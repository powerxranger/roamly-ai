# Prompt & Schema Architecture Audit — Phase 1 Baseline

**Date:** 2026-12-30  
**Baseline commit:** `c8ec647` (`main`)  
**Scope:** backend prompts, Pydantic models, graph state, public/frontend payload usage,
the Verdict eval suite, and test coupling.

This is the Phase 1 audit before any prompt/schema refactor. The goal is to establish
what exists, what is duplicated, what is actually consumed, and what can be simplified
without losing the reliability built up so far.

---

## Executive summary

1. **The prompts are overgrown and patched per scenario.** Nine templates total
   **59,920 chars (~15.0k estimated tokens)**. `ITINERARY_PROMPT` alone is 18,162 chars
   with 33 “never” statements; `ROUTER_PROMPT` is 15,115 chars.
2. **A full new-trip plan spends ~40k prompt tokens across 6 calls** (live baseline:
   mean 40,384 prompt / 3,992 completion for 6-call plans). Prompt templates are only
   about one third of that; search/tool context and schema overhead are the rest, so
   both prompt trimming and context budgeting are needed.
3. **Rules are duplicated between prompts and code.** Router preservation/activation
   rules, hotel policy/nights/city checks, itinerary budget math/nights/currency, and
   route constraints are enforced in Python *and* repeated in prose. That invites drift
   and wastes tokens.
4. **Prompt examples mirror multiple eval tasks.** Even though a test blocks eval city
   names, scenario examples (Iceland ring road in 6 days, Ladakh high altitude, mode
   phrase lists, open-jaw, day-trip-on-final-day, “make Day 2 relaxed”, “$2,800 total”)
   closely track eval prompts. That inflates eval scores and risks wording overfitting.
5. **203 test lines assert exact prompt wording** across 17 backend test files. Those
   tests are effectively prompt snapshots; they made sense as short-term guardrails, but
   they lock in bloat and make principled refactoring harder.
6. **The Pydantic layer is a strength, but it has accumulated duplicated/derived/dead
   fields.** 18 models / ~850 lines is reasonable as a domain layer; the waste is in
   duplicated state shadows, LLM-asked display strings, and legacy/dead fields.
7. **Graph state is triplicated.** `TripState` (30 channels), `PlanBranchState` (27), and
   `PlanBranchInput` (25) repeat the same channel list, and completed `TripPlan` data
   exists both as `plan` and as top-level shadow fields.
8. **Recommendation:** do not rewrite blindly. First replace prompt-text tests with
   behavior/validator/eval tests, then extract shared policy fragments, move
   deterministic invariants into code, prune schema/state duplicates, and add paraphrase
   regression coverage.

---

## 1. Baseline metrics

### 1.1 Prompt template inventory

Token estimates are `chars / 4`; live node token counts are averages from 32 saved live
audit responses (before any refactor).

| Prompt | Lines | Chars | Est. tokens | Numbered / bullets | Negative-rule lines | Live avg prompt / completion (n) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `ROUTER_PROMPT` | 108 | 15,115 | ~3,779 | 20 / 60 | 11 (“never” ×8) | 5,239 / 193 (32) |
| `FLIGHTS_PROMPT` | 56 | 8,607 | ~2,152 | 19 / 23 | 7 (“never” ×8) | 8,097 / 584 (15) |
| `HOTELS_PROMPT` | 36 | 6,582 | ~1,646 | 9 / 15 | 10 (“never” ×9) | 6,380 / 340 (17) |
| `ITINERARY_PROMPT` | 76 | 18,162 | ~4,540 | 13 / 51 | 25 (“never” ×33) | 6,431 / 1,424 (22) |
| `ESSENTIALS_PROMPT` | 22 | 2,688 | ~672 | 10 / 2 | 2 | 9,258 / 1,528 (15) |
| `WEATHER_PROMPT` | 22 | 2,576 | ~644 | 4 / 8 | 6 | 5,976 / 106 (17) |
| `QUICK_REPLY_PROMPT` | 22 | 3,039 | ~760 | 3 / 11 | 4 | 702 / 135 (8) |
| `ADVICE_PROMPT` | 32 | 2,431 | ~608 | 6 / 13 | 3 | 5,250 / 1,142 (2) |
| `NO_DESTINATION_ADVICE_PROMPT` | 10 | 720 | ~180 | 4 / 0 | 3 | not observed |
| **Total** | | **59,920** | **~14,980** | | | |

