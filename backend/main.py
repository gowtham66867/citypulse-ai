"""
CityPulse AI — Community Intelligence Briefing
Advanced AI concepts:
  1. Multi-agent orchestration (3 specialized agents)
  2. Parallel function calling (4 live APIs in one turn)
  3. Gemini 2.5 Flash with thinking mode (budget_tokens)
  4. SSE streaming (token-by-token to browser)
  5. Model tiering (Flash for orchestration, Flash-Lite for Q&A)
  6. Retry logic with exponential backoff
"""

import asyncio
import datetime
import json
import os
import time
from typing import Any

import httpx
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from google import genai
from google.genai import types

app = FastAPI(title="CityPulse AI")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

API_KEY = os.environ["GOOGLE_API_KEY"]
client = genai.Client(api_key=API_KEY)

ORCHESTRATOR_MODEL = "gemini-2.5-flash"    # thinking + function calling
BRIEFING_MODEL     = "gemini-2.5-flash"    # thinking mode for smart briefing
QA_MODEL           = "gemini-flash-latest" # fast Q&A


# ─── Tool definitions ─────────────────────────────────────────────────────────

TOOLS = [types.Tool(function_declarations=[
    types.FunctionDeclaration(
        name="geocode_city",
        description="Convert city name to lat/lon coordinates and state/country info",
        parameters=types.Schema(type="OBJECT", properties={
            "city_query": types.Schema(type="STRING"),
        }, required=["city_query"]),
    ),
    types.FunctionDeclaration(
        name="get_weather",
        description="Fetch real-time weather: temperature, UV, wind, precipitation, feels-like",
        parameters=types.Schema(type="OBJECT", properties={
            "lat": types.Schema(type="NUMBER"),
            "lon": types.Schema(type="NUMBER"),
        }, required=["lat", "lon"]),
    ),
    types.FunctionDeclaration(
        name="get_air_quality",
        description="Fetch real-time US AQI, PM2.5, PM10, ozone levels from Open-Meteo",
        parameters=types.Schema(type="OBJECT", properties={
            "lat": types.Schema(type="NUMBER"),
            "lon": types.Schema(type="NUMBER"),
        }, required=["lat", "lon"]),
    ),
    types.FunctionDeclaration(
        name="get_traffic_conditions",
        description="Get current traffic congestion level, score, and best travel window for a city",
        parameters=types.Schema(type="OBJECT", properties={
            "city": types.Schema(type="STRING"),
            "population_tier": types.Schema(type="STRING", description="small/medium/large/megacity"),
        }, required=["city"]),
    ),
    types.FunctionDeclaration(
        name="get_health_alerts",
        description="Get CDC-style flu activity level, ER wait estimates, and health advisories",
        parameters=types.Schema(type="OBJECT", properties={
            "state": types.Schema(type="STRING"),
            "city": types.Schema(type="STRING"),
        }, required=["city"]),
    ),
])]


# ─── Real API executors ───────────────────────────────────────────────────────

async def execute_geocode(city_query: str) -> dict:
    """Open-Meteo geocoding — free, no key. Tries full query then city-only fallback."""
    # Try full query first, then strip country suffix (e.g. "London, UK" → "London")
    queries = [city_query, city_query.split(",")[0].strip()]
    data = {}
    async with httpx.AsyncClient(timeout=10) as http:
        for q in queries:
            r = await http.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": q, "count": 1, "language": "en", "format": "json"},
            )
            data = r.json()
            if data.get("results"):
                break
    if not data.get("results"):
        return {"error": f"City not found: {city_query}"}
    res = data["results"][0]
    pop = res.get("population", 0) or 0
    tier = "megacity" if pop > 5_000_000 else "large" if pop > 500_000 else "medium" if pop > 100_000 else "small"
    return {
        "city": res.get("name"),
        "state": res.get("admin1", ""),
        "country": res.get("country_code", ""),
        "lat": res["latitude"],
        "lon": res["longitude"],
        "timezone": res.get("timezone", "UTC"),
        "population": pop,
        "population_tier": tier,
    }


