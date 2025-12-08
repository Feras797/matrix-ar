import asyncio
import os
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

# Environment variables to pass to MCP servers
def get_mcp_env():
    """Get environment variables needed by MCP servers."""
    env = os.environ.copy()
    for key in ["GOOGLE_MAPS_API_KEY", "ANTHROPIC_API_KEY", "ELEVEN_LABS_API", "GOOGLE_API_KEY"]:
        if key in os.environ:
            env[key] = os.environ[key]
    return env

# Path to the claude_agent_app directory (for uv --directory)
CLAUDE_AGENT_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Path to the calendar server script
CALENDAR_SERVER_SCRIPT = os.path.join(CLAUDE_AGENT_APP_DIR, "calendar_server.py")
# Path to the location server script
LOCATION_SERVER_SCRIPT = os.path.join(CLAUDE_AGENT_APP_DIR, "location_server.py")


class CalendarMcpClient:
    async def run_tool(self, tool_name: str, arguments: dict) -> str:
        """Connect to server, run tool, and close connection."""
        server_params = StdioServerParameters(
            command="uv",
            args=["run", "--directory", CLAUDE_AGENT_APP_DIR, CALENDAR_SERVER_SCRIPT],
            env=get_mcp_env()
        )

        async with AsyncExitStack() as stack:
            stdio_transport = await stack.enter_async_context(stdio_client(server_params))
            stdio, write = stdio_transport
            session = await stack.enter_async_context(ClientSession(stdio, write))
            await session.initialize()

            result = await session.call_tool(tool_name, arguments=arguments)
            return result.content[0].text

# Global calendar client instance
_calendar_client = CalendarMcpClient()

async def get_upcoming_events(max_results: int = 10) -> str:
    """List upcoming events from the user's primary calendar.

    Args:
        max_results: The maximum number of events to return (default: 10).
    """
    return await _calendar_client.run_tool("get_upcoming_events", {"max_results": max_results})

async def create_event(
    summary: str,
    start_time: str,
    end_time: str,
    description: str = "",
    location: str = "",
) -> str:
    """Create a new event in the user's primary calendar.

    Args:
        summary: The title of the event.
        start_time: The start time of the event in ISO 8601 format.
        end_time: The end time of the event in ISO 8601 format.
        description: A description of the event (optional).
        location: The location of the event (optional).
    """
    return await _calendar_client.run_tool("create_event", {
        "summary": summary,
        "start_time": start_time,
        "end_time": end_time,
        "description": description,
        "location": location
    })


class LocationMcpClient:
    async def run_tool(self, tool_name: str, arguments: dict) -> str:
        """Connect to server, run tool, and close connection."""
        server_params = StdioServerParameters(
            command="uv",
            args=["run", "--directory", CLAUDE_AGENT_APP_DIR, LOCATION_SERVER_SCRIPT],
            env=get_mcp_env()
        )

        async with AsyncExitStack() as stack:
            stdio_transport = await stack.enter_async_context(stdio_client(server_params))
            stdio, write = stdio_transport
            session = await stack.enter_async_context(ClientSession(stdio, write))
            await session.initialize()

            result = await session.call_tool(tool_name, arguments=arguments)
            return result.content[0].text

# Global location client instance
_location_client = LocationMcpClient()

async def get_current_location() -> str:
    """Get the current location of the user.

    Returns:
        A JSON string containing location details (city, region, country, coordinates).
    """
    return await _location_client.run_tool("get_location", {})


# =============================================================================
# Pollen API
# =============================================================================
POLLEN_SERVER_SCRIPT = os.path.join(CLAUDE_AGENT_APP_DIR, "google_pollen.py")


class PollenMcpClient:
    async def run_tool(self, tool_name: str, arguments: dict) -> str:
        """Connect to server, run tool, and close connection."""
        server_params = StdioServerParameters(
            command="uv",
            args=["run", "--directory", CLAUDE_AGENT_APP_DIR, POLLEN_SERVER_SCRIPT],
            env=get_mcp_env()
        )

        async with AsyncExitStack() as stack:
            stdio_transport = await stack.enter_async_context(stdio_client(server_params))
            stdio, write = stdio_transport
            session = await stack.enter_async_context(ClientSession(stdio, write))
            await session.initialize()

            result = await session.call_tool(tool_name, arguments=arguments)
            return result.content[0].text


_pollen_client = PollenMcpClient()


async def get_pollen_forecast(location: str, days: int = 1) -> str:
    """Get pollen forecast for a location.

    Args:
        location: Location to check (address, city name, or "lat,lng")
        days: Number of days to forecast (1-5)
    """
    return await _pollen_client.run_tool("get_pollen_forecast", {"location": location, "days": days})


# =============================================================================
# Air Quality API
# =============================================================================
AIR_QUALITY_SERVER_SCRIPT = os.path.join(CLAUDE_AGENT_APP_DIR, "google_airquality.py")


class AirQualityMcpClient:
    async def run_tool(self, tool_name: str, arguments: dict) -> str:
        """Connect to server, run tool, and close connection."""
        server_params = StdioServerParameters(
            command="uv",
            args=["run", "--directory", CLAUDE_AGENT_APP_DIR, AIR_QUALITY_SERVER_SCRIPT],
            env=get_mcp_env()
        )

        async with AsyncExitStack() as stack:
            stdio_transport = await stack.enter_async_context(stdio_client(server_params))
            stdio, write = stdio_transport
            session = await stack.enter_async_context(ClientSession(stdio, write))
            await session.initialize()

            result = await session.call_tool(tool_name, arguments=arguments)
            return result.content[0].text


_air_quality_client = AirQualityMcpClient()


async def get_air_quality(location: str) -> str:
    """Get current air quality for a location.

    Args:
        location: Location to check (address, city name, or "lat,lng")
    """
    return await _air_quality_client.run_tool("get_air_quality", {"location": location})


