#!/usr/bin/env python3
"""
Interactive G1 Glasses Connection Tool

Scans for all G1 devices, lets you select which to connect to,
and maintains a continuous connection for sending messages.

Usage:
    python g1_interactive.py
"""
import asyncio
import sys
import logging
import io
import zlib
import signal
import json
import base64
import os
import inspect
import re
from contextlib import suppress

from dotenv import load_dotenv
import websockets
import lc3
from bleak import BleakClient, BleakScanner

# Optional: sounddevice for computer mic fallback
try:
    import sounddevice as sd
    SOUNDDEVICE_AVAILABLE = True
except ImportError:
    SOUNDDEVICE_AVAILABLE = False
from PIL import Image, ImageDraw, ImageFont

# Load environment variables from .env file
load_dotenv()
# Also load claude_agent_app environment
load_dotenv(os.path.join(os.path.dirname(__file__), 'claude_agent_app', 'anthropic_agent', '.env'))

# Add claude_agent_app to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'claude_agent_app'))

# Graceful shutdown flag
shutdown_requested = False

def signal_handler(sig, frame):
    """Handle Ctrl+C gracefully."""
    global shutdown_requested
    if shutdown_requested:
        # Second Ctrl+C - force exit
        print("\nForce exit.")
        sys.exit(1)
    shutdown_requested = True
    print("\n\nShutting down gracefully... (Ctrl+C again to force)")

# Configure logging
logging.basicConfig(level=logging.WARNING, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Nordic UART Service UUIDs
UART_SERVICE_UUID = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"
UART_TX_CHAR_UUID = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"  # Write to glasses
UART_RX_CHAR_UUID = "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"  # Receive from glasses

# Command bytes
CMD_INIT_AI_MODE = 0x4D
CMD_TEXT_DISPLAY = 0x4E
CMD_HEARTBEAT = 0x25

# Image transmission commands
CMD_IMAGE_DATA = 0x15
CMD_IMAGE_FINISH = 0x20
CMD_IMAGE_CRC = 0x16
IMAGE_ADDRESS = bytes([0x00, 0x1c, 0x00, 0x00])

# Microphone commands
CMD_MIC_CONTROL = 0x0E
CMD_MIC_DATA = 0xF1
MIC_ENABLE = 0x01
MIC_DISABLE = 0x00

# Gesture commands (touchpad tap events)
CMD_GESTURE = 0xF5
GESTURE_DOUBLE_TAP = 0x00  # Use this for transcription toggle
GESTURE_SINGLE_TAP = 0x01
# Note: Long-press (0x17/0x18) triggers built-in Even AI mode - don't use

# ElevenLabs realtime STT
ELEVENLABS_WS_URL = "wss://api.elevenlabs.io/v1/speech-to-text/realtime?model_id=scribe_v2_realtime"

# LC3 decoder for G1 microphone audio
# G1 sends LC3 encoded audio at 16kHz with 10ms frame duration
LC3_SAMPLE_RATE = 16000
LC3_FRAME_DURATION_US = 10000  # 10ms
LC3_FRAME_SIZE = 20  # Each LC3 frame is 20 bytes (G1 sends 200-byte packets = 10 frames)
lc3_decoder = None  # Initialized on first use

# AI/Screen control commands (not needed - NEW_CONTENT flag handles clearing)
# CMD_START_AI = 0xF5
# SUBCMD_STOP = 0x18

# Screen status byte components
# Lower nibble: action (0x01 = NEW_CONTENT, 0x00 = continuation)
# Upper nibble: mode
#   0x30 = AI_DISPLAYING    - TRIGGERS AI LISTENING (don't use!)
#   0x40 = DISPLAY_COMPLETE - TRIGGERS AI LISTENING (don't use!)
#   0x50 = MANUAL_MODE      - TRIGGERS AI LISTENING (don't use!)
#   0x70 = TEXT_SHOW        - Simple text display, NO AI mode
SCREEN_NEW_CONTENT = 0x01
SCREEN_TEXT_SHOW = 0x70  # Use this for text display without AI mode

# Global sequence counter for packet ordering
_text_seq = 0

# Global queue for microphone audio data
audio_queue = asyncio.Queue()

# Double-tap transcription toggle state
_toggle_transcription_requested = False
_transcription_active = False
_transcription_task = None
_transcription_stop_event = None

# Jarvis voice-activated mode state
_jarvis_display_active = False  # True = showing transcription, False = standby (listening for "Jarvis")

# Display constants
DISPLAY_WIDTH = 576
DISPLAY_HEIGHT = 136
IMAGE_PACKET_SIZE = 194

# Sample ASCII art for testing
SAMPLE_ASCII_ART = """
  ____  _    ___ _
 / ___|| |  / _ | |__ _ ___ ___
| |  _ | | | | | | '_ | / __/ __|
| |_| || |_| |_| | |_) | \__ \__ \\
 \\____|___|\\___/|_.__/|_|___/___/

     Even Realities G1 Test
"""

# Path to sample BMP files from Even demo app
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SAMPLE_BMP_1 = os.path.join(SCRIPT_DIR, "assets", "sample_1.bmp")
SAMPLE_BMP_2 = os.path.join(SCRIPT_DIR, "assets", "sample_2.bmp")


# Debug flag for MIC data
_mic_debug = False
_mic_packet_count = 0

def notification_handler(sender, data: bytearray):
    """Handle incoming BLE notifications from glasses."""
    global _mic_packet_count

    if len(data) < 1:
        return

    cmd = data[0]

    # MIC audio data (0xF1)
    if cmd == CMD_MIC_DATA:
        seq = data[1] if len(data) > 1 else 0
        audio_bytes = bytes(data[2:])
        _mic_packet_count += 1

        if _mic_debug:
            print(f"  [MIC] Audio packet #{_mic_packet_count} seq={seq} len={len(audio_bytes)} bytes")

        try:
            audio_queue.put_nowait(audio_bytes)
        except asyncio.QueueFull:
            pass

    # MIC control response (0x0E)
    elif cmd == CMD_MIC_CONTROL:
        if len(data) >= 2:
            status = data[1]
            enable = data[2] if len(data) > 2 else 0
            status_str = "SUCCESS" if status == 0xC9 else "FAILED"
            print(f"  [MIC] Enable response: {status_str} (0x{status:02X})")

    # Gesture events (0xF5) - touchpad taps
    elif cmd == CMD_GESTURE:
        global _toggle_transcription_requested
        gesture = data[1] if len(data) > 1 else 0
        if gesture == GESTURE_DOUBLE_TAP:
            print("  [GESTURE] Double-tap - toggling transcription")
            _toggle_transcription_requested = True
        elif gesture == GESTURE_SINGLE_TAP:
            print("  [GESTURE] Single-tap detected")

    # Other notifications - debug print unknown commands
    elif _mic_debug:
        print(f"  [BLE] Notification cmd=0x{cmd:02X} len={len(data)}")


def get_next_seq():
    """Get next sequence number for packet ordering."""
    global _text_seq
    _text_seq = (_text_seq + 1) % 256
    return _text_seq


async def clear_screen(right_client, left_client):
    """
    Clear screen by sending empty/minimal text with NEW_CONTENT flag.

    Note: The 0xF5 command triggers AI mode, so we use text with NEW_CONTENT flag instead.
    The NEW_CONTENT bit (0x01) in screen status automatically clears previous content.
    """
    # Send a single space with NEW_CONTENT flag to clear
    # The 0x41 status byte (DISPLAY_COMPLETE | NEW_CONTENT) clears and shows new content
    clear_packet = build_text_packet(" ", seq=get_next_seq())

    if right_client and right_client.is_connected:
        try:
            await right_client.write_gatt_char(UART_TX_CHAR_UUID, clear_packet, response=True)
        except Exception as e:
            logger.error(f"Failed to clear RIGHT: {e}")

    if left_client and left_client.is_connected:
        try:
            await left_client.write_gatt_char(UART_TX_CHAR_UUID, clear_packet, response=True)
        except Exception as e:
            logger.error(f"Failed to clear LEFT: {e}")

    await asyncio.sleep(0.05)  # Brief delay for glasses to process


def load_bmp_file(filepath: str) -> bytes:
    """Load a BMP file from disk and return raw bytes."""
    try:
        with open(filepath, 'rb') as f:
            return f.read()
    except FileNotFoundError:
        print(f"  Error: File not found: {filepath}")
        return None
    except Exception as e:
        print(f"  Error loading BMP: {e}")
        return None


def render_ascii_to_bmp(ascii_art: str) -> bytes:
    """
    Render ASCII art text to a 576x136 1-bit BMP image.
    Returns raw BMP file bytes.
    """
    # Create white background image
    img = Image.new('RGB', (DISPLAY_WIDTH, DISPLAY_HEIGHT), color='white')
    draw = ImageDraw.Draw(img)

    # Try to use a monospace font, fall back to default
    try:
        # Try common monospace fonts
        font = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", 14)
    except (IOError, OSError):
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 14)
        except (IOError, OSError):
            # Fall back to default font
            font = ImageFont.load_default()

    # Draw the ASCII art text in black
    draw.text((10, 10), ascii_art.strip(), fill='black', font=font)

    # Convert to 1-bit (black and white)
    img_1bit = img.convert('1')

    # Save to BMP format in memory
    bmp_buffer = io.BytesIO()
    img_1bit.save(bmp_buffer, format='BMP')
    bmp_bytes = bmp_buffer.getvalue()

    return bmp_bytes