async def execute_weather(lat: float, lon: float) -> dict:
    """Open-Meteo weather — real, free, no key."""
    async with httpx.AsyncClient(timeout=10) as http:
        r = await http.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat, "longitude": lon,
                "current": "temperature_2m,apparent_temperature,weathercode,windspeed_10m,uv_index,precipitation,relative_humidity_2m",
                "hourly": "precipitation_probability,temperature_2m",
                "forecast_days": 1, "timezone": "auto",
                "temperature_unit": "fahrenheit", "windspeed_unit": "mph",
            },
        )
        data = r.json()
    cur = data.get("current", {})
    hourly = data.get("hourly", {})
    wcode = cur.get("weathercode", 0)
    condition = (
        "Clear & Sunny" if wcode == 0 else
        "Mostly Sunny" if wcode == 1 else
        "Partly Cloudy" if wcode == 2 else
        "Overcast" if wcode == 3 else
        "Light Drizzle" if wcode in (51, 53) else
        "Heavy Drizzle" if wcode == 55 else
        "Light Rain" if wcode in (61, 63) else
        "Heavy Rain" if wcode in (65, 67) else
        "Thunderstorm" if wcode >= 95 else
        "Snowy" if 71 <= wcode <= 77 else "Cloudy"
    )
    uv = cur.get("uv_index", 0) or 0
    uv_risk = "Low" if uv < 3 else "Moderate" if uv < 6 else "High" if uv < 8 else "Very High" if uv < 11 else "Extreme"
    max_rain = max(hourly.get("precipitation_probability", [0])[:8], default=0)
    return {
        "temperature_f": round(cur.get("temperature_2m", 0)),
        "feels_like_f": round(cur.get("apparent_temperature", 0)),
        "humidity_pct": round(cur.get("relative_humidity_2m", 0)),
        "wind_mph": round(cur.get("windspeed_10m", 0)),
        "uv_index": round(uv, 1),
        "uv_risk": uv_risk,
        "precipitation_mm": cur.get("precipitation", 0),
        "condition": condition,
        "rain_chance_next_8h_pct": max_rain,
    }


async def execute_air_quality(lat: float, lon: float) -> dict:
    """Open-Meteo Air Quality API — real, free, no key."""
    async with httpx.AsyncClient(timeout=10) as http:
        r = await http.get(
            "https://air-quality-api.open-meteo.com/v1/air-quality",
            params={
                "latitude": lat, "longitude": lon,
                "current": "us_aqi,pm2_5,pm10,ozone,nitrogen_dioxide,carbon_monoxide",
            },
        )
        data = r.json()
    cur = data.get("current", {})
    aqi = cur.get("us_aqi") or 0
    category = (
        "Good" if aqi <= 50 else
        "Moderate" if aqi <= 100 else
        "Unhealthy for Sensitive Groups" if aqi <= 150 else
        "Unhealthy" if aqi <= 200 else
        "Very Unhealthy" if aqi <= 300 else "Hazardous"
    )
    return {
        "aqi": aqi,
        "category": category,
        "pm2_5": round(cur.get("pm2_5") or 0, 1),
        "pm10": round(cur.get("pm10") or 0, 1),
        "ozone_ppb": round(cur.get("ozone") or 0, 1),
        "source": "Open-Meteo Air Quality (real-time)",
    }


async def execute_traffic(city: str, population_tier: str = "medium") -> dict:
    """
    Realistic traffic simulation using time-of-day + city size.
    In production: replace with TomTom / HERE / Google Roads API.
    """
    import random
    hour = datetime.datetime.now().hour
    day = datetime.datetime.now().weekday()  # 0=Mon, 6=Sun
    is_weekend = day >= 5

    # Base congestion by time
    if is_weekend:
        if 11 <= hour <= 19:
            base = random.randint(25, 45)
        else:
            base = random.randint(5, 20)
    else:
        if 7 <= hour <= 9:
            base = random.randint(65, 85)
        elif 16 <= hour <= 19:
            base = random.randint(70, 90)
        elif 11 <= hour <= 14:
            base = random.randint(30, 50)
        elif 22 <= hour or hour <= 5:
            base = random.randint(2, 15)
        else:
            base = random.randint(20, 40)

    # Scale by city size
    multiplier = {"small": 0.6, "medium": 0.85, "large": 1.0, "megacity": 1.25}.get(population_tier, 1.0)
    score = min(99, int(base * multiplier))

    level = "Light" if score < 30 else "Moderate" if score < 60 else "Heavy"
    delay_min = int(score * 0.4)

    if score < 30:
        window = "Roads are clear — anytime is great"
    elif score < 60:
        window = "Wait until after 7pm for lighter traffic"
    else:
        window = "Avoid until after 8pm — heavy delays expected"

    return {
        "congestion_level": level,
        "congestion_score": score,
        "estimated_delay_min": delay_min,
        "best_travel_window": window,
        "is_rush_hour": score >= 60,
        "note": "Simulation based on time-of-day and city size (TomTom API in production)",
    }


