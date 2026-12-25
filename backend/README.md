# Roamly AI - Backend API ✈️

The backend service for **Roamly AI**, an agentic travel planning application powered by **FastAPI**, **LangGraph**, and **FastMCP**.

---

## 🏗️ Architecture

- **LangGraph state machine**:
  - **Routing**: `router` classifies each message into one of three paths:
    - **Quick reply** (`router -> quick_reply -> END`): off-topic queries, missing origins, or ambiguous requests.
    - **Advice** (`router -> advice -> END`): context-grounded follow-ups (local food, hidden spots) in one hop without rebuilding the itinerary.
    - **Planning** (`router → planning_quota → start_planning → (trip_branch: [flights, hotels, weather] → itinerary) ∥ essentials → finalize → END`).
  - **Two parallel planning lanes**: `trip_branch` is a subgraph that fans out to flights, hotels, and weather, waits for those three, then builds the itinerary. `essentials` starts in the same parent superstep and runs alongside the whole trip_branch lane. `finalize` joins both lanes and attaches the essentials block to the `TripPlan`.
  - **Streaming progress**: SSE emits `node_start` and `node_complete` events from LangGraph's `updates` and `debug` streams (including nodes inside the `trip_branch` subgraph).
- **Hybrid MCP (Model Context Protocol)**:
  - **Remote Streamable HTTP MCP**: Tavily search for real-time transit and accommodation research, using one persistent streamable-HTTP MCP session for the life of the process.
  - **Local Stdio FastMCP**: In-house FastMCP server (`src/mcp_servers/weather_server.py`) delivering structured multi-day forecasts and atmospheric observations via OpenWeather API, with one persistent stdio session.
  - **Persistent sessions** (`src/mcp_servers/persistent.py`): avoid creating a new MCP session per tool call; sessions reconnect once if dropped and close at shutdown.
- **Multi-Provider LLM Engine** (`src/clients/llm.py`):
  - **Shared priority chain for all calls** (planning, router, quick reply, advice): DeepSeek `deepseek-flash` → Gemini `gemini-3.6-flash`.
  - The paid DeepSeek key receives every call first; Gemini is the sole emergency fallback and only runs when DeepSeek fails.
  - Without `DEEPSEEK_API_KEY`, Gemini handles requests directly. Without `GEMINI_API_KEY`, the backend runs DeepSeek-only.
  - Generous output ceilings prevent truncation without forcing token usage: router 300, quick reply 800, research 2,000, advice 2,000, and itinerary 8,000. Limits map to the appropriate DeepSeek or Gemini parameter.
  - Itinerary synthesis uses an 8,000-token budget and a 90-second timeout. DeepSeek extended thinking is opt-in via `LLM_THINKING_PLAN=true` (default off): A/B testing showed ~66% faster itinerary generation and ~46% faster total requests with comparable plan quality. Other agents keep thinking disabled and use the 15-second default timeout.
- **Zero Hardcoding & Pre-Formulated Queries**:
  - Clean Pydantic domain models without regex, string slicing, or static heuristics.
  - Search queries pre-formulated during routing to minimize latency and token spend (6 LLM calls per full new-trip plan: router, flights, hotels, weather, essentials, itinerary).
- **Startup warm-up** (`src/warmup.py`): pre-builds the compiled graph, cached LLM clients, and MCP tool handles during app lifespan so the first request does not pay cold-process setup. Best effort; failures fall back to lazy initialization.
- **Thread Persistence**: Durable SQLite checkpointer (`AsyncSqliteSaver`) locally at `backend/data/roamly.sqlite` (override with `CHECKPOINT_DB_PATH`), switching to the Postgres checkpointer when `DATABASE_URL` is set. Preserves state across conversational turns and restarts; falls back to in-memory state in tests or if the store cannot be opened.
- **Trip History**: Finished plans are saved to `backend/data/trips.sqlite` (`TRIPS_DB_PATH`), or Postgres when `DATABASE_URL` is set, and exposed through `GET /api/trips`, `GET /api/trips/{thread_id}`, and `DELETE /api/trips/{thread_id}`. The frontend's "My Trips" drawer reopens them into the chat.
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