Notes:
- `ESSENTIALS`, `FLIGHTS`, `HOTELS`, and `WEATHER` have short-to-medium templates but
  high prompt-token usage because the full Tavily/OpenWeather search context is inserted.
- Template size alone is not the whole cost problem; **search context budgeting** is
  equally important.
- Minor hygiene: router numbering is out of order (`8e` before `8d`), a symptom of
  incremental patching.

### 1.2 Live request baseline

From 32 successful live audit runs stored during the deep audit:

| Cohort | n | Avg prompt tokens | Median | Avg completion | Avg calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| All responses | 32 | 24,863 | 22,700 | 2,503 | 4 |
| Plan responses | 22 | 33,056 | 39,465 | 3,406 | 5 |
| Conversation responses | 10 | 6,838 | 5,896 | 519 | 2 |

Full new-trip plan breakdown:
- **6 calls (n=12):** mean 40,384 prompt tokens, 3,992 completion tokens.
- **7 calls (retry, n=2):** mean 44,384 prompt tokens, 4,926 completion tokens.
- **3-call edits:** mean ~18,094 prompt / 1,865 completion.
- **4-call edits (duration change):** mean ~25,498 prompt / 2,341 completion.

Per-node averages across all observed responses:

| Node | n | Avg prompt | Avg completion |
| --- | ---: | ---: | ---: |
| `essentials` | 15 | 9,258 | 1,528 |
| `flights` | 15 | 8,097 | 584 |
| `hotels` | 17 | 6,380 | 340 |
| `itinerary` | 22 | 6,431 | 1,424 |
| `weather` | 17 | 5,976 | 106 |
| `router` | 32 | 5,239 | 193 |
| `advice` | 2 | 5,250 | 1,142 |
| `quick_reply` | 8 | 702 | 135 |

### 1.3 Test and eval baseline

- Backend: **413 passed, 4 skipped** (`pytest -q`).
- Frontend: **133 passed** across 18 files.
- Playwright E2E (Chromium, preview build): **6 passed**, including axe landing + plan scans.
- Eval suite: **47 tasks, 418 declarative checks** + judge rubric.
  - Metadata categories: `plan` 31, `multi_turn` 8, `conversation` 6, `infeasible` 2.
  - Check types: `equals` 62, `min_length` 47, `truthy` 111, `array_length_equals` 37,
    `contains_all` 42, `non_empty` 111, `last_equals` 8.
- Prompt-wording coupling: **203 assertion lines referencing prompt templates** across
  17 backend test files — led by `test_quality_guards.py` (74),
  `test_quality_alignment.py` (32), `test_return_logistics.py` (14),
  `test_duration_question_prompts.py` (13), `test_infeasible_routes.py` (12),
  `test_daytrip_prompts.py` (10), `test_roadtrip_prompts.py` (9).

---

## 2. Prompt rule map and overfitting risk

### 2.1 What each prompt is responsible for