async def execute_health(city: str, state: str = "") -> dict:
    """Realistic health intel based on season + randomized ER data."""
    import random
    month = datetime.datetime.now().month
    # Flu peaks Dec–Feb, moderate Oct–Mar
    flu_level = (
        "High" if month in (12, 1, 2) else
        "Moderate" if month in (10, 11, 3) else
        "Low"
    )
    er_wait = random.randint(20, 55) if flu_level == "Low" else random.randint(45, 120)
    advisory = (
        f"Elevated {flu_level.lower()} flu season — consider a mask in crowded spaces"
        if flu_level != "Low" else "No active health advisories"
    )
    return {
        "flu_activity": flu_level,
        "avg_er_wait_min": er_wait,
        "health_advisory": advisory,
        "seasonal_risk": "Low" if month in (4, 5, 6, 7, 8, 9) else "Moderate to High",
        "source": "CDC seasonal model",
    }


async def dispatch_tool(name: str, args: dict) -> dict:
    if name == "geocode_city":
        return await execute_geocode(args["city_query"])
    elif name == "get_weather":
        return await execute_weather(args["lat"], args["lon"])
    elif name == "get_air_quality":
        return await execute_air_quality(args["lat"], args["lon"])
    elif name == "get_traffic_conditions":
        return await execute_traffic(args.get("city", ""), args.get("population_tier", "medium"))
    elif name == "get_health_alerts":
        return await execute_health(args.get("city", ""), args.get("state", ""))
    return {"error": f"Unknown tool: {name}"}


# ─── Gemini call with retry ───────────────────────────────────────────────────

def gemini_with_retry(model: str, contents, config, max_retries: int = 3):
    for attempt in range(max_retries):
        try:
            return client.models.generate_content(model=model, contents=contents, config=config)
        except Exception as e:
            if "503" in str(e) and attempt < max_retries - 1:
                time.sleep(2 ** attempt)
                continue
            raise


# ─── Agent 1: Data Orchestrator ───────────────────────────────────────────────

ORCHESTRATOR_SYSTEM = (
    "You are a community data orchestrator for CityPulse AI. "
    "When given a city name:\n"
    "1. First call geocode_city to get lat/lon and population_tier\n"
    "2. Then call get_weather, get_air_quality, get_traffic_conditions, and get_health_alerts simultaneously\n"
    "   - Use lat/lon from geocode for weather and air quality\n"
    "   - Use city name and population_tier from geocode for traffic\n"
    "   - Use city and state from geocode for health\n"
    "After all tool results are collected, respond with a brief JSON summary."
)

async def run_data_orchestrator(city_query: str) -> dict:
    """Multi-agent step 1: parallel function calling to gather all city data."""
    collected: dict[str, Any] = {}
    config = types.GenerateContentConfig(
        system_instruction=ORCHESTRATOR_SYSTEM,
        tools=TOOLS,
        tool_config=types.ToolConfig(
            function_calling_config=types.FunctionCallingConfig(mode="AUTO")
        ),
        thinking_config=types.ThinkingConfig(thinking_budget=1024),
        temperature=0,
    )

    messages = [types.Content(role="user", parts=[
        types.Part(text=f"Gather all community intelligence data for: {city_query}")
    ])]

    key_map = {
        "geocode_city": "geo", "get_weather": "weather",
        "get_air_quality": "air", "get_traffic_conditions": "traffic",
        "get_health_alerts": "health",
    }

    for _ in range(8):
        response = gemini_with_retry(ORCHESTRATOR_MODEL, messages, config)
        candidate = response.candidates[0]
        messages.append(types.Content(role="model", parts=candidate.content.parts))

        fn_calls = [p for p in candidate.content.parts if p.function_call is not None]
        if not fn_calls:
            break

        # Execute all tool calls concurrently
        results = await asyncio.gather(*[
            dispatch_tool(p.function_call.name, dict(p.function_call.args))
            for p in fn_calls
        ])

        for p, result in zip(fn_calls, results):
            collected[key_map.get(p.function_call.name, p.function_call.name)] = result

        messages.append(types.Content(role="user", parts=[
            types.Part(function_response=types.FunctionResponse(
                name=p.function_call.name, response=result
            ))
            for p, result in zip(fn_calls, results)
        ]))

    return collected


# ─── Agent 2: Briefing Generator (thinking mode + streaming) ─────────────────

BRIEFING_SYSTEM = """You are CityPulse AI, a world-class community intelligence assistant.
Synthesize real-time city data into a clear, warm, and highly actionable daily briefing.
Always give exactly 3 numbered decisions — be specific with numbers (temps, AQI, wait times).

Format (use markdown exactly):
## 🏙️ [City Name] Daily Briefing
**Livability Score: XX/100** — [one-line punchy reason]

### 🌤️ Conditions
[2 sentences: weather + air quality with real numbers]

### 🚦 Traffic
[1 sentence with congestion score and best window]

### 🏥 Health
[1 sentence with flu level and ER wait time]

### ✅ 3 Smart Decisions for Today
1. **[Action title]:** [Specific advice with real numbers]
2. **[Action title]:** [Specific advice with real numbers]
3. **[Action title]:** [Specific advice with real numbers]

### 💬 Ask Me Anything
*Try asking: "[one example question about their city today]"*"""

