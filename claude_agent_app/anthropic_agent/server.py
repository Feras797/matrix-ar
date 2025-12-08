"""
FastAPI Frontend for Anthropic Claude Agent with Dynamic MCP Tool Loading

Run with: uvicorn anthropic_agent.server:app --reload --port 8000
"""

import asyncio
from typing import Optional
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from google.adk.agents import LlmAgent
from google.adk.models.lite_llm import LiteLlm
from google.genai import types

from .mcp_registry import registry


# Request/Response models
class MCPServerRequest(BaseModel):
    name: str
    command: str
    args: list[str]
    env: Optional[dict] = None


class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = "default"


class ChatResponse(BaseModel):
    response: str
    session_id: str


# Built-in tools
def get_current_time(city: str) -> dict:
    """Returns the current time in a specified city.

    Args:
        city: The name of the city to get the current time for.

    Returns:
        A dictionary containing the status, city name, and current time.
    """
    import datetime
    return {
        "status": "success",
        "city": city,
        "time": datetime.datetime.now().strftime("%I:%M %p")
    }


# Agent factory
def create_agent(tools: list = None) -> LlmAgent:
    """Create an agent with the specified tools."""
    all_tools = [get_current_time]

    if tools:
        all_tools.extend(tools)

    # Add MCP registry tools
    all_tools.extend(registry.get_all_tools())

    return LlmAgent(
        model=LiteLlm(model="anthropic/claude-sonnet-4-20250514"),
        name="anthropic_agent",
        description="A helpful assistant powered by Anthropic Claude with dynamic tool support.",
        instruction="""You are a helpful assistant powered by Anthropic Claude.
You have access to various tools that can help users with different tasks.
Use the appropriate tool based on the user's request.
Always be helpful, accurate, and concise.""",
        tools=all_tools,
    )