| Prompt | Core responsibility | Duplicated in code or other prompts | Refactor direction |
| --- | --- | --- | --- |
| `ROUTER_PROMPT` | Intent taxonomy, activation flags, structured field extraction, preserving established trip state, search query generation | Preservation of stay style / travelers / budget / currency / route cities / dates / duration and activation-flag enforcement are all re-enforced in `router.py`. Mode-preference phrases repeat in quick-reply/infeasible rules. | Keep only semantic classification + extraction rules. Let code own preservation/flag enforcement. Compress field extraction examples. Remove legacy `reply_message` instruction. |
| `FLIGHTS_PROMPT` | Compare air/rail/road, route feasibility, one-way/open-jaw, fares, airports, transfers, provenance | Route endpoint rules also appear in router/hotels/itinerary and `route_constraint`; currency rule repeated across 5 prompts; mode scenario prose overlaps route/loop rules in hotels/itinerary. | Use shared currency/route fragments; keep general mode selection principles; move airport/carrier validation to schema + retries; drop repeated “never” lines. |
| `HOTELS_PROMPT` | Stay count/style/budget fit, multi-city bases/nights, route/road-trip overnighting, currency | `hotels.py::_hotel_quality_issues` already retries missing city/nights, nights sum, arrival/return city, luxury/value tier fit, nightly cap; `route_constraint` is injected; ring-road/road-trip/high-altitude guidance repeats flights/itinerary. | Prompt states goals; validator owns concrete rules and correction messages. Remove ring-road and high-altitude essays from prompt; drive via runtime constraints + validator. |
| `ITINERARY_PROMPT` | Day plan, pacing, arrival/departure, budget synthesis, recommendations, follow-ups, image intent, edits | Largest overlap: budget math/nights/currency/scope/stay choice recomputed in `itinerary.py` + `utils/budget.py`; day count and sequential numbering validated; route constraints injected; pacing/high-altitude/road-trip/seasonal/day-trip rules are long prose; image/follow-up style repeats advice prompt. | Split into: (a) short role/output contract, (b) shared policy fragments, (c) runtime constraint block computed in code, (d) deterministic validators/retries. Remove numeric formulas the code already computes. |
| `ESSENTIALS_PROMPT` | Phrases/etiquette/souvenirs/cash/connectivity/safety/emergency counts and grounding | Mostly unique; search context dominates tokens. | Keep, trim redundant count/format repetition via schema descriptions; cap search context. |
| `WEATHER_PROMPT` | Convert forecast/seasonal context to compact conditions, temp, summary, packing, provenance | Provenance decisions and timeline handling mostly applied in `weather.py`; field descriptions repeat descriptions in `Weather` model. | Keep short; remove duplicated field formatting from schema or prompt (one source of truth). |
| `QUICK_REPLY_PROMPT` | Off-topic, needs-details, infeasible replies | Infeasible/mode phrases repeat router prompt. | Keep; share short policy block with router where sensible. |
| `ADVICE_PROMPT` | Grounded local recommendations with active itinerary context | Follow-up and image-intent rules duplicate itinerary prompt. | Extract shared follow-up/image-intent fragment. |
| `NO_DESTINATION_ADVICE_PROMPT` | Generic travel advice without inventing a destination | Unique, short. | Keep as-is. |

### 2.2 Cross-cutting duplication matrix

| Policy area | Prompts | Deterministic code already present | Recommendation |
| --- | --- | --- | --- |
| Currency symbol/format rules | Router, flights, hotels, itinerary, essentials, advice | `utils/currency.py` (`resolve_currency`, `currency_rule`, formatting/normalization) | Single runtime `currency_rule` injection; remove repeated prose from router/agents. |
| Budget cap, nights, midpoint, stay choice, per-person split | Router (extraction), hotels, itinerary | `utils/budget.py` reconciliation, cap clamping, formatting, stay selection; `itinerary.py` retries and `budget_warning` | Prompt states goal (“fit the cap”); code computes nights, midpoint stays, totals, formatting. |
| Route endpoints / return city / open-jaw | Router, flights, hotels, itinerary | `utils/logistics.py` (`route_constraint`, `align_hotels_to_route`, hotel/city matching); router fallbacks | One computed route constraint block + validator; stop repeating in prose. |
| Road-trip/ring-road feasibility | Flights, hotels, itinerary | Not centrally modeled; check-then-rewrite prose only | Add lightweight route-distance/drive-time feasibility helper or explicit runtime constraint; keep one concise general policy. |
| High-altitude pacing | Hotels, itinerary | Not modeled; prose only | General pacing validator/checklist (elevation + first day) rather than examples; or runtime constraint when elevation known. |
| Arrival/departure day pacing & day-trip timing | Itinerary, quick reply | Only day count/sequential numbering validated | Deterministic schedule checks where possible (last-day transfer vs flight time, day-trip timing) with one concise policy. |
| Follow-up suggestions and image intent | Itinerary, advice | Frontend validates/uses `image_query`/`image_kind`; no backend style validator | Shared output-contract fragment. |
| Visa/seasonality advice | Flights, itinerary, quick reply | No validator | Keep concise once per output; shared fragment if needed. |
| Prompt anti-injection / treat tool data as data | Flights, hotels, itinerary system messages, etc. | System prompts in agents; redaction | Keep system-level, not repeated in every user prompt. |
| Eval-style numeric/format examples | Itinerary, weather, essentials | Backend formats/normalizes some fields | Keep only format examples where the model truly controls format; remove duplicate numeric formulas. |

