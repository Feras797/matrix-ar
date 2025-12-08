# CLAUDE.md

Guidance for Claude Code when working with this repository.

## Project Overview

Matrix-AR is an open-source SDK for Even Realities G1 smart glasses. It provides:
- BLE connection to G1 glasses (both lenses)
- Text and image display on HUD
- Live speech-to-text transcription (G1 mic or computer mic)
- Voice assistant with Claude AI integration
- Touch-to-talk gesture control
- Extensible tools via MCP servers

## Running the Application

```bash
# Install
pip install -e ".[all]"

# Environment
export ELEVEN_LABS_API=your_key
export ANTHROPIC_API_KEY=your_key      # Optional
export GOOGLE_MAPS_API_KEY=your_key    # Optional

# Run
matrix-ar
# or
python -m matrix_ar
```

## Project Structure

```
matrix_ar/
├── core/              # BLE communication
│   ├── connection.py  # G1Connection, scan_g1_devices, connect_to_pair
│   ├── display.py     # send_text, send_image, clear_screen
│   └── protocol.py    # Packet building, heartbeat
├── audio/             # Audio processing
│   ├── microphone.py  # enable_mic, disable_mic, AudioBuffer
│   └── transcription.py # ElevenLabsTranscriber, LocalMicTranscriber
├── agent/             # AI integration
│   ├── claude.py      # invoke_claude_agent
│   ├── jarvis.py      # Voice-activated mode
│   └── jarvis_touch.py # Touch-to-talk mode
├── tools/             # Google API tools (conditional)
├── cli.py             # Interactive CLI
└── constants.py       # Protocol constants

claude_agent_app/      # MCP-based agent with web UI
├── anthropic_agent/   # Agent core + FastAPI server
└── *_server.py        # MCP servers (places, transit, calendar, etc.)
```

## Key Commands

| Command | Description |
|---------|-------------|
| `/jarvis` | Voice assistant ("Jarvis Start/Stop") |
| `/jarvis-touch` | Touch-to-talk (hold temple arm) |
| `/live` | G1 mic transcription |
| `/live-local` | Computer mic transcription |
| `/img [fast\|turbo]` | Display image |
| `/clear` | Clear display |
| `/status` | Connection status |
| `/quit` | Exit |

## G1 Protocol Summary

| Item | Value |
|------|-------|
| Service UUID | `6E400001-B5A3-F393-E0A9-E50E24DCCA9E` |
| TX (write) | `6E400002-B5A3-F393-E0A9-E50E24DCCA9E` |
| RX (notify) | `6E400003-B5A3-F393-E0A9-E50E24DCCA9E` |
| Display | 576x136 pixels, 1-bit BMP |
| Audio | LC3 codec, 16kHz, 10ms frames |

### Protocol Commands
- `0x4E` - Text display (status `0x71` avoids AI mode)
- `0x15/0x20/0x16` - Image data/finish/CRC
- `0x0E` - Mic control (enable `0x01`, disable `0x00`)
- `0xF1` - Audio data packets
- `0xF5` - Gesture events
- `0x25` - Heartbeat (every 5 seconds)

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) - System design
- [docs/BLE_PROTOCOL.md](docs/BLE_PROTOCOL.md) - Protocol specification
- [docs/API_REFERENCE.md](docs/API_REFERENCE.md) - Public API
- [docs/AGENT_INTEGRATION.md](docs/AGENT_INTEGRATION.md) - Claude/MCP setup
- [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) - Development guide

## Dependencies

Core: `bleak`, `Pillow`, `websockets`, `httpx`, `python-dotenv`
Optional: `lc3` (audio), `litellm`/`anthropic` (agent), `sounddevice` (local mic)