# Global state
current_agent: Optional[LlmAgent] = None
chat_history: dict[str, list] = {}  # session_id -> list of messages


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize agent on startup."""
    global current_agent
    current_agent = create_agent()
    yield


app = FastAPI(
    title="Anthropic Claude Agent API",
    description="API for interacting with Claude agent and managing MCP tools",
    version="1.0.0",
    lifespan=lifespan
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", response_class=HTMLResponse)
async def root():
    """Serve the frontend UI."""
    return """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Claude Agent with MCP Tools</title>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: #1a1a2e;
            color: #eee;
            min-height: 100vh;
            display: flex;
        }
        .sidebar {
            width: 300px;
            background: #16213e;
            padding: 20px;
            border-right: 1px solid #0f3460;
            overflow-y: auto;
        }
        .main {
            flex: 1;
            display: flex;
            flex-direction: column;
            max-width: calc(100% - 300px);
        }
        h1 { font-size: 1.2em; margin-bottom: 20px; color: #e94560; }
        h2 { font-size: 1em; margin: 20px 0 10px; color: #0f3460; background: #e94560; padding: 8px; border-radius: 4px; }
        .server-form input, .server-form button {
            width: 100%;
            padding: 10px;
            margin-bottom: 10px;
            border: none;
            border-radius: 4px;
        }
        .server-form input {
            background: #0f3460;
            color: #eee;
        }
        .server-form button {
            background: #e94560;
            color: white;
            cursor: pointer;
            font-weight: bold;
        }
        .server-form button:hover { background: #ff6b6b; }
        .server-list { list-style: none; }
        .server-item {
            background: #0f3460;
            padding: 10px;
            margin-bottom: 8px;
            border-radius: 4px;
        }
        .server-name { font-weight: bold; color: #e94560; }
        .server-tools { font-size: 0.85em; color: #aaa; margin-top: 5px; }
        .disconnect-btn {
            background: #ff4757;
            border: none;
            color: white;
            padding: 4px 8px;
            border-radius: 3px;
            cursor: pointer;
            font-size: 0.8em;
            margin-top: 8px;
        }
        .chat-container {
            flex: 1;
            display: flex;
            flex-direction: column;
            padding: 20px;
        }
        .messages {
            flex: 1;
            overflow-y: auto;
            padding: 20px;
            background: #0f3460;
            border-radius: 8px;
            margin-bottom: 20px;
        }
        .message {
            margin-bottom: 15px;
            padding: 12px;
            border-radius: 8px;
            max-width: 80%;
        }
        .user-message {
            background: #e94560;
            margin-left: auto;
        }
        .assistant-message {
            background: #16213e;
        }
        .input-area {
            display: flex;
            gap: 10px;
        }
        .input-area input {
            flex: 1;
            padding: 15px;
            border: none;
            border-radius: 8px;
            background: #0f3460;
            color: #eee;
            font-size: 1em;
        }
        .input-area button {
            padding: 15px 30px;
            background: #e94560;
            border: none;
            border-radius: 8px;
            color: white;
            font-weight: bold;
            cursor: pointer;
        }
        .input-area button:hover { background: #ff6b6b; }
        .input-area button:disabled { background: #666; cursor: not-allowed; }
        .loading { opacity: 0.7; }
        .presets { margin-bottom: 15px; }
        .preset-btn {
            background: #0f3460;
            border: 1px solid #e94560;
            color: #e94560;
            padding: 6px 10px;
            border-radius: 4px;
            cursor: pointer;
            font-size: 0.8em;
            margin-right: 5px;
            margin-bottom: 5px;
        }
        .preset-btn:hover { background: #e94560; color: white; }
    </style>
</head>
<body>
    <div class="sidebar">
        <h1>🤖 Claude Agent</h1>

        <h2>Connect MCP Server</h2>
        <div class="server-form">
            <input type="text" id="serverName" placeholder="Server name (e.g., weather)">
            <input type="text" id="serverCommand" placeholder="Command (e.g., uv)">
            <input type="text" id="serverArgs" placeholder="Args (comma-separated)">
            <button onclick="connectServer()">Connect Server</button>
        </div>

        <div class="presets">
            <button class="preset-btn" onclick="addPreset('weather', 'uv', 'run,weather.py')">+ Weather</button>
            <button class="preset-btn" onclick="addPreset('calendar', 'uv', 'run,calendar_server.py')">+ Calendar</button>
            <button class="preset-btn" onclick="addPreset('location', 'uv', 'run,location_server.py')">+ Location</button>
            <button class="preset-btn" onclick="addPreset('transit', 'uv', 'run,here_transit.py')">+ Transit</button>
        </div>

        <h2>Connected Servers</h2>
        <ul class="server-list" id="serverList"></ul>
    </div>

    <div class="main">
        <div class="chat-container">
            <div class="messages" id="messages"></div>
            <div class="input-area">
                <input type="text" id="userInput" placeholder="Type your message..." onkeypress="if(event.key==='Enter')sendMessage()">
                <button id="sendBtn" onclick="sendMessage()">Send</button>
            </div>
        </div>
    </div>

    <script>
        const API_URL = '';

        async function connectServer() {
            const name = document.getElementById('serverName').value;
            const command = document.getElementById('serverCommand').value;
            const argsStr = document.getElementById('serverArgs').value;
            const args = argsStr.split(',').map(a => a.trim()).filter(a => a);

            if (!name || !command || args.length === 0) {
                alert('Please fill in all fields');
                return;
            }

            try {
                const response = await fetch(`${API_URL}/mcp/connect`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ name, command, args })
                });

                if (!response.ok) throw new Error(await response.text());

                const data = await response.json();
                alert(`Connected! Tools: ${data.tools.map(t => t.name).join(', ')}`);

                // Clear form
                document.getElementById('serverName').value = '';
                document.getElementById('serverCommand').value = '';
                document.getElementById('serverArgs').value = '';

                loadServers();
            } catch (err) {
                alert('Error: ' + err.message);
            }
        }

        function addPreset(name, command, args) {
            document.getElementById('serverName').value = name;
            document.getElementById('serverCommand').value = command;
            document.getElementById('serverArgs').value = args;
        }

        async function disconnectServer(name) {
            try {
                await fetch(`${API_URL}/mcp/disconnect/${name}`, { method: 'DELETE' });
                loadServers();
            } catch (err) {
                alert('Error: ' + err.message);
            }
        }

        async function loadServers() {
            try {
                const response = await fetch(`${API_URL}/mcp/servers`);
                const servers = await response.json();

                const list = document.getElementById('serverList');
                list.innerHTML = servers.map(s => `
                    <li class="server-item">
                        <div class="server-name">${s.name}</div>
                        <div class="server-tools">Tools: ${s.tools.join(', ') || 'none'}</div>
                        <button class="disconnect-btn" onclick="disconnectServer('${s.name}')">Disconnect</button>
                    </li>
                `).join('');
            } catch (err) {
                console.error('Failed to load servers:', err);
            }
        }

        async function sendMessage() {
            const input = document.getElementById('userInput');
            const message = input.value.trim();
            if (!message) return;

            const messagesDiv = document.getElementById('messages');
            const sendBtn = document.getElementById('sendBtn');

            // Add user message
            messagesDiv.innerHTML += `<div class="message user-message">${escapeHtml(message)}</div>`;
            input.value = '';
            sendBtn.disabled = true;

            // Add loading indicator
            const loadingId = 'loading-' + Date.now();
            messagesDiv.innerHTML += `<div class="message assistant-message loading" id="${loadingId}">Thinking...</div>`;
            messagesDiv.scrollTop = messagesDiv.scrollHeight;

            try {
                const response = await fetch(`${API_URL}/chat`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ message })
                });

                if (!response.ok) throw new Error(await response.text());

                const data = await response.json();

                // Replace loading with response
                document.getElementById(loadingId).outerHTML =
                    `<div class="message assistant-message">${escapeHtml(data.response)}</div>`;
            } catch (err) {
                document.getElementById(loadingId).outerHTML =
                    `<div class="message assistant-message" style="color: #ff4757;">Error: ${escapeHtml(err.message)}</div>`;
            }

            sendBtn.disabled = false;
            messagesDiv.scrollTop = messagesDiv.scrollHeight;
        }

        function escapeHtml(text) {
            const div = document.createElement('div');
            div.textContent = text;
            return div.innerHTML;
        }

        // Load servers on page load
        loadServers();
    </script>
</body>
</html>
"""


@app.post("/mcp/connect")
async def connect_mcp_server(request: MCPServerRequest):
    """Connect to an MCP server and register its tools."""
    global current_agent

    try:
        tools = await registry.connect_server(
            name=request.name,
            command=request.command,
            args=request.args,
            env=request.env
        )

        # Rebuild agent with new tools
        current_agent = create_agent()

        return {
            "status": "connected",
            "server": request.name,
            "tools": tools
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/mcp/disconnect/{server_name}")
async def disconnect_mcp_server(server_name: str):
    """Disconnect from an MCP server."""
    global current_agent

    if not registry.disconnect_server(server_name):
        raise HTTPException(status_code=404, detail="Server not found")

    # Rebuild agent without the server's tools
    current_agent = create_agent()

    return {"status": "disconnected", "server": server_name}


@app.get("/mcp/servers")
async def list_mcp_servers():
    """List all connected MCP servers."""
    return registry.list_servers()


@app.get("/tools")
async def list_tools():
    """List all available tools."""
    tools = []

    # Built-in tools
    tools.append({
        "name": "get_current_time",
        "source": "built-in",
        "description": "Returns the current time in a specified city"
    })

    # MCP tools
    for server in registry.list_servers():
        for tool_name in server["tools"]:
            tools.append({
                "name": f"{server['name']}_{tool_name}",
                "source": f"mcp:{server['name']}",
                "description": registry.servers[server["name"]].tools[tool_name].get("description", "")
            })

    return tools


@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """Send a message to the agent."""
    global current_agent, chat_history

    if not current_agent:
        raise HTTPException(status_code=500, detail="Agent not initialized")

    try:
        # Get or create chat history for this session
        if request.session_id not in chat_history:
            chat_history[request.session_id] = []

        # Get the model from the agent
        model = current_agent.model

        # Build messages for the LLM
        messages = []

        # Add system instruction
        if current_agent.instruction:
            messages.append({
                "role": "system",
                "content": current_agent.instruction
            })

        # Add chat history
        for msg in chat_history[request.session_id]:
            messages.append(msg)

        # Add current user message
        messages.append({
            "role": "user",
            "content": request.message
        })

        # Get tools from agent
        tools_for_llm = []
        if current_agent.tools:
            for tool in current_agent.tools:
                # Build tool schema from function
                import inspect
                sig = inspect.signature(tool)
                params = {}
                required = []
                for name, param in sig.parameters.items():
                    param_type = "string"
                    if param.annotation != inspect.Parameter.empty:
                        if param.annotation == int:
                            param_type = "integer"
                        elif param.annotation == float:
                            param_type = "number"
                        elif param.annotation == bool:
                            param_type = "boolean"
                    params[name] = {"type": param_type}
                    if param.default == inspect.Parameter.empty:
                        required.append(name)

                tools_for_llm.append({
                    "type": "function",
                    "function": {
                        "name": tool.__name__,
                        "description": tool.__doc__ or "",
                        "parameters": {
                            "type": "object",
                            "properties": params,
                            "required": required
                        }
                    }
                })

        # Call LiteLLM directly
        import litellm

        response = await litellm.acompletion(
            model="anthropic/claude-sonnet-4-20250514",
            messages=messages,
            tools=tools_for_llm if tools_for_llm else None,
            max_tokens=4096
        )

        assistant_message = response.choices[0].message

        # Handle tool calls if present
        if hasattr(assistant_message, 'tool_calls') and assistant_message.tool_calls:
            # Execute tool calls
            tool_results = []
            for tool_call in assistant_message.tool_calls:
                func_name = tool_call.function.name
                import json
                func_args = json.loads(tool_call.function.arguments)

                # Find and execute the tool
                result = None
                for tool in current_agent.tools:
                    if tool.__name__ == func_name:
                        if asyncio.iscoroutinefunction(tool):
                            result = await tool(**func_args)
                        else:
                            result = tool(**func_args)
                        break

                tool_results.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": json.dumps(result) if result else "Tool not found"
                })

            # Add assistant message with tool calls to messages
            messages.append({
                "role": "assistant",
                "content": assistant_message.content,
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments
                        }
                    }
                    for tc in assistant_message.tool_calls
                ]
            })

            # Add tool results
            messages.extend(tool_results)

            # Get final response
            response = await litellm.acompletion(
                model="anthropic/claude-sonnet-4-20250514",
                messages=messages,
                tools=tools_for_llm if tools_for_llm else None,
                max_tokens=4096
            )
            assistant_message = response.choices[0].message

        response_text = assistant_message.content or ""

        # Save to chat history
        chat_history[request.session_id].append({
            "role": "user",
            "content": request.message
        })
        chat_history[request.session_id].append({
            "role": "assistant",
            "content": response_text
        })

        return ChatResponse(
            response=response_text,
            session_id=request.session_id
        )

    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/reset")
async def reset_session(session_id: str = "default"):
    """Reset a chat session."""
    global chat_history
    chat_history[session_id] = []
    return {"status": "reset", "session_id": session_id}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
