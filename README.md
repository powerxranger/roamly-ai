# Roamly AI ✈️

**Describe a trip in plain English. Roamly researches flights, stays, and weather in parallel, then builds a complete day-by-day plan.**

**Live demo →** [roamly-frontend-eight.vercel.app](https://roamly-frontend-eight.vercel.app/)

[![Live demo](https://img.shields.io/badge/Live_demo-Visit-2F5D3A?style=flat-square)](https://roamly-frontend-eight.vercel.app/)

[![CI](https://github.com/powerxranger/roamly-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/powerxranger/roamly-ai/actions/workflows/ci.yml)
[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C)](https://langchain-ai.github.io/langgraph/)
[![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=0B1220)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-06B6D4?logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)

![Roamly landing page](docs/screenshots/landing.png)

---

## 🧐 About

Planning a trip usually means juggling browser tabs: flights in one, hotels in another, weather in a third, and a notes app trying to hold it together. Roamly turns that into one conversation.

> *"Plan a 7-day trip to Tokyo and Kyoto in late spring for two people, mid-range budget, interested in food, temples, and cherry blossoms."*

A semantic router decides what kind of request it is, then either asks a clarifying question, answers from local context, or sends three research scouts out in parallel. The result streams back as a structured plan with transit, hotels, weather, a day-by-day itinerary, and follow-up suggestions.

**Architecture page:** run the app and open **`/architecture.html`** for the full system map (also embedded below).

![Roamly system architecture](docs/screenshots/architecture.png)

<p align="center">
  <img src="docs/screenshots/mobile.png" alt="Roamly on a 390px mobile viewport" width="280" />
</p>

---

## ♿ Accessibility

- Audited with axe-core at **390px and 1440px**: zero WCAG 2.1 A/AA violations on the landing page, all results tabs, both drawers, and the architecture page.
- Landing verified at **320px and 390px**; results and drawers verified at **390px**, with no horizontal overflow.
- Dialog focus trap, Escape to close, background scroll lock, and focus restoration to the trigger.
- ARIA tab pattern with arrow-key, Home, and End navigation for the results tabs.
- Accessible names on every control, including icon-only buttons.
- Visible focus rings, a skip link, labelled inputs, live regions for planning/copy status, and `prefers-reduced-motion` support.

---

## ✨ What makes it interesting

- **Semantic routing, not keyword matching.** A structured LLM call classifies intent and picks one of three execution paths.
- **Parallel research with a barrier fan-in.** Flight, hotel, and weather scouts run concurrently; the itinerary agent waits for all three before synthesizing.
- **Typed state end to end.** Pydantic models replace regex scraping, so every agent reads and writes the same validated shape.
- **MCP at the edges.** Tavily is called over streamable HTTP; weather runs against a local FastMCP stdio server.
- **Provider fallback with hard timeouts.** DeepSeek Flash is primary; Gemini Flash is the emergency fallback. A slow provider cannot hang the request indefinitely.
- **Durable, browser-scoped state.** LangGraph checkpoints and saved trips live in SQLite. No sign-in: a bearer guest token ties trips to the device, and cross-profile thread access is rejected.
- **Streaming UX.** Server-Sent Events report each node as it completes, so the UI can show the pipeline moving instead of a blank spinner.
- **Two-tier demo limits.** A generous message gate (60 / 10 min, 500 / day per guest; 200 / 10 min, 1,500 / day per IP) protects the API, while planning runs have their own quota (30 / 10 min, 200 / day per guest) charged *after* the router, so greetings, guardrails, and advisor Q&A never consume planning budget. A global 1,000-plan daily ceiling is the real cost backstop.

---

## 🧠 Execution paths

| Path | Trigger | Flow | Cost |
| --- | --- | --- | --- |
| **Guardrail** | Off-topic, prompt injection, vague region, missing origin | `router → guardrail → END` | 2 LLM calls |
| **Advisor** | Food, neighborhoods, follow-up Q&A | `router → advisor → END` | 2 LLM calls |
| **Planning** | New trip or surgical modification | `router → fan-out → [flight, hotel, weather] → itinerary → END` | 5 LLM calls |

The three research scouts only depend on the initial intent, which is why they can fan out. The itinerary agent is the fan-in barrier: it combines all three streams into the final `TripPlan`, budget, and next-step suggestions.

### Agents

| Agent | Responsibility |
| --- | --- |
| **Router** | Classifies intent, extracts destination/origin, chooses the path |
| **Guardrail** | Declines out-of-scope work, narrows broad regions, asks for missing origin |
| **Advisor** | Grounded local recommendations using the active itinerary + Tavily |
| **Flight & transit** | Compares air, rail, and road options with fares and terminals |
| **Hotel scout** | Three stays across luxury, boutique, and value tiers |
| **Weather** | Primary-city extraction, OpenWeather forecast, packing notes |
| **Itinerary** | Fan-in synthesis of the full structured plan |

---

## 🛠️ Tech stack

| Layer | Choice | Why |
| --- | --- | --- |
| Orchestration | **LangGraph** | Conditional routing, parallel fan-out, checkpointed threads |
| API | **FastAPI** | Async streaming, typed request models, simple deployment |
| Models | **DeepSeek Flash → Gemini Flash** | Paid primary with a single, explicit fallback |
| Tooling | **FastMCP** | Typed tools over stdio (weather) and HTTP (Tavily) |
| State | **SQLite + aiosqlite** | Zero-config local persistence behind a swappable seam |
| Frontend | **React + Vite + TypeScript + Tailwind** | Fast iteration and a component-driven results view |
| Streaming | **SSE** | Node-by-node progress without WebSocket overhead |

---

## 🚀 Quick start

### Prerequisites

- **Python ≥ 3.11** and **[uv](https://docs.astral.sh/uv/)**
- **Node.js 18+**
- API keys: [DeepSeek](https://platform.deepseek.com/) (primary), optional [Gemini](https://aistudio.google.com/) fallback, [Tavily](https://tavily.com/), and [OpenWeather](https://openweathermap.org/api)

### 1. Backend

```bash
cd backend
cp .env.example .env      # Windows: copy .env.example .env
# Fill in DEEPSEEK_API_KEY, TAVILY_API_KEY, OPENWEATHER_API_KEY
uv run python main.py
```

The API runs at **http://127.0.0.1:8000** with Swagger at `/docs`.

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

The app runs at **http://localhost:5173**. Vite proxies `/api` and `/health` to the backend, so no local CORS setup is needed.

> Bare minimum to boot: one LLM key, plus Tavily and OpenWeather for the full planning path. Missing research keys degrade individual sections rather than crashing the request.

---

## 🧪 Tests

```bash
cd backend
uv run pytest -q
```

71 backend tests cover persistence, trip history, transcripts, model fallback, rate limiting, the Pydantic architecture, destination imagery, and API behavior.

GitHub Actions runs the backend suite and the frontend production build on every push to `main` and every pull request.

```bash
cd frontend
npm run build
```

---

## 🚢 Deployment

The project is designed for a split deployment.

| Piece | Platform | Configuration |
| --- | --- | --- |
| Frontend | **Vercel** | Root directory `frontend`; set `VITE_API_BASE_URL` to the Render API URL |
| Backend | **Render** | Root directory `backend`; start `uvicorn main:app --host 0.0.0.0 --port $PORT`; health check `/health` |
| State | **SQLite files** | `backend/data/roamly.sqlite` and `backend/data/trips.sqlite` |

`render.yaml` and `frontend/vercel.json` are included. Environment variables for the backend:

```env
DEEPSEEK_API_KEY=...
GEMINI_API_KEY=...            # optional fallback
TAVILY_API_KEY=...
OPENWEATHER_API_KEY=...
CORS_ORIGINS=*                # or your Vercel origin
RATE_LIMIT_ENABLED=true       # guest + IP planning windows
```

**Persistence caveat:** Render's default filesystem is ephemeral. For durable production history, attach a persistent disk or replace the SQLite stores with Postgres. Both are isolated behind `src/clients/checkpointer.py` and `src/db/trips.py`, so the graph and API do not change.

---

## 🧭 Design decisions

- **Three paths instead of one pipeline.** Most travel messages do not need full research. Short-circuiting guardrails and local Q&A keeps latency and cost down.
- **Pydantic over parsing.** Every agent boundary is a validated model, which makes the graph debuggable and removes fragile string handling.
- **Fan-out, then a barrier.** Parallel scouts cut wall-clock time, while the itinerary agent still receives a complete picture.
- **Explicit fallback, not a router.** DeepSeek is always first, Gemini is always second. One predictable order is easier to reason about than provider scoring.
- **Guest tokens instead of accounts.** The demo stays frictionless while still scoping trips to a browser profile. The storage layer can be swapped for real auth later.
- **Rate limits in-process, on purpose.** A single-instance demo keeps counters in memory; moving them to Redis is a one-module swap, and the limits are already isolated behind a small interface.
- **Best-effort everything at the edges.** History, imagery, and individual research tools must never take down a planning request.

---

## 📁 Project structure

```text
roamly-ai/
├── backend/
│   ├── main.py                 # FastAPI app, SSE endpoint, guest auth
│   ├── src/
│   │   ├── agents/             # router, guardrail, advisor, scouts, itinerary
│   │   ├── graph/              # graph wiring, shared state, runner
│   │   ├── clients/            # LLM chain, SQLite checkpointer, images
│   │   ├── db/                 # trip history + transcript store
│   │   └── mcp_servers/        # Tavily HTTP and weather stdio servers
│   └── tests/                  # 71 unit/integration tests
├── frontend/
│   ├── src/components/         # landing, chat, results, drawers
│   ├── public/architecture.html
│   └── vercel.json
├── docs/screenshots/
└── render.yaml
```

---

## 🚧 Known limits / next steps

- SQLite is ideal for a portfolio demo but not for multi-instance production; Postgres is the next persistence step.
- Guest profiles are device-scoped by design. Real accounts and shareable public trip links are not implemented yet.
- The four sample postcards use CC-licensed Wikimedia photos, resized and bundled locally. See [`frontend/public/postcards/CREDITS.md`](frontend/public/postcards/CREDITS.md). A production build would use a licensed image provider.
- The sample set is intentionally small: Paris, Thailand, Japan, and Rajasthan.

---

Built as an exploration of agentic orchestration, typed state, and streaming UX.
