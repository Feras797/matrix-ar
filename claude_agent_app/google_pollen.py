"""Google Pollen API MCP Server."""
import os
import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("google-pollen")

GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY")
POLLEN_URL = "https://pollen.googleapis.com/v1/forecast:lookup"
GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"


async def geocode_location(location: str) -> tuple[float, float] | None:
    """Convert address to lat,lng coordinates."""
    if "," in location:
        parts = location.split(",")
        try:
            return float(parts[0].strip()), float(parts[1].strip())
        except ValueError:
            pass

    async with httpx.AsyncClient() as client:
        response = await client.get(GEOCODE_URL, params={"address": location, "key": GOOGLE_MAPS_API_KEY})
        data = response.json()
        if data.get("results"):
            loc = data["results"][0]["geometry"]["location"]
            return loc["lat"], loc["lng"]
    return None


@mcp.tool()
async def get_pollen_forecast(location: str, days: int = 1) -> str:
    """Get pollen forecast for a location.

    Args:
        location: Location to check (address, city name, or "lat,lng")
        days: Number of days to forecast (1-5)
    """
    if not GOOGLE_MAPS_API_KEY:
        return "Error: GOOGLE_MAPS_API_KEY not set"

    coords = await geocode_location(location)
    if not coords:
        return f"Could not find location: {location}"

    lat, lng = coords

    params = {
        "location.latitude": lat,
        "location.longitude": lng,
        "days": min(max(days, 1), 5),
        "key": GOOGLE_MAPS_API_KEY,
        "languageCode": "en"
    }

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(POLLEN_URL, params=params, timeout=15.0)
            response.raise_for_status()
            data = response.json()

            result_parts = [f"Pollen Forecast for {location}:"]

            daily_info = data.get("dailyInfo", [])
            if not daily_info:
                return f"No pollen data available for {location}"

            for day in daily_info[:days]:
                date = day.get("date", {})
                date_str = f"{date.get('month', '?')}/{date.get('day', '?')}"
                result_parts.append(f"\n{date_str}:")

                pollen_types = day.get("pollenTypeInfo", [])
                for pollen in pollen_types:
                    display_name = pollen.get("displayName", "Unknown")
                    index_info = pollen.get("indexInfo", {})

                    if index_info:
                        value = index_info.get("value", "N/A")
                        category = index_info.get("category", "Unknown")
                        result_parts.append(f"  {display_name}: {category} ({value}/5)")

                # Plant info
                plant_info = day.get("plantInfo", [])
                high_plants = [p for p in plant_info if p.get("indexInfo", {}).get("value", 0) >= 3]
                if high_plants:
                    result_parts.append("  High pollen from:")
                    for plant in high_plants[:3]:
                        name = plant.get("displayName", "Unknown")
                        result_parts.append(f"    - {name}")

            return "\n".join(result_parts)

        except httpx.HTTPStatusError as e:
            return f"API Error: {e.response.status_code} - {e.response.text}"
        except Exception as e:
            return f"Error fetching pollen data: {str(e)}"


def main():
    mcp.run(transport='stdio')


if __name__ == "__main__":
    main()