def calculate_crc32(data: bytes) -> int:
    """Calculate CRC32 checksum for image verification."""
    # Use zlib's crc32 (same as CRC32-XZ)
    return zlib.crc32(data) & 0xFFFFFFFF


async def send_packet_to_lenses(right_client, left_client, packet, use_response=True):
    """Send a packet to both lenses in parallel."""
    async def send_to_lens(client, name):
        if client and client.is_connected:
            try:
                await client.write_gatt_char(UART_TX_CHAR_UUID, packet, response=use_response)
            except Exception as e:
                logger.error(f"Failed to send to {name}: {e}")

    await asyncio.gather(
        send_to_lens(right_client, "RIGHT"),
        send_to_lens(left_client, "LEFT")
    )


async def send_image(right_client, left_client, bmp_data: bytes, speed_mode: str = "normal"):
    """
    Send a BMP image to the glasses using the image protocol.

    Speed modes:
    - normal: 10ms delay, sequential sends, with ACK (safest)
    - fast: 5ms delay, parallel sends, with ACK
    - turbo: 2ms delay, parallel sends, no ACK (fastest, may lose packets)
    """
    import time
    start_time = time.time()

    # Configure based on speed mode
    if speed_mode == "fast":
        delay = 0.005
        parallel = True
        use_response = True
    elif speed_mode == "turbo":
        delay = 0.002
        parallel = True
        use_response = False
    else:  # normal
        delay = 0.010
        parallel = False
        use_response = True

    # Prepend address header to image data
    image_with_address = IMAGE_ADDRESS + bmp_data

    # Calculate CRC on the address-prefixed data
    crc = calculate_crc32(image_with_address)

    # Split into packets - each packet needs [0x15, index, ...data...]
    packets = []
    for idx, i in enumerate(range(0, len(bmp_data), IMAGE_PACKET_SIZE)):
        chunk = bmp_data[i:i + IMAGE_PACKET_SIZE]
        if idx == 0:
            packet = bytes([CMD_IMAGE_DATA, idx & 0xFF]) + IMAGE_ADDRESS + chunk
        else:
            packet = bytes([CMD_IMAGE_DATA, idx & 0xFF]) + chunk
        packets.append(packet)

    print(f"  Sending image: {len(bmp_data)} bytes in {len(packets)} packets ({speed_mode} mode)...")

    # Send packets to both lenses
    for idx, packet in enumerate(packets):
        if parallel:
            # Fast/turbo: send to both lenses in parallel
            await send_packet_to_lenses(right_client, left_client, packet, use_response)
        else:
            # Normal: send sequentially
            if right_client and right_client.is_connected:
                try:
                    await right_client.write_gatt_char(UART_TX_CHAR_UUID, packet, response=use_response)
                except Exception as e:
                    logger.error(f"Failed to send packet {idx} to RIGHT: {e}")

            if left_client and left_client.is_connected:
                try:
                    await left_client.write_gatt_char(UART_TX_CHAR_UUID, packet, response=use_response)
                except Exception as e:
                    logger.error(f"Failed to send packet {idx} to LEFT: {e}")

        # Progress indicator (less frequent for speed)
        if speed_mode == "normal" and ((idx + 1) % 10 == 0 or idx == len(packets) - 1):
            print(f"  Progress: {idx + 1}/{len(packets)} packets")

        await asyncio.sleep(delay)

    # Send finish command: [0x20, 0x0d, 0x0e]
    finish_cmd = bytes([CMD_IMAGE_FINISH, 0x0d, 0x0e])
    if parallel:
        await send_packet_to_lenses(right_client, left_client, finish_cmd, use_response=True)
    else:
        if right_client and right_client.is_connected:
            await right_client.write_gatt_char(UART_TX_CHAR_UUID, finish_cmd, response=True)
        if left_client and left_client.is_connected:
            await left_client.write_gatt_char(UART_TX_CHAR_UUID, finish_cmd, response=True)

    await asyncio.sleep(0.05)

    # Send CRC verification
    crc_bytes = crc.to_bytes(4, byteorder='little')
    crc_cmd = bytes([CMD_IMAGE_CRC]) + crc_bytes
    if parallel:
        await send_packet_to_lenses(right_client, left_client, crc_cmd, use_response=True)
    else:
        if right_client and right_client.is_connected:
            await right_client.write_gatt_char(UART_TX_CHAR_UUID, crc_cmd, response=True)
        if left_client and left_client.is_connected:
            await left_client.write_gatt_char(UART_TX_CHAR_UUID, crc_cmd, response=True)

    elapsed = time.time() - start_time
    print(f"  Image sent! CRC: 0x{crc:08X} ({elapsed:.2f}s)")
    return True


