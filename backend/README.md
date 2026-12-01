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
  - **Shared priority chain for all calls** (planning, router, guardrail, advisor): DeepSeek `deepseek-flash` → Gemini `gemini-3.6-flash` → Gemini `gemini-3.5-flash-lite` → Groq `openai/gpt-oss-120b` → Groq `openai/gpt-oss-20b`.
  - The paid DeepSeek key receives every call first; Gemini and Groq only run when an earlier provider fails. The old "speed" and "capacity" lanes now resolve to the same order.
  - Without `DEEPSEEK_API_KEY` the provider is skipped and the chain degrades gracefully to Gemini + Groq.
  - Every agent requests only the output tokens it needs (router 300, guardrail 800, research 1,500, plan 4,000), because reserve-based gateways like Groq charge the requested budget against the per-minute quota.
- **Zero Hardcoding & Pre-Formulated Queries**:
  - Clean Pydantic domain models without regex, string slicing, or static heuristics.
  - Search queries pre-formulated during routing to minimize latency and token spend (5 LLM calls per full plan).
- **Thread Persistence**: In-memory `MemorySaver` checkpointer preserving state across conversational turns.

---

## 🚀 Quick Start

### 1. Prerequisites
- Python >= 3.11
- [uv](https://docs.astral.sh/uv/) package manager

### 2. Setup Environment
```bash
cp .env.example .env
# Provide DEEPSEEK_API_KEY (primary) plus TAVILY_API_KEY and OPENWEATHER_API_KEY in .env.
# GEMINI_API_KEY / GROQ_API_KEY are optional fallbacks.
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
