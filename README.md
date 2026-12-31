# Roamly AI ✈️

**Describe a trip in plain English. Roamly researches flights, stays, weather, and local essentials in parallel with building a complete day-by-day plan.**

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

A semantic router decides what kind of request it is, then either asks a clarifying question, answers from local context, or launches two parallel planning lanes: flights, hotels, weather, and destination essentials research start together, with the router pinning the arrival and flight-home cities up front so every agent agrees on the route endpoints; the itinerary waits only for flights/hotels/weather while essentials keeps running alongside the whole pipeline. The result streams back as a structured plan with transit, hotels, weather, destination essentials, a day-by-day itinerary, and follow-up suggestions.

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
- **Two parallel planning lanes.** Essentials starts at the same time as the research agents and runs through the whole pipeline. The trip-plan branch runs flights, hotels, and weather in parallel, then the itinerary. The router pins the arrival city and flight-home city up front, so flights, hotels, and the itinerary share the same route endpoints without waiting for each other. A finalize step joins both lanes and attaches essentials. Itinerary edits reuse the established essentials.
- **Typed state end to end.** Pydantic models replace regex scraping, so every agent reads and writes the same validated shape.
- **MCP at the edges.** Tavily is called over streamable HTTP; weather runs against a local FastMCP stdio server. Each server keeps one persistent MCP session open so tool calls skip the per-call session handshake overhead.
- **Provider fallback with hard timeouts.** DeepSeek Flash is primary; Gemini Flash is the emergency fallback. A slow provider cannot hang the request indefinitely.
- **Durable, browser-scoped state.** LangGraph checkpoints and saved trips use SQLite locally and Postgres in production. No sign-in: a bearer guest token ties trips to the device, and cross-profile thread access is rejected.
- **Streaming UX.** Server-Sent Events report each node as it starts and completes, so the UI can show the pipeline moving instead of a blank spinner.
- **Share-ready output.** Print a clean multi-page PDF containing every section (not just the active tab), and create copyable read-only public share links.
- **One-click booking shortcuts.** Every plan includes live, pre-filled search links for Google Flights, Skyscanner, Kayak, Booking.com, and Airbnb, using the route, IATA codes, stay length, traveler count, travel dates, and one-way/open-jaw routing when available.
- **Shareable itineraries.** Create an unguessable, read-only public link to a finished plan. Viewers get the full results UI and Save as PDF, without editing or seeing the owner profile.
- **Two-tier demo limits.** A generous message gate (60 / 10 min, 500 / day per guest; 200 / 10 min, 1,500 / day per IP) protects the API, while planning runs have their own quota (30 / 10 min, 200 / day per guest) charged *after* the router, so greetings, guardrails, and advisor Q&A never consume planning budget. A global 1,000-plan daily ceiling is the real cost backstop.

---

## 📊 Evaluated with Verdict

