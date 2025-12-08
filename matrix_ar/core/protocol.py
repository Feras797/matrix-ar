"""
G1 Protocol Implementation.

Low-level protocol functions for building packets and sending commands.
"""

from __future__ import annotations

import zlib
from typing import TYPE_CHECKING

from matrix_ar.constants import (
    CMD_HEARTBEAT,
    CMD_TEXT_DISPLAY,
    SCREEN_NEW_CONTENT,
    SCREEN_TEXT_SHOW,
)

if TYPE_CHECKING:
    from matrix_ar.core.connection import G1Connection

# Global sequence counter for packet ordering
_text_seq = 0


def get_next_seq() -> int:
    """Get next sequence number for packet ordering."""
    global _text_seq
    _text_seq = (_text_seq + 1) % 256
    return _text_seq


def build_text_packet(
    text: str,
    seq: int | None = None,
    page: int = 1,
    max_pages: int = 1,
) -> bytes:
    """
    Build a text display packet for G1 glasses.

    Screen status byte structure:
    - Lower nibble (action): 0x01 = NEW_CONTENT (clear and show new)
    - Upper nibble (mode): 0x70 = TEXT_SHOW (simple text, no AI mode)

    Uses 0x71 = TEXT_SHOW | NEW_CONTENT to display text WITHOUT triggering AI listening.

    Args:
        text: The text to display.
        seq: Sequence number (auto-generated if None).
        page: Current page number.
        max_pages: Total number of pages.

    Returns:
        Bytes representing the text display packet.
    """
    if seq is None:
        seq = get_next_seq()

    text_bytes = text.encode("utf-8")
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
        max_pages & 0xFF,  # Max pages
    ])

    return header + text_bytes


def build_heartbeat_packet(seq: int) -> bytes:
    """
    Build a heartbeat packet to maintain connection.

    Args:
        seq: Sequence number.

    Returns:
        Bytes representing the heartbeat packet.
    """
    return bytes([CMD_HEARTBEAT, 0x06, 0x00, seq & 0xFF, 0x04, seq & 0xFF])


async def send_heartbeat(connection: G1Connection, seq: int) -> None:
    """
    Send heartbeat to maintain connection.

    Args:
        connection: The G1Connection to send heartbeat to.
        seq: Sequence number.
    """
    heartbeat = build_heartbeat_packet(seq)
    await connection.write(heartbeat, response=False)


def calculate_crc32(data: bytes) -> int:
    """
    Calculate CRC32 checksum for image verification.

    Args:
        data: The data to calculate CRC for.

    Returns:
        CRC32 checksum as unsigned 32-bit integer.
    """
    return zlib.crc32(data) & 0xFFFFFFFF
