"""
G1 Glasses BLE Connection Management.

Handles scanning, connecting, and maintaining connections to G1 glasses.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Callable

from bleak import BleakClient, BleakScanner

from matrix_ar.constants import (
    CONNECT_TIMEOUT,
    MAX_CONNECT_RETRIES,
    SCAN_TIMEOUT,
    UART_RX_CHAR_UUID,
    UART_TX_CHAR_UUID,
)

logger = logging.getLogger(__name__)


@dataclass
class G1Device:
    """Represents a discovered G1 device (single lens)."""

    name: str
    address: str
    side: str  # "left" or "right"


@dataclass
class G1DevicePair:
    """Represents a pair of G1 lenses."""

    device_id: str
    left: G1Device | None = None
    right: G1Device | None = None


@dataclass
class G1Connection:
    """Manages BLE connections to both G1 lenses."""

    right_client: BleakClient | None = None
    left_client: BleakClient | None = None
    _notification_handler: Callable | None = None
    _stop_event: asyncio.Event = field(default_factory=asyncio.Event)

    @property
    def is_connected(self) -> bool:
        """Check if at least one lens is connected."""
        right_ok = self.right_client and self.right_client.is_connected
        left_ok = self.left_client and self.left_client.is_connected
        return bool(right_ok or left_ok)

    @property
    def right_connected(self) -> bool:
        """Check if right lens is connected."""
        return bool(self.right_client and self.right_client.is_connected)

    @property
    def left_connected(self) -> bool:
        """Check if left lens is connected."""
        return bool(self.left_client and self.left_client.is_connected)

    def set_notification_handler(self, handler: Callable) -> None:
        """Set the handler for BLE notifications."""
        self._notification_handler = handler

    async def write(self, data: bytes, response: bool = True) -> None:
        """Write data to both connected lenses in parallel."""

        async def write_to_client(client: BleakClient | None, name: str) -> None:
            if client and client.is_connected:
                try:
                    await client.write_gatt_char(UART_TX_CHAR_UUID, data, response=response)
                except Exception as e:
                    logger.error(f"Failed to write to {name}: {e}")

        await asyncio.gather(
            write_to_client(self.right_client, "RIGHT"),
            write_to_client(self.left_client, "LEFT"),
        )

    async def write_right(self, data: bytes, response: bool = True) -> None:
        """Write data to right lens only."""
        if self.right_client and self.right_client.is_connected:
            await self.right_client.write_gatt_char(UART_TX_CHAR_UUID, data, response=response)

    async def write_left(self, data: bytes, response: bool = True) -> None:
        """Write data to left lens only."""
        if self.left_client and self.left_client.is_connected:
            await self.left_client.write_gatt_char(UART_TX_CHAR_UUID, data, response=response)

    async def disconnect(self) -> None:
        """Disconnect from both lenses."""
        self._stop_event.set()

        async def safe_disconnect(client: BleakClient | None, name: str) -> None:
            if client and client.is_connected:
                try:
                    await asyncio.wait_for(client.disconnect(), timeout=2.0)
                    logger.info(f"Disconnected from {name}")
                except Exception as e:
                    logger.warning(f"Error disconnecting {name}: {e}")

        await asyncio.gather(
            safe_disconnect(self.right_client, "RIGHT"),
            safe_disconnect(self.left_client, "LEFT"),
        )


async def scan_g1_devices(timeout: int = SCAN_TIMEOUT) -> dict[str, G1DevicePair]:
    """
    Scan for all G1 devices and group by device ID.

    Returns:
        Dictionary mapping device IDs to G1DevicePair objects.
    """
    logger.info(f"Scanning for G1 devices ({timeout}s)...")
    devices = await BleakScanner.discover(timeout=timeout)

    g1_devices: dict[str, G1DevicePair] = {}

    for device in devices:
        name = device.name or ""
        if "G1_" not in name:
            continue

        parts = name.split("_")
        if len(parts) < 2:
            continue

        device_id = parts[1]
        side = "left" if "_L_" in name else "right" if "_R_" in name else "unknown"

        if device_id not in g1_devices:
            g1_devices[device_id] = G1DevicePair(device_id=device_id)

        g1_device = G1Device(name=name, address=device.address, side=side)

        if side == "left":
            g1_devices[device_id].left = g1_device
        elif side == "right":
            g1_devices[device_id].right = g1_device

    return g1_devices


async def connect_to_device(
    device: G1Device,
    notification_handler: Callable | None = None,
    max_retries: int = MAX_CONNECT_RETRIES,
) -> BleakClient | None:
    """
    Connect to a single G1 lens.

    Args:
        device: The G1Device to connect to.
        notification_handler: Optional callback for BLE notifications.
        max_retries: Maximum connection attempts.

    Returns:
        Connected BleakClient or None if connection failed.
    """
    client: BleakClient | None = None

    for attempt in range(1, max_retries + 1):
        try:
            logger.info(f"Connecting to {device.name}... (attempt {attempt}/{max_retries})")
            client = BleakClient(device.address)
            await client.connect(timeout=CONNECT_TIMEOUT)
            break
        except Exception as e:
            logger.warning(f"Connection attempt {attempt} failed: {e}")
            if attempt == max_retries:
                logger.error(f"Failed to connect after {max_retries} attempts")
                return None
            await asyncio.sleep(2.0)

    if not client or not client.is_connected:
        return None

    logger.info(f"Connected to {device.name}")

    if notification_handler:
        try:
            await client.start_notify(UART_RX_CHAR_UUID, notification_handler)
        except Exception as e:
            logger.warning(f"Failed to subscribe to notifications: {e}")

    return client


async def connect_to_pair(
    pair: G1DevicePair,
    notification_handler: Callable | None = None,
) -> G1Connection:
    """
    Connect to a G1 device pair (both lenses).

    Args:
        pair: The G1DevicePair to connect to.
        notification_handler: Optional callback for BLE notifications.

    Returns:
        G1Connection with both clients (may be None if connection failed).
    """
    connection = G1Connection()
    connection.set_notification_handler(notification_handler)

    # Connect to right lens first (has the microphone)
    if pair.right:
        connection.right_client = await connect_to_device(pair.right, notification_handler)

    if pair.left:
        connection.left_client = await connect_to_device(pair.left, notification_handler)

    return connection
