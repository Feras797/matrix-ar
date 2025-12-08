"""
G1 Display Functions.

High-level functions for displaying text and images on G1 glasses.
"""

from __future__ import annotations

import asyncio
import io
import logging
import time
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from PIL import Image, ImageDraw, ImageFont

from matrix_ar.constants import (
    CMD_IMAGE_CRC,
    CMD_IMAGE_DATA,
    CMD_IMAGE_FINISH,
    DISPLAY_HEIGHT,
    DISPLAY_WIDTH,
    IMAGE_ADDRESS,
    IMAGE_PACKET_SIZE,
    UART_TX_CHAR_UUID,
)
from matrix_ar.core.protocol import build_text_packet, calculate_crc32, get_next_seq

if TYPE_CHECKING:
    from matrix_ar.core.connection import G1Connection

logger = logging.getLogger(__name__)

SpeedMode = Literal["normal", "fast", "turbo"]


async def send_text(connection: G1Connection, text: str) -> None:
    """
    Send text instantly to glasses.

    The NEW_CONTENT flag (0x01) in status byte 0x71 tells glasses to
    replace display content automatically - no separate clear needed.
    Uses parallel non-blocking sends for instant display.

    Args:
        connection: The G1Connection to send text to.
        text: The text to display.
    """
    seq = get_next_seq()
    packet = build_text_packet(text, seq=seq)
    await connection.write(packet, response=True)


async def clear_screen(connection: G1Connection) -> None:
    """
    Clear screen by sending a space with NEW_CONTENT flag.

    Args:
        connection: The G1Connection to clear.
    """
    await send_text(connection, " ")
    await asyncio.sleep(0.05)


def load_bmp_file(filepath: str | Path) -> bytes | None:
    """
    Load a BMP file from disk and return raw bytes.

    Args:
        filepath: Path to the BMP file.

    Returns:
        Raw BMP bytes or None if loading failed.
    """
    try:
        with open(filepath, "rb") as f:
            return f.read()
    except FileNotFoundError:
        logger.error(f"File not found: {filepath}")
        return None
    except Exception as e:
        logger.error(f"Error loading BMP: {e}")
        return None


def render_text_to_bmp(text: str, font_size: int = 14) -> bytes:
    """
    Render text to a 576x136 1-bit BMP image.

    Args:
        text: The text to render (supports multiline).
        font_size: Font size to use.

    Returns:
        Raw BMP file bytes.
    """
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT), color="white")
    draw = ImageDraw.Draw(img)

    # Try to use a monospace font
    font = None
    font_paths = [
        "/System/Library/Fonts/Menlo.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/TTF/DejaVuSansMono.ttf",
    ]
    for path in font_paths:
        try:
            font = ImageFont.truetype(path, font_size)
            break
        except (IOError, OSError):
            continue

    if font is None:
        font = ImageFont.load_default()

    draw.text((10, 10), text.strip(), fill="black", font=font)

    # Convert to 1-bit (black and white)
    img_1bit = img.convert("1")

    # Save to BMP format in memory
    bmp_buffer = io.BytesIO()
    img_1bit.save(bmp_buffer, format="BMP")
    return bmp_buffer.getvalue()


async def send_image(
    connection: G1Connection,
    bmp_data: bytes,
    speed_mode: SpeedMode = "normal",
) -> bool:
    """
    Send a BMP image to the glasses using the image protocol.

    Speed modes:
    - normal: 10ms delay, sequential sends, with ACK (safest)
    - fast: 5ms delay, parallel sends, with ACK
    - turbo: 2ms delay, parallel sends, no ACK (fastest, may lose packets)

    Args:
        connection: The G1Connection to send image to.
        bmp_data: Raw BMP file bytes.
        speed_mode: Speed mode for transmission.

    Returns:
        True if image was sent successfully.
    """
    start_time = time.time()

    # Configure based on speed mode
    config = {
        "normal": {"delay": 0.010, "parallel": False, "response": True},
        "fast": {"delay": 0.005, "parallel": True, "response": True},
        "turbo": {"delay": 0.002, "parallel": True, "response": False},
    }
    cfg = config.get(speed_mode, config["normal"])

    # Prepend address header to image data
    image_with_address = IMAGE_ADDRESS + bmp_data

    # Calculate CRC on the address-prefixed data
    crc = calculate_crc32(image_with_address)

    # Split into packets
    packets = []
    for idx, i in enumerate(range(0, len(bmp_data), IMAGE_PACKET_SIZE)):
        chunk = bmp_data[i : i + IMAGE_PACKET_SIZE]
        if idx == 0:
            packet = bytes([CMD_IMAGE_DATA, idx & 0xFF]) + IMAGE_ADDRESS + chunk
        else:
            packet = bytes([CMD_IMAGE_DATA, idx & 0xFF]) + chunk
        packets.append(packet)

    logger.info(f"Sending image: {len(bmp_data)} bytes in {len(packets)} packets ({speed_mode})")

    # Send packets to both lenses
    for idx, packet in enumerate(packets):
        if cfg["parallel"]:
            await connection.write(packet, response=cfg["response"])
        else:
            # Sequential writes
            if connection.right_client and connection.right_client.is_connected:
                try:
                    await connection.right_client.write_gatt_char(
                        UART_TX_CHAR_UUID, packet, response=cfg["response"]
                    )
                except Exception as e:
                    logger.error(f"Failed to send packet {idx} to RIGHT: {e}")

            if connection.left_client and connection.left_client.is_connected:
                try:
                    await connection.left_client.write_gatt_char(
                        UART_TX_CHAR_UUID, packet, response=cfg["response"]
                    )
                except Exception as e:
                    logger.error(f"Failed to send packet {idx} to LEFT: {e}")

        await asyncio.sleep(cfg["delay"])

    # Send finish command
    finish_cmd = bytes([CMD_IMAGE_FINISH, 0x0D, 0x0E])
    await connection.write(finish_cmd, response=True)
    await asyncio.sleep(0.05)

    # Send CRC verification
    crc_bytes = crc.to_bytes(4, byteorder="little")
    crc_cmd = bytes([CMD_IMAGE_CRC]) + crc_bytes
    await connection.write(crc_cmd, response=True)

    elapsed = time.time() - start_time
    logger.info(f"Image sent! CRC: 0x{crc:08X} ({elapsed:.2f}s)")
    return True


def filter_for_glasses(text: str, max_length: int = 250) -> str:
    """
    Filter text to only valid printable ASCII for glasses display.

    Args:
        text: The text to filter.
        max_length: Maximum output length.

    Returns:
        Filtered text suitable for glasses display.
    """
    # Keep only printable ASCII (space through tilde: 32-126)
    filtered = "".join(c if 32 <= ord(c) <= 126 else " " for c in text)
    # Collapse multiple spaces
    while "  " in filtered:
        filtered = filtered.replace("  ", " ")
    filtered = filtered.strip()
    # Truncate
    if len(filtered) > max_length:
        filtered = filtered[: max_length - 3] + "..."
    return filtered
