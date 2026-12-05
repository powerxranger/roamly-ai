# Roamly AI ✈️

A multi-agent AI travel planner powered by LangGraph. Describe the trip you want in plain English and get back flights, hotels, weather, and a complete day-by-day itinerary - researched for you in about a minute.

---

## 🧐 About

Planning a trip usually means juggling multiple browser tabs: one for flights, another for hotels, a third for weather, and a notes app trying to fit it all together. **Roamly AI** streamlines this into a unified agentic workflow.

You describe your travel desires in natural language:
> *"Plan a 7-day trip to Tokyo and Kyoto in late October for two people, mid-range budget, interested in food and temples"*

A team of specialized agents handles the research:
- 🧭 **Router Agent**: Analyzes travel intent, pre-formulates search queries, and selects the ideal execution path.
- 🛡️ **Guardrail Agent**: Intercepts out-of-scope queries and asks clarifying questions for ambiguous requests (e.g. missing origins).
- 💡 **Local Advisor Agent**: Fast 1-hop local recommendations and travel Q&A grounded in active itinerary context without full pipeline re-runs.
- ✈️ **Transit Agent**: Identifies multi-modal transit options across air, rail, and driving with fare ranges and route logistics.
- 🏨 **Hotel Agent**: Discovers accommodations matching destination, style, and budget parameters.
- 🌤️ **Weather Agent**: FastMCP-powered meteorological forecasts and climate-grounded packing tips.
- 🗺️ **Itinerary Agent**: Creates realistic daily schedules and directly synthesizes the complete, structured `TripPlan`.

---

## 🚀 Getting Started

### Prerequisites

- **Python >= 3.11**
- **[uv](https://docs.astral.sh/uv/)** (recommended package manager)
- **API Keys**:
  - [DeepSeek](https://platform.deepseek.com/) (Primary LLM: deepseek-flash, paid key) receives every call first. [Google Gemini](https://aistudio.google.com/) (gemini-3.6-flash) is the optional emergency fallback. At least one LLM key is required.
  - [Tavily](https://tavily.com/) (Web search for transit and hotels)
  - [OpenWeather](https://openweathermap.org/api) (Multi-day weather forecasts)

### Quick Start

#### 1. Backend (FastAPI + LangGraph)
```bash
cd backend
# Fill in your API keys in .env
cp .env.example .env

# Run FastAPI backend server
uv run python main.py
```
Backend API will be running at **http://127.0.0.1:8000** (Swagger docs at `/docs`).

#### 2. Frontend (React + Vite + TypeScript)
```bash
cd frontend
npm install
npm run dev
```
Frontend will be running at **http://localhost:5173**.

---

## 🐳 Docker Deployment

To run via Docker Compose:

```bash
cd backend
docker compose up -d
```

---

## 🛠️ Architecture

- **Backend**: FastAPI, LangGraph, LangChain, FastMCP (Model Context Protocol)
- **Agent Orchestration**: Dynamic 3-path state machine:
  - Path 1: Guardrail short-circuit (`router_agent -> guardrail_agent -> END`)
  - Path 2: Fast advisor (`router_agent -> advisor_agent -> END`)
  - Path 3: Planning research fan-out (`router_agent -> scout_fanout -> [flight_agent, hotel_agent, weather_agent] -> itinerary_agent -> END`)
- **LLM Engine**: Multi-provider with one shared priority chain for every call: DeepSeek (`deepseek-flash`) → Gemini (`gemini-3.6-flash`). The paid DeepSeek key handles all planning, routing, guardrail and advisory calls first; Gemini is the sole emergency fallback. Either provider can be used alone when the other key is not configured.
- **Data Integrations**:
  - Live Transit & Hotels: Tavily Search MCP
  - Weather & Forecasts: Custom OpenWeather FastMCP stdio server
- **Cost & Latency Optimization**: Streamlined scout execution with pre-formulated search queries (5 LLM calls per planning request)
- **State & Memory**: Durable SQLite checkpointer (`AsyncSqliteSaver`) via LangGraph, so threads survive restarts (`backend/data/roamly.sqlite`, override with `CHECKPOINT_DB_PATH`)
- **Trip History**: Finished plans are saved to `backend/data/trips.sqlite` (`TRIPS_DB_PATH`) and reopened from the frontend's "My Trips" drawer
- **Device Profiles**: No sign-in required. A browser-scoped bearer token (kept in `localStorage`) ties trips to that device; clearing browser data or switching devices starts a fresh profile
- **India-first Examples**: Sample journeys showcase INR budgets, rail/road transit, and family or vegetarian preferences, alongside international itineraries
- **Frontend**: Modern React (Vite + TypeScript + Tailwind CSS) with live agent execution pipeline visualization, tabbed travel breakdown, and decoupled deployment (Vercel + Render)
