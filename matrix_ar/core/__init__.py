"""
Jarvis AR Core - BLE connection and G1 protocol implementation.
"""

from __future__ import annotations

from matrix_ar.core.connection import G1Connection, scan_g1_devices
from matrix_ar.core.display import clear_screen, send_image, send_text
from matrix_ar.core.protocol import build_text_packet, send_heartbeat

__all__ = [
    "G1Connection",
    "scan_g1_devices",
    "send_text",
    "send_image",
    "clear_screen",
    "build_text_packet",
    "send_heartbeat",
]