async def scan_all_g1_devices(timeout: int = 10):
    """Scan for all G1 devices and group by device ID."""
    print(f"\n🔍 Scanning for G1 devices ({timeout}s)...")
    devices = await BleakScanner.discover(timeout=timeout)

    g1_devices = {}
    for device in devices:
        name = device.name or ""
        if "G1_" in name:
            # Extract device ID (e.g., "99" from "Even G1_99_L_xxxx")
            parts = name.split("_")
            if len(parts) >= 2:
                device_id = parts[1]
                side = "left" if "_L_" in name else "right" if "_R_" in name else "unknown"

                if device_id not in g1_devices:
                    g1_devices[device_id] = {"left": None, "right": None}

                g1_devices[device_id][side] = {
                    "name": name,
                    "address": device.address
                }

    return g1_devices


def display_devices(devices: dict):
    """Display found devices in a nice format."""
    if not devices:
        print("\n❌ No G1 devices found.")
        print("Make sure:")
        print("  1. Glasses are out of the charging case")
        print("  2. Bluetooth is enabled on your computer")
        print("  3. Glasses are not connected to another device")
        return False

    print("\n" + "=" * 50)
    print("  Found G1 Devices")
    print("=" * 50)

    device_list = sorted(devices.keys())
    for i, device_id in enumerate(device_list, 1):
        lenses = devices[device_id]
        print(f"\n  [{i}] G1_{device_id}")
        print("  " + "-" * 40)
        if lenses["left"]:
            print(f"      Left:  {lenses['left']['name']}")
        else:
            print("      Left:  NOT FOUND")
        if lenses["right"]:
            print(f"      Right: {lenses['right']['name']}")
        else:
            print("      Right: NOT FOUND")

    print("\n" + "=" * 50)
    return True


async def connect_single(device_address: str, device_name: str, max_retries: int = 3):
    """Connect to a single BLE device."""
    client = None

    for attempt in range(1, max_retries + 1):
        try:
            print(f"  Connecting to {device_name}... (attempt {attempt}/{max_retries})")
            client = BleakClient(device_address)
            await client.connect(timeout=20.0)
            break
        except Exception as e:
            print(f"  ⚠️  Connection attempt {attempt} failed: {e}")
            if attempt == max_retries:
                print(f"  ❌ Failed to connect after {max_retries} attempts")
                return None
            print("  Retrying in 2 seconds...")
            await asyncio.sleep(2.0)

    if not client or not client.is_connected:
        print(f"  ❌ Failed to connect to {device_name}")
        return None

    print(f"  ✅ Connected to {device_name}")

    # Subscribe to notifications (silent)
    try:
        await client.start_notify(UART_RX_CHAR_UUID, notification_handler)
    except Exception:
        pass  # Silent failure

    # NOTE: Removed AI mode initialization (CMD_INIT_AI_MODE 0x4D) as it triggers
    # "Even AI listening..." mode. Text/image display works without it.

    return client


def build_text_packet(text: str, seq: int = 0, page: int = 1, max_pages: int = 1):
    """Build a text display packet for G1 glasses.

    Screen status byte structure:
    - Lower nibble (action): 0x01 = NEW_CONTENT (clear and show new)
    - Upper nibble (mode): 0x70 = TEXT_SHOW (simple text, no AI mode)

    Uses 0x71 = TEXT_SHOW | NEW_CONTENT to display text WITHOUT triggering AI listening.
    """
    text_bytes = text.encode('utf-8')

    # Use TEXT_SHOW mode (0x70) to avoid triggering AI listening mode
    # 0x71 = SCREEN_TEXT_SHOW (0x70) | SCREEN_NEW_CONTENT (0x01)
    screen_status = SCREEN_TEXT_SHOW | SCREEN_NEW_CONTENT

    header = bytes([
        CMD_TEXT_DISPLAY,  # 0x4E - Text command
        seq & 0xFF,        # Sequence number
        1,                 # Total packets
        0,                 # Packet index
        screen_status,     # Screen status with NEW_CONTENT flag
        0x00,              # Position high byte
        0x00,              # Position low byte
        page & 0xFF,       # Page number
        max_pages & 0xFF   # Max pages
    ])

    return header + text_bytes


# clear_screen() removed - not needed!
# The NEW_CONTENT flag (0x01) in status byte 0x71 tells glasses to replace content automatically.


async def send_text(right_client, left_client, text: str):
    """Send text instantly to glasses.

    The NEW_CONTENT flag (0x01) in status byte 0x71 tells glasses to
    replace display content automatically - no separate clear needed.
    Uses parallel non-blocking sends for instant display.
    """
    seq = get_next_seq()
    packet = build_text_packet(text, seq=seq)

    # Send to BOTH glasses in parallel with non-blocking writes
    # response=False means don't wait for BLE acknowledgment (faster)
    async def send_to_glass(client, name):
        if client and client.is_connected:
            try:
                await client.write_gatt_char(UART_TX_CHAR_UUID, packet, response=True)
                logger.debug(f"Text sent to {name}")
            except Exception as e:
                logger.error(f"Failed to send to {name}: {e}")

    # Parallel send to both glasses simultaneously
    await asyncio.gather(
        send_to_glass(right_client, "RIGHT"),
        send_to_glass(left_client, "LEFT")
    )


async def send_heartbeat(right_client, left_client, seq: int):
    """Send heartbeat to maintain connection."""
    heartbeat = bytes([CMD_HEARTBEAT, 0x06, 0x00, seq & 0xFF, 0x04, seq & 0xFF])

    if right_client and right_client.is_connected:
        try:
            await right_client.write_gatt_char(UART_TX_CHAR_UUID, heartbeat, response=False)
        except:
            pass

    if left_client and left_client.is_connected:
        try:
            await left_client.write_gatt_char(UART_TX_CHAR_UUID, heartbeat, response=False)
        except:
            pass


async def heartbeat_loop(right_client, left_client, stop_event: asyncio.Event):
    """Background task to send heartbeats."""
    seq = 0
    while not stop_event.is_set():
        await send_heartbeat(right_client, left_client, seq)
        seq = (seq + 1) % 256
        await asyncio.sleep(5)