# =============================================================================
# Places API
# =============================================================================
PLACES_SERVER_SCRIPT = os.path.join(CLAUDE_AGENT_APP_DIR, "google_places.py")


class PlacesMcpClient:
    async def run_tool(self, tool_name: str, arguments: dict) -> str:
        """Connect to server, run tool, and close connection."""
        server_params = StdioServerParameters(
            command="uv",
            args=["run", "--directory", CLAUDE_AGENT_APP_DIR, PLACES_SERVER_SCRIPT],
            env=get_mcp_env()
        )

        async with AsyncExitStack() as stack:
            stdio_transport = await stack.enter_async_context(stdio_client(server_params))
            stdio, write = stdio_transport
            session = await stack.enter_async_context(ClientSession(stdio, write))
            await session.initialize()

            result = await session.call_tool(tool_name, arguments=arguments)
            return result.content[0].text


_places_client = PlacesMcpClient()


async def find_nearby_places(location: str, place_type: str, radius: int = 5000) -> str:
    """Find nearby places of a specific type.

    Args:
        location: Location to search near (address or "lat,lng")
        place_type: Type of place - restaurant, cafe, pharmacy, hospital, atm, gas_station, supermarket, etc.
        radius: Search radius in meters (default 5000, max 50000)
    """
    return await _places_client.run_tool("find_nearby_places", {
        "location": location,
        "place_type": place_type,
        "radius": radius
    })


async def search_places(query: str, location: str = None) -> str:
    """Search for places by text query.

    Args:
        query: What to search for (e.g., "Italian restaurant", "coffee shop with wifi")
        location: Optional location to bias search (address or "lat,lng")
    """
    args = {"query": query}
    if location:
        args["location"] = location
    return await _places_client.run_tool("search_places", args)


async def get_place_details(place_name: str, location: str = None) -> str:
    """Get detailed information about a specific place.

    Args:
        place_name: Name of the place to look up
        location: Optional location context (address or "lat,lng")
    """
    args = {"place_name": place_name}
    if location:
        args["location"] = location
    return await _places_client.run_tool("get_place_details", args)


# =============================================================================
# Transit/Directions API
# =============================================================================
TRANSIT_SERVER_SCRIPT = os.path.join(CLAUDE_AGENT_APP_DIR, "google_transit.py")


class TransitMcpClient:
    async def run_tool(self, tool_name: str, arguments: dict) -> str:
        """Connect to server, run tool, and close connection."""
        server_params = StdioServerParameters(
            command="uv",
            args=["run", "--directory", CLAUDE_AGENT_APP_DIR, TRANSIT_SERVER_SCRIPT],
            env=get_mcp_env()
        )

        async with AsyncExitStack() as stack:
            stdio_transport = await stack.enter_async_context(stdio_client(server_params))
            stdio, write = stdio_transport
            session = await stack.enter_async_context(ClientSession(stdio, write))
            await session.initialize()

            result = await session.call_tool(tool_name, arguments=arguments)
            return result.content[0].text


_transit_client = TransitMcpClient()


async def get_transit_directions(
    origin: str,
    destination: str,
    mode: str = "transit",
    departure_time: str = "now"
) -> str:
    """Get directions between two locations.

    Args:
        origin: Starting location (address or "lat,lng")
        destination: Destination location (address or "lat,lng")
        mode: Travel mode - "transit", "driving", "walking", "bicycling"
        departure_time: Departure time - "now" or Unix timestamp
    """
    return await _transit_client.run_tool("get_transit_directions", {
        "origin": origin,
        "destination": destination,
        "mode": mode,
        "departure_time": departure_time
    })


async def search_nearby_transit(location: str, query: str = "train station") -> str:
    """Search for nearby transit stations or stops.

    Args:
        location: Location to search near (address or "lat,lng")
        query: What to search for (e.g., "train station", "bus stop", "subway")
    """
    return await _transit_client.run_tool("search_nearby_transit", {
        "location": location,
        "query": query
    })


# =============================================================================
# Distance Matrix API
# =============================================================================
DISTANCE_SERVER_SCRIPT = os.path.join(CLAUDE_AGENT_APP_DIR, "google_distance.py")


class DistanceMcpClient:
    async def run_tool(self, tool_name: str, arguments: dict) -> str:
        """Connect to server, run tool, and close connection."""
        server_params = StdioServerParameters(
            command="uv",
            args=["run", "--directory", CLAUDE_AGENT_APP_DIR, DISTANCE_SERVER_SCRIPT],
            env=get_mcp_env()
        )

        async with AsyncExitStack() as stack:
            stdio_transport = await stack.enter_async_context(stdio_client(server_params))
            stdio, write = stdio_transport
            session = await stack.enter_async_context(ClientSession(stdio, write))
            await session.initialize()

            result = await session.call_tool(tool_name, arguments=arguments)
            return result.content[0].text


_distance_client = DistanceMcpClient()


async def get_distance(origin: str, destination: str, mode: str = "driving") -> str:
    """Get distance and travel time between two locations.

    Args:
        origin: Starting location (address or "lat,lng")
        destination: Destination location (address or "lat,lng")
        mode: Travel mode - "driving", "walking", "bicycling", "transit"
    """
    return await _distance_client.run_tool("get_distance", {
        "origin": origin,
        "destination": destination,
        "mode": mode
    })


async def compare_travel_modes(origin: str, destination: str) -> str:
    """Compare travel times for different modes of transport.

    Args:
        origin: Starting location (address or "lat,lng")
        destination: Destination location (address or "lat,lng")
    """
    return await _distance_client.run_tool("compare_travel_modes", {
        "origin": origin,
        "destination": destination
    })
