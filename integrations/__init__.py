"""
Jarvis AR Integrations - MCP servers for external services.

These are standalone MCP (Model Context Protocol) servers that can be run
independently or connected to the Jarvis AR agent.

Available integrations:
- weather.py - US weather alerts and forecasts (NWS API)
- calendar_server.py - Google Calendar integration
- location_server.py - IP/GPS-based location services
- here_transit.py - Public transport departures (HERE API)

Usage:
    # Run a server directly
    uv run integrations/weather.py

    # Or use with MCP client
    from mcp.client import ClientSession
"""