### 2.3 Example-to-eval overlap (overfitting evidence)

A test (`test_prompts_and_schema_descriptions_avoid_eval_city_examples`) prevents eval
city names from appearing, but scenario examples still closely match eval tasks:

| Prompt example / rule | Matching eval task(s) |
| --- | --- |
| “full coastal ring road needing 7-8 days in a 6-day trip” (flights/hotels/itinerary) | `iceland-ring-road-6d` (6-day Iceland Ring Road) |
| High-altitude gradual ascent around 3,500 m (hotels/itinerary) | `ladakh-roadtrip-8d` |
| Mode phrase list `'by car', 'from car', 'drive', 'road only', 'no flights', 'only train'` (router/infeasible) | `drive-across-ocean-infeasible`, `paris-train-not-flight`, `delhi-varanasi-train-4d` |
| Open-jaw “fly into one city, home from another” rules | `swiss-alps-openjaw-8d` |
| Final-day day trip timing / extra night / late flight rules | `rome-add-daytrip` |
| “Make Day 2 more relaxed” example phrasing | `paris-relax-day2` |
| “$2,800 total” budget example | `paris-spring-5d` (“about $2,800 total”; showcase prompt removed from canonical suite) |
| “Switch to boutique stays under $150” example | `rome-change-hotel` (“switch us to a boutique hotel in Trastevere”) |
| “3-day weekend” / “a week” examples | multiple weekend/week-long tasks |

This does not mean the rules are wrong; many encode real product behavior. The risk is
**generalization**: the eval suite may reward memorized wording while paraphrases fail.
Any refactor should check paraphrases that were not used while writing prompts.

### 2.4 Schema/prompt duplication

The structured-output schemas pass `Field(description=...)` to the model, while the
prompt repeats many of the same field instructions (e.g. `Weather` field descriptions
vs `WEATHER_PROMPT`, `TransitInfo` fields vs `FLIGHTS_PROMPT`, `Hotel` fields vs
`HOTELS_PROMPT`, `Itinerary` fields vs `ITINERARY_PROMPT`). This duplicates tokens
and creates two places to keep consistent. Choose one authoritative source per
instruction and keep the other terse.

---

## 3. Schema, field, and state inventory

Legend:
- **KEEP-PUBLIC** — part of API/share/eval/frontend contract; keep.
- **KEEP-INTERNAL** — needed inside agents/state; keep unless architecture changes.
- **DERIVED** — can be computed from canonical fields; stop asking the LLM for a
  second copy or derive at response assembly.
- **LEGACY** — retained for older checkpoints/tests only; do not expand; remove when
  migration window allows.
- **DEAD** — no real consumer; remove.

### 3.1 Model-by-model field map (18 models)

#### `Intent` — 25 fields (KEEP-INTERNAL routing contract)
- **KEEP**: `intent_type`, `destination`, `origin`, `arrival_city`, `return_city`,
  `primary_city`, `duration_days`, `travel_dates`, `travel_start_date`,
  `travel_end_date`, `timeline_precision`, `currency_code`, `needs_flights`,
  `needs_hotels`, `needs_weather`, `needs_itinerary`, `stay_style`,
  `traveler_count`, `one_way`, `budget_amount`, `budget_scope`,
  `refinement_summary`.
