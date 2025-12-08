"""
Jarvis Voice Assistant Mode.

Voice-activated assistant using Claude AI with "Jarvis" wake word.
"""

from __future__ import annotations

import asyncio
import logging
import re
from contextlib import suppress
from typing import TYPE_CHECKING, Callable

from matrix_ar.agent.claude import invoke_claude_agent
from matrix_ar.audio.microphone import AudioBuffer, disable_mic, enable_mic
from matrix_ar.audio.transcription import ElevenLabsTranscriber
from matrix_ar.core.display import filter_for_glasses, send_text

if TYPE_CHECKING:
    from matrix_ar.core.connection import G1Connection

logger = logging.getLogger(__name__)


def find_jarvis_command(text: str) -> str | None:
    """
    Find 'Jarvis' + command in text.

    Handles common misrecognitions: jarvis, jarviz, charvis, etc.

    Args:
        text: Transcribed text to search.

    Returns:
        'start', 'stop', 'end', or None.
    """
    text_lower = text.lower()
    # Pattern matches: jarvis, jarviz, charvis, charviz, charles, charges
    pattern = r"[cj]h?ar[vgl][ie][sz]?[,.]?\s*(\w+)"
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


class JarvisMode:
    """
    Jarvis voice-activated assistant mode.

    Voice commands:
    - "Jarvis Start" - Begin recording with fresh session
    - "Jarvis Stop" - Execute agent with recorded text
    - "Jarvis End" - Exit Jarvis mode

    Flow:
    1. WAITING: Listen for "Jarvis Start" or "Jarvis End"
    2. RECORDING: Fresh ElevenLabs session, show live text, wait for "Jarvis Stop"
    3. EXECUTING: Send to agent, display response, return to WAITING
    """

    def __init__(
        self,
        connection: G1Connection,
        tools: list[Callable] | None = None,
        system_instruction: str | None = None,
    ):
        """
        Initialize Jarvis mode.

        Args:
            connection: G1Connection to the glasses.
            tools: Optional list of tools for Claude agent.
            system_instruction: Optional system instruction for Claude.
        """
        self.connection = connection
        self.tools = tools
        self.system_instruction = system_instruction
        self.audio_buffer = AudioBuffer()
        self._should_exit = False
        self._keyboard_exit = False

    async def run(self) -> None:
        """Run Jarvis mode until exit."""
        logger.info("Starting Jarvis mode...")
        print("\n  Starting Jarvis mode with Claude Agent...")
        print("  Commands: 'Jarvis Start' (record) | 'Jarvis Stop' (execute) | 'Jarvis End' (exit)")
        print("  Press Enter to exit.\n")

        # Enable mic on right glass (no AI mode init needed for wake word mode)
        print("  Enabling microphone...")
        await enable_mic(self.connection)
        await asyncio.sleep(0.5)

        skip_waiting_display = False

        try:
            while not self._should_exit:
                # === WAITING STATE ===
                if not skip_waiting_display:
                    await send_text(self.connection, "Jarvis is waiting for instructions")
                    print("  [JARVIS] Waiting for instructions...")
                    self.audio_buffer.clear()

                    command = await self._run_listener_session()

                    if command == "end" or self._keyboard_exit:
                        print("\n  [JARVIS] Ending...")
                        break

                    if command != "start":
                        continue

                skip_waiting_display = False

                # === RECORDING STATE ===
                print("\n  [JARVIS] Recording started - speak your command...")
                self.audio_buffer.clear()

                user_text, rec_command = await self._run_recording_session()

                if rec_command == "end" or self._keyboard_exit:
                    print("\n  [JARVIS] Ending...")
                    break

                # === EXECUTING STATE ===
                await send_text(self.connection, "Jarvis is executing")
                await asyncio.sleep(0.3)
                print("\n  [JARVIS] Executing...")
                print(f"  [JARVIS] User command: {user_text}")

                if user_text:
                    agent_response = await invoke_claude_agent(
                        user_text,
                        tools=self.tools,
                        system_instruction=self.system_instruction,
                    )
                    print(f"  [AGENT] Response: {agent_response}")

                    display_response = filter_for_glasses(agent_response)
                    print(f"  [AGENT] Display: {display_response}")

                    # Send response multiple times to ensure display update
                    await asyncio.sleep(0.5)
                    await send_text(self.connection, display_response)
                    await asyncio.sleep(0.8)
                    await send_text(self.connection, display_response)
                else:
                    await send_text(self.connection, "No command recorded")
                    print("  [JARVIS] No command recorded")

                print("  [JARVIS] Response displayed. Say 'Jarvis Start' for new command.")

                # === WAIT FOR NEXT COMMAND ===
                self.audio_buffer.clear()
                post_response_command = await self._run_listener_session()

                if post_response_command == "end" or self._keyboard_exit:
                    print("\n  [JARVIS] Ending...")
                    break

                if post_response_command == "start":
                    skip_waiting_display = True

        finally:
            await disable_mic(self.connection)
            await send_text(self.connection, " ")
            print("\n  Jarvis mode stopped.")

    async def _run_listener_session(self) -> str | None:
        """Listen for 'Jarvis Start' or 'Jarvis End'. Returns the command detected."""
        detected_command: str | None = None
        stop_event = asyncio.Event()

        async def listener_callback(text: str, is_final: bool = False) -> None:
            nonlocal detected_command
            command = find_jarvis_command(text)
            if command in ["start", "end"]:
                detected_command = command
                stop_event.set()

        transcriber = ElevenLabsTranscriber(listener_callback, self.audio_buffer)
        transcription_task = asyncio.create_task(transcriber.start())

        while not stop_event.is_set() and not self._keyboard_exit:
            if transcription_task.done():
                break
            await asyncio.sleep(0.1)

        transcriber.stop()
        transcription_task.cancel()
        with suppress(asyncio.CancelledError):
            await transcription_task

        return "end" if self._keyboard_exit else detected_command

    async def _run_recording_session(self) -> tuple[str, str | None]:
        """
        Fresh ElevenLabs session for recording.

        Returns:
            Tuple of (recorded_text, command) where command is 'stop' or 'end'.
        """
        recorded_text = ""
        last_display = ""
        detected_command: str | None = None
        stop_event = asyncio.Event()

        async def recording_callback(text: str, is_final: bool = False) -> None:
            nonlocal recorded_text, last_display, detected_command

            # Check for stop/end command
            command = find_jarvis_command(text)
            if command in ["stop", "end"]:
                detected_command = command
                stop_event.set()
                return

            # Display and record text
            recorded_text = text.strip()
            marker = "[FINAL]" if is_final else "[...]"
            print(f"  {marker} {text}")

            # Update glasses display
            if text.strip() and text.strip() != last_display:
                last_display = text.strip()
                await send_text(self.connection, text.strip())

        transcriber = ElevenLabsTranscriber(recording_callback, self.audio_buffer)
        transcription_task = asyncio.create_task(transcriber.start())

        while not stop_event.is_set() and not self._keyboard_exit:
            if transcription_task.done():
                break
            await asyncio.sleep(0.1)

        transcriber.stop()
        transcription_task.cancel()
        with suppress(asyncio.CancelledError):
            await transcription_task

        if self._keyboard_exit:
            return "", "end"
        return recorded_text, detected_command or "stop"

    def request_exit(self) -> None:
        """Request Jarvis mode to exit."""
        self._keyboard_exit = True
        self._should_exit = True
