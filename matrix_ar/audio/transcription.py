"""
Speech-to-Text Transcription.

ElevenLabs WebSocket-based transcription for both G1 mic and local mic.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
from abc import ABC, abstractmethod
from contextlib import suppress
from typing import TYPE_CHECKING, Awaitable, Callable, Protocol

import lc3
import websockets

from matrix_ar.audio.microphone import AudioBuffer
from matrix_ar.constants import (
    ELEVENLABS_WS_URL,
    LC3_FRAME_DURATION_US,
    LC3_FRAME_SIZE,
    LC3_FRAMES_PER_CHUNK,
    LC3_SAMPLE_RATE,
)

if TYPE_CHECKING:
    from matrix_ar.core.connection import G1Connection

logger = logging.getLogger(__name__)

# Type alias for transcription callback
TranscriptionCallback = Callable[[str, bool], Awaitable[None]]


class BaseTranscriber(ABC):
    """Abstract base class for transcription services."""

    def __init__(self, callback: TranscriptionCallback):
        """
        Initialize transcriber.

        Args:
            callback: Async function called with (text, is_final) for each transcript.
        """
        self.callback = callback
        self._stop_event = asyncio.Event()

    @abstractmethod
    async def start(self) -> None:
        """Start transcription."""
        pass

    def stop(self) -> None:
        """Signal transcription to stop."""
        self._stop_event.set()

    @property
    def is_stopped(self) -> bool:
        """Check if transcription has been stopped."""
        return self._stop_event.is_set()


class ElevenLabsTranscriber(BaseTranscriber):
    """
    ElevenLabs-based transcription for G1 microphone audio.

    Handles LC3 decoding and WebSocket streaming to ElevenLabs API.
    """

    def __init__(
        self,
        callback: TranscriptionCallback,
        audio_buffer: AudioBuffer,
    ):
        """
        Initialize ElevenLabs transcriber.

        Args:
            callback: Async function called with (text, is_final) for each transcript.
            audio_buffer: Buffer containing LC3-encoded audio from G1 mic.
        """
        super().__init__(callback)
        self.audio_buffer = audio_buffer
        self._decoder: lc3.Decoder | None = None

    def _init_decoder(self) -> bool:
        """Initialize LC3 decoder if needed."""
        if self._decoder is not None:
            return True

        try:
            self._decoder = lc3.Decoder(
                frame_duration_us=LC3_FRAME_DURATION_US,
                sample_rate_hz=LC3_SAMPLE_RATE,
                num_channels=1,
            )
            logger.info("LC3 decoder initialized (16kHz, 10ms frames)")
            return True
        except Exception as e:
            logger.error(f"Error initializing LC3 decoder: {e}")
            return False

    async def start(self) -> None:
        """Start transcription from G1 microphone."""
        api_key = os.environ.get("ELEVEN_LABS_API")
        if not api_key:
            logger.error("ELEVEN_LABS_API environment variable not set")
            return

        if not self._init_decoder():
            return

        headers = {"xi-api-key": api_key}

        try:
            async with websockets.connect(ELEVENLABS_WS_URL, additional_headers=headers) as ws:
                # Wait for session_started
                msg = await ws.recv()
                session_data = json.loads(msg)
                if session_data.get("message_type") == "session_started":
                    logger.info("ElevenLabs session started")

                # Run send and receive concurrently
                await asyncio.gather(
                    self._send_audio(ws),
                    self._receive_transcripts(ws),
                )

        except websockets.exceptions.WebSocketException as e:
            logger.error(f"ElevenLabs connection failed: {e}")
        except Exception as e:
            logger.error(f"ElevenLabs error: {e}")

    async def _send_audio(self, ws: websockets.WebSocketClientProtocol) -> None:
        """Send LC3 audio chunks to ElevenLabs."""
        frames_decoded = 0
        decode_errors = 0
        chunks_sent = 0
        pcm_buffer = bytearray()

        while not self.is_stopped:
            lc3_frame = await self.audio_buffer.get(timeout=0.5)
            if lc3_frame is None:
                # Send any remaining buffered audio on timeout
                if pcm_buffer:
                    await self._send_pcm_chunk(ws, pcm_buffer)
                    chunks_sent += 1
                    pcm_buffer.clear()
                continue

            # Decode LC3 frames (200-byte packet = 10 x 20-byte frames)
            num_frames = len(lc3_frame) // LC3_FRAME_SIZE

            for frame_idx in range(num_frames):
                start = frame_idx * LC3_FRAME_SIZE
                end = start + LC3_FRAME_SIZE
                frame_data = lc3_frame[start:end]

                if len(frame_data) < LC3_FRAME_SIZE:
                    break

                try:
                    pcm_data = self._decoder.decode(frame_data, bit_depth=16)
                    frames_decoded += 1
                    pcm_buffer.extend(pcm_data)

                    # Send when we have enough buffered (~250ms)
                    if frames_decoded % LC3_FRAMES_PER_CHUNK == 0 and pcm_buffer:
                        await self._send_pcm_chunk(ws, pcm_buffer)
                        chunks_sent += 1
                        pcm_buffer.clear()

                except Exception as e:
                    decode_errors += 1
                    if decode_errors <= 5:
                        logger.warning(f"LC3 decode error: {e}")

        logger.info(f"Audio send done: {frames_decoded} frames, {chunks_sent} chunks")

    async def _send_pcm_chunk(
        self,
        ws: websockets.WebSocketClientProtocol,
        pcm_data: bytes | bytearray,
    ) -> None:
        """Send a PCM audio chunk to ElevenLabs."""
        try:
            audio_b64 = base64.b64encode(bytes(pcm_data)).decode()
            await ws.send(json.dumps({
                "message_type": "input_audio_chunk",
                "audio_base_64": audio_b64,
                "sample_rate": LC3_SAMPLE_RATE,
            }))
        except Exception as e:
            logger.warning(f"Error sending audio chunk: {e}")

    async def _receive_transcripts(self, ws: websockets.WebSocketClientProtocol) -> None:
        """Receive transcription results from ElevenLabs."""
        while not self.is_stopped:
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=0.5)
                data = json.loads(msg)
                msg_type = data.get("message_type")

                if msg_type == "partial_transcript":
                    text = data.get("text", "")
                    if text.strip():
                        await self.callback(text, False)
                elif msg_type == "committed_transcript":
                    text = data.get("text", "")
                    if text.strip():
                        await self.callback(text, True)
                elif msg_type == "error":
                    logger.error(f"ElevenLabs error: {data}")

            except asyncio.TimeoutError:
                continue
            except websockets.exceptions.ConnectionClosed:
                logger.info("WebSocket closed")
                break
            except Exception as e:
                if not self.is_stopped:
                    logger.error(f"Error receiving transcript: {e}")
                break


class LocalMicTranscriber(BaseTranscriber):
    """
    ElevenLabs-based transcription using computer's microphone.

    Requires sounddevice package.
    """

    def __init__(self, callback: TranscriptionCallback):
        """
        Initialize local mic transcriber.

        Args:
            callback: Async function called with (text, is_final) for each transcript.
        """
        super().__init__(callback)
        self._audio_queue: asyncio.Queue[bytes] = asyncio.Queue()

    async def start(self) -> None:
        """Start transcription from local microphone."""
        try:
            import sounddevice as sd
        except ImportError:
            logger.error("sounddevice not installed. Run: pip install sounddevice")
            return

        api_key = os.environ.get("ELEVEN_LABS_API")
        if not api_key:
            logger.error("ELEVEN_LABS_API environment variable not set")
            return

        # Audio callback for sounddevice
        def audio_callback(indata, frames, time_info, status):
            if status:
                logger.warning(f"Audio status: {status}")
            try:
                self._audio_queue.put_nowait(bytes(indata))
            except asyncio.QueueFull:
                pass

        # Start microphone stream
        try:
            stream = sd.InputStream(
                samplerate=16000,
                channels=1,
                dtype="int16",
                blocksize=1600,  # 100ms chunks at 16kHz
                callback=audio_callback,
            )
            stream.start()
            logger.info("Local microphone started (16kHz, mono)")
        except Exception as e:
            logger.error(f"Error starting microphone: {e}")
            return

        headers = {"xi-api-key": api_key}

        try:
            async with websockets.connect(ELEVENLABS_WS_URL, additional_headers=headers) as ws:
                msg = await ws.recv()
                session_data = json.loads(msg)
                if session_data.get("message_type") == "session_started":
                    logger.info("ElevenLabs session started")

                await asyncio.gather(
                    self._send_local_audio(ws),
                    self._receive_transcripts(ws),
                )

        except Exception as e:
            logger.error(f"ElevenLabs error: {e}")
        finally:
            stream.stop()
            stream.close()

    async def _send_local_audio(self, ws: websockets.WebSocketClientProtocol) -> None:
        """Send local mic audio to ElevenLabs."""
        chunks_sent = 0

        while not self.is_stopped:
            try:
                pcm_data = await asyncio.wait_for(self._audio_queue.get(), timeout=0.5)
                audio_b64 = base64.b64encode(pcm_data).decode()
                await ws.send(json.dumps({
                    "message_type": "input_audio_chunk",
                    "audio_base_64": audio_b64,
                    "sample_rate": 16000,
                }))
                chunks_sent += 1
            except asyncio.TimeoutError:
                continue
            except Exception as e:
                if not self.is_stopped:
                    logger.warning(f"Error sending audio: {e}")
                break

        logger.info(f"Local audio send done: {chunks_sent} chunks")

    async def _receive_transcripts(self, ws: websockets.WebSocketClientProtocol) -> None:
        """Receive transcription results (same as ElevenLabsTranscriber)."""
        while not self.is_stopped:
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=0.5)
                data = json.loads(msg)
                msg_type = data.get("message_type")

                if msg_type == "partial_transcript":
                    text = data.get("text", "")
                    if text.strip():
                        await self.callback(text, False)
                elif msg_type == "committed_transcript":
                    text = data.get("text", "")
                    if text.strip():
                        await self.callback(text, True)

            except asyncio.TimeoutError:
                continue
            except websockets.exceptions.ConnectionClosed:
                break
            except Exception as e:
                if not self.is_stopped:
                    logger.error(f"Error receiving transcript: {e}")
                break
