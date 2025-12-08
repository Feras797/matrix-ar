"""
Optional tools for Claude agent.

Google API tools are loaded only if GOOGLE_MAPS_API_KEY is set.
"""

from __future__ import annotations

import os
import re
from typing import Callable, Optional

import httpx

# API configuration
GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY")
GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"


# =============================================================================
# Shared utilities
# =============================================================================

async def _geocode_location(location: str) -> tuple[float, float] | None:
    """Convert address to lat,lng coordinates."""
    # Check if already coordinates
    if "," in location:
        parts = location.split(",")
        try:
            return float(parts[0].strip()), float(parts[1].strip())
        except ValueError:
            pass

    async with httpx.AsyncClient() as client:
        response = await client.get(
            GEOCODE_URL,
            params={"address": location, "key": GOOGLE_MAPS_API_KEY}
        )
        data = response.json()
        if data.get("results"):
            loc = data["results"][0]["geometry"]["location"]
            return loc["lat"], loc["lng"]
    return None


async def _geocode_to_string(location: str) -> str | None:
    """Convert address to lat,lng string format."""
    if "," in location and location.replace(",", "").replace(".", "").replace("-", "").replace(" ", "").isdigit():
        return location  # Already coordinates

    async with httpx.AsyncClient() as client:
        response = await client.get(
            GEOCODE_URL,
            params={"address": location, "key": GOOGLE_MAPS_API_KEY}
        )
        data = response.json()
        if data.get("results"):
            loc = data["results"][0]["geometry"]["location"]
            return f"{loc['lat']},{loc['lng']}"
    return None


# =============================================================================
# Air Quality Tool
# =============================================================================

async def get_air_quality(location: str) -> str:
    """Get current air quality for a location including AQI, pollutants, and health advice.

    Args:
        location: Location to check - address, city name, or "lat,lng" coordinates
    """
    if not GOOGLE_MAPS_API_KEY:
        return "Error: GOOGLE_MAPS_API_KEY not set"

    coords = await _geocode_location(location)
    if not coords:
        return f"Could not find location: {location}"

    lat, lng = coords
    url = "https://airquality.googleapis.com/v1/currentConditions:lookup"

    body = {
        "location": {"latitude": lat, "longitude": lng},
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
                f"{url}?key={GOOGLE_MAPS_API_KEY}",
                headers={"Content-Type": "application/json"},
                json=body,
                timeout=15.0
            )
            response.raise_for_status()
            data = response.json()

            result_parts = [f"Air Quality for {location}:"]

            # Get the universal AQI index
            for index in data.get("indexes", []):
                if index.get("code") == "uaqi":
                    aqi = index.get("aqi", "N/A")
                    category = index.get("category", "Unknown")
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
                for p in pollutants[:4]:
                    code = p.get("code", "").upper()
                    conc = p.get("concentration", {})
                    value = conc.get("value", "N/A")
                    unit = conc.get("units", "")
                    result_parts.append(f"  {code}: {value} {unit}")

            return "\n".join(result_parts)

        except httpx.HTTPStatusError as e:
            return f"API Error: {e.response.status_code}"
        except Exception as e:
            return f"Error fetching air quality: {str(e)}"


# =============================================================================
# Pollen Forecast Tool
# =============================================================================

async def get_pollen_forecast(location: str, days: int = 1) -> str:
    """Get pollen forecast for a location with pollen types and risk levels.

    Args:
        location: Location to check - address, city name, or "lat,lng" coordinates
        days: Number of days to forecast (1-5)
    """
    if not GOOGLE_MAPS_API_KEY:
        return "Error: GOOGLE_MAPS_API_KEY not set"

    coords = await _geocode_location(location)
    if not coords:
        return f"Could not find location: {location}"

    lat, lng = coords
    url = "https://pollen.googleapis.com/v1/forecast:lookup"

    params = {
        "location.latitude": lat,
        "location.longitude": lng,
        "days": min(max(days, 1), 5),
        "key": GOOGLE_MAPS_API_KEY,
        "languageCode": "en"
    }

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, params=params, timeout=15.0)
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

                for pollen in day.get("pollenTypeInfo", []):
                    display_name = pollen.get("displayName", "Unknown")
                    index_info = pollen.get("indexInfo", {})

                    if index_info:
                        value = index_info.get("value", "N/A")
                        category = index_info.get("category", "Unknown")
                        result_parts.append(f"  {display_name}: {category} ({value}/5)")

                # High pollen plants
                plant_info = day.get("plantInfo", [])
                high_plants = [p for p in plant_info if p.get("indexInfo", {}).get("value", 0) >= 3]
                if high_plants:
                    result_parts.append("  High pollen from:")
                    for plant in high_plants[:3]:
                        result_parts.append(f"    - {plant.get('displayName', 'Unknown')}")

            return "\n".join(result_parts)

        except httpx.HTTPStatusError as e:
            return f"API Error: {e.response.status_code}"
        except Exception as e:
            return f"Error fetching pollen data: {str(e)}"


