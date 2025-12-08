# Claude Agent with Dynamic MCP Tools

An AI agent powered by Anthropic Claude with a web UI for dynamically connecting MCP servers.

## Quick Start

```bash
# 1. Install uv (if not installed)
curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"

# 2. Install dependencies
uv sync

# 3. Configure API key
cp anthropic_agent/.env.example anthropic_agent/.env
# Edit anthropic_agent/.env and add your Anthropic API key

# 4. Run the server
source .venv/bin/activate
source anthropic_agent/.env
uvicorn anthropic_agent.server:app --reload --port 8000
```

Open http://localhost:8000 in your browser.

## Features

- Chat with Claude via web UI
- Dynamically connect MCP servers at runtime
- Tools are automatically added to the agent
- Session-based chat history

## Project Structure

```
.
├── anthropic_agent/
│   ├── __init__.py
│   ├── agent.py           # ADK agent (for adk run)
│   ├── server.py          # FastAPI web server
│   ├── mcp_registry.py    # Dynamic MCP tool registry
│   ├── mcp_wrapper.py     # Static MCP tool wrappers
│   └── .env.example       # API key template
├── weather.py             # Weather MCP server
├── calendar_server.py     # Google Calendar MCP server
├── location_server.py     # Location MCP server
├── here_transit.py        # HERE Transit MCP server
├── pyproject.toml
└── README.md
```

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | Web UI |
| `/chat` | POST | Send message to agent |
| `/mcp/connect` | POST | Connect to MCP server |
| `/mcp/disconnect/{name}` | DELETE | Disconnect MCP server |
| `/mcp/servers` | GET | List connected servers |
| `/tools` | GET | List all available tools |
| `/reset` | POST | Reset chat session |

## Connecting MCP Servers

### Via Web UI

1. Enter server name (e.g., `weather`)
2. Enter command (e.g., `uv`)
3. Enter args comma-separated (e.g., `run,weather.py`)
4. Click "Connect Server"

### Via API

```bash
curl -X POST http://localhost:8000/mcp/connect \
  -H "Content-Type: application/json" \
  -d '{"name": "weather", "command": "uv", "args": ["run", "weather.py"]}'
```

## Available MCP Servers

| Server | Command | Args |
|--------|---------|------|
| Weather | `uv` | `run,weather.py` |
| Calendar | `uv` | `run,calendar_server.py` |
| Location | `uv` | `run,location_server.py` |
| Transit | `uv` | `run,here_transit.py` |

## Alternative: Run with ADK CLI

```bash
source .venv/bin/activate
source anthropic_agent/.env
adk run anthropic_agent
```

## License

MIT
