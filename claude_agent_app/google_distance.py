"""Google Distance Matrix API MCP Server."""
import os
import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("google-distance")

GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY")
DISTANCE_MATRIX_URL = "https://maps.googleapis.com/maps/api/distancematrix/json"


@mcp.tool()
async def get_distance(
    origin: str,
    destination: str,
    mode: str = "driving"
) -> str:
    """Get distance and travel time between two locations.

    Args:
        origin: Starting location (address or "lat,lng")
        destination: Destination location (address or "lat,lng")
        mode: Travel mode - "driving", "walking", "bicycling", "transit"
    """
    if not GOOGLE_MAPS_API_KEY:
        return "Error: GOOGLE_MAPS_API_KEY not set"

    params = {
        "origins": origin,
        "destinations": destination,
        "mode": mode,
        "key": GOOGLE_MAPS_API_KEY
    }

    if mode == "transit":
        params["departure_time"] = "now"

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(DISTANCE_MATRIX_URL, params=params, timeout=15.0)
            response.raise_for_status()
            data = response.json()

            if data.get("status") != "OK":
                return f"Error: {data.get('status')} - {data.get('error_message', '')}"

            rows = data.get("rows", [])
            if not rows or not rows[0].get("elements"):
                return "No route found"

            element = rows[0]["elements"][0]
            if element.get("status") != "OK":
                return f"No route found: {element.get('status')}"

            distance = element.get("distance", {}).get("text", "Unknown")
            duration = element.get("duration", {}).get("text", "Unknown")

            origin_addr = data.get("origin_addresses", [origin])[0]
            dest_addr = data.get("destination_addresses", [destination])[0]

            result_parts = [
                f"From: {origin_addr}",
                f"To: {dest_addr}",
                f"Distance: {distance}",
                f"Duration ({mode}): {duration}"
            ]

            # Add traffic duration if available (driving only)
            if element.get("duration_in_traffic"):
                traffic_duration = element["duration_in_traffic"]["text"]
                result_parts.append(f"With traffic: {traffic_duration}")

            return "\n".join(result_parts)

        except Exception as e:
            return f"Error calculating distance: {str(e)}"


@mcp.tool()
async def compare_travel_modes(origin: str, destination: str) -> str:
    """Compare travel times for different modes of transport.

    Args:
        origin: Starting location (address or "lat,lng")
        destination: Destination location (address or "lat,lng")
    """
    if not GOOGLE_MAPS_API_KEY:
        return "Error: GOOGLE_MAPS_API_KEY not set"

    modes = ["driving", "transit", "walking", "bicycling"]
    results = []

    async with httpx.AsyncClient() as client:
        for mode in modes:
            params = {
                "origins": origin,
                "destinations": destination,
                "mode": mode,
                "key": GOOGLE_MAPS_API_KEY
            }

            if mode == "transit":
                params["departure_time"] = "now"

            try:
                response = await client.get(DISTANCE_MATRIX_URL, params=params, timeout=15.0)
                data = response.json()

                if data.get("status") == "OK":
                    element = data["rows"][0]["elements"][0]
                    if element.get("status") == "OK":
                        duration = element["duration"]["text"]
                        distance = element["distance"]["text"]
                        results.append(f"  {mode.capitalize()}: {duration} ({distance})")
                    else:
                        results.append(f"  {mode.capitalize()}: Not available")
            except:
                results.append(f"  {mode.capitalize()}: Error")

    origin_addr = data.get("origin_addresses", [origin])[0] if data else origin
    dest_addr = data.get("destination_addresses", [destination])[0] if data else destination

    return f"Travel options from {origin_addr} to {dest_addr}:\n" + "\n".join(results)


def main():
    mcp.run(transport='stdio')


if __name__ == "__main__":
    main()
