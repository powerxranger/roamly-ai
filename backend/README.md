# Roamly AI - Backend API ✈️

The backend service for **Roamly AI**, an agentic travel planning application powered by **FastAPI**, **LangGraph**, and **FastMCP**.

---

## 🏗️ Architecture

- **LangGraph Dynamic State Machine**:
  - **Supervisor Routing**: `router_agent` classifies user intent into three distinct paths:
    - **Path 1 (Guardrail & Boundary)**: `router_agent -> guardrail_agent -> END` for out-of-scope queries, missing origins, or ambiguous requests.
    - **Path 2 (Fast Local Advisor)**: `router_agent -> advisor_agent -> END` for context-grounded follow-up recommendations (e.g. local food, hidden spots) in 1 hop without rebuilding the itinerary.
    - **Path 3 (Planning Research Fan-Out)**: `router_agent -> scout_fanout -> [flight_agent, hotel_agent, weather_agent] -> itinerary_agent -> END`.
  - **Synchronization Barrier**: `itinerary_agent` synchronizes parallel research streams, builds daily schedules, and compiles the structured `TripPlan` directly to `END`.
- **Hybrid MCP (Model Context Protocol)**:
  - **Remote Streamable HTTP MCP**: Tavily search for real-time transit and accommodation scouting.
  - **Local Stdio FastMCP**: In-house FastMCP server (`src/mcp_servers/weather_server.py`) delivering structured multi-day forecasts and atmospheric observations via OpenWeather API.
- **Multi-Provider LLM Engine** (`src/clients/llm.py`):
  - **Shared priority chain for all calls** (planning, router, guardrail, advisor): DeepSeek `deepseek-flash` → Gemini `gemini-3.6-flash`.
  - The paid DeepSeek key receives every call first; Gemini is the sole emergency fallback and only runs when DeepSeek fails.
  - Without `DEEPSEEK_API_KEY`, Gemini handles requests directly. Without `GEMINI_API_KEY`, the backend runs DeepSeek-only.
  - Generous output ceilings prevent truncation without forcing token usage: router 300, guardrail 800, research 2,000, advisor 2,000, and itinerary 8,000. Limits map to the appropriate DeepSeek or Gemini parameter.
  - Quality-first itinerary synthesis uses DeepSeek extended thinking and a 90-second timeout. Other agents keep thinking disabled and use the 15-second default timeout.
- **Zero Hardcoding & Pre-Formulated Queries**:
  - Clean Pydantic domain models without regex, string slicing, or static heuristics.
  - Search queries pre-formulated during routing to minimize latency and token spend (5 LLM calls per full plan).
- **Thread Persistence**: Durable SQLite checkpointer (`AsyncSqliteSaver`) preserving state across conversational turns and restarts, stored at `backend/data/roamly.sqlite` (override with `CHECKPOINT_DB_PATH`). Falls back to in-memory state in tests or if the store cannot be opened.
- **Trip History**: Finished plans are saved to `backend/data/trips.sqlite` (`TRIPS_DB_PATH`) and exposed through `GET /api/trips`, `GET /api/trips/{thread_id}`, and `DELETE /api/trips/{thread_id}`. The frontend's "My Trips" drawer reopens them into the chat.
- **Device Profiles**: `POST /api/guest` issues a high-entropy bearer token whose hash is stored in `users`. The browser keeps the raw token in `localStorage` and sends it as `Authorization: Bearer`. Travel and history endpoints require it and scope every query to that profile; the first profile claims trips created before profiles existed. Clear browser data or switch devices and you start a fresh profile.

---

## 🚀 Quick Start

### 1. Prerequisites
- Python >= 3.11
- [uv](https://docs.astral.sh/uv/) package manager

### 2. Setup Environment
```bash
cp .env.example .env
# Provide DEEPSEEK_API_KEY (primary) plus TAVILY_API_KEY and OPENWEATHER_API_KEY in .env.
# GEMINI_API_KEY is the optional emergency fallback.
```

### 3. Run Locally
```bash
uv run python main.py
```
- API server: **http://127.0.0.1:8000**
- Interactive Swagger docs: **http://127.0.0.1:8000/docs**

---

## 🐳 Docker Deployment

```bash
docker compose up -d
```
Container includes non-root least-privilege security (`app:app` UID 1001), multi-stage builds with `uv` layer caching, and automated healthcheck probes.
