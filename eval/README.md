# Roamly eval protocol + suite

This folder holds everything Verdict needs to evaluate Roamly as a generic HTTP
agent: no Verdict-specific code lives there for Roamly.

## 1. Eval endpoint

`POST /api/eval` exposes Roamly's existing planning pipeline
(`stream_travel_agent` / the same graph as `/api/travel`) through Verdict's
generic agent contract.

Auth: send `X-Eval-Key: <EVAL_API_KEY>` (set `EVAL_API_KEY` in the backend env).

Request body:

```json
{
  "task_id": "rome-weekend-3d",
  "input": {"message": "Plan a 3-day weekend in Rome from London for a couple who loves art, ancient ruins, and pasta."},
  "expected": {"checks": []},
  "metadata": {}
}
```

Multi-turn tasks pass `input.turns: ["...", "..."]` and share one Roamly thread.

**JSON mode** (`Accept: application/json`):

```json
{
  "output": {"success": true, "response_type": "plan", "answer": "...", "plan": {...}},
  "steps": [{"name": "router", "status": "ok", "started_at": 0.01, "finished_at": 0.4, "metadata": {"intent_type": "new_trip"}}],
  "tool_calls": [],
  "latency_ms": 41234,
  "metadata": {"response_types": ["plan"], "intents": ["new_trip"], "turns": 1, "usage": {...}}
}
```

**SSE stream mode** (`Accept: text/event-stream`):

```text
data: {"event": "node_start", "node": "router", "_elapsed_ms": 12}

data: {"event": "node_complete", "node": "router", "_elapsed_ms": 430, "intent_type": "new_trip", ...}

data: {"event": "complete", "result": {"output": {...}, "latency_ms": 41234, "metadata": {...}}}
```

Errors are returned as normal HTTP errors (JSON mode) or `{"event": "error",
"error": "...", "status_code": ...}` (SSE mode).

In the Verdict Workbench **Agents** tab:

- Endpoint URL: `https://roamly-backend-40vo.onrender.com/api/eval`
- Response mode: **SSE stream** (or **JSON** to use non-streaming)
- Auth header: `X-Eval-Key`, Auth scheme: blank, API key: the server `EVAL_API_KEY`

## 2. Suite JSON

`roamly-suite.json` is the single source of truth for Roamly's evaluation:
26 tasks (15 single-turn plans, 5 multi-turn conversations, 6 routing/advice/
boundary/infeasible cases), declarative checks, the 4-task smoke tier, and the
travel-plan judge rubric. Import it through the Verdict Workbench UI to populate
the suite.

Keep every task we want to evaluate in this one lean file; delete, merge, or
update tasks here instead of adding parallel or held-out suite files. Every
task must cover a distinct output shape, region, constraint, or failure mode —
prefer updating or merging an existing task over adding a near-duplicate. Use
the smoke tier for quick checks and the full suite before releases, and keep
prompt/validator regressions in the automated test suite.

Check types used by the suite:

- `equals` ? dotted path equals value
- `last_equals` ? last item of an array path equals value
- `truthy` ? value exists and is non-empty
- `min_length` ? string at path has at least N characters
- `array_length_equals` / `array_length_min` ? array length checks
- `contains_all` ? all values appear in `$text` (accent/case-folded when `fold: true`)
- `non_empty` ? all `paths` non-empty and at least one path in each `any_of` group non-empty

The suite judge config includes a `when` gate so only plan responses are judged (`output.response_type == "plan"` and non-empty `output.plan`).

The old `final_night_at_return_city` travel-specific check is intentionally not
part of this generic declarative suite.
