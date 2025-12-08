# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is a Python tool for interacting with Even Realities G1 smart glasses via Bluetooth Low Energy (BLE). It provides:
- BLE connection to G1 glasses (both left and right lenses)
- Text display on the glasses HUD
- Image/BMP rendering and transmission
- Live speech-to-text transcription (via G1 mic or computer mic) using ElevenLabs API

## Running the Application

```bash
# Install dependencies
pip install -r requirements.txt
pip install python-dotenv websockets lc3  # Additional deps
pip install sounddevice  # Optional, for computer mic transcription

# Set up environment (required for live transcription)
export ELEVEN_LABS_API=your_api_key_here
# Or add to .env file

# Run the interactive tool
python g1_interactive.py
```

## Architecture

### BLE Communication
- Uses Nordic UART Service (NUS) for communication with glasses
- TX characteristic (write): `6E400002-B5A3-F393-E0A9-E50E24DCCA9E`
- RX characteristic (notify): `6E400003-B5A3-F393-E0A9-E50E24DCCA9E`
- Connects to both left and right lenses independently

### Key Protocol Details
- **Text display**: Command `0x4E` with screen status `0x71` (TEXT_SHOW | NEW_CONTENT) - avoids triggering AI listening mode
- **Image transmission**: Command `0x15` for data packets, `0x20` for finish, `0x16` for CRC verification
- **Microphone**: Command `0x0E` to enable/disable, `0xF1` for audio data packets
- **Heartbeat**: Command `0x25` sent every 5 seconds to maintain connection

### Audio Pipeline
G1 mic audio is LC3 encoded (16kHz, 10ms frames, 20-byte packets). The pipeline:
1. BLE notification receives 200-byte packets (10 LC3 frames)
2. LC3 decoder converts to 16-bit PCM
3. PCM audio streamed to ElevenLabs WebSocket API
4. Transcription results displayed on glasses and terminal

### Display
- Resolution: 576x136 pixels, 1-bit BMP format
- Image packets are 194 bytes each with CRC32 verification

## Interactive Commands

When running `g1_interactive.py`:
- `/live` - G1 glasses microphone transcription (LC3 decode)
- `/live-local` - Computer microphone transcription
- `/img [fast|turbo]` - Send ASCII art image
- `/sample1`, `/sample2` - Send sample BMP images
- `/clear` - Clear display
- `/status` - Show connection status
- `/quit` - Exit

## Dependencies

Key libraries:
- `bleak` - BLE communication
- `lc3` - LC3 audio codec decoding
- `websockets` - ElevenLabs realtime API
- `Pillow` - Image rendering
