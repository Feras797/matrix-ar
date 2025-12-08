"""
Jarvis AR - Open-source AR assistant for Even Realities G1 smart glasses.

Features:
- BLE connection to G1 glasses (both lenses)
- Text display on the glasses HUD
- Image/BMP rendering and transmission
- Live speech-to-text transcription via ElevenLabs
- Claude AI agent integration for voice commands
"""

from __future__ import annotations

__version__ = "0.1.0"
__author__ = "Feras Khab"

from matrix_ar.constants import (
    DISPLAY_HEIGHT,
    DISPLAY_WIDTH,
    UART_RX_CHAR_UUID,
    UART_SERVICE_UUID,
    UART_TX_CHAR_UUID,
)

__all__ = [
    "__version__",
    "UART_SERVICE_UUID",
    "UART_TX_CHAR_UUID",
    "UART_RX_CHAR_UUID",
    "DISPLAY_WIDTH",
    "DISPLAY_HEIGHT",
]
