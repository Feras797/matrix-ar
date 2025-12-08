"""Google Directions API MCP Server for transit/directions."""
import os
from typing import Optional
import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("google-transit")

GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY")
DIRECTIONS_BASE_URL = "https://maps.googleapis.com/maps/api/directions/json"


@mcp.tool()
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
    if not GOOGLE_MAPS_API_KEY:
        return "Error: GOOGLE_MAPS_API_KEY not set"

    params = {
        "origin": origin,
        "destination": destination,
        "mode": mode,
        "key": GOOGLE_MAPS_API_KEY,
    }

    if departure_time == "now":
        params["departure_time"] = "now"
    else:
        params["departure_time"] = departure_time

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(DIRECTIONS_BASE_URL, params=params, timeout=15.0)
            response.raise_for_status()
            data = response.json()

            if data.get("status") != "OK":
                return f"Error: {data.get('status')} - {data.get('error_message', 'No routes found')}"

            routes = data.get("routes", [])
            if not routes:
                return "No routes found"

            route = routes[0]
            leg = route["legs"][0]

            result_parts = [
                f"From: {leg['start_address']}",
                f"To: {leg['end_address']}",
                f"Distance: {leg['distance']['text']}",
                f"Duration: {leg['duration']['text']}",
                "",
                "Steps:"
            ]

            for i, step in enumerate(leg["steps"][:10], 1):  # Limit to 10 steps
                instruction = step.get("html_instructions", "").replace("<b>", "").replace("</b>", "").replace("<div>", " ").replace("</div>", "")
                # Remove HTML tags
                import re
                instruction = re.sub('<[^<]+?>', '', instruction)
                duration = step.get("duration", {}).get("text", "")

                if step.get("transit_details"):
                    transit = step["transit_details"]
                    line = transit.get("line", {})
                    result_parts.append(
                        f"{i}. {line.get('short_name', '')} {line.get('name', '')} - "
                        f"{transit.get('departure_stop', {}).get('name', '')} → "
                        f"{transit.get('arrival_stop', {}).get('name', '')} ({duration})"
                    )
                else:
                    result_parts.append(f"{i}. {instruction} ({duration})")

            return "\n".join(result_parts)

        except Exception as e:
            return f"Error fetching directions: {str(e)}"


@mcp.tool()
async def search_nearby_transit(
    location: str,
    query: str = "train station"
) -> str:
    """Search for nearby transit stations or stops.

    Args:
        location: Location to search near (address or "lat,lng")
        query: What to search for (e.g., "train station", "bus stop", "subway")
    """
    if not GOOGLE_MAPS_API_KEY:
        return "Error: GOOGLE_MAPS_API_KEY not set"

    # First geocode the location if it's not coordinates
    if "," not in location or not location.replace(",", "").replace(".", "").replace("-", "").replace(" ", "").isdigit():
        geocode_url = "https://maps.googleapis.com/maps/api/geocode/json"
        async with httpx.AsyncClient() as client:
            response = await client.get(geocode_url, params={"address": location, "key": GOOGLE_MAPS_API_KEY})
            data = response.json()
            if data.get("results"):
                loc = data["results"][0]["geometry"]["location"]
                location = f"{loc['lat']},{loc['lng']}"
            else:
                return f"Could not find location: {location}"

    # Now search nearby
    places_url = "https://maps.googleapis.com/maps/api/place/nearbysearch/json"
    params = {
        "location": location,
        "radius": 1000,
        "keyword": query,
        "key": GOOGLE_MAPS_API_KEY
    }

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(places_url, params=params, timeout=15.0)
            response.raise_for_status()
            data = response.json()

            if data.get("status") != "OK":
                return f"Error: {data.get('status')}"

            results = data.get("results", [])[:5]
            if not results:
                return f"No {query} found nearby"

            result_parts = [f"Nearby {query}:"]
            for place in results:
                name = place.get("name", "Unknown")
                vicinity = place.get("vicinity", "")
                result_parts.append(f"- {name}: {vicinity}")

            return "\n".join(result_parts)

        except Exception as e:
            return f"Error searching: {str(e)}"


def main():
    mcp.run(transport='stdio')


if __name__ == "__main__":
    main()
