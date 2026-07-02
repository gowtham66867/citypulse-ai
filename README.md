# 🏙️ CityPulse AI — Community Intelligence Briefing

**Hackathon: AI for Better Living and Smarter Communities**

> Type any city. In 30 seconds get a live AI briefing — air quality, weather, traffic, ER wait times — synthesized into 3 actionable decisions for your day.

## Advanced Claude Code Concepts Used

| Concept | Where |
|---|---|
| **Multi-Agent Orchestration** | 3 specialized agents: Data Orchestrator → Briefing Generator → Q&A Agent |
| **Parallel Tool Use** | 4 APIs fetched simultaneously in one agentic loop |
| **Extended Thinking** | `budget_tokens: 8000` for nuanced community recommendations |
| **SSE Streaming** | Token-by-token briefing delivery via Server-Sent Events |
| **Prompt Caching** | `cache_control: ephemeral` on system prompt (beta header) |
| **Model Selection** | Sonnet 4.6 for orchestration/thinking, Haiku 4.5 for low-latency Q&A |

## Architecture

```
User → FastAPI SSE endpoint
         │
         ├─ Agent 1: Data Orchestrator (claude-sonnet-4-6)
         │    └─ Parallel tool calls → Geocode + Weather + AQI + Traffic + Health
         │
         ├─ Agent 2: Briefing Generator (claude-sonnet-4-6 + extended thinking)
         │    └─ Streams markdown briefing token by token
         │
         └─ Agent 3: Q&A Bot (claude-haiku-4-5) ← fast follow-up answers
```

## Quick Start

```bash
cp .env.example .env
# Add your ANTHROPIC_API_KEY to .env

chmod +x run_local.sh
./run_local.sh

# Open frontend/index.html in your browser
```

## Deploy to Cloud Run

```bash
export ANTHROPIC_API_KEY=sk-ant-...
export GCP_PROJECT=your-project-id
chmod +x deploy_cloudrun.sh
./deploy_cloudrun.sh
```

## APIs Used (all free)

- **Open-Meteo** — weather + geocoding (no key needed)
- **AirNow** — EPA air quality (free gov API, optional)
- **Traffic + Health** — realistic simulation (replace with TomTom/HERE in prod)

## Problem Statement

People spend 30–45 minutes across multiple apps (weather, maps, news, health alerts) to decide simple daily questions like "Should I exercise outside?" or "Is traffic bad today?"

CityPulse AI collapses this into a 30-second AI briefing with 3 concrete decisions — a clear demonstration of AI acceleration in everyday community life.
