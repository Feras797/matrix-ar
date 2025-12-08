"""
Jarvis Touch-to-Talk Mode.

Hold temple arm to record, release to execute command with Claude agent.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from typing import TYPE_CHECKING, Callable

from matrix_ar.agent.claude import invoke_claude_agent
from matrix_ar.audio.microphone import AudioBuffer, disable_mic, enable_mic, send_ai_mode_init
from matrix_ar.audio.transcription import ElevenLabsTranscriber
from matrix_ar.constants import CMD_EXIT_AI_MODE, UART_TX_CHAR_UUID
from matrix_ar.core.display import filter_for_glasses, send_text

if TYPE_CHECKING:
    from matrix_ar.core.connection import G1Connection

logger = logging.getLogger(__name__)


class JarvisTouchMode:
    """
    Jarvis touch-to-talk mode.

    Hold temple arm -> start recording
    Release temple arm -> execute with Claude agent

    States:
    - IDLE: Waiting for long-press start
    - RECORDING: User is holding, transcribing speech
    - PROCESSING: Sending to Claude agent
    - DISPLAYING: Showing response
    """

    STATE_IDLE = "idle"
    STATE_RECORDING = "recording"
    STATE_PROCESSING = "processing"
    STATE_DISPLAYING = "displaying"

    def __init__(
        self,
        connection: G1Connection,
        tools: list[Callable] | None = None,
        system_instruction: str | None = None,
    ):
        """
        Initialize touch-to-talk mode.

        Args:
            connection: G1Connection to the glasses.
            tools: Optional list of tools for Claude agent.
            system_instruction: Optional system instruction for Claude.
        """
        self.connection = connection
        self.tools = tools
        self.system_instruction = system_instruction
        self.audio_buffer = AudioBuffer()

        self._state = self.STATE_IDLE
        self._should_exit = False
        self._keyboard_exit = False

        # Touch events (set by notification handler)
        self._touch_start_event = asyncio.Event()
        self._touch_end_event = asyncio.Event()

        # Transcription state
        self._transcriber: ElevenLabsTranscriber | None = None
        self._transcription_task: asyncio.Task | None = None
        self._recorded_text = ""
        self._last_display_text = ""

    async def run(self) -> None:
        """Run touch-to-talk mode until exit."""
        logger.info("Starting Jarvis touch-to-talk mode...")
        print("\n  Starting Jarvis touch-to-talk mode...")
        print("  HOLD temple arm to record, RELEASE to execute")
        print("  Press Enter to exit.\n")

        # Initialize AI mode (required before mic enable)
        print("  Initializing AI mode...")
        await send_ai_mode_init(self.connection)
        print("  Waiting for glasses to settle...")
        await asyncio.sleep(2.0)

        # Enable mic (keep enabled for entire session)
        print("  Enabling microphone...")
        await enable_mic(self.connection)
        await asyncio.sleep(0.5)

        try:
            while not self._should_exit:
                if self._state == self.STATE_IDLE:
                    await self._handle_idle_state()

                elif self._state == self.STATE_RECORDING:
                    await self._handle_recording_state()

                elif self._state == self.STATE_PROCESSING:
                    await self._handle_processing_state()

                elif self._state == self.STATE_DISPLAYING:
                    await self._handle_displaying_state()

        finally:
            await self._cleanup()

    async def _handle_idle_state(self) -> None:
        """Handle idle state - waiting for long-press."""
        await send_text(self.connection, "Hold temple to speak")
        print("  [JARVIS-TOUCH] Ready - hold temple arm to record")

        # Clear events and buffer
        self._touch_start_event.clear()
        self._touch_end_event.clear()
        self.audio_buffer.clear()

        # Wait for touch start or exit
        while not self._touch_start_event.is_set() and not self._should_exit:
            await asyncio.sleep(0.05)

        if self._should_exit:
            return

        self._state = self.STATE_RECORDING

    async def _handle_recording_state(self) -> None:
        """Handle recording state - user is holding temple."""
        # Immediately suppress Even AI mode
        await self._suppress_even_ai()

        # Show recording indicator
        await send_text(self.connection, "Recording...")
        print("\n  [JARVIS-TOUCH] Recording started - speak now")

        # Reset state
        self._recorded_text = ""
        self._last_display_text = ""
        self._touch_end_event.clear()
        self.audio_buffer.clear()

        # Start fresh transcription session
        self._transcriber = ElevenLabsTranscriber(
            self._transcription_callback,
            self.audio_buffer,
        )
        self._transcription_task = asyncio.create_task(self._transcriber.start())

        # Keep recording until touch end or exit
        refresh_counter = 0
        while not self._touch_end_event.is_set() and not self._should_exit:
            # Periodically refresh screen to maintain control over Even AI
            refresh_counter += 1
            if refresh_counter >= 4 and self._last_display_text:  # ~200ms
                await send_text(self.connection, self._last_display_text)
                refresh_counter = 0
            await asyncio.sleep(0.05)

        # Stop transcription
        if self._transcriber:
            self._transcriber.stop()
        if self._transcription_task:
            self._transcription_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._transcription_task

        if self._should_exit:
            return

        self._state = self.STATE_PROCESSING

    async def _handle_processing_state(self) -> None:
        """Handle processing state - execute command with Claude."""
        await send_text(self.connection, "Processing...")
        print(f"\n  [JARVIS-TOUCH] Processing: {self._recorded_text}")

        if self._recorded_text.strip():
            agent_response = await invoke_claude_agent(
                self._recorded_text,
                tools=self.tools,
                system_instruction=self.system_instruction,
            )
            print(f"  [AGENT] Response: {agent_response}")

            display_response = filter_for_glasses(agent_response)
            self._last_display_text = display_response
        else:
            self._last_display_text = "No speech detected"
            print("  [JARVIS-TOUCH] No speech detected")

        self._state = self.STATE_DISPLAYING

    async def _handle_displaying_state(self) -> None:
        """Handle displaying state - show response."""
        # Send response multiple times to ensure display
        for _ in range(3):
            await send_text(self.connection, self._last_display_text)
            await asyncio.sleep(0.5)

        print(f"  [JARVIS-TOUCH] Displayed: {self._last_display_text}")

        # Wait briefly then return to idle
        await asyncio.sleep(2.0)
        self._state = self.STATE_IDLE

    async def _transcription_callback(self, text: str, is_final: bool = False) -> None:
        """Callback for transcription updates."""
        if text.strip():
            self._recorded_text = text.strip()
            self._last_display_text = text.strip()

            marker = "[FINAL]" if is_final else "[...]"
            print(f"  {marker} {text}")

            # Update glasses display
            await send_text(self.connection, text.strip())

    async def _suppress_even_ai(self) -> None:
        """Attempt to suppress Even AI mode."""
        # Send exit AI mode command
        try:
            if self.connection.right_client and self.connection.right_client.is_connected:
                await self.connection.right_client.write_gatt_char(
                    UART_TX_CHAR_UUID, CMD_EXIT_AI_MODE, response=False
                )
            if self.connection.left_client and self.connection.left_client.is_connected:
                await self.connection.left_client.write_gatt_char(
                    UART_TX_CHAR_UUID, CMD_EXIT_AI_MODE, response=False
                )
        except Exception as e:
            logger.warning(f"Failed to send exit AI command: {e}")

        # Immediately override screen with our text (0x70 mode)
        await send_text(self.connection, "Recording...")
        await asyncio.sleep(0.02)
        await send_text(self.connection, "Recording...")

    async def _cleanup(self) -> None:
        """Cleanup on exit."""
        if self._transcriber:
            self._transcriber.stop()
        if self._transcription_task:
            self._transcription_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._transcription_task

        await disable_mic(self.connection)
        await send_text(self.connection, " ")
        print("\n  Jarvis touch-to-talk mode stopped.")

    def on_long_press_start(self) -> None:
        """Called when long-press starts (0x17)."""
        logger.info("Long-press start detected")
        print("  [GESTURE] Long-press START - beginning recording")
        self._touch_start_event.set()

    def on_long_press_end(self) -> None:
        """Called when long-press ends (0x18 or 0x24)."""
        logger.info("Long-press end detected")
        print("  [GESTURE] Long-press END - stopping recording")
        self._touch_end_event.set()

    def request_exit(self) -> None:
        """Request touch mode to exit."""
        self._keyboard_exit = True
        self._should_exit = True
        self._touch_start_event.set()  # Wake up from waiting
        self._touch_end_event.set()  # Wake up from recording
