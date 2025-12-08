#!/usr/bin/env python3
"""
Test simultaneous tap detection on G1 glasses.

Detects when BOTH left and right touchpads are tapped within a short window.
Only prints output when a simultaneous tap is detected.

Usage:
    python test_gestures.py
"""
import asyncio
import sys
import time
from bleak import BleakClient, BleakScanner

# Nordic UART Service UUIDs
UART_SERVICE_UUID = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"
UART_TX_CHAR_UUID = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"
UART_RX_CHAR_UUID = "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"

# Gesture detection
CMD_GESTURE = 0xF5
GESTURE_SINGLE_TAP = 0x01
CMD_HEARTBEAT = 0x25

# Simultaneous tap detection
SIMULTANEOUS_WINDOW = 0.4  # 400ms window for both taps
left_tap_time = None
right_tap_time = None
tap_count = 0


def make_handler(side: str):
    """Create a notification handler for a specific side (left/right)."""
    def handler(sender, data: bytearray):
        global left_tap_time, right_tap_time, tap_count

        if len(data) < 1:
            return

        cmd = data[0]

        # Only care about gesture events
        if cmd != CMD_GESTURE:
            return

        gesture = data[1] if len(data) > 1 else 0

        # Only care about single taps (most reliable gesture)
        if gesture != GESTURE_SINGLE_TAP:
            return

        now = time.time()

        # Record tap time for this side
        if side == "left":
            left_tap_time = now
            other_time = right_tap_time
        else:
            right_tap_time = now
            other_time = left_tap_time

        # Check if other side tapped within window
        if other_time is not None and (now - other_time) < SIMULTANEOUS_WINDOW:
            tap_count += 1
            print()
            print("=" * 50)
            print(f"  SIMULTANEOUS TAP #{tap_count} DETECTED!")
            print("=" * 50)
            print()
            # Reset both times to prevent double-detection
            left_tap_time = None
            right_tap_time = None

    return handler


async def scan_for_g1():
    """Scan for G1 devices."""
    print("Scanning for G1 devices (10s)...")
    devices = await BleakScanner.discover(timeout=10)

    g1_devices = {}
    for device in devices:
        name = device.name or ""
        if "G1_" in name:
            parts = name.split("_")
            if len(parts) >= 2:
                device_id = parts[1]
                side = "left" if "_L_" in name else "right"

                if device_id not in g1_devices:
                    g1_devices[device_id] = {"left": None, "right": None}

                g1_devices[device_id][side] = {
                    "name": name,
                    "address": device.address
                }

    return g1_devices


async def connect_glass(address, name, side):
    """Connect to a single glass with side-specific handler."""
    print(f"  Connecting to {name} ({side})...")
    client = BleakClient(address)
    await client.connect(timeout=20.0)

    if client.is_connected:
        print(f"  Connected to {name}")
        # Use side-specific handler
        await client.start_notify(UART_RX_CHAR_UUID, make_handler(side))
        return client
    return None


async def send_heartbeat(client):
    """Send heartbeat to keep connection alive."""
    if client and client.is_connected:
        heartbeat = bytes([CMD_HEARTBEAT, 0x06, 0x00, 0x00, 0x04, 0x00])
        try:
            await client.write_gatt_char(UART_TX_CHAR_UUID, heartbeat, response=False)
        except:
            pass


async def main():
    print("=" * 50)
    print("  G1 Simultaneous Tap Test")
    print("=" * 50)
    print()
    print("Tap BOTH left and right touchpads at the same time.")
    print("Output appears only when simultaneous tap is detected.")
    print()

    # Scan
    devices = await scan_for_g1()

    if not devices:
        print("No G1 devices found!")
        return 1

    # Show found devices
    device_list = sorted(devices.keys())
    print(f"\nFound {len(devices)} G1 device(s):")
    for i, device_id in enumerate(device_list, 1):
        lenses = devices[device_id]
        left = "Yes" if lenses["left"] else "No"
        right = "Yes" if lenses["right"] else "No"
        print(f"  [{i}] G1_{device_id} - Left: {left}, Right: {right}")

    # Select device
    if len(device_list) == 1:
        selected_id = device_list[0]
    else:
        choice = input(f"\nSelect device [1-{len(device_list)}]: ")
        idx = int(choice) - 1
        selected_id = device_list[idx]

    selected = devices[selected_id]

    # Check both glasses are available
    if not selected["left"] or not selected["right"]:
        print("\nError: Need BOTH left and right glasses for simultaneous tap detection!")
        return 1

    print(f"\nConnecting to G1_{selected_id}...")

    # Connect both glasses with separate handlers
    right_client = await connect_glass(
        selected["right"]["address"],
        selected["right"]["name"],
        "right"
    )

    left_client = await connect_glass(
        selected["left"]["address"],
        selected["left"]["name"],
        "left"
    )

    if not right_client or not left_client:
        print("Failed to connect to both glasses!")
        return 1

    print("\n" + "=" * 50)
    print("  READY - Tap BOTH touchpads simultaneously")
    print("  Press Ctrl+C to exit")
    print("=" * 50 + "\n")

    # Main loop - just send heartbeats and wait
    try:
        while True:
            await send_heartbeat(right_client)
            await send_heartbeat(left_client)
            await asyncio.sleep(5)

    except KeyboardInterrupt:
        print("\n\nExiting...")
    finally:
        if right_client and right_client.is_connected:
            await right_client.disconnect()
        if left_client and left_client.is_connected:
            await left_client.disconnect()
        print(f"Total simultaneous taps detected: {tap_count}")

    return 0


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