- **KEEP / EVALUATE DERIVE**: `flight_search_query`, `hotel_search_query` — used as
  the Tavily query when present, but each agent already has a deterministic fallback
  query. Keep only if live eval shows better search results than deterministic queries.
- **LEGACY**: `reply_message` — router forces it to `None` for quick-reply intents;
  only a legacy fallback in `quick_reply.py` / old tests reads it.

#### `TransitOption` — 6 fields
- **KEEP**: `mode`, `duration`, `fare_range`, `operators`, `terminals`, `details`.
  Used by Flights UI and eval checks (`train_option`/`road_option`).

#### `TransitInfo` — 20 fields
- **KEEP-PUBLIC/UI/EVAL**: `origin`, `destination`, `route_type`, `primary_mode`,
  `mode_summary`, `mode_recommendation`, `departure_airport`, `arrival_airport`,
  `return_city`, `origin_to_airport_transit`, `airport_to_destination_transit`,
  `duration`, `fare_range`, `airlines`, `airports`, `train_option`, `road_option`,
  `season_tips`.
- **EVALUATE / DERIVED**: `summary` — not mapped into the frontend data model and not
  rendered in the structured UI; used by eval checks (`flights.summary` as one
  `any_of` option) and raw formatted `flight_results`. Candidate to merge into
  `mode_recommendation` or keep only for eval/raw compatibility.
- **KEEP / SURFACE OR KEEP INTERNAL**: `source` — recorded and included in raw
  `flight_results` (“Data Source: …”), parsed into frontend `flights.source`, but not
  displayed in the structured FlightBoard. Same gap exists for hotel/essentials source.

#### `Hotel` — 9 fields
- **KEEP**: `name`, `tier`, `city`, `nights`, `price_range`, `location`,
  `amenities`, `description` — all consumed by HotelDeck/print/hotel logic.
- **KEEP / SURFACE**: `source` — used to label raw `hotels` text and parsed by
  frontend, but not shown in structured UI.

#### `HotelList` — 1 field
- **KEEP-INTERNAL**: `hotels` wrapper for structured LLM output.

#### `TourPhrase` — 4 fields; `Souvenir` — 3; `CashGuidance` — 4;
`ConnectivityGuidance` — 4; `EmergencyContact` — 4
- **KEEP**: all fields render in `EssentialsPanel`; `source` on emergency contacts is
  displayed/linked. No dead fields found.

#### `Essentials` — 11 fields
- **KEEP**: `country_code`, `phrases`, `etiquette`, `souvenirs`, `cash`,
  `connectivity`, `safety`, `emergency`, `emergency_note`, `researched_on`.
- **KEEP / SURFACE**: `source` — populated by essentials agent and parsed into
  frontend, but not displayed anywhere yet (Weather does display source). Consider
  showing provenance or keeping for API/diagnostics.

#### `ImageIntent` — 2 fields (base for `Itinerary`, `Advice`)
- **KEEP**: `image_query`, `image_kind` — used by backend image resolution and
  frontend `messageImages`/App message reconstruction.

#### `ItineraryDay` — 6 fields
- **KEEP**: `day_number`, `title`, `morning`, `afternoon`, `evening`, `highlights`.

#### `BudgetItem` — 3 fields
- **KEEP**: `category` (budget reconciliation + UI), `label`, `amount`.

#### `Itinerary` — 12 direct fields (+ inherited `image_query`, `image_kind`)
- **KEEP-INTERNAL/OUTPUT**: `destination`, `duration_days`, `summary`,
  `budget_basis`, `budget_scope`, `stay_choice`, `budget_items`, `recommendations`,
  `followup_suggestions`, `days`.
- **DERIVED / REMOVE**: `duration_rationale` — only used to prefix formatted
  `itinerary_text`, not included in the public `TripPlan`; low value.
- **DERIVED / REMOVE GENERATION**: `estimated_budget` — `itinerary.py` builds
  `structured_budget` from `budget_items` via `format_budget`; `result.estimated_budget`
  is only a fallback when structured formatting yields nothing. Prompt currently asks
  for both; make `budget_items` the source of truth (keep a read fallback only).

