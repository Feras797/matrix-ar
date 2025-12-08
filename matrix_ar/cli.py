"""
Jarvis AR - Interactive CLI.

Main command-line interface for interacting with G1 glasses.
"""

from __future__ import annotations

import asyncio
import logging
import os
import select
import signal
import sys
from contextlib import suppress
from pathlib import Path

from dotenv import load_dotenv

from matrix_ar import __version__
from matrix_ar.audio.microphone import AudioBuffer, disable_mic, enable_mic, send_ai_mode_init
from matrix_ar.audio.transcription import ElevenLabsTranscriber, LocalMicTranscriber
from matrix_ar.constants import (
    CMD_GESTURE,
    CMD_MIC_CONTROL,
    CMD_MIC_DATA,
    GESTURE_DOUBLE_TAP,
    GESTURE_LONG_PRESS_END,
    GESTURE_LONG_PRESS_END_ALT,
    GESTURE_LONG_PRESS_START,
    GESTURE_SINGLE_TAP,
    HEARTBEAT_INTERVAL,
    SAMPLE_ASCII_ART,
)
from matrix_ar.core.connection import G1Connection, connect_to_pair, scan_g1_devices
from matrix_ar.core.display import (
    clear_screen,
    load_bmp_file,
    render_text_to_bmp,
    send_image,
    send_text,
)
from matrix_ar.core.protocol import send_heartbeat

# Configure logging
logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# Load environment variables from project root .env file
load_dotenv(Path(__file__).parent.parent / '.env')

# Graceful shutdown flag
shutdown_requested = False

# Global audio buffer for mic data
audio_buffer = AudioBuffer()

# Mic debug state
_mic_debug = False
_mic_packet_count = 0

# Touch-to-talk mode reference (for notification handler)
_jarvis_touch_mode = None


def signal_handler(sig, frame):
    """Handle Ctrl+C gracefully."""
    global shutdown_requested
    if shutdown_requested:
        print("\nForce exit.")
        sys.exit(1)
    shutdown_requested = True
    print("\n\nShutting down gracefully... (Ctrl+C again to force)")


def notification_handler(sender, data: bytearray):
    """Handle incoming BLE notifications from glasses."""
    global _mic_packet_count, _jarvis_touch_mode

    if len(data) < 1:
        return

    cmd = data[0]

    # MIC audio data (0xF1)
    if cmd == CMD_MIC_DATA:
        audio_bytes = bytes(data[2:])
        _mic_packet_count += 1

        if _mic_debug:
            seq = data[1] if len(data) > 1 else 0
            print(f"  [MIC] Audio packet #{_mic_packet_count} seq={seq} len={len(audio_bytes)} bytes")

        audio_buffer.put_nowait(audio_bytes)

    # MIC control response
    elif cmd == CMD_MIC_CONTROL:
        if len(data) >= 2:
            status = data[1]
            if status == 0xC9:
                print("  [MIC] Disabled (0xC9)")
            elif status == 0xCA:
                print("  [MIC] Enabled (0xCA)")
            else:
                print(f"  [MIC] Response: 0x{status:02X}")

    # Gesture events
    elif cmd == CMD_GESTURE:
        gesture = data[1] if len(data) > 1 else 0
        if gesture == GESTURE_DOUBLE_TAP:
            print("  [GESTURE] Double-tap detected")
        elif gesture == GESTURE_SINGLE_TAP:
            print("  [GESTURE] Single-tap detected")
        # Long-press handling for touch-to-talk
        elif gesture == GESTURE_LONG_PRESS_START:
            if _jarvis_touch_mode:
                _jarvis_touch_mode.on_long_press_start()
        elif gesture in (GESTURE_LONG_PRESS_END, GESTURE_LONG_PRESS_END_ALT):
            if _jarvis_touch_mode:
                _jarvis_touch_mode.on_long_press_end()

    elif _mic_debug:
        print(f"  [BLE] Notification cmd=0x{cmd:02X} len={len(data)}")


async def heartbeat_loop(connection: G1Connection, stop_event: asyncio.Event) -> None:
    """Background task to send heartbeats."""
    seq = 0
    while not stop_event.is_set():
        await send_heartbeat(connection, seq)
        seq = (seq + 1) % 256
        await asyncio.sleep(HEARTBEAT_INTERVAL)


