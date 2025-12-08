"""
G1 Microphone Control.

Functions for enabling/disabling the G1 glasses microphone.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

from matrix_ar.constants import (
    CMD_INIT_AI_MODE,
    CMD_MIC_CONTROL,
    MIC_DISABLE,
    MIC_ENABLE,
    UART_TX_CHAR_UUID,
)

if TYPE_CHECKING:
    from bleak import BleakClient

    from matrix_ar.core.connection import G1Connection

logger = logging.getLogger(__name__)


async def send_ai_mode_init(connection: G1Connection) -> None:
    """
    Send AI mode init command to glasses.

    This MUST be called before enabling the microphone, otherwise
    the mic enable will fail with 0xCA.

    Args:
        connection: G1Connection to both lenses.
    """
    cmd = bytes([CMD_INIT_AI_MODE, 0x01])

    if connection.right_client and connection.right_client.is_connected:
        await connection.right_client.write_gatt_char(UART_TX_CHAR_UUID, cmd, response=True)
        logger.info("AI mode init sent to RIGHT glass")

    if connection.left_client and connection.left_client.is_connected:
        await connection.left_client.write_gatt_char(UART_TX_CHAR_UUID, cmd, response=True)
        logger.info("AI mode init sent to LEFT glass")


async def enable_mic(connection_or_client: G1Connection | BleakClient) -> None:
    """
    Enable G1 microphone.

    Note: The microphone is on the RIGHT glass only.

    Args:
        connection_or_client: G1Connection or BleakClient for the right lens.
    """
    cmd = bytes([CMD_MIC_CONTROL, MIC_ENABLE])

    # Check if it's a G1Connection or BleakClient
    if hasattr(connection_or_client, "right_client"):
        # G1Connection
        client = connection_or_client.right_client
    else:
        # BleakClient
        client = connection_or_client

    if client and client.is_connected:
        await client.write_gatt_char(UART_TX_CHAR_UUID, cmd, response=True)
        logger.info("Microphone enabled")


async def disable_mic(connection_or_client: G1Connection | BleakClient) -> None:
    """
    Disable G1 microphone.

    Args:
        connection_or_client: G1Connection or BleakClient for the right lens.
    """
    cmd = bytes([CMD_MIC_CONTROL, MIC_DISABLE])

    if hasattr(connection_or_client, "right_client"):
        client = connection_or_client.right_client
    else:
        client = connection_or_client

    if client and client.is_connected:
        await client.write_gatt_char(UART_TX_CHAR_UUID, cmd, response=True)
        logger.info("Microphone disabled")


class AudioBuffer:
    """Thread-safe audio buffer for accumulating microphone data."""

    def __init__(self, maxsize: int = 1000):
        """Initialize audio buffer with optional max size."""
        self._queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=maxsize)

    def put_nowait(self, data: bytes) -> None:
        """Add audio data to buffer (non-blocking)."""
        try:
            self._queue.put_nowait(data)
        except asyncio.QueueFull:
            pass  # Drop oldest data if full

    async def get(self, timeout: float = 0.5) -> bytes | None:
        """Get audio data from buffer with timeout."""
        try:
            return await asyncio.wait_for(self._queue.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return None

    def clear(self) -> None:
        """Clear all data from buffer."""
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                break

    @property
    def empty(self) -> bool:
        """Check if buffer is empty."""
        return self._queue.empty()