async def enable_mic(client):
    """Enable G1 microphone on the specified glass."""
    if client and client.is_connected:
        cmd = bytes([CMD_MIC_CONTROL, MIC_ENABLE])
        await client.write_gatt_char(UART_TX_CHAR_UUID, cmd, response=True)


async def disable_mic(client):
    """Disable G1 microphone on the specified glass."""
    if client and client.is_connected:
        cmd = bytes([CMD_MIC_CONTROL, MIC_DISABLE])
        await client.write_gatt_char(UART_TX_CHAR_UUID, cmd, response=True)


async def start_transcription(right_client, left_client):
    """Start mic and transcription (triggered by double-tap)."""
    global audio_queue, _mic_debug, _mic_packet_count
    global _transcription_active, _transcription_task, _transcription_stop_event

    if _transcription_active:
        return  # Already recording

    print("\n  Starting transcription...")
    _transcription_active = True
    _transcription_stop_event = asyncio.Event()

    # Reset audio state
    _mic_debug = True
    _mic_packet_count = 0
    audio_queue = asyncio.Queue()

    last_text = {"value": ""}

    async def display_transcript(text, is_final=False):
        """Display transcript on glasses and terminal."""
        if text != last_text["value"]:
            last_text["value"] = text
            await send_text(right_client, left_client, text)
            marker = "[FINAL]" if is_final else "[...]"
            print(f"  {marker} {text}")

    # Enable MIC on right glass (has the microphone)
    await enable_mic(right_client)
    await asyncio.sleep(0.5)  # Wait for mic to initialize

    # Start transcription task
    _transcription_task = asyncio.create_task(
        elevenlabs_transcription(display_transcript, _transcription_stop_event)
    )
    print("  Transcribing... (double-tap to stop)")


async def stop_transcription(right_client, left_client):
    """Stop mic and transcription (triggered by double-tap)."""
    global _transcription_active, _transcription_task, _transcription_stop_event, _mic_debug, _mic_packet_count

    if not _transcription_active:
        return  # Not recording

    print("\n  Stopping transcription...")

    # Signal stop and cleanup
    _transcription_stop_event.set()
    _transcription_task.cancel()
    with suppress(asyncio.CancelledError):
        await _transcription_task

    await disable_mic(right_client)
    _mic_debug = False

    # Clear display
    await send_text(right_client, left_client, " ")

    print(f"  Transcription stopped. MIC packets: {_mic_packet_count}")

    # Reset state
    _transcription_active = False
    _transcription_task = None
    _transcription_stop_event = None


async def elevenlabs_transcription(text_callback, stop_event: asyncio.Event):
    """Connect to ElevenLabs and stream audio for transcription."""
    global lc3_decoder

    api_key = os.environ.get("ELEVEN_LABS_API")
    if not api_key:
        print("  Error: ELEVEN_LABS_API environment variable not set")
        print("  Run: export ELEVEN_LABS_API=your_api_key_here")
        return

    # Initialize LC3 decoder if needed
    if lc3_decoder is None:
        try:
            lc3_decoder = lc3.Decoder(
                frame_duration_us=LC3_FRAME_DURATION_US,
                sample_rate_hz=LC3_SAMPLE_RATE,
                num_channels=1
            )
            print("  LC3 decoder initialized (16kHz, 10ms frames)")
        except Exception as e:
            print(f"  Error initializing LC3 decoder: {e}")
            return

    headers = {"xi-api-key": api_key}

    try:
        async with websockets.connect(ELEVENLABS_WS_URL, additional_headers=headers) as ws:
            # Wait for session_started
            msg = await ws.recv()
            session_data = json.loads(msg)
            if session_data.get("message_type") == "session_started":
                print("  ElevenLabs session started")

            async def send_audio():
                """Send audio chunks from queue to ElevenLabs."""
                print("  [AUDIO] send_audio() task started")
                frames_decoded = 0
                decode_errors = 0
                send_errors = 0
                chunks_sent = 0

                # Buffer to accumulate ~250ms of audio before sending
                # ElevenLabs recommends 100ms-1s chunks, and needs 2s before transcription starts
                # 250ms = 25 frames at 10ms each = 8000 bytes PCM (25 * 320)
                FRAMES_PER_CHUNK = 25
                pcm_buffer = bytearray()

                while not stop_event.is_set():
                    try:
                        # Wait for LC3 audio frame with timeout
                        lc3_frame = await asyncio.wait_for(
                            audio_queue.get(), timeout=0.5
                        )

                        # Decode LC3 to PCM (16-bit signed)
                        # IMPORTANT: Each 200-byte BLE packet contains 10 x 20-byte LC3 frames
                        # We must split and decode each 20-byte frame individually
                        num_lc3_frames = len(lc3_frame) // LC3_FRAME_SIZE

                        for frame_idx in range(num_lc3_frames):
                            start = frame_idx * LC3_FRAME_SIZE
                            end = start + LC3_FRAME_SIZE
                            frame_data = lc3_frame[start:end]

                            if len(frame_data) < LC3_FRAME_SIZE:
                                break  # Incomplete frame

                            try:
                                pcm_data = lc3_decoder.decode(frame_data, bit_depth=16)
                                frames_decoded += 1
                                pcm_buffer.extend(pcm_data)

                                # Log first few successful decodes, then periodic updates
                                if frames_decoded <= 3:
                                    print(f"  [AUDIO] Frame {frames_decoded}: LC3={len(frame_data)}b -> PCM={len(pcm_data)}b")
                                elif frames_decoded % 1000 == 0:
                                    print(f"  [AUDIO] Progress: {frames_decoded} frames, {chunks_sent} chunks sent")

                                # Send when we have enough buffered (250ms worth)
                                if frames_decoded % FRAMES_PER_CHUNK == 0 and pcm_buffer:
                                    try:
                                        audio_b64 = base64.b64encode(bytes(pcm_buffer)).decode()
                                        await ws.send(json.dumps({
                                            "message_type": "input_audio_chunk",
                                            "audio_base_64": audio_b64,
                                            "sample_rate": LC3_SAMPLE_RATE
                                        }))
                                        chunks_sent += 1
                                        if chunks_sent <= 3:
                                            print(f"  [AUDIO] Sent chunk {chunks_sent}: {len(pcm_buffer)}b PCM ({FRAMES_PER_CHUNK * 10}ms)")
                                        pcm_buffer.clear()
                                    except Exception as send_err:
                                        send_errors += 1
                                        if send_errors <= 3:
                                            print(f"  [AUDIO] Send error #{send_errors}: {send_err}")

                            except Exception as decode_err:
                                decode_errors += 1
                                if decode_errors <= 5:
                                    print(f"  [AUDIO] Decode error #{decode_errors}: {decode_err}")

                    except asyncio.TimeoutError:
                        # Send any remaining buffered audio on timeout
                        if pcm_buffer:
                            try:
                                audio_b64 = base64.b64encode(bytes(pcm_buffer)).decode()
                                await ws.send(json.dumps({
                                    "message_type": "input_audio_chunk",
                                    "audio_base_64": audio_b64,
                                    "sample_rate": LC3_SAMPLE_RATE
                                }))
                                chunks_sent += 1
                                pcm_buffer.clear()
                            except:
                                pass
                        continue
                    except Exception as e:
                        if not stop_event.is_set():
                            print(f"  [AUDIO] Queue error: {e}")
                        break

                print(f"  [AUDIO] Done: {frames_decoded} frames, {chunks_sent} chunks, {decode_errors} decode errors")

            async def receive_transcripts():
                """Receive transcription results from ElevenLabs."""
                print("  [STT] receive_transcripts() task started")
                msg_count = 0
                while not stop_event.is_set():
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=0.5)
                        data = json.loads(msg)
                        msg_type = data.get("message_type")
                        msg_count += 1

                        # Debug: show all message types
                        if msg_count <= 5 or msg_type not in ["partial_transcript", "committed_transcript"]:
                            print(f"  [STT] Message #{msg_count}: {msg_type}")

                        if msg_type == "partial_transcript":
                            text = data.get("text", "")
                            if text.strip():
                                await text_callback(text, is_final=False)
                        elif msg_type == "committed_transcript":
                            text = data.get("text", "")
                            if text.strip():
                                await text_callback(text, is_final=True)
                        elif msg_type == "error":
                            print(f"  [STT] Error from ElevenLabs: {data}")
                    except asyncio.TimeoutError:
                        continue
                    except websockets.exceptions.ConnectionClosed:
                        print("  [STT] WebSocket closed")
                        break
                    except Exception as e:
                        if not stop_event.is_set():
                            print(f"  [STT] Error receiving: {e}")
                        break
                print(f"  [STT] Total messages received: {msg_count}")

            # Run send and receive concurrently
            await asyncio.gather(send_audio(), receive_transcripts())

    except websockets.exceptions.WebSocketException as e:
        print(f"  ElevenLabs connection failed: {e}")
    except Exception as e:
        print(f"  ElevenLabs error: {e}")


