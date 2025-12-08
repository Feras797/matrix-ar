from typing import Any, Optional
import httpx
import os
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

load_dotenv()

# Initialize FastMCP server
mcp = FastMCP("here-transit")

# Constants
HERE_TRANSIT_API_BASE = "https://transit.router.hereapi.com/v8"
GEOCODE_API_BASE = "https://geocode.search.hereapi.com/v1"
API_KEY = os.environ.get("HERE_API_KEY")

async def make_here_request(url: str, params: dict[str, Any] = None) -> dict[str, Any] | None:
    """Make a request to the HERE API with proper error handling."""
    if not API_KEY:
        raise ValueError("HERE_API_KEY environment variable is not set")
    
    if params is None:
        params = {}
    
    params["apiKey"] = API_KEY
    
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, params=params, timeout=30.0)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            print(f"HTTP error occurred: {e}")
            return None
        except Exception as e:
            print(f"An error occurred: {e}")
            return None

async def geocode_location(query: str) -> str | None:
    """Geocode a query to get a lat,lon string."""
    url = f"{GEOCODE_API_BASE}/geocode"
    params = {
        "q": query,
        "limit": 1
    }
    data = await make_here_request(url, params)
    
    if data and "items" in data and len(data["items"]) > 0:
        position = data["items"][0]["position"]
        return f"{position['lat']},{position['lng']}"
    return None

@mcp.tool()
async def search_stations(query: str, city: Optional[str] = None, center: Optional[str] = None, max_results: int = 5) -> str:
    """Search for public transit stations by name and location.
    
    Args:
        query: Name of the station to search for (e.g., "Alexanderplatz").
        city: Optional city name to narrow down the search (e.g., "Berlin").
        center: Optional location context as "lat,lon". If not provided, will try to geocode city or query.
        max_results: Maximum number of results to return.
    """
    # Determine the center for the search
    search_center = center
    
    if not search_center:
        if city:
            # If city is provided, geocode the city
            search_center = await geocode_location(city)
        else:
            # If no city, try to geocode the query itself to find a location
            search_center = await geocode_location(query)
            
    # If we still don't have a center, default to Berlin but warn
    if not search_center:
        search_center = "52.5200,13.4050"
        print(f"Warning: Could not determine location for '{query}'. Defaulting to Berlin.")
    
    # Append radius if not present (simple check)
    if "," in search_center and search_center.count(",") == 1:
        search_center += ",10000" # Default to 10km radius

    url = f"{HERE_TRANSIT_API_BASE}/stations"
    params = {
        "in": search_center,
        "name": query,
        "max": max_results
    }
    
    data = await make_here_request(url, params)
    
    if not data or "stations" not in data:
        return "No stations found or error occurred."
        
    if not data["stations"]:
        return f"No stations found for '{query}' near {search_center}."

    results = []
    for station in data["stations"]:
        place = station.get("place", {})
        location = place.get("location", {})
        results.append(f"""
Name: {place.get('name')}
ID: {place.get('id')}
Location: {location.get('lat')}, {location.get('lng')}
""")
    
    return "\n---\n".join(results)

@mcp.tool()
async def get_departures(station_id: str, max_results: int = 10) -> str:
    """Get next departures for a specific station.
    
    Args:
        station_id: The ID of the station (use search_stations to find this).
        max_results: Maximum number of departures to return.
    """
    url = f"{HERE_TRANSIT_API_BASE}/departures"
    params = {
        "ids": station_id,
        "max": max_results
    }
    
    data = await make_here_request(url, params)
    
    if not data or "boards" not in data:
        return "No departures found or error occurred."
        
    results = []
    for board in data["boards"]:
        for departure in board.get("departures", []):
            transport = departure.get("transport", {})
            time = departure.get("time", "")
            delay = departure.get("delay", 0)
            
            results.append(f"""
Line: {transport.get('name')} ({transport.get('headsign')})
Time: {time}
Delay: {delay} minutes
Direction: {transport.get('headsign')}
""")
            
    return "\n---\n".join(results)

def main():
    mcp.run(transport='stdio')

if __name__ == "__main__":
    main()
