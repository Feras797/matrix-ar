# Architecture

System architecture for the Matrix-AR SDK.

## Overview

```
+------------------+     BLE      +------------------+
|                  | <----------> |   G1 Glasses     |
|   matrix_ar      |              |   (Left/Right)   |
|   Python SDK     |              +------------------+
|                  |
+--------+---------+
         |
         v
+------------------+     HTTP     +------------------+
|   Agent Layer    | <----------> |   External APIs  |
|   (Claude/MCP)   |              |   (Google, etc)  |
+------------------+              +------------------+
```

## Module Structure

### Core Package: `matrix_ar/`

```
matrix_ar/
├── __init__.py          # Package exports, version
├── __main__.py          # Entry point: python -m matrix_ar
├── cli.py               # Interactive CLI, command routing
├── constants.py         # Protocol constants, UUIDs, config
│
├── core/                # BLE communication layer
│   ├── __init__.py
│   ├── connection.py    # G1Connection, scan, connect
│   ├── display.py       # send_text, send_image, clear
│   └── protocol.py      # Packet building functions
│
├── audio/               # Audio processing layer
│   ├── __init__.py
│   ├── microphone.py    # Mic control, AudioBuffer
│   └── transcription.py # STT (ElevenLabs, local mic)
│
├── agent/               # AI integration layer
│   ├── __init__.py
│   ├── claude.py        # Claude API via LiteLLM
│   ├── jarvis.py        # Voice-activated assistant
│   └── jarvis_touch.py  # Touch-to-talk mode
│
└── tools/               # Optional API tools
    └── __init__.py      # Google Maps tools (conditional)
```

### Agent Application: `claude_agent_app/`

```
claude_agent_app/
├── anthropic_agent/     # Agent core
│   ├── agent.py         # LlmAgent definition
│   ├── mcp_wrapper.py   # MCP client abstractions
│   ├── mcp_registry.py  # Dynamic tool registry
│   └── server.py        # FastAPI web server
│
├── location_server.py   # Location MCP server
├── calendar_server.py   # Google Calendar MCP server
├── calendar_auth.py     # OAuth2 setup helper
├── weather.py           # NWS weather MCP server
├── google_places.py     # Google Places MCP server
├── google_transit.py    # Google Directions MCP server
├── google_distance.py   # Distance Matrix MCP server
├── google_pollen.py     # Pollen API MCP server
└── google_airquality.py # Air Quality MCP server
```

## Component Responsibilities

### Core Layer

| Component | File | Responsibility |
|-----------|------|----------------|
| G1Connection | `core/connection.py` | BLE client management, write operations |
| scan_g1_devices | `core/connection.py` | Device discovery, lens pairing |
| send_text | `core/display.py` | Text display with proper status bytes |
| send_image | `core/display.py` | Image transmission with CRC |
| build_text_packet | `core/protocol.py` | Protocol packet construction |

### Audio Layer

| Component | File | Responsibility |
|-----------|------|----------------|
| enable_mic | `audio/microphone.py` | Activate right-lens microphone |
| AudioBuffer | `audio/microphone.py` | Thread-safe audio queue |
| ElevenLabsTranscriber | `audio/transcription.py` | LC3 decode + WebSocket STT |
| LocalMicTranscriber | `audio/transcription.py` | Computer microphone fallback |

### Agent Layer

| Component | File | Responsibility |
|-----------|------|----------------|
| invoke_claude_agent | `agent/claude.py` | Claude API calls with tools |
| JarvisMode | `agent/jarvis.py` | Voice wake word ("Jarvis") detection |
| JarvisTouchMode | `agent/jarvis_touch.py` | Touch-to-talk gesture handling |

## Data Flow

### Text Display Flow

```
User Input
    |
    v
send_text(connection, text)
    |
    v
build_text_packet(text, status=0x71)
    |
    v
connection.write(packet) --> Both lenses (parallel)
    |
    v
G1 HUD Display
```

### Audio Transcription Flow

```
G1 Microphone (right lens)
    |
    v
BLE Notification (0xF1 packets, 200 bytes)
    |
    v
notification_handler --> AudioBuffer.put()
    |
    v
ElevenLabsTranscriber._send_audio()
    |
    v
LC3 Decoder (20-byte frames --> PCM)
    |
    v
WebSocket --> ElevenLabs API
    |
    v
Transcript callback --> Display on glasses
```

### Jarvis Voice Flow

```
User: "Jarvis Start"
    |
    v
JarvisMode.WAITING --> RECORDING
    |
    v
User speaks query
    |
    v
User: "Jarvis Stop"
    |
    v
JarvisMode.RECORDING --> EXECUTING
    |
    v
invoke_claude_agent(transcript, tools)
    |
    v
Claude response --> send_text() --> G1 Display
    |
    v
JarvisMode.EXECUTING --> WAITING
```

## MCP Architecture

Model Context Protocol enables modular tool integration.

```
Agent (LlmAgent)
    |
    v
MCP Wrapper (mcp_wrapper.py)
    |
    v
Stdio Transport (subprocess)
    |
    v
MCP Server (e.g., google_places.py)
    |
    v
External API (Google Places)
```

### MCP Servers

| Server | Tools | API |
|--------|-------|-----|
| location_server.py | get_location, get_precise_location | Google Geolocation, ip-api |
| calendar_server.py | get_upcoming_events, create_event | Google Calendar v3 |
| weather.py | get_alerts, get_forecast | NWS (National Weather Service) |
| google_places.py | find_nearby_places, search_places, get_place_details | Google Places |
| google_transit.py | get_transit_directions, search_nearby_transit | Google Directions |
| google_distance.py | get_distance, compare_travel_modes | Distance Matrix |
| google_pollen.py | get_pollen_forecast | Google Pollen |
| google_airquality.py | get_air_quality | Google Air Quality |

## Connection Lifecycle

```
1. Scan        scan_g1_devices()
                   |
                   v
2. Connect     connect_to_pair(pair)
                   |
                   v
3. Setup       Start heartbeat_loop (every 5s)
               Set notification_handler
                   |
                   v
4. Operate     send_text(), enable_mic(), etc.
                   |
                   v
5. Disconnect  connection.disconnect()
               stop_event.set()
```

## Threading Model

- **Main Thread**: CLI input, user interaction
- **Asyncio Event Loop**: BLE operations, heartbeat, agent calls
- **Audio Buffer**: Thread-safe queue bridges BLE notifications to async processing

## Dependencies

### Required
- `bleak` - BLE communication
- `Pillow` - Image rendering
- `websockets` - ElevenLabs API
- `python-dotenv` - Environment loading
- `httpx` - Async HTTP

### Optional (glasses)
- `lc3` - LC3 audio codec

### Optional (agent)
- `anthropic` - Claude SDK
- `litellm` - LLM abstraction
- `google-adk` - Google agent framework
- `mcp` - Model Context Protocol

### Optional (local-mic)
- `sounddevice` - Computer microphone
- `numpy` - Audio buffer operations