async def start_live_transcription(right_client, left_client):
    """Start live speech-to-text mode."""
    global audio_queue, _mic_debug, _mic_packet_count

    # Enable debug output and reset counter
    _mic_debug = True
    _mic_packet_count = 0

    # Clear any old audio data
    audio_queue = asyncio.Queue()

    print("\n  Starting live transcription...")
    print("  Speak into the G1 microphone.")
    print("  Press Enter to stop.\n")

    stop_event = asyncio.Event()
    last_text = ""

    async def display_transcript(text, is_final=False):
        """Display transcript on glasses and terminal."""
        nonlocal last_text
        # Only update if text changed
        if text != last_text:
            last_text = text
            await send_text(right_client, left_client, text)
            marker = "[FINAL]" if is_final else "[...]"
            print(f"  {marker} {text}")

    # Enable MIC on right glass (has the microphone)
    print("  Enabling microphone on RIGHT glass...")
    await enable_mic(right_client)
    await asyncio.sleep(0.5)  # Wait for mic to initialize

    # Start transcription task
    transcription_task = asyncio.create_task(
        elevenlabs_transcription(display_transcript, stop_event)
    )

    # Wait for Enter key to stop
    try:
        await get_input("  [Press Enter to stop transcription]\n")
    except EOFError:
        pass

    # Signal stop and cleanup
    stop_event.set()
    transcription_task.cancel()
    with suppress(asyncio.CancelledError):
        await transcription_task

    await disable_mic(right_client)
    _mic_debug = False

    print(f"\n  Live transcription stopped.")
    print(f"  Total MIC packets received: {_mic_packet_count}")


async def invoke_claude_agent(user_message: str) -> str:
    """Send message to Claude Agent and get response.

    Args:
        user_message: The user's voice command/query

    Returns:
        The agent's response as a string
    """
    try:
        import litellm
        from anthropic_agent import root_agent
    except ImportError as e:
        print(f"  [AGENT] Import error: {e}")
        return "Agent not available - missing dependencies"

    try:
        # Build messages for Claude
        messages = []
        if root_agent.instruction:
            messages.append({"role": "system", "content": root_agent.instruction})
        prefixed_message = "Reply in under 200 chars. Key facts only, no filler. " + user_message
        messages.append({"role": "user", "content": prefixed_message})

        # Build tool schema from agent tools
        tools_for_llm = []
        if root_agent.tools:
            for tool in root_agent.tools:
                sig = inspect.signature(tool)
                params = {}
                required = []
                for name, param in sig.parameters.items():
                    param_type = "string"
                    if param.annotation != inspect.Parameter.empty:
                        if param.annotation == int:
                            param_type = "integer"
                        elif param.annotation == float:
                            param_type = "number"
                        elif param.annotation == bool:
                            param_type = "boolean"
                    params[name] = {"type": param_type}
                    if param.default == inspect.Parameter.empty:
                        required.append(name)

                tools_for_llm.append({
                    "type": "function",
                    "function": {
                        "name": tool.__name__,
                        "description": tool.__doc__ or "",
                        "parameters": {
                            "type": "object",
                            "properties": params,
                            "required": required
                        }
                    }
                })

        # Call Claude via LiteLLM
        print(f"  [AGENT] Calling Claude with: {user_message[:50]}...")
        response = await litellm.acompletion(
            model="anthropic/claude-sonnet-4-20250514",
            messages=messages,
            tools=tools_for_llm if tools_for_llm else None,
            max_tokens=4096
        )

        assistant_message = response.choices[0].message

        # Handle tool calls if present
        if hasattr(assistant_message, 'tool_calls') and assistant_message.tool_calls:
            print(f"  [AGENT] Executing {len(assistant_message.tool_calls)} tool(s)...")
            tool_results = []

            for tool_call in assistant_message.tool_calls:
                func_name = tool_call.function.name
                func_args = json.loads(tool_call.function.arguments)
                print(f"  [AGENT] Tool: {func_name}({func_args})")

                # Find and execute the tool
                result = None
                for tool in root_agent.tools:
                    if tool.__name__ == func_name:
                        if asyncio.iscoroutinefunction(tool):
                            result = await tool(**func_args)
                        else:
                            result = tool(**func_args)
                        break

                tool_results.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": json.dumps(result) if result else "Tool not found"
                })

            # Add assistant message with tool calls
            messages.append({
                "role": "assistant",
                "content": assistant_message.content,
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments
                        }
                    }
                    for tc in assistant_message.tool_calls
                ]
            })
            messages.extend(tool_results)

            # Get final response after tool execution
            response = await litellm.acompletion(
                model="anthropic/claude-sonnet-4-20250514",
                messages=messages,
                tools=tools_for_llm if tools_for_llm else None,
                max_tokens=4096
            )
            assistant_message = response.choices[0].message

        return assistant_message.content or "No response from agent"

    except Exception as e:
        print(f"  [AGENT] Error: {e}")
        import traceback
        traceback.print_exc()
        return f"Agent error: {str(e)}"