async def get_input(prompt: str) -> str:
    """Get input asynchronously."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, input, prompt)


async def get_input_nonblocking(timeout: float = 0.3) -> str | None:
    """Non-blocking input check with timeout."""
    ready, _, _ = select.select([sys.stdin], [], [], timeout)
    if ready:
        return sys.stdin.readline().rstrip("\n")
    return None


def display_devices(devices: dict) -> bool:
    """Display found devices in a nice format."""
    if not devices:
        print("\nNo G1 devices found.")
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
        pair = devices[device_id]
        print(f"\n  [{i}] G1_{device_id}")
        print("  " + "-" * 40)
        if pair.left:
            print(f"      Left:  {pair.left.name}")
        else:
            print("      Left:  NOT FOUND")
        if pair.right:
            print(f"      Right: {pair.right.name}")
        else:
            print("      Right: NOT FOUND")

    print("\n" + "=" * 50)
    return True


async def start_live_transcription(connection: G1Connection) -> None:
    """Start live speech-to-text using G1 microphone."""
    global _mic_debug, _mic_packet_count

    _mic_debug = True
    _mic_packet_count = 0
    audio_buffer.clear()

    print("\n  Starting live transcription...")
    print("  Speak into the G1 microphone.")
    print("  Press Enter to stop.\n")

    last_text = ""

    async def display_transcript(text: str, is_final: bool = False) -> None:
        nonlocal last_text
        if text != last_text:
            last_text = text
            await send_text(connection, text)
            marker = "[FINAL]" if is_final else "[...]"
            print(f"  {marker} {text}")

    print("  Initializing AI mode...")
    await send_ai_mode_init(connection)
    await asyncio.sleep(2.0)

    print("  Enabling microphone on RIGHT glass...")
    await enable_mic(connection)
    await asyncio.sleep(0.5)

    transcriber = ElevenLabsTranscriber(display_transcript, audio_buffer)
    transcription_task = asyncio.create_task(transcriber.start())

    try:
        await get_input("  [Press Enter to stop transcription]\n")
    except EOFError:
        pass

    transcriber.stop()
    transcription_task.cancel()
    with suppress(asyncio.CancelledError):
        await transcription_task

    await disable_mic(connection)
    _mic_debug = False

    print(f"\n  Live transcription stopped.")
    print(f"  Total MIC packets received: {_mic_packet_count}")


async def start_local_transcription(connection: G1Connection) -> None:
    """Start live speech-to-text using computer's microphone."""
    print("\n  Starting local mic transcription...")
    print("  Speak into your computer's microphone.")
    print("  Press Enter to stop.\n")

    last_text = ""

    async def display_transcript(text: str, is_final: bool = False) -> None:
        nonlocal last_text
        if text != last_text:
            last_text = text
            await send_text(connection, text)
            marker = "[FINAL]" if is_final else "[...]"
            print(f"  {marker} {text}")

    transcriber = LocalMicTranscriber(display_transcript)
    transcription_task = asyncio.create_task(transcriber.start())

    try:
        await get_input("  [Press Enter to stop transcription]\n")
    except EOFError:
        pass

    transcriber.stop()
    transcription_task.cancel()
    with suppress(asyncio.CancelledError):
        await transcription_task

    print("\n  Local transcription stopped.")


async def start_jarvis_mode(connection: G1Connection) -> None:
    """Start Jarvis voice-activated mode."""
    from matrix_ar.agent.jarvis import JarvisMode
    from matrix_ar.tools import get_available_tools

    # Set the audio buffer for notifications
    global audio_buffer

    # Load optional tools (Google APIs if configured)
    tools = get_available_tools()
    if tools:
        print(f"  Loaded {len(tools)} Google API tools")
    else:
        print("  No Google API key - running with LLM only")

    jarvis = JarvisMode(connection, tools=tools)
    jarvis.audio_buffer = audio_buffer

    # Start keyboard exit check
    async def check_keyboard_exit():
        try:
            await get_input("")
            jarvis.request_exit()
        except EOFError:
            jarvis.request_exit()

    keyboard_task = asyncio.create_task(check_keyboard_exit())

    try:
        await jarvis.run()
    finally:
        keyboard_task.cancel()
        with suppress(asyncio.CancelledError):
            await keyboard_task