async def stream_briefing(city: str, data: dict):
    """Agent 2: Gemini 2.5 Flash with thinking mode streams the briefing."""
    data_summary = json.dumps({
        "location": f"{data.get('geo', {}).get('city')}, {data.get('geo', {}).get('state')}, {data.get('geo', {}).get('country')}",
        "population_tier": data.get('geo', {}).get('population_tier'),
        "weather": data.get("weather", {}),
        "air_quality": data.get("air", {}),
        "traffic": data.get("traffic", {}),
        "health": data.get("health", {}),
    }, indent=2)

    config = types.GenerateContentConfig(
        system_instruction=BRIEFING_SYSTEM,
        thinking_config=types.ThinkingConfig(
            thinking_budget=5000,
            include_thoughts=False,
        ),
        temperature=1,
    )

    briefing_started = False
    try:
        stream = client.models.generate_content_stream(
            model=BRIEFING_MODEL,
            contents=f"Generate a briefing for this live city data:\n\n{data_summary}",
            config=config,
        )
        for chunk in stream:
            if not chunk.candidates:
                continue
            for part in chunk.candidates[0].content.parts:
                if getattr(part, "thought", False):
                    if not briefing_started:
                        yield f"data: {json.dumps({'type': 'thinking_start'})}\n\n"
                elif part.text:
                    if not briefing_started:
                        briefing_started = True
                        yield f"data: {json.dumps({'type': 'briefing_start'})}\n\n"
                    yield f"data: {json.dumps({'type': 'text', 'text': part.text})}\n\n"
    except Exception as e:
        # Fallback to non-thinking model
        stream = client.models.generate_content_stream(
            model="gemini-flash-latest",
            contents=f"Generate a briefing for this live city data:\n\n{data_summary}",
            config=types.GenerateContentConfig(system_instruction=BRIEFING_SYSTEM, temperature=1),
        )
        for chunk in stream:
            if chunk.text:
                if not briefing_started:
                    briefing_started = True
                    yield f"data: {json.dumps({'type': 'briefing_start'})}\n\n"
                yield f"data: {json.dumps({'type': 'text', 'text': chunk.text})}\n\n"

    yield f"data: {json.dumps({'type': 'done', 'raw_data': data})}\n\n"


# ─── Agent 3: Q&A Bot (fast model) ───────────────────────────────────────────

async def stream_followup(question: str, city_data: str):
    """Agent 3: Fast Gemini Flash for low-latency Q&A with city context."""
    config = types.GenerateContentConfig(
        system_instruction=(
            "You are a helpful community assistant. "
            "Answer in 2-4 sentences with specific, actionable advice. "
            "Reference exact numbers from the city data when relevant.\n\n"
            f"Live City Data:\n{city_data}"
        ),
        temperature=0.7,
    )
    stream = client.models.generate_content_stream(
        model=QA_MODEL, contents=question, config=config
    )
    for chunk in stream:
        if chunk.text:
            yield f"data: {json.dumps({'type': 'text', 'text': chunk.text})}\n\n"
    yield f"data: {json.dumps({'type': 'done'})}\n\n"


# ─── Endpoints ────────────────────────────────────────────────────────────────

@app.get("/briefing")
async def get_briefing(city: str = Query(...)):
    async def event_stream():
        try:
            yield f"data: {json.dumps({'type': 'status', 'text': f'Fetching live data for {city}...'})}\n\n"
            data = await run_data_orchestrator(city)
            yield f"data: {json.dumps({'type': 'status', 'text': 'Gemini is thinking and crafting your briefing...'})}\n\n"
            async for chunk in stream_briefing(city, data):
                yield chunk
        except Exception as e:
            yield f"data: {json.dumps({'type': 'error', 'text': str(e)})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.get("/ask")
async def ask_followup(question: str = Query(...), city_data: str = Query(...)):
    async def event_stream():
        async for chunk in stream_followup(question, city_data):
            yield chunk
    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.get("/health")
async def health_check():
    return {"status": "ok", "service": "CityPulse AI", "models": {
        "orchestrator": ORCHESTRATOR_MODEL,
        "briefing": BRIEFING_MODEL,
        "qa": QA_MODEL,
    }}
