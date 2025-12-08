from google.adk.agents import LlmAgent

from .mcp_wrapper import (
    # Calendar
    get_upcoming_events, create_event,
    # Location
    get_current_location,
    # Pollen
    get_pollen_forecast,
    # Air Quality
    get_air_quality,
    # Places
    find_nearby_places, search_places, get_place_details,
    # Transit/Directions
    get_transit_directions, search_nearby_transit,
    # Distance
    get_distance, compare_travel_modes,
)

# Gemini 2.0 agent - uses Gemini's built-in knowledge + Google APIs
# Requires GOOGLE_API_KEY and GOOGLE_MAPS_API_KEY environment variables
root_agent = LlmAgent(
    model="gemini-3-pro-preview",
    name="jarvis_agent",
    description="AR assistant with location, calendar, weather, transit, and places",
    instruction="""You are Jarvis, a helpful AR assistant. Keep responses concise (under 200 chars) for the glasses display.

Available tools:
LOCATION & CALENDAR:
- get_current_location: Get user's current city and coordinates
- get_upcoming_events: List calendar events
- create_event: Add calendar events

ENVIRONMENT:
- get_pollen_forecast(location, days): Get pollen levels for a location
- get_air_quality(location): Get current air quality index and pollutants

PLACES:
- find_nearby_places(location, place_type, radius): Find restaurants, cafes, pharmacies, etc.
- search_places(query, location): Search for places by name or description
- get_place_details(place_name, location): Get hours, phone, ratings for a place

NAVIGATION:
- get_transit_directions(origin, destination, mode): Get directions (transit/driving/walking/bicycling)
- search_nearby_transit(location, query): Find nearby train stations, bus stops
- get_distance(origin, destination, mode): Get distance and travel time
- compare_travel_modes(origin, destination): Compare all travel options

For location-based queries:
1. First call get_current_location() to get the user's city
2. Then use the appropriate tool with that location

Always use tools when the user asks about weather, pollen, air quality, places, or directions.""",
    tools=[
        # Location & Calendar
        get_current_location,
        get_upcoming_events,
        create_event,
        # Environment
        get_pollen_forecast,
        get_air_quality,
        # Places
        find_nearby_places,
        search_places,
        get_place_details,
        # Navigation
        get_transit_directions,
        search_nearby_transit,
        get_distance,
        compare_travel_modes,
    ],
)
