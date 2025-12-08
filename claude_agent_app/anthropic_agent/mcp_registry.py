"""
Dynamic MCP Server Registry

Allows connecting to MCP servers at runtime and dynamically registering their tools.
"""

import asyncio
import inspect
from contextlib import AsyncExitStack
from typing import Any, Callable, Optional
from dataclasses import dataclass, field

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@dataclass
class MCPServer:
    """Represents a connected MCP server."""
    name: str
    command: str
    args: list[str]
    tools: dict[str, dict] = field(default_factory=dict)
    env: Optional[dict] = None


class MCPRegistry:
    """Registry for dynamically connecting to MCP servers and managing tools."""

    def __init__(self):
        self.servers: dict[str, MCPServer] = {}
        self._tool_functions: dict[str, Callable] = {}

    async def connect_server(
        self,
        name: str,
        command: str,
        args: list[str],
        env: Optional[dict] = None
    ) -> list[dict]:
        """
        Connect to an MCP server and discover its tools.

        Args:
            name: Unique name for this server
            command: Command to run the server (e.g., "uv", "python", "npx")
            args: Arguments for the command (e.g., ["run", "server.py"])
            env: Optional environment variables

        Returns:
            List of tool definitions from the server
        """
        server_params = StdioServerParameters(
            command=command,
            args=args,
            env=env
        )

        # Connect and list tools
        async with AsyncExitStack() as stack:
            stdio_transport = await stack.enter_async_context(stdio_client(server_params))
            stdio, write = stdio_transport
            session = await stack.enter_async_context(ClientSession(stdio, write))
            await session.initialize()

            # Get available tools
            tools_response = await session.list_tools()
            tools = {}

            for tool in tools_response.tools:
                tools[tool.name] = {
                    "name": tool.name,
                    "description": tool.description,
                    "input_schema": tool.inputSchema
                }

                # Create a wrapper function for this tool
                self._create_tool_function(name, tool.name, tool.description, tool.inputSchema, command, args, env)

        # Store server info
        self.servers[name] = MCPServer(
            name=name,
            command=command,
            args=args,
            tools=tools,
            env=env
        )

        return list(tools.values())

    def _create_tool_function(
        self,
        server_name: str,
        tool_name: str,
        description: str,
        input_schema: dict,
        command: str,
        args: list[str],
        env: Optional[dict]
    ):
        """Create a callable function for an MCP tool."""

        # Build function signature from schema
        properties = input_schema.get("properties", {})
        required = input_schema.get("required", [])

        async def tool_func(**kwargs) -> str:
            """Dynamically created MCP tool function."""
            server_params = StdioServerParameters(
                command=command,
                args=args,
                env=env
            )

            async with AsyncExitStack() as stack:
                stdio_transport = await stack.enter_async_context(stdio_client(server_params))
                stdio, write = stdio_transport
                session = await stack.enter_async_context(ClientSession(stdio, write))
                await session.initialize()

                result = await session.call_tool(tool_name, arguments=kwargs)
                if result.content:
                    return result.content[0].text
                return ""

        # Set function metadata for ADK
        tool_func.__name__ = f"{server_name}_{tool_name}"
        tool_func.__doc__ = self._build_docstring(description, properties, required)

        # Store the function
        full_name = f"{server_name}_{tool_name}"
        self._tool_functions[full_name] = tool_func

    def _build_docstring(self, description: str, properties: dict, required: list) -> str:
        """Build a docstring from schema for ADK tool discovery."""
        lines = [description, "", "Args:"]

        for prop_name, prop_info in properties.items():
            prop_type = prop_info.get("type", "any")
            prop_desc = prop_info.get("description", "")
            req_marker = " (required)" if prop_name in required else ""
            lines.append(f"    {prop_name}: {prop_desc}{req_marker}")

        return "\n".join(lines)

    def disconnect_server(self, name: str) -> bool:
        """
        Disconnect from an MCP server and remove its tools.

        Args:
            name: Name of the server to disconnect

        Returns:
            True if server was found and removed
        """
        if name not in self.servers:
            return False

        server = self.servers[name]

        # Remove tool functions
        for tool_name in server.tools:
            full_name = f"{name}_{tool_name}"
            if full_name in self._tool_functions:
                del self._tool_functions[full_name]

        del self.servers[name]
        return True

    def get_all_tools(self) -> list[Callable]:
        """Get all registered tool functions."""
        return list(self._tool_functions.values())

    def get_server_tools(self, server_name: str) -> list[Callable]:
        """Get tool functions for a specific server."""
        if server_name not in self.servers:
            return []

        tools = []
        for tool_name in self.servers[server_name].tools:
            full_name = f"{server_name}_{tool_name}"
            if full_name in self._tool_functions:
                tools.append(self._tool_functions[full_name])
        return tools

    def list_servers(self) -> list[dict]:
        """List all connected servers and their tools."""
        return [
            {
                "name": server.name,
                "command": server.command,
                "args": server.args,
                "tools": list(server.tools.keys())
            }
            for server in self.servers.values()
        ]


# Global registry instance
registry = MCPRegistry()
