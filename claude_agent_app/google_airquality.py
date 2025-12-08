"""Google Air Quality API MCP Server."""
import os
import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("google-airquality")

GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY")
AIR_QUALITY_URL = "https://airquality.googleapis.com/v1/currentConditions:lookup"
GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"


async def geocode_location(location: str) -> tuple[float, float] | None:
    """Convert address to lat,lng coordinates."""
    # Check if already coordinates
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
async def get_air_quality(location: str) -> str:
    """Get current air quality for a location.

    Args:
        location: Location to check (address, city name, or "lat,lng")
    """
    if not GOOGLE_MAPS_API_KEY:
        return "Error: GOOGLE_MAPS_API_KEY not set"

    coords = await geocode_location(location)
    if not coords:
        return f"Could not find location: {location}"

    lat, lng = coords

    headers = {
        "Content-Type": "application/json",
    }

    body = {
        "location": {
            "latitude": lat,
            "longitude": lng
        },
        "extraComputations": [
            "HEALTH_RECOMMENDATIONS",
            "DOMINANT_POLLUTANT_CONCENTRATION",
            "POLLUTANT_CONCENTRATION"
        ],
        "languageCode": "en"
    }

    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(
                f"{AIR_QUALITY_URL}?key={GOOGLE_MAPS_API_KEY}",
                headers=headers,
                json=body,
                timeout=15.0
            )
            response.raise_for_status()
            data = response.json()

            # Parse the response
            result_parts = [f"Air Quality for {location}:"]

            # Get the universal AQI index
            indexes = data.get("indexes", [])
            for index in indexes:
                if index.get("code") == "uaqi":  # Universal AQI
                    aqi = index.get("aqi", "N/A")
                    category = index.get("category", "Unknown")
                    color = index.get("color", {})
                    dominant = index.get("dominantPollutant", "")

                    result_parts.append(f"AQI: {aqi} - {category}")
                    if dominant:
                        result_parts.append(f"Dominant pollutant: {dominant.upper()}")

            # Health recommendations
            recommendations = data.get("healthRecommendations", {})
            general = recommendations.get("generalPopulation")
            if general:
                result_parts.append(f"Advice: {general}")

            # Key pollutants
            pollutants = data.get("pollutants", [])
            if pollutants:
                result_parts.append("Pollutants:")
                for p in pollutants[:4]:  # Top 4 pollutants
                    code = p.get("code", "").upper()
                    conc = p.get("concentration", {})
                    value = conc.get("value", "N/A")
                    unit = conc.get("units", "")
                    result_parts.append(f"  {code}: {value} {unit}")

            return "\n".join(result_parts)

        except httpx.HTTPStatusError as e:
            return f"API Error: {e.response.status_code} - {e.response.text}"
        except Exception as e:
            return f"Error fetching air quality: {str(e)}"


def main():
    mcp.run(transport='stdio')


if __name__ == "__main__":
    main()
