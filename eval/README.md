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
  "task_id": "paris-spring-5d",
  "input": {"message": "Plan a 5-day trip to Paris..."},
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

`roamly-suite.json` contains 47 tasks (43 held-out + 4 public showcase prompts),
declarative checks, the 4-task smoke tier, and the travel-plan judge rubric.
Import it through the Verdict Workbench UI to populate the suite.

`roamly-heldout-suite.json` is a separate 13-task paraphrase suite used as the
regression check for prompt/schema refactors. Keep it out of prompt-tuning loops:
run it before and after changing prompts or validators and compare pass rate plus
the LLM judge scores.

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