#### `Weather` — 6 fields
- **KEEP**: `timeline`, `current_conditions`, `temperature`, `forecast_summary`,
  `packing_list`, `source` — all used by WeatherWidget/print/eval (source shown via
  provenance label).

#### `TripPlan` — 24 fields (KEEP-PUBLIC contract)
- **KEEP**: `destination_title`, `origin`, `travel_dates`, `travel_start_date`,
  `travel_end_date`, `duration_days`, `duration_label`, `currency_code`,
  `estimated_budget`, `budget_scope`, `budget_basis`, `budget_warning`,
  `traveler_count`, `one_way`, `stay_choice`, `budget_items`, `overview_summary`,
  `flights`, `hotels`, `itinerary_days`, `weather`, `recommendations`,
  `followup_suggestions`, `essentials`.
- **DERIVED (keep in payload for consumers/back-compat, stop model-facing
  duplication):** `duration_label` (from `duration_days`), `budget_warning` (from
  reconciliation), `estimated_budget` (from `budget_items` + basis/currency; still
  asserted by eval/UI).
- `stay_choice` is an internal selection hint that also reaches the public payload;
  frontend uses it to order/select hotels. Keep for now, mark as internal-ish.

#### `Advice` — 2 direct fields (+ inherited image fields)
- **KEEP**: `answer`, `followup_suggestions`, `image_query`, `image_kind`.

### 3.2 Graph state channels — duplication map

`TripState` has **30 channels**; `PlanBranchState` **27**; `PlanBranchInput` **25**.
The three TypedDicts repeat almost the same schema (maintenance risk: forgetting a
channel in `PlanBranchInput` silently drops it in the subgraph).

| Group | Channels | Status / recommendation |
| --- | --- | --- |
| Identity/control | `query`, `user_id`, `messages`, `llm_calls`, `history`, `response_type`, `answer_source`, `skip_quota` | **KEEP**. `messages` reducer needed for concurrent lanes; `answer_source` is response-level. |
| Intake | `intent` | **KEEP** as canonical routing/extraction state (also persisted in checkpoints). |
| Research results | `flight_data`, `hotel_data`, `weather_data`, `itinerary_days`, `essentials` | **KEEP** while agents need typed partial inputs for edits/retries. Note they largely duplicate `plan.flights/hotels/weather/itinerary_days/essentials` after planning completes. |
| Formatted raw text | `flights` (returned as `flight_results`; raw/print fallback; fed to itinerary), `hotels` (fed to itinerary prompt), `weather` (fed to itinerary prompt), `itinerary_text` (advice fallback + response `itinerary` fallback) | **KEEP FOR NOW**; needed as prompt context and raw/print fallback. Could later generate from structured data for display, but structured formatting is not identical. |
| Completed plan | `plan` | **KEEP** as the canonical `TripPlan` dict for response/share/persistence. |
| Plan shadow fields | `destination`, `origin`, `travel_dates`, `travel_start_date`, `travel_end_date`, `summary`, `estimated_budget`, `recommendations`, `followup_suggestions`, `essentials` | **DUPLICATE** of `plan` once finalize completes; needed mid-pipeline/legacy response assembly. Recommendation: choose `plan` as canonical after finalize; have `_build_response`/router read fallbacks from `plan`; keep only what agents need before plan creation. |
| Image fields | `image_query`, `image_kind` | Not part of `TripPlan`; carried at response/transcript turn level. **KEEP** top-level. |

Responses also repeat contract fields:
- `destination` duplicates `plan.destination_title` (used by frontend fallback/App).
- `followup_suggestions` duplicates `plan.followup_suggestions` (used by frontend).
- `flight_results` / `itinerary` raw strings are deliberate fallback/raw/print data.
- `source` maps to `answer_source`.
Keep these for compatibility, but document them as derived/legacy aliases rather than
independent sources of truth.

### 3.3 Frontend dead/unused fields

- `trip_type` / `tripType` in `frontend/src/types.ts` and `frontend/src/utils/parser.ts`
  is never emitted by the backend and never read by UI. **DEAD — remove.**
