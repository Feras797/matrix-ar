# Agent Integration Guide

Integration with Claude AI and MCP (Model Context Protocol) servers.

## Overview

The agent system provides two integration methods:

1. **Direct Claude Integration** (`matrix_ar.agent`) - Lightweight, uses LiteLLM
2. **MCP-based Agent** (`claude_agent_app`) - Full-featured with Google ADK

## Direct Integration (matrix_ar.agent)

### Setup

```bash
pip install matrix-ar[agent]
export ANTHROPIC_API_KEY=your_key
export GOOGLE_MAPS_API_KEY=your_key  # Optional, for tools
```

### Usage

```python
from matrix_ar.agent.claude import invoke_claude_agent
from matrix_ar.tools import get_available_tools

response = await invoke_claude_agent(
    user_message="What restaurants are nearby?",
    tools=get_available_tools(),
)
```

### Voice Assistant Modes

#### Jarvis Mode (Voice-Activated)

Wake words: "Jarvis Start" / "Jarvis Stop"

```python
from matrix_ar.agent.jarvis import JarvisMode

jarvis = JarvisMode(
    connection=g1_connection,
    audio_buffer=audio_buffer,
    tools=get_available_tools(),
)
await jarvis.start()
```

States:
- `WAITING` - Listening for "Jarvis Start"
- `RECORDING` - Capturing user query
- `EXECUTING` - Processing with Claude

#### Touch Mode (Touch-to-Talk)

Hold temple arm to record, release to execute.

```python
from matrix_ar.agent.jarvis_touch import JarvisTouchMode

touch_mode = JarvisTouchMode(
    connection=g1_connection,
    audio_buffer=audio_buffer,
    tools=get_available_tools(),
)
```

Gesture events:
- `0x17` - Long press start (begin recording)
- `0x18` / `0x24` - Long press end (execute query)

---

## MCP-based Agent (claude_agent_app)

Full-featured agent with Google ADK and modular MCP servers.

### Setup

```bash
cd claude_agent_app
pip install -e .

# Required environment variables
export GOOGLE_API_KEY=your_key       # For Gemini
export GOOGLE_MAPS_API_KEY=your_key  # For Places, Transit, etc.
export ANTHROPIC_API_KEY=your_key    # Optional
```

### Running the Web Server

```bash
cd claude_agent_app
uvicorn anthropic_agent.server:app --port 8000
```

Access at `http://localhost:8000`

### API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | Web chat UI |
| `/chat` | POST | Send message to agent |
| `/tools` | GET | List available tools |
| `/mcp/connect` | POST | Connect MCP server |
| `/mcp/disconnect/{name}` | DELETE | Disconnect server |
| `/mcp/servers` | GET | List connected servers |
| `/reset` | POST | Reset session |

### Chat Request

```bash
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "Find coffee shops nearby"}'
```

---

## MCP Servers

Each server provides specialized tools via Model Context Protocol.

### Available Servers

| Server | Script | Tools |
|--------|--------|-------|
| Location | `location_server.py` | get_location, get_precise_location |
| Calendar | `calendar_server.py` | get_upcoming_events, create_event |
| Places | `google_places.py` | find_nearby_places, search_places, get_place_details |
| Transit | `google_transit.py` | get_transit_directions, search_nearby_transit |
| Distance | `google_distance.py` | get_distance, compare_travel_modes |
| Pollen | `google_pollen.py` | get_pollen_forecast |
| Air Quality | `google_airquality.py` | get_air_quality |
| Weather | `weather.py` | get_alerts, get_forecast |

### Starting Individual Servers

```bash
cd claude_agent_app
uv run location_server.py
```

### Connecting via API

```bash
curl -X POST http://localhost:8000/mcp/connect \
  -H "Content-Type: application/json" \
  -d '{
    "name": "location",
    "command": "uv",
    "args": ["run", "location_server.py"]
  }'
```

---

## Google Calendar Setup

Calendar integration requires OAuth2 authentication.

### 1. Create OAuth Credentials

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create/select a project
3. Enable Google Calendar API
4. Create OAuth 2.0 Client ID (Desktop application)
5. Download as `credentials.json`

### 2. Place Credentials

```bash
cp credentials.json claude_agent_app/credentials.json
```

### 3. Authenticate

```bash
cd claude_agent_app
python calendar_auth.py
```

This opens a browser for OAuth flow and creates `token.json`.

---

## Tool Reference

### Location Tools

```python
get_current_location() -> str
# Returns: {"city": "...", "region": "...", "country": "...", "coordinates": "lat,lng"}
```

### Calendar Tools

```python
get_upcoming_events(max_results: int = 10) -> str
create_event(summary, start_time, end_time, description="", location="") -> str
# Times in ISO 8601 format: "2024-01-15T10:00:00"
```

### Places Tools

```python
find_nearby_places(location, place_type, radius=5000) -> str
# place_type: restaurant, cafe, pharmacy, hospital, atm, gas_station, supermarket

search_places(query, location=None) -> str
# query: "Italian restaurant", "coffee shop with wifi"

get_place_details(place_name, location=None) -> str
# Returns: hours, phone, rating, website
```

### Navigation Tools

```python
get_transit_directions(origin, destination, mode="transit") -> str
# mode: transit, driving, walking, bicycling

search_nearby_transit(location, query="train station") -> str
# query: "train station", "bus stop", "subway"

get_distance(origin, destination, mode="driving") -> str
compare_travel_modes(origin, destination) -> str
```

### Environment Tools

```python
get_pollen_forecast(location, days=1) -> str
# days: 1-5

get_air_quality(location) -> str
# Returns: AQI, pollutants, health advice
```

### Weather Tools

```python
get_alerts(state: str) -> str
# state: 2-letter US state code

get_forecast(latitude: float, longitude: float) -> str
```

---

## Environment Variables

| Variable | Required For | Description |
|----------|--------------|-------------|
| `ANTHROPIC_API_KEY` | matrix_ar.agent | Claude API access |
| `GOOGLE_API_KEY` | Google ADK agent | Gemini model |
| `GOOGLE_MAPS_API_KEY` | All Google tools | Places, Transit, Pollen, Air Quality |
| `ELEVEN_LABS_API` | Transcription | Speech-to-text |
| `HERE_API_KEY` | HERE Transit | Alternative transit API |

---

## Architecture

```
User Query
    |
    v
Agent (LlmAgent / Claude)
    |
    v
MCP Wrapper (async function)
    |
    v
Stdio Transport (subprocess)
    |
    v
MCP Server (FastMCP)
    |
    v
External API (Google, etc.)
```

MCP communication uses stdio transport:
- Agent spawns server as subprocess
- Communicates via stdin/stdout JSON-RPC
- Server executes tool and returns result
- Connection closed after each call