# =============================================================================
# Places Tools
# =============================================================================

async def find_nearby_places(location: str, place_type: str, radius: int = 5000) -> str:
    """Find nearby places of a specific type.

    Args:
        location: Location to search near - address or "lat,lng" coordinates
        place_type: Type of place - restaurant, cafe, pharmacy, hospital, atm, gas_station, supermarket
        radius: Search radius in meters (default 5000, max 50000)
    """
    if not GOOGLE_MAPS_API_KEY:
        return "Error: GOOGLE_MAPS_API_KEY not set"

    coords = await _geocode_to_string(location)
    if not coords:
        return f"Could not find location: {location}"

    url = "https://maps.googleapis.com/maps/api/place/nearbysearch/json"
    params = {
        "location": coords,
        "radius": min(radius, 50000),
        "type": place_type,
        "key": GOOGLE_MAPS_API_KEY
    }

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, params=params, timeout=15.0)
            response.raise_for_status()
            data = response.json()

            if data.get("status") not in ["OK", "ZERO_RESULTS"]:
                return f"Error: {data.get('status')}"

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
                    line += f" ({rating}*)"
                if status:
                    line += f" [{status}]"
                if vicinity:
                    line += f": {vicinity}"
                result_parts.append(line)

            return "\n".join(result_parts)

        except Exception as e:
            return f"Error searching places: {str(e)}"


async def search_places(query: str, location: Optional[str] = None) -> str:
    """Search for places by text query.

    Args:
        query: What to search for - e.g., "Italian restaurant", "coffee shop"
        location: Optional location to bias search - address or "lat,lng"
    """
    if not GOOGLE_MAPS_API_KEY:
        return "Error: GOOGLE_MAPS_API_KEY not set"

    url = "https://maps.googleapis.com/maps/api/place/textsearch/json"
    params = {
        "query": query,
        "key": GOOGLE_MAPS_API_KEY
    }

    if location:
        coords = await _geocode_to_string(location)
        if coords:
            params["location"] = coords
            params["radius"] = 5000

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, params=params, timeout=15.0)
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
                    line += f" ({rating}*)"
                if address:
                    line += f": {address}"
                result_parts.append(line)

            return "\n".join(result_parts)

        except Exception as e:
            return f"Error searching: {str(e)}"


async def get_place_details(place_name: str, location: Optional[str] = None) -> str:
    """Get detailed information about a specific place.

    Args:
        place_name: Name of the place to look up
        location: Optional location context - address or "lat,lng"
    """
    if not GOOGLE_MAPS_API_KEY:
        return "Error: GOOGLE_MAPS_API_KEY not set"

    text_url = "https://maps.googleapis.com/maps/api/place/textsearch/json"
    details_url = "https://maps.googleapis.com/maps/api/place/details/json"

    params = {
        "query": place_name,
        "key": GOOGLE_MAPS_API_KEY
    }

    if location:
        coords = await _geocode_to_string(location)
        if coords:
            params["location"] = coords
            params["radius"] = 5000

    async with httpx.AsyncClient() as client:
        try:
            # First search for the place
            response = await client.get(text_url, params=params, timeout=15.0)
            data = response.json()

            if not data.get("results"):
                return f"Place not found: {place_name}"

            place_id = data["results"][0]["place_id"]

            # Get details
            details_params = {
                "place_id": place_id,
                "fields": "name,formatted_address,formatted_phone_number,opening_hours,rating,price_level,website",
                "key": GOOGLE_MAPS_API_KEY
            }

            response = await client.get(details_url, params=details_params, timeout=15.0)
            details = response.json().get("result", {})

            result_parts = [f"{details.get('name', place_name)}"]

            if details.get("formatted_address"):
                result_parts.append(f"Address: {details['formatted_address']}")

            if details.get("formatted_phone_number"):
                result_parts.append(f"Phone: {details['formatted_phone_number']}")

            if details.get("rating"):
                price = "$" * details.get("price_level", 0) if details.get("price_level") else ""
                result_parts.append(f"Rating: {details['rating']}* {price}")

            if details.get("opening_hours", {}).get("weekday_text"):
                result_parts.append("Hours:")
                for day in details["opening_hours"]["weekday_text"][:3]:
                    result_parts.append(f"  {day}")

            if details.get("website"):
                result_parts.append(f"Web: {details['website']}")

            return "\n".join(result_parts)

        except Exception as e:
            return f"Error getting details: {str(e)}"