def filter_for_glasses(text: str, max_length: int = 250) -> str:
    """Filter text to only valid printable ASCII for glasses display."""
    # Keep only printable ASCII (space through tilde: 32-126)
    filtered = ''.join(c if 32 <= ord(c) <= 126 else ' ' for c in text)
    # Collapse multiple spaces
    while '  ' in filtered:
        filtered = filtered.replace('  ', ' ')
    filtered = filtered.strip()
    # Truncate
    if len(filtered) > max_length:
        filtered = filtered[:max_length-3] + "..."
    return filtered


async def start_jarvis_mode(right_client, left_client):
    """Start Jarvis voice-activated mode with Claude Agent integration.

    Uses FRESH ElevenLabs session per command for clean transcription.

    Voice commands:
    - "Jarvis Start" - Begin recording with fresh session
    - "Jarvis Stop" - Execute agent with recorded text
    - "Jarvis End" - Exit Jarvis mode

    Flow:
    1. WAITING: Listen for "Jarvis Start" or "Jarvis End"
    2. RECORDING: Fresh ElevenLabs session, show live text, wait for "Jarvis Stop"
    3. EXECUTING: Send to agent, display response, return to WAITING
    """
    global audio_queue, _mic_debug, _mic_packet_count

    # Reset state
    _mic_debug = False
    _mic_packet_count = 0
    audio_queue = asyncio.Queue()

    print("\n  Starting Jarvis mode with Claude Agent...")
    print("  Commands: 'Jarvis Start' (record) | 'Jarvis Stop' (execute) | 'Jarvis End' (exit)")
    print("  Press Enter to exit.\n")

    should_exit = {"value": False}
    keyboard_exit = {"value": False}

    def find_jarvis_command(text):
        """Find 'jarvis' + command in text. Returns 'start', 'stop', 'end', or None."""
        text_lower = text.lower()
        # Pattern matches: jarvis, jarviz, charvis, charviz, charles, charges
        pattern = r'[cj]h?ar[vgl][ie][sz]?[,.]?\s*(\w+)'
        matches = list(re.finditer(pattern, text_lower, re.IGNORECASE))
        if matches:
            last_match = matches[-1]
            command_word = last_match.group(1) if last_match.lastindex else ""
            if command_word.startswith("start"):
                return "start"
            elif command_word.startswith("stop"):
                return "stop"
            elif command_word.startswith("end"):
                return "end"
        return None

    async def run_listener_session():
        """Listen for 'Jarvis Start' or 'Jarvis End'. Returns the command detected."""
        api_key = os.environ.get("ELEVEN_LABS_API")
        if not api_key:
            print("  Error: ELEVEN_LABS_API not set")
            return "end"

        detected_command = {"value": None}
        stop_event = asyncio.Event()

        async def listener_callback(text, is_final=False):
            command = find_jarvis_command(text)
            if command in ["start", "end"]:
                detected_command["value"] = command
                stop_event.set()
            # Only print in waiting mode for debugging
            if not detected_command["value"]:
                marker = "[FINAL]" if is_final else "[...]"
                print(f"  {marker} {text}")

        # Run transcription until command detected or keyboard exit
        transcription_task = asyncio.create_task(
            elevenlabs_transcription(listener_callback, stop_event)
        )

        while not stop_event.is_set() and not keyboard_exit["value"]:
            if transcription_task.done():
                break
            await asyncio.sleep(0.1)

        stop_event.set()
        transcription_task.cancel()
        with suppress(asyncio.CancelledError):
            await transcription_task

        if keyboard_exit["value"]:
            return "end"
        return detected_command["value"] or "end"

    async def run_recording_session():
        """Fresh ElevenLabs session for recording. Returns (text, command).
        command is 'stop' or 'end'."""
        api_key = os.environ.get("ELEVEN_LABS_API")
        if not api_key:
            return "", "end"

        recorded_text = {"value": ""}
        last_display = {"value": ""}
        detected_command = {"value": None}
        stop_event = asyncio.Event()

        async def recording_callback(text, is_final=False):
            # Check for stop/end command
            command = find_jarvis_command(text)
            if command in ["stop", "end"]:
                detected_command["value"] = command
                stop_event.set()
                return

            # Display and record text (this is fresh, no offset needed!)
            recorded_text["value"] = text.strip()
            marker = "[FINAL]" if is_final else "[...]"
            print(f"  {marker} {text}")

            # Update glasses display
            if text.strip() and text.strip() != last_display["value"]:
                last_display["value"] = text.strip()
                await send_text(right_client, left_client, text.strip())

        # Run transcription until stop/end detected
        transcription_task = asyncio.create_task(
            elevenlabs_transcription(recording_callback, stop_event)
        )

        while not stop_event.is_set() and not keyboard_exit["value"]:
            if transcription_task.done():
                break
            await asyncio.sleep(0.1)

        stop_event.set()
        transcription_task.cancel()
        with suppress(asyncio.CancelledError):
            await transcription_task

        if keyboard_exit["value"]:
            return "", "end"
        return recorded_text["value"], detected_command["value"] or "stop"

    # Keyboard exit handler
    async def check_keyboard_exit():
        try:
            await get_input("")
            keyboard_exit["value"] = True
            should_exit["value"] = True
        except EOFError:
            keyboard_exit["value"] = True
            should_exit["value"] = True

    keyboard_task = asyncio.create_task(check_keyboard_exit())

    # Enable MIC on right glass (keep enabled for entire session)
    print("  Enabling microphone...")
    await enable_mic(right_client)
    await asyncio.sleep(0.5)

    skip_waiting_display = False  # Flag to skip "waiting" display after response

    try:
        while not should_exit["value"]:
            # === WAITING STATE ===
            if not skip_waiting_display:
                await send_text(right_client, left_client, "Jarvis is waiting for instructions")
                print("  [JARVIS] Waiting for instructions...")

                # Clear audio queue before listening
                while not audio_queue.empty():
                    try:
                        audio_queue.get_nowait()
                    except:
                        break

                command = await run_listener_session()

                if command == "end" or keyboard_exit["value"]:
                    print("\n  [JARVIS] Ending...")
                    break

                if command != "start":
                    continue  # Loop back if not "start"

            skip_waiting_display = False  # Reset flag

            # === RECORDING STATE (Fresh Session) ===
            print("\n  [JARVIS] Recording started - speak your command...")

            # Clear audio queue before recording
            while not audio_queue.empty():
                try:
                    audio_queue.get_nowait()
                except:
                    break

            user_text, rec_command = await run_recording_session()

            if rec_command == "end" or keyboard_exit["value"]:
                print("\n  [JARVIS] Ending...")
                break

            # === EXECUTING STATE ===
            await send_text(right_client, left_client, "Jarvis is executing")
            await asyncio.sleep(0.3)
            print("\n  [JARVIS] Executing...")
            print(f"  [JARVIS] User command: {user_text}")

            if user_text:
                agent_response = await invoke_claude_agent(user_text)
                print(f"  [AGENT] Response: {agent_response}")

                display_response = filter_for_glasses(agent_response)
                print(f"  [AGENT] Display: {display_response}")

                # Send response multiple times to ensure glasses update
                await asyncio.sleep(0.5)
                await send_text(right_client, left_client, display_response)
                await asyncio.sleep(0.8)
                await send_text(right_client, left_client, display_response)
                await asyncio.sleep(0.8)
                await send_text(right_client, left_client, display_response)
            else:
                await send_text(right_client, left_client, "No command recorded")
                print("  [JARVIS] No command recorded")

            print("  [JARVIS] Response displayed. Say 'Jarvis Start' for new command.")

            # === RESPONSE DISPLAYED STATE ===
            # Wait for "start" or "end" while keeping response on display
            while not audio_queue.empty():
                try:
                    audio_queue.get_nowait()
                except:
                    break

            post_response_command = await run_listener_session()

            if post_response_command == "end" or keyboard_exit["value"]:
                print("\n  [JARVIS] Ending...")
                break

            if post_response_command == "start":
                skip_waiting_display = True  # Skip "waiting" display, go to RECORDING

    finally:
        # Cancel keyboard task if still running
        keyboard_task.cancel()
        with suppress(asyncio.CancelledError):
            await keyboard_task

        # Cleanup
        await disable_mic(right_client)
        _mic_debug = False

        # Clear glasses display on exit
        await send_text(right_client, left_client, " ")

        print(f"\n  Jarvis mode stopped.")
        print(f"  Total MIC packets received: {_mic_packet_count}")