- `flights.source`, `hotels[].source`, `essentials.source` are parsed but not rendered
  in structured components (Weather source is rendered). Decide: surface provenance in
  UI or treat as API metadata.
- `Parsed*` frontend interfaces are an intentional parser/view boundary; not redundant
  with payload types.

---

## 4. Strengths to preserve during refactor

- **Typed end-to-end contract**: Pydantic validation + structured outputs are a major
  reliability asset; do not replace with loose JSON.
- **Parallel planning lanes**: flights/hotels/weather + essentials concurrent is good
  for latency; keep unless measured evidence says otherwise.
- **Provenance and fallbacks**: source labels, weather forecast/seasonal distinction,
  search fallback, budget warnings.
- **Deterministic validators/retries already built**: hotel quality retry, budget-cap
  retry/trimming, weather retry, schedule validation, route alignment. Move more rules
  here rather than adding prose.
- **Eval + E2E + axe infrastructure** is now in place; use it as the safety net.

---

## 5. Recommended refactor sequence and acceptance criteria

### Phase 2.0 — Make prompt refactoring safe (prerequisite)
- Replace exact prompt-text assertions (203 lines) with behavior/validator tests:
  - Test schema/validator enforcement (budget math, nights, city matching, flags,
    route constraints, date extraction).
  - Test agents with mocked structured LLM outputs and correction retries.
  - Keep only minimal prompt smoke checks (e.g., formatting placeholders present).
- Add **paraphrase regression coverage** (new prompts not used while writing prompt rules)
  covering: ring road shorter than needed, high altitude, rural/rail/road, open-jaw,
  day-trip final day, tight budget, missing details, non-English/typos, adversarial
  injection, multi-city, local trips.
- **Acceptance:** prompts can be reworded without breaking unit tests; behavioral
  tests + eval pass on baseline.

### Phase 2.1 — Deduplicate prompt architecture
- Extract shared fragments: currency, budget goal, route endpoints, visa/seasonal,
  output style/follow-ups/image intent, data-not-instructions safety.
- Remove from prompts rules already enforced in code (router preservation/flag
  enforcement; hotel validator duplicates; itinerary formulas recomputed in code).
- Replace destination-specific scenario essays with general decision principles;
  move concrete constraint values into a runtime block computed in code.
- Remove `reply_message` instruction; fix numbering; keep one source of truth between
  Field descriptions and prompts.
- **Target:** ~40–50% reduction in template chars/tokens with eval parity or better;
  measure per-node prompt tokens before/after.
- **Acceptance:** templates ≤ ~30–35k chars total, eval score not lower, latency/cost
  lower.

### Phase 2.2 — Move deterministic invariants and constraints into code
- Build a small runtime `TripConstraints` bundle computed from intent/state: days,
  nights, date window, route cities, currency, traveler count, budget cap/scope,
  stay style, one-way, local trip. Inject only the relevant values into prompts.
- Own in code/validators:
  - nights/day counts, budget math/formatting, currency normalization;
  - hotel count/city/nights/tier/cap checks (mostly exist);
  - route endpoint alignment (mostly exists);
  - schedule checks (day count/sequential exists; add arrival/departure day,
    final-night/return-city, day-trip timing checks where practical);
  - feasible-drive/route-time heuristics (replace ring-road/high-altitude prose with a
    helper/constraint when location data supports it).
- Use targeted correction retries with concrete violations instead of long upfront
  “never” lists.
- **Acceptance:** each moved rule has a deterministic test; prompts no longer restate
  the formula; live eval parity.

### Phase 2.3 — Schema and state cleanup
- Remove dead/derived fields: frontend `trip_type`, `duration_rationale`,
  `Itinerary.estimated_budget` generation (keep read fallback), legacy `reply_message`
  handling after migration, evaluate `TransitInfo.summary`.