Roamly is evaluated with **[Verdict](https://github.com/powerxranger/verdict)**, an open-source evaluation harness for LLM agents that I built alongside this project.

- **26-task eval suite:** 15 single-turn plans (including 3 India-focused tasks), 5 multi-turn conversations (clarification, hotel/transit/itinerary edits, short-trip infeasibility), and 6 routing/advice/boundary/infeasible cases, with deterministic checks, router-intent checks, and an LLM judge with a fixed rubric scoring itinerary quality, grounding, personalization, completeness, and clarity. Every task lives in one lean file: [`eval/roamly-suite.json`](eval/roamly-suite.json) is the single source of truth.
- **Connected through the UI:** Roamly exposes a generic evaluation endpoint at `POST /api/eval` (JSON or SSE streaming, `X-Eval-Key` auth) that reuses the existing planning pipeline, and publishes [`eval/roamly-suite.json`](eval/roamly-suite.json) for import in the Verdict Workbench. See [`eval/README.md`](eval/README.md) for the protocol and setup.
- **What the eval caught:** a missing-origin guardrail slip (fixed with a code-level clarification guard), plus weather provenance, pacing, multi-city stays, budget reconciliation, road-trip honesty, hotel-edit itinerary re-anchoring, hotel tier/budget-fit retries, and high-altitude/road-trip pacing gaps, all fixed and verified with live eval runs.
- **Judge calibration study:** a strict 12-plan human review exposed a lenient judge (mean 4.05 vs human 3.17; Spearman -0.28). Tightening the rubric anchors and capping scores for material defects lifted agreement to 75% within one point and Spearman 0.53 on the same saved plans.

**Live reports:** [Post-fix 43-task live run](https://powerxranger.github.io/verdict/reports/roamly-43-quality-fixed.html) · [43-task baseline report](https://powerxranger.github.io/verdict/reports/roamly-43-baseline.html) · [Historical 17-task report](https://powerxranger.github.io/verdict/reports/roamly.html) · [Judge calibration study](https://powerxranger.github.io/verdict/reports/roamly-calibration.html) · [Verdict demo](https://powerxranger.github.io/verdict/)

---

## 🧠 Execution paths

| Path | Trigger | Flow | Cost |
| --- | --- | --- | --- |
| **Quick reply** | Off-topic, prompt injection, vague region, missing origin, infeasible route/mode (e.g. car-only across an ocean) | `router → quick_reply → END` | 2 LLM calls |
| **Advice** | Food, neighborhoods, follow-up Q&A | `router → advice → END` | 2 LLM calls |
| **Planning** | New trip or a focused edit | `router → planning_quota → start_planning → (trip_branch: [flights, hotels, weather] → itinerary) ∥ essentials → finalize → END` | 6 LLM calls on new trip |

Essentials depends only on the destination and preferences, so it starts immediately alongside flights, hotels, and weather and keeps running while the itinerary is synthesized. The router pins the arrival city and flight-home city up front so flights, hotels, and the itinerary share the same route endpoints; the trip-plan branch fans out to all three research agents, waits for them, then builds the itinerary. The finalize join waits for both lanes and attaches essentials to the final `TripPlan`, budget, and next-step suggestions.

### Steps

| Step | Responsibility |
| --- | --- |
| **Router** | Classifies intent, extracts destination/origin, chooses the path |
| **Quick reply** | Declines off-topic work, narrows broad regions, asks for missing origin, explains impossible route/mode requests upfront |
| **Advice** | Grounded local recommendations using the active itinerary + Tavily |
| **Flights & transit** | Compares air, rail, and road options with fares and terminals |
| **Hotels** | Three stays on single-city trips (or one per overnight city on multi-city trips), matched to tier and budget |
| **Weather** | Primary-city extraction, OpenWeather forecast, packing notes |
| **Essentials** | Live-search phrases, etiquette, souvenirs, cash, connectivity, safety, and sourced emergency contacts |
| **Itinerary** | Combines flights, hotels, and weather into the day-by-day plan, budget, and tips while essentials runs alongside |
| **Finalize** | Joins both planning lanes and attaches the essentials block to the finished `TripPlan` |

---

## 🛠️ Tech stack

| Layer | Choice | Why |
| --- | --- | --- |
| Orchestration | **LangGraph** | Conditional routing, parallel fan-out, checkpointed threads |
| API | **FastAPI** | Async streaming, typed request models, simple deployment |
| Models | **DeepSeek Flash → Gemini Flash** | Paid primary with a single, explicit fallback |
| Tooling | **FastMCP** | Typed tools over stdio (weather) and HTTP (Tavily) |
| State | **SQLite / Postgres** | Zero-config local SQLite; managed Postgres in production |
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

> **Postgres note:** production and CI run Postgres on Linux. Local Windows development uses SQLite so the stdio weather MCP keeps working. If you need Postgres locally, use WSL or the CI service rather than switching the local event loop.

> Bare minimum to boot: one LLM key, plus Tavily and OpenWeather for the full planning path. Missing research keys degrade individual sections rather than crashing the request.

---

## 🧪 Tests

```bash
cd backend
uv run pytest -q
```

400+ backend tests (including Postgres integration tests in CI) cover persistence, trip history, transcripts, model fallback, rate limiting, the Pydantic architecture, destination imagery, destination essentials, currency consistency, MCP sessions, failure fallbacks, advice destination guards, duration policy, budget reconciliation, health readiness, and API behavior.

GitHub Actions runs the backend suite (with Postgres integration tests), the frontend unit tests and production build, and Playwright end-to-end acceptance tests (including axe-core accessibility checks) on every push to `main` and every pull request.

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
| State | **Managed Postgres** | Free Neon project (recommended); set `DATABASE_URL` on Render. Local dev uses SQLite. |

`render.yaml` and `frontend/vercel.json` are included. Environment variables for the backend:

```env
DEEPSEEK_API_KEY=...
GEMINI_API_KEY=...            # optional fallback
TAVILY_API_KEY=...
OPENWEATHER_API_KEY=...
CORS_ORIGINS=*                # or your Vercel origin
DATABASE_URL=postgresql://... # Neon/other managed Postgres; not provisioned by Render
RATE_LIMIT_ENABLED=true       # guest + IP planning windows
EVAL_API_KEY=...              # optional; required for POST /api/eval (X-Eval-Key)
```

**Persistence:** local development uses SQLite with no setup. In production, set `DATABASE_URL` to any managed Postgres. `render.yaml` treats it as a secret and does not create a database. Both the LangGraph checkpoint store and trip history are isolated behind `src/clients/checkpointer.py` and `src/db/trips.py`, so the same graph and API run on either engine. `GET /health` and `GET /api/config` report the active `trips` and `checkpoints` backends. Health returns **503 + `status: degraded`** when either store failed to initialize, so a broken deploy is never served as healthy.

### Free Postgres with Neon

Neon has a permanent free plan with no credit card: 1 GB storage, 100 compute-hours per project per month, and compute that scales to zero after 5 minutes idle. That is plenty for a portfolio demo.

1. Create a free project at [neon.com](https://neon.com) in the region closest to your Render service.
2. Open **Connect** and copy the **Pooled connection** string. It looks like `postgresql://user:password@ep-...-pooler.region.aws.neon.tech/neondb?sslmode=require`.
3. On Render, open `roamly-backend` → **Environment** → add `DATABASE_URL` with that value.
4. Redeploy and check `https://roamly-backend-40vo.onrender.com/health`.

The app uses `prepare_threshold=0` for Neon's PgBouncer pooler. Neon wakes automatically on the next query after idling, so no manual resume is needed. The free plan is enough for the demo; upgrade only if it ever gets real traffic.

---

## 🧭 Design decisions

- **Three paths instead of one pipeline.** Most travel messages do not need full research. Short-circuiting quick replies and local Q&A keeps latency and cost down.
- **Pydantic over parsing.** Every agent boundary is a validated model, which makes the graph debuggable and removes fragile string handling.
- **Two parallel lanes.** The trip_branch (flights, hotels, weather → itinerary) and essentials run concurrently from the first planning step; the join only attaches the finished essentials block to the plan. The router pins the route's arrival and flight-home cities up front so the parallel agents stay aligned on where the trip starts and ends.
- **Explicit fallback, not a router.** DeepSeek is always first, Gemini is always second. One predictable order is easier to reason about than provider scoring.
- **Guest tokens instead of accounts.** The demo stays frictionless while still scoping trips to a browser profile. The storage layer can be swapped for real auth later.
- **Same repository, two databases.** SQLite keeps local development zero-config; Postgres is selected by `DATABASE_URL` in production. The schema and queries stay identical behind a tiny connection adapter.
- **Rate limits in-process, on purpose.** A single-instance demo keeps counters in memory; moving them to Redis is a one-module swap, and the limits are already isolated behind a small interface.
- **Best-effort everything at the edges.** History, imagery, and individual research tools must never take down a planning request.

---

## 📁 Project structure

```text
roamly-ai/
├── backend/
│   ├── main.py                 # FastAPI app, SSE endpoint, guest auth
│   ├── src/
│   │   ├── warmup.py           # Startup pre-warm for clients, graph, and MCP tools
│   │   ├── agents/             # router, quick reply, advice, flights, hotels, weather, essentials, itinerary
│   │   ├── graph/              # graph wiring, shared state, runner
│   │   ├── clients/            # LLM chain, SQLite/Postgres checkpointer, images
│   │   ├── db/                 # trip history + transcript store, DB adapter
│   │   └── mcp_servers/        # Tavily HTTP and weather stdio servers
│   └── tests/                  # 220+ unit/integration tests
├── frontend/
│   ├── src/components/         # landing, chat, results, drawers
│   ├── public/architecture.html
│   └── vercel.json
├── docs/screenshots/
└── render.yaml
```

---

## 🚧 Known limits / next steps

- The free Neon Postgres plan includes 1 GB storage and 100 compute-hours per project per month, with scale-to-zero after 5 minutes idle. That is sufficient for a demo; upgrade for sustained traffic.
- Guest profiles are device-scoped by design. Real accounts are not implemented yet, but finished plans can be shared through unguessable read-only links.
- The four sample postcards use CC-licensed Wikimedia photos, resized and bundled locally. See [`frontend/public/postcards/CREDITS.md`](frontend/public/postcards/CREDITS.md). A production build would use a licensed image provider.
- The sample set is intentionally small: Paris, Thailand, Japan, and Rajasthan.

---

Built as an exploration of agentic orchestration, typed state, and streaming UX.