async def start_jarvis_touch_mode(connection: G1Connection) -> None:
    """Start Jarvis touch-to-talk mode."""
    from matrix_ar.agent.jarvis_touch import JarvisTouchMode
    from matrix_ar.tools import get_available_tools

    global audio_buffer, _jarvis_touch_mode

    # Load optional tools (Google APIs if configured)
    tools = get_available_tools()
    if tools:
        print(f"  Loaded {len(tools)} Google API tools")
    else:
        print("  No Google API key - running with LLM only")

    jarvis_touch = JarvisTouchMode(connection, tools=tools)
    jarvis_touch.audio_buffer = audio_buffer

    # Register global reference for notification handler
    _jarvis_touch_mode = jarvis_touch

    # Start keyboard exit check
    async def check_keyboard_exit():
        try:
            await get_input("")
            jarvis_touch.request_exit()
        except EOFError:
            jarvis_touch.request_exit()

    keyboard_task = asyncio.create_task(check_keyboard_exit())

    try:
        await jarvis_touch.run()
    finally:
        _jarvis_touch_mode = None  # Clear global reference
        keyboard_task.cancel()
        with suppress(asyncio.CancelledError):
            await keyboard_task


async def run_cli() -> int:
    """Run the interactive CLI."""
    global shutdown_requested

    signal.signal(signal.SIGINT, signal_handler)

    print("=" * 50)
    print(f"  Jarvis AR v{__version__}")
    print("  Open-Source AR assistant")
    print("=" * 50)

    # Scan for devices
    print("\nScanning for G1 devices...")
    devices = await scan_g1_devices()

    if not display_devices(devices):
        return 1

    # Let user select device
    device_list = sorted(devices.keys())

    while True:
        try:
            choice = await get_input(f"\nSelect device [1-{len(device_list)}] or 'r' to rescan: ")

            if choice.lower() == "r":
                devices = await scan_g1_devices()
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
    print(f"\nSelected: G1_{selected_id}")

    # Connect
    connection = await connect_to_pair(selected, notification_handler)

    if not connection.is_connected:
        print("\nFailed to connect to any glasses!")
        return 1

    # Show connection status
    print("\n" + "=" * 50)
    print("  Connection Status")
    print("=" * 50)
    print(f"  Right: {'Connected' if connection.right_connected else 'Not connected'}")
    print(f"  Left:  {'Connected' if connection.left_connected else 'Not connected'}")
    print("=" * 50)
    print("\nType messages and press Enter to send.")
    print("\nCommands:")
    print("  /jarvis                - Voice-activated mode (wake word)")
    print("  /jarvis-touch          - Touch-to-talk mode (hold temple)")
    print("  /live                  - Live STT using G1 mic")
    print("  /live-local            - Live STT using computer mic")
    print("  /img [fast|turbo]      - Send ASCII art image")
    print("  /clear                 - Clear glasses display")
    print("  /status                - Show connection status")
    print("  /quit                  - Disconnect and exit")
    print("\nRequires: export ELEVEN_LABS_API=your_key for /jarvis and /live")
    print("=" * 50 + "\n")

    # Start heartbeat
    stop_event = asyncio.Event()
    heartbeat_task = asyncio.create_task(heartbeat_loop(connection, stop_event))

    try:
        print("> ", end="", flush=True)
        while True:
            if shutdown_requested:
                break

            message = await get_input_nonblocking(0.3)
            if message is None:
                continue

            if shutdown_requested:
                break

            cmd = message.strip().lower()

            if cmd == "/quit":
                break
            elif cmd == "/status":
                r_status = "Connected" if connection.right_connected else "Disconnected"
                l_status = "Connected" if connection.left_connected else "Disconnected"
                print(f"  Right: {r_status}")
                print(f"  Left:  {l_status}")
            elif cmd == "/clear":
                await clear_screen(connection)
                print("  [Display cleared]")
            elif cmd == "/jarvis":
                await start_jarvis_mode(connection)
            elif cmd == "/jarvis-touch":
                await start_jarvis_touch_mode(connection)
            elif cmd == "/live":
                await start_live_transcription(connection)
            elif cmd == "/live-local":
                await start_local_transcription(connection)
            elif cmd.startswith("/img"):
                parts = cmd.split()
                speed = parts[1] if len(parts) > 1 and parts[1] in ["fast", "turbo"] else "normal"
                print(f"  Rendering ASCII art ({speed} mode)...")
                bmp_data = render_text_to_bmp(SAMPLE_ASCII_ART)
                await send_image(connection, bmp_data, speed_mode=speed)
            elif message.strip():
                await send_text(connection, message)
                print(f"  [Sent: {len(message)} chars]")

            print("> ", end="", flush=True)

    finally:
        stop_event.set()
        heartbeat_task.cancel()
        with suppress(asyncio.CancelledError):
            await heartbeat_task

        print("\nDisconnecting...")
        await connection.disconnect()
        print("Disconnected.")

    return 0


def main() -> None:
    """Main entry point."""
    exit_code = asyncio.run(run_cli())
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