async def elevenlabs_stt_local(text_callback, stop_event: asyncio.Event, local_queue: asyncio.Queue):
    """Connect to ElevenLabs and stream audio from local queue (computer mic)."""
    api_key = os.environ.get("ELEVEN_LABS_API")
    if not api_key:
        print("  Error: ELEVEN_LABS_API environment variable not set")
        return

    headers = {"xi-api-key": api_key}

    try:
        async with websockets.connect(ELEVENLABS_WS_URL, additional_headers=headers) as ws:
            # Wait for session_started
            msg = await ws.recv()
            session_data = json.loads(msg)
            if session_data.get("message_type") == "session_started":
                print("  ElevenLabs session started")

            async def send_audio():
                """Send PCM audio chunks to ElevenLabs."""
                print("  [AUDIO] send_audio() task started (local mic)")
                chunks_sent = 0
                send_errors = 0

                while not stop_event.is_set():
                    try:
                        pcm_data = await asyncio.wait_for(local_queue.get(), timeout=0.5)
                        chunks_sent += 1

                        if chunks_sent <= 3:
                            print(f"  [AUDIO] Chunk {chunks_sent}: PCM={len(pcm_data)}b")

                        try:
                            audio_b64 = base64.b64encode(pcm_data).decode()
                            await ws.send(json.dumps({
                                "message_type": "input_audio_chunk",
                                "audio_base_64": audio_b64,
                                "sample_rate": 16000
                            }))
                        except Exception as send_err:
                            send_errors += 1
                            if send_errors <= 3:
                                print(f"  [AUDIO] Send error #{send_errors}: {send_err}")

                    except asyncio.TimeoutError:
                        continue
                    except Exception as e:
                        if not stop_event.is_set():
                            print(f"  [AUDIO] Queue error: {e}")
                        break

                print(f"  [AUDIO] Done: {chunks_sent} chunks sent, {send_errors} errors")

            async def receive_transcripts():
                """Receive transcription results from ElevenLabs."""
                while not stop_event.is_set():
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=0.5)
                        data = json.loads(msg)
                        msg_type = data.get("message_type")

                        if msg_type == "partial_transcript":
                            text = data.get("text", "")
                            if text.strip():
                                await text_callback(text, is_final=False)
                        elif msg_type == "committed_transcript":
                            text = data.get("text", "")
                            if text.strip():
                                await text_callback(text, is_final=True)
                    except asyncio.TimeoutError:
                        continue
                    except websockets.exceptions.ConnectionClosed:
                        break
                    except Exception as e:
                        if not stop_event.is_set():
                            logger.error(f"Error receiving transcript: {e}")
                        break

            await asyncio.gather(send_audio(), receive_transcripts())

    except websockets.exceptions.WebSocketException as e:
        print(f"  ElevenLabs connection failed: {e}")
    except Exception as e:
        print(f"  ElevenLabs error: {e}")


async def start_local_transcription(right_client, left_client):
    """Start live speech-to-text using computer's microphone."""
    if not SOUNDDEVICE_AVAILABLE:
        print("  Error: sounddevice not installed")
        print("  Run: pip install sounddevice")
        return

    print("\n  Starting local mic transcription...")
    print("  Speak into your computer's microphone.")
    print("  Press Enter to stop.\n")

    stop_event = asyncio.Event()
    local_queue = asyncio.Queue()
    last_text = ""

    async def display_transcript(text, is_final=False):
        """Display transcript on glasses and terminal."""
        nonlocal last_text
        if text != last_text:
            last_text = text
            await send_text(right_client, left_client, text)
            marker = "[FINAL]" if is_final else "[...]"
            print(f"  {marker} {text}")

    # Audio callback for sounddevice
    def audio_callback(indata, frames, time_info, status):
        if status:
            print(f"  [MIC] Status: {status}")
        # indata is numpy array, convert to bytes
        try:
            local_queue.put_nowait(bytes(indata))
        except asyncio.QueueFull:
            pass

    # Start microphone stream
    try:
        stream = sd.InputStream(
            samplerate=16000,
            channels=1,
            dtype='int16',
            blocksize=1600,  # 100ms chunks at 16kHz
            callback=audio_callback
        )
        stream.start()
        print("  Computer microphone started (16kHz, mono)")
    except Exception as e:
        print(f"  Error starting microphone: {e}")
        return

    # Start transcription task
    transcription_task = asyncio.create_task(
        elevenlabs_stt_local(display_transcript, stop_event, local_queue)
    )

    # Wait for Enter key to stop
    try:
        await get_input("  [Press Enter to stop transcription]\n")
    except EOFError:
        pass

    # Cleanup
    stop_event.set()
    stream.stop()
    stream.close()
    transcription_task.cancel()
    with suppress(asyncio.CancelledError):
        await transcription_task

    print("\n  Local transcription stopped.")