# =============================================================================
# Transit/Directions Tool
# =============================================================================

async def get_transit_directions(
    origin: str,
    destination: str,
    mode: str = "transit"
) -> str:
    """Get directions between two locations with step-by-step instructions.

    Args:
        origin: Starting location - address or "lat,lng" coordinates
        destination: Destination location - address or "lat,lng" coordinates
        mode: Travel mode - "transit", "driving", "walking", "bicycling"
    """
    if not GOOGLE_MAPS_API_KEY:
        return "Error: GOOGLE_MAPS_API_KEY not set"

    url = "https://maps.googleapis.com/maps/api/directions/json"
    params = {
        "origin": origin,
        "destination": destination,
        "mode": mode,
        "key": GOOGLE_MAPS_API_KEY,
        "departure_time": "now"
    }

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, params=params, timeout=15.0)
            response.raise_for_status()
            data = response.json()

            if data.get("status") != "OK":
                return f"Error: {data.get('status')} - No routes found"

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

            for i, step in enumerate(leg["steps"][:10], 1):
                instruction = step.get("html_instructions", "")
                instruction = re.sub('<[^<]+?>', '', instruction)  # Remove HTML tags
                duration = step.get("duration", {}).get("text", "")

                if step.get("transit_details"):
                    transit = step["transit_details"]
                    line = transit.get("line", {})
                    result_parts.append(
                        f"{i}. {line.get('short_name', '')} {line.get('name', '')} - "
                        f"{transit.get('departure_stop', {}).get('name', '')} -> "
                        f"{transit.get('arrival_stop', {}).get('name', '')} ({duration})"
                    )
                else:
                    result_parts.append(f"{i}. {instruction} ({duration})")

            return "\n".join(result_parts)

        except Exception as e:
            return f"Error fetching directions: {str(e)}"


# =============================================================================
# Distance Tool
# =============================================================================

async def get_distance(origin: str, destination: str, mode: str = "driving") -> str:
    """Get distance and travel time between two locations.

    Args:
        origin: Starting location - address or "lat,lng" coordinates
        destination: Destination location - address or "lat,lng" coordinates
        mode: Travel mode - "driving", "walking", "bicycling", "transit"
    """
    if not GOOGLE_MAPS_API_KEY:
        return "Error: GOOGLE_MAPS_API_KEY not set"

    url = "https://maps.googleapis.com/maps/api/distancematrix/json"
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
            response = await client.get(url, params=params, timeout=15.0)
            response.raise_for_status()
            data = response.json()

            if data.get("status") != "OK":
                return f"Error: {data.get('status')}"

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


# =============================================================================
# Tool Registration
# =============================================================================

def get_available_tools() -> list[Callable]:
    """Return available tools based on configured API keys.

    Returns empty list if GOOGLE_MAPS_API_KEY not set, allowing
    the agent to work with just the LLM.
    """
    if not os.environ.get("GOOGLE_MAPS_API_KEY"):
        return []

    return [
        get_air_quality,
        get_pollen_forecast,
        find_nearby_places,
        search_places,
        get_place_details,
        get_transit_directions,
        get_distance,
    ]


__all__ = [
    "get_available_tools",
    "get_air_quality",
    "get_pollen_forecast",
    "find_nearby_places",
    "search_places",
    "get_place_details",
    "get_transit_directions",
    "get_distance",
]