- Decide `source` fields: surface in UI or keep as API metadata; document.
- Consolidate graph state around `plan` as canonical post-finalize, with legacy
  checkpoint fallback (existing `LEGACY_CHANNELS` path supports migration). Deduplicate
  `PlanBranchState`/`PlanBranchInput` definitions where possible.
- Keep public payload backward compatible for saved/shared trips and eval checks.
- **Acceptance:** every Pydantic/state field has a mapped consumer; no dead fields;
  response/share/eval contracts unchanged.

### Phase 2.4 — Context and output budgeting
- Measure/cap search context per agent (Tavily result size drives most prompt tokens).
  Keep relevant snippets, dedupe, trim boilerplate.
- For live OpenWeather forecast, evaluate deterministic formatting vs LLM call; for
  seasonal guidance keep LLM synthesis but cap context.
- Trim output tokens where possible (e.g., Weather already lean; Essentials completes
  ~1.5k tokens per plan from long research context).
- **Target:** full 6-call plan prompt tokens from ~40k toward ~25–30k (combine prompt
  and context savings), without reducing grounding.
- **Acceptance:** token/latency reduction measured; eval quality ≥ baseline; spot-check
  live plans for missing nuance.

### Phase 2.5 — Agent/model topology experiments (after prompts/schemas are clean)
- Evaluate model tiering for low-complexity nodes (router/quick-reply) only if provider
  pricing supports it; keep strong model for itinerary.
- Evaluate whether weather live-forecast synthesis needs an LLM call at all.
- Do not merge flights/hotels/weather/essentials just to reduce call count: they are
  parallel, grounded, and already fast (~8–12s full plan); measure before changing.
- **Acceptance:** quality/latency/cost comparison on eval + live matrix justifies each
  topology change.

---

## 6. Suggested immediate next slice

1. Add paraphrase regression coverage + convert one prompt-heavy test file
   (`test_quality_guards.py`) to behavior/validator tests.
2. Refactor `ITINERARY_PROMPT` first as a vertical slice: extract shared output/image/
   follow-up fragments, remove budget formulas computed in code, compress pacing/route
   rules, rely on runtime `TripConstraints` + existing/new validators.
3. Measure template size, per-node prompt tokens, completion tokens, latency, and eval
   results before/after. If parity holds, repeat for router/hotels/flights, then prune
   schema/state fields.

This sequence keeps the hard-won reliability, makes prompt changes testable, and
directly addresses the “too many examples / too many fields” concern in a measurable way.

---

## 7. Phase 2 implementation outcome (2026-12-30)

The phased refactor described above has been implemented across PRs #94?#98:

- **Prompt templates:** 59,920 ? 30,267 chars across all templates (**~49.5% smaller**), including shared `IMAGE_INTENT_RULES` and code-computed `System Constraints`.
- **Test coupling:** prompt-wording snapshot assertions were replaced with behavior/integration/validator tests; `eval/roamly-suite.json` remains the single canonical Verdict eval suite.
- **Schema/state cleanup:** removed dead frontend `trip_type`, legacy `Intent.reply_message` (keeping checkpoint fallback), and `Itinerary.duration_rationale`; unified graph state schemas on shared TypedDict bases.
- **Formal deterministic eval:** **47/47 tasks, 418/418 checks passed** on merged main; after removing the 4 public showcase prompts, the canonical 43-task suite is **43/43 tasks, 378/378 checks passed**.
- **LLM judge scoring (33 plan outputs in the canonical suite, tightened rubric):** average **3.71/5**; clarity 4.00, completeness 3.88, personalization 3.76, itinerary 3.73, grounding 3.18.
- **Follow-up quality fixes (#98):** round-trip ground transit return legs, retention of explicitly requested destination cities, per-person fare standardization, day-plan/tip consistency, and generic visa/entry guidance (no unverified named schemes).
- **Deployment smoke:** Render backend `/health` and `/api/config` healthy on Postgres; Vercel frontend 200; guest, live plan (Lisbon, 3 days), saved trip restore, and share create/read verified.

Remaining quality opportunities are primarily model-data grounding (mandatory local fees/facts when search context is thin) and deterministic overnight-base validation for long road-trip days.