async def get_input(prompt: str) -> str:
    """Get input asynchronously."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, input, prompt)


async def get_input_nonblocking(timeout: float = 0.3) -> str:
    """Non-blocking input check with timeout. Returns None if no input available."""
    import select

    ready, _, _ = select.select([sys.stdin], [], [], timeout)
    if ready:
        return sys.stdin.readline().rstrip('\n')
    return None


async def main():
    # Register signal handler for graceful shutdown
    signal.signal(signal.SIGINT, signal_handler)

    print("=" * 50)
    print("  Even Realities G1 - Interactive Connection Tool")
    print("=" * 50)

    # Scan for devices
    devices = await scan_all_g1_devices()

    if not display_devices(devices):
        return 1

    # Let user select device
    device_list = sorted(devices.keys())

    while True:
        try:
            choice = await get_input(f"\nSelect device [1-{len(device_list)}] or 'r' to rescan: ")

            if choice.lower() == 'r':
                devices = await scan_all_g1_devices()
                if not display_devices(devices):
                    return 1
                device_list = sorted(devices.keys())
                continue

            idx = int(choice) - 1
            if 0 <= idx < len(device_list):
                selected_id = device_list[idx]
                break
            else:
                print(f"Please enter a number between 1 and {len(device_list)}")
        except ValueError:
            print("Invalid input. Enter a number or 'r' to rescan.")
        except EOFError:
            return 0

    selected = devices[selected_id]
    print(f"\n📱 Selected: G1_{selected_id}")

    # Connect - RIGHT first, then LEFT
    right_client = None
    left_client = None

    if selected["right"]:
        right_client = await connect_single(
            selected["right"]["address"],
            selected["right"]["name"]
        )

    if selected["left"]:
        left_client = await connect_single(
            selected["left"]["address"],
            selected["left"]["name"]
        )

    if not right_client and not left_client:
        print("\n❌ Failed to connect to any glasses!")
        return 1

    # Show connection status and instructions
    print("\n" + "=" * 50)
    print("  Connection Status")
    print("=" * 50)
    print(f"  Right: {'✅ Connected' if right_client else '❌ Not connected'}")
    print(f"  Left:  {'✅ Connected' if left_client else '❌ Not connected'}")
    print("=" * 50)
    print("\nType messages and press Enter to send.")
    print("\nCommands:")
    print("  /jarvis                - Voice-activated mode (say 'Jarvis' to toggle)")
    print("  /live                  - Live STT using G1 glasses mic")
    print("  /live-local            - Live STT using computer mic")
    print("  /img [fast|turbo]      - Send ASCII art image")
    print("  /sample1 [fast|turbo]  - Send Even demo sample 1")
    print("  /sample2 [fast|turbo]  - Send Even demo sample 2")
    print("  /clear                 - Clear glasses display")
    print("  /status                - Show connection status")
    print("  /quit                  - Disconnect and exit")
    print("\nRequires: export ELEVEN_LABS_API=your_key for /jarvis and /live")
    print("=" * 50 + "\n")

    # Start background tasks
    stop_event = asyncio.Event()
    heartbeat_task = asyncio.create_task(heartbeat_loop(right_client, left_client, stop_event))

    try:
        seq = 0
        print("> ", end="", flush=True)  # Initial prompt
        while True:
            try:
                global _toggle_transcription_requested, _transcription_active

                if shutdown_requested:
                    break

                # Check for double-tap transcription toggle
                if _toggle_transcription_requested:
                    _toggle_transcription_requested = False
                    print()  # Newline after prompt
                    if _transcription_active:
                        await stop_transcription(right_client, left_client)
                    else:
                        await start_transcription(right_client, left_client)
                    print("> ", end="", flush=True)  # Restore prompt
                    continue

                # Non-blocking input check
                message = await get_input_nonblocking(0.3)
                if message is None:
                    continue  # No input, loop again to check flags

                if shutdown_requested:
                    break

                if message.strip().lower() == '/quit':
                    break
                elif message.strip().lower() == '/status':
                    r_status = "Connected" if (right_client and right_client.is_connected) else "Disconnected"
                    l_status = "Connected" if (left_client and left_client.is_connected) else "Disconnected"
                    print(f"  Right: {r_status}")
                    print(f"  Left:  {l_status}")
                elif message.strip().lower() == '/clear':
                    await send_text(right_client, left_client, " ")
                    print("  [Display cleared]")
                elif message.strip().lower() == '/jarvis':
                    await start_jarvis_mode(right_client, left_client)
                elif message.strip().lower() == '/live':
                    await start_live_transcription(right_client, left_client)
                elif message.strip().lower() == '/live-local':
                    await start_local_transcription(right_client, left_client)
                elif message.strip().lower().startswith('/img'):
                    parts = message.strip().lower().split()
                    speed = parts[1] if len(parts) > 1 and parts[1] in ["fast", "turbo"] else "normal"
                    print(f"  Rendering ASCII art ({speed} mode)...")
                    bmp_data = render_ascii_to_bmp(SAMPLE_ASCII_ART)
                    await send_image(right_client, left_client, bmp_data, speed_mode=speed)
                elif message.strip().lower().startswith('/sample1'):
                    parts = message.strip().lower().split()
                    speed = parts[1] if len(parts) > 1 and parts[1] in ["fast", "turbo"] else "normal"
                    print(f"  Loading Even demo sample 1 ({speed} mode)...")
                    bmp_data = load_bmp_file(SAMPLE_BMP_1)
                    if bmp_data:
                        await send_image(right_client, left_client, bmp_data, speed_mode=speed)
                elif message.strip().lower().startswith('/sample2'):
                    parts = message.strip().lower().split()
                    speed = parts[1] if len(parts) > 1 and parts[1] in ["fast", "turbo"] else "normal"
                    print(f"  Loading Even demo sample 2 ({speed} mode)...")
                    bmp_data = load_bmp_file(SAMPLE_BMP_2)
                    if bmp_data:
                        await send_image(right_client, left_client, bmp_data, speed_mode=speed)
                elif message.strip():
                    await send_text(right_client, left_client, message)
                    print(f"  [Sent: {len(message)} chars]")
                    seq += 1

                # Restore prompt after command
                print("> ", end="", flush=True)

            except EOFError:
                break

    finally:
        # Stop background tasks
        stop_event.set()
        heartbeat_task.cancel()
        with suppress(asyncio.CancelledError):
            await heartbeat_task

        # Disconnect with timeout
        print("\nDisconnecting...")

        async def safe_disconnect(client, name):
            if client and client.is_connected:
                try:
                    await asyncio.wait_for(client.disconnect(), timeout=2.0)
                except Exception:
                    pass

        await asyncio.gather(
            safe_disconnect(left_client, "LEFT"),
            safe_disconnect(right_client, "RIGHT")
        )
        print("✅ Disconnected.")

    return 0


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
