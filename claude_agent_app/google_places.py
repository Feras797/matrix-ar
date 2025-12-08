"""Google Places API MCP Server for finding nearby places."""
import os
from typing import Optional
import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("google-places")

GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY")
PLACES_NEARBY_URL = "https://maps.googleapis.com/maps/api/place/nearbysearch/json"
PLACES_TEXT_URL = "https://maps.googleapis.com/maps/api/place/textsearch/json"
PLACES_DETAILS_URL = "https://maps.googleapis.com/maps/api/place/details/json"
GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"


async def geocode_location(location: str) -> Optional[str]:
    """Convert address to lat,lng coordinates."""
    if "," in location and location.replace(",", "").replace(".", "").replace("-", "").replace(" ", "").isdigit():
        return location  # Already coordinates

    async with httpx.AsyncClient() as client:
        response = await client.get(GEOCODE_URL, params={"address": location, "key": GOOGLE_MAPS_API_KEY})
        data = response.json()
        if data.get("results"):
            loc = data["results"][0]["geometry"]["location"]
            return f"{loc['lat']},{loc['lng']}"
    return None


@mcp.tool()
async def find_nearby_places(
    location: str,
    place_type: str,
    radius: int = 5000
) -> str:
    """Find nearby places of a specific type.

    Args:
        location: Location to search near (address or "lat,lng")
        place_type: Type of place - restaurant, cafe, pharmacy, hospital, atm, gas_station, supermarket, etc.
        radius: Search radius in meters (default 5000, max 50000)
    """
    if not GOOGLE_MAPS_API_KEY:
        return "Error: GOOGLE_MAPS_API_KEY not set"

    coords = await geocode_location(location)
    if not coords:
        return f"Could not find location: {location}"

    params = {
        "location": coords,
        "radius": min(radius, 50000),
        "type": place_type,
        "key": GOOGLE_MAPS_API_KEY
    }

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(PLACES_NEARBY_URL, params=params, timeout=15.0)
            response.raise_for_status()
            data = response.json()

            if data.get("status") not in ["OK", "ZERO_RESULTS"]:
                return f"Error: {data.get('status')} - {data.get('error_message', '')}"

            results = data.get("results", [])[:5]
            if not results:
                return f"No {place_type} found within {radius}m"

            result_parts = [f"Nearby {place_type}s:"]
            for place in results:
                name = place.get("name", "Unknown")
                vicinity = place.get("vicinity", "")
                rating = place.get("rating", "N/A")
                open_now = place.get("opening_hours", {}).get("open_now")
                status = "Open" if open_now else "Closed" if open_now is False else ""

                line = f"- {name}"
                if rating != "N/A":
                    line += f" ({rating}★)"
                if status:
                    line += f" [{status}]"
                if vicinity:
                    line += f": {vicinity}"
                result_parts.append(line)

            return "\n".join(result_parts)

        except Exception as e:
            return f"Error searching places: {str(e)}"


@mcp.tool()
async def search_places(query: str, location: Optional[str] = None) -> str:
    """Search for places by text query.

    Args:
        query: What to search for (e.g., "Italian restaurant", "coffee shop with wifi")
        location: Optional location to bias search (address or "lat,lng")
    """
    if not GOOGLE_MAPS_API_KEY:
        return "Error: GOOGLE_MAPS_API_KEY not set"

    params = {
        "query": query,
        "key": GOOGLE_MAPS_API_KEY
    }

    if location:
        coords = await geocode_location(location)
        if coords:
            params["location"] = coords
            params["radius"] = 5000

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(PLACES_TEXT_URL, params=params, timeout=15.0)
            response.raise_for_status()
            data = response.json()

            if data.get("status") not in ["OK", "ZERO_RESULTS"]:
                return f"Error: {data.get('status')}"

            results = data.get("results", [])[:5]
            if not results:
                return f"No results for '{query}'"

            result_parts = [f"Results for '{query}':"]
            for place in results:
                name = place.get("name", "Unknown")
                address = place.get("formatted_address", "")
                rating = place.get("rating", "N/A")

                line = f"- {name}"
                if rating != "N/A":
                    line += f" ({rating}★)"
                if address:
                    line += f": {address}"
                result_parts.append(line)

            return "\n".join(result_parts)

        except Exception as e:
            return f"Error searching: {str(e)}"


@mcp.tool()
async def get_place_details(place_name: str, location: Optional[str] = None) -> str:
    """Get detailed information about a specific place.

    Args:
        place_name: Name of the place to look up
        location: Optional location context (address or "lat,lng")
    """
    if not GOOGLE_MAPS_API_KEY:
        return "Error: GOOGLE_MAPS_API_KEY not set"

    # First search for the place
    params = {
        "query": place_name,
        "key": GOOGLE_MAPS_API_KEY
    }

    if location:
        coords = await geocode_location(location)
        if coords:
            params["location"] = coords
            params["radius"] = 5000

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(PLACES_TEXT_URL, params=params, timeout=15.0)
            data = response.json()

            if not data.get("results"):
                return f"Place not found: {place_name}"

            place_id = data["results"][0]["place_id"]

            # Get details
            details_params = {
                "place_id": place_id,
                "fields": "name,formatted_address,formatted_phone_number,opening_hours,rating,price_level,website,reviews",
                "key": GOOGLE_MAPS_API_KEY
            }

            response = await client.get(PLACES_DETAILS_URL, params=details_params, timeout=15.0)
            details = response.json().get("result", {})

            result_parts = [f"📍 {details.get('name', place_name)}"]

            if details.get("formatted_address"):
                result_parts.append(f"Address: {details['formatted_address']}")

            if details.get("formatted_phone_number"):
                result_parts.append(f"Phone: {details['formatted_phone_number']}")

            if details.get("rating"):
                price = "$" * details.get("price_level", 0) if details.get("price_level") else ""
                result_parts.append(f"Rating: {details['rating']}★ {price}")

            if details.get("opening_hours", {}).get("weekday_text"):
                result_parts.append("Hours:")
                for day in details["opening_hours"]["weekday_text"][:3]:  # First 3 days
                    result_parts.append(f"  {day}")

            if details.get("website"):
                result_parts.append(f"Web: {details['website']}")

            return "\n".join(result_parts)

        except Exception as e:
            return f"Error getting details: {str(e)}"


def main():
    mcp.run(transport='stdio')


if __name__ == "__main__":
    main()
