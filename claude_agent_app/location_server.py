import os
import json
from typing import Any, Optional
import httpx
from mcp.server.fastmcp import FastMCP

# Initialize FastMCP server
mcp = FastMCP("location")

GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY")

async def get_ip_location() -> str:
    """Fallback to IP-based location using ip-api.com."""
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get("http://ip-api.com/json/", timeout=10.0)
            response.raise_for_status()
            data = response.json()

            if data.get("status") == "fail":
                return json.dumps({"error": f"Unable to determine location: {data.get('message', 'Unknown error')}"})

            city = data.get("city", "Unknown")
            region = data.get("regionName", "Unknown")
            country = data.get("country", "Unknown")
            lat = data.get("lat", 0.0)
            lon = data.get("lon", 0.0)

            return json.dumps({
                "latitude": lat,
                "longitude": lon,
                "coordinates": f"{lat},{lon}",
                "city": city,
                "region": region,
                "country": country,
                "source": "ip-api"
            })

        except Exception as e:
            return json.dumps({"error": f"Error fetching location: {str(e)}"})

@mcp.tool()
async def get_location() -> str:
    """Get the current location as JSON with coordinates.

    Returns JSON with: latitude, longitude, coordinates (as "lat,lon" string for Google APIs),
    city, region, country, accuracy, and source.

    Uses Google Geolocation API if available, otherwise falls back to IP-based location.
    """
    if not GOOGLE_MAPS_API_KEY:
        return await get_ip_location()

    url = f"https://www.googleapis.com/geolocation/v1/geolocate?key={GOOGLE_MAPS_API_KEY}"

    async with httpx.AsyncClient() as client:
        try:
            # Empty body for IP-based geolocation from Google
            response = await client.post(url, json={}, timeout=10.0)
            response.raise_for_status()
            data = response.json()

            location = data.get("location", {})
            lat = location.get("lat")
            lng = location.get("lng")
            accuracy = data.get("accuracy")

            return json.dumps({
                "latitude": lat,
                "longitude": lng,
                "coordinates": f"{lat},{lng}",
                "accuracy": accuracy,
                "source": "google"
            })

        except Exception as e:
            # Fallback to IP location
            return await get_ip_location()

@mcp.tool()
async def get_precise_location(wifi_access_points: list[dict] = None, cell_towers: list[dict] = None) -> str:
    """Get precise location using Wi-Fi or Cell Tower data.
    
    Args:
        wifi_access_points: List of Wi-Fi access point objects (macAddress, signalStrength, etc.)
        cell_towers: List of cell tower objects (cellId, locationAreaCode, etc.)
    """
    if not GOOGLE_MAPS_API_KEY:
        return "Error: GOOGLE_MAPS_API_KEY not set. Cannot use precise location."

    url = f"https://www.googleapis.com/geolocation/v1/geolocate?key={GOOGLE_MAPS_API_KEY}"
    
    body = {}
    if wifi_access_points:
        body["wifiAccessPoints"] = wifi_access_points
    if cell_towers:
        body["cellTowers"] = cell_towers
        
    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(url, json=body, timeout=10.0)
            response.raise_for_status()
            data = response.json()
            
            location = data.get("location", {})
            lat = location.get("lat")
            lng = location.get("lng")
            accuracy = data.get("accuracy")
            
            return f"Precise Location: Lat: {lat}, Lon: {lng} (Accuracy: {accuracy}m)"
            
        except Exception as e:
            return f"Error fetching precise location: {str(e)}"

def main():
    # Initialize and run the server
    mcp.run(transport='stdio')

if __name__ == "__main__":
    main()
