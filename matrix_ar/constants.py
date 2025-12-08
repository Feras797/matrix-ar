"""
Jarvis AR - Constants and Configuration

All protocol constants, UUIDs, and configuration values for G1 glasses communication.
"""

from __future__ import annotations

# =============================================================================
# BLE Service UUIDs (Nordic UART Service)
# =============================================================================

UART_SERVICE_UUID = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"
UART_TX_CHAR_UUID = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"  # Write to glasses
UART_RX_CHAR_UUID = "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"  # Receive from glasses

# =============================================================================
# G1 Protocol Commands
# =============================================================================

# Core commands
CMD_INIT_AI_MODE = 0x4D
CMD_TEXT_DISPLAY = 0x4E
CMD_HEARTBEAT = 0x25

# Image transmission
CMD_IMAGE_DATA = 0x15
CMD_IMAGE_FINISH = 0x20
CMD_IMAGE_CRC = 0x16

# Microphone control
CMD_MIC_CONTROL = 0x0E
CMD_MIC_DATA = 0xF1
MIC_ENABLE = 0x01
MIC_DISABLE = 0x00

# Gesture events (touchpad)
CMD_GESTURE = 0xF5
GESTURE_DOUBLE_TAP = 0x00
GESTURE_SINGLE_TAP = 0x01

# Long-press gestures (temple arm hold for touch-to-talk)
GESTURE_LONG_PRESS_START = 0x17  # Temple hold begins
GESTURE_LONG_PRESS_END = 0x18    # Temple hold released
GESTURE_LONG_PRESS_END_ALT = 0x24  # Alternate release code (Even AI recording ended)

# AI mode control (send TO glasses)
CMD_EXIT_AI_MODE = bytes([0xF5, 0x00])  # Exit Even AI mode, return to dashboard

# =============================================================================
# Screen Status Bytes
# =============================================================================

# Lower nibble: action
SCREEN_NEW_CONTENT = 0x01  # Clear and show new content

# Upper nibble: mode
# 0x30 = AI_DISPLAYING    - TRIGGERS AI LISTENING (don't use!)
# 0x40 = DISPLAY_COMPLETE - TRIGGERS AI LISTENING (don't use!)
# 0x50 = MANUAL_MODE      - TRIGGERS AI LISTENING (don't use!)
# 0x70 = TEXT_SHOW        - Simple text display, NO AI mode
SCREEN_TEXT_SHOW = 0x70

# =============================================================================
# Display Configuration
# =============================================================================

DISPLAY_WIDTH = 576
DISPLAY_HEIGHT = 136
IMAGE_PACKET_SIZE = 194
IMAGE_ADDRESS = bytes([0x00, 0x1C, 0x00, 0x00])

# =============================================================================
# Audio Configuration (LC3 Codec)
# =============================================================================

LC3_SAMPLE_RATE = 16000
LC3_FRAME_DURATION_US = 10000  # 10ms
LC3_FRAME_SIZE = 20  # Each LC3 frame is 20 bytes
LC3_FRAMES_PER_PACKET = 10  # G1 sends 200-byte packets = 10 frames
LC3_FRAMES_PER_CHUNK = 25  # ~250ms buffer before sending to STT

# =============================================================================
# ElevenLabs STT Configuration
# =============================================================================

ELEVENLABS_WS_URL = "wss://api.elevenlabs.io/v1/speech-to-text/realtime?model_id=scribe_v2_realtime"

# =============================================================================
# Connection Settings
# =============================================================================

SCAN_TIMEOUT = 10  # seconds
CONNECT_TIMEOUT = 20.0  # seconds
MAX_CONNECT_RETRIES = 3
HEARTBEAT_INTERVAL = 5  # seconds

# =============================================================================
# Agent Configuration
# =============================================================================

DEFAULT_CLAUDE_MODEL = "anthropic/claude-sonnet-4-20250514"
MAX_DISPLAY_LENGTH = 250  # Max chars for glasses display

# =============================================================================
# Sample Content
# =============================================================================

SAMPLE_ASCII_ART = """
  ____  _    ___ _
 / ___|| |  / _ | |__ _ ___ ___
| |  _ | | | | | | '_ | / __/ __|
| |_| || |_| |_| | |_) | \\__ \\__ \\
 \\____|___|\\___/|_.__/|_|___/___/

     Even Realities G1 Test
"""
