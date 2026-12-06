# Destination imagery in the conversation

Product and technical design note. Status: proposal, not implemented.

## TL;DR

Images should behave like **context**, not decoration.

- **Show a destination image once per thread, when the trip is introduced.**
  Not on every follow-up. A repeated hero image is noise, not information.
- **Show a small, topic-specific image when the conversation moves to a new
  visual subject** (a landmark, a dish, a neighbourhood, occasionally a hotel).
  One image per *idea*, not one image per message.
- **Do not show origin imagery in the chat.** Origin is logistics, not desire.
  If it appears at all, it belongs inside the transit tab as a small route card.
- **Treat entity images as a separate capability with a higher bar.** A wrong
  restaurant photo is worse than no photo. Only ship entities once we can source
  and verify them; otherwise fall back to no image.
- **Never block text on an image fetch.** Text streams first; imagery resolves
  asynchronously and quietly disappears on failure.

The core rule: **the same subject never gets a second hero image in the same
conversation.** Novelty is the signal.

## What exists today

- `backend/src/clients/destination_images.py` resolves one lead image per place
  from Wikipedia (`pageimages`) and normalises the Wikimedia thumbnail URL.
- `GET /api/destination-image?name=` exposes it. Nothing in the chat UI calls it
  yet; only the four hard-coded landing postcards are images.
- The trip plan already carries `destination`, `origin`, hotel names, day
  titles, and restaurant/landmark names inside markdown text.
- The assistant response currently has no image field. The UI has no shared
  "already shown" state.

So the backend capability is roughly 60% built. The missing parts are the
**image contract**, the **topic intent**, and the **repetition policy**.

## Product principle

A travel answer is a sequence of ideas:

1. "Here is the trip." -> establish the place visually, once.
2. "What should I eat?" -> show a dish or food street, if it adds recognition.
3. "Add Nara on Day 4." -> show Nara once, because it is a new place.
4. "Make Day 2 more relaxed." -> show nothing. The change is about pacing, not
   a place.
5. "How do I get there from Delhi?" -> show nothing in chat; transit tab owns the
   route.

An image is justified when it answers one of these:

- "What does this place look like?" (destination, landmark, neighbourhood)
- "What is this dish?" (food)
- "Which property are we talking about?" (hotel, only with reliable sourcing)

It is not justified when it merely restates the destination the user already
saw. That is the failure mode to design against.

## Behaviour matrix

| Situation | Image? | Subject | Placement | Notes |
|---|---|---|---|---|
| First plan for a destination | Yes | Destination | Plan header hero | Once per thread |
| Plan edit (add day, change hotel, change transit) | No | - | - | Same destination, already seen |
| Plan edit that introduces a new place (day trip, new city) | Yes, small | New place | Inline postcard | Only if place is genuinely new |
| Follow-up about the destination generally | No if already shown | - | - | Suppress duplicate |
| Follow-up about a new destination ("What about Lisbon?") | Yes | New destination | Inline postcard | Once |
| Food / dish / market question | Yes | Specific dish or market | Inline postcard | Kind = food |
| Landmark / neighbourhood question | Yes | Specific landmark | Inline postcard | Kind = landmark |
| Specific restaurant | Usually no | - | - | Wikipedia coverage is unreliable; wrong photo is worse than none |
| Specific hotel | Usually no | - | - | Same; use provider photos later |
| Transit / origin / "how do I get there" | No in chat | Origin | Transit tab only, if ever | Never two heroes |
| Off-topic / needs details / quick reply | No | - | - | Nothing to illustrate |
| Restored saved trip | Yes, once | Destination | Plan header hero | Reset seen-state on load |
| Share page / print | Yes | Destination | Header | Static, no dedupe needed |

## The repetition problem

This is the most important product decision.

A follow-up question like "What are the best ramen shops?" is *related to the
destination*, but it is not *about the destination as a whole*. Re-showing the
Tokyo skyline answers a question the user did not ask. Two better rules:

1. **Subject-level dedupe.** Keep a per-thread set of normalised subjects that
   have already been illustrated. Suppress a second image for the same subject.
2. **Novelty check.** Only request an image when the answer introduces a subject
   that is not in that set.

This produces the right rhythm:

- Plan 1: Tokyo hero.
- "Best ramen?" -> Ramen image (new subject).
- "More ramen near Shinjuku?" -> no image (same subject).
- "What about a day trip to Nara?" -> Nara image (new subject).
- "Make Day 2 calmer." -> no image.
- "How do I get to Nara?" -> no image in chat.

If an image fails to resolve, the subject is not marked as seen, so a later
answer can still try once. If it renders, it is marked seen immediately.

### Where the seen-state lives

Phase 1: frontend only, a `Set<string>` held in `App` and passed to message
cards. Reset on "New Trip" and when loading a saved trip. Cheap, no backend
schema change, survives only for the current browser session.

Phase 2: persist `images_shown` in the LangGraph checkpoint / trip transcript if
we want dedupe across reloads and devices. Worth doing only after the policy
proves right.

## Should we show the origin?

**No, not in the conversation.**

- The destination is the emotional subject of the trip; the origin is a
  logistical fact. Two hero images compete and confuse the hierarchy.
- For local trips, origin and destination are the same city; a second image is
  meaningless.
- For multi-city trips, "origin" may be an airport or a neighbourhood, not a
  photogenic place.
- The transit tab is the right home for origin context. A small two-up
  "origin -> destination" strip there could be lovely later, but it is a
  separate, lower-priority feature.

If we ever show origin, it should be a **thumbnail in the transit route card**,
captioned with the city name, never a hero in the chat.

## Should we show restaurants, hotels, and food?

Short answer: **food and landmarks yes, specific businesses no (for now).**

- **Food / dish / market:** high value, recognisable, and reasonably well
  covered by Wikimedia (e.g. "Ramen", "Tsukiji Outer Market", "Pav bhaji").
  Good candidate for Phase 2.
- **Landmarks / neighbourhoods:** high value and well covered. Good Phase 2.
- **Specific restaurants:** poor structured coverage, high risk of the wrong
  photo, and licensing is murkier. Do not use Wikipedia lead images for this.
  A restaurant needs a provider photo (Google Places, Tripadvisor, Yelp) with a
  clear attribution and a stable image URL. That is a separate integration.
- **Specific hotels:** same. Use the booking provider's photo only when we have
  a verified property match. Never show a generic city photo labelled as the
  hotel.

The safe failure mode is **no image**, not a plausible but wrong one.

## Sourcing and quality

Phase 1 uses the existing Wikipedia/Commons resolver. It is license-safe and
free, but it has limits:

- one lead image per article, not a gallery;
- lead images can be maps, flags, coats of arms, or logos;
- hotlinking Wikimedia is acceptable for a demo, not ideal at scale;
- every image needs attribution.

Quality guards to add:

- reject thumbnail URLs whose filenames contain `flag`, `coat_of_arms`, `map`,
  `logo`, `seal`, `icon`, or `.svg`;
- prefer landscape images when dimensions are available;
- keep a negative cache so a bad lookup is not retried every turn;
- caption honestly: "Tokyo · photo via Wikimedia Commons", not "your hotel".

For production, move to a licensed provider (Unsplash/Pexels for atmosphere,
Google Places/Tripadvisor for properties) behind the same `ImageRef` contract.
The UI should not care which provider won.

## Contract

Keep the image resolver behind one shape so providers can change later.

```jsonc
{
  "subject": "Tokyo",
  "kind": "destination",        // destination | landmark | food | hotel | origin
  "url": "https://.../800px-...",
  "alt": "Tokyo skyline at dusk",
  "credit": "Wikimedia Commons",
  "credit_url": "https://commons.wikimedia.org/wiki/File:...",
  "width": 800,
  "height": 533
}
```

The assistant response can carry **intent**, not the fetched image:

```jsonc
{
  "image_query": "Ramen",       // concise visual subject, or null
  "image_kind": "food"          // drives UI treatment and policy
}
```

Reasons to return the query instead of the bytes/URL:

- text is never blocked by a slow image lookup;
- the client can skip the request when the subject was already shown;
- the client can cache and retry independently;
- the same contract works for future providers and galleries.

For plans, the subject is the plan destination, so no extra LLM field is
needed. For advice, the advice model should emit `image_query` and `image_kind`
as part of its structured output.

### Proposed `Advice` model additions

```python
image_query: Optional[str] = Field(
    default=None,
    description="A short, concrete visual subject (place, landmark, dish, or "
                "market) that best illustrates this answer, e.g. 'Ramen', "
                "'Senso-ji', 'Tsukiji Outer Market'. Null if no clear subject.",
)
image_kind: Literal["destination", "landmark", "food", "hotel", "none"] = "none"
```

Validation: drop queries that are questions, longer than ~60 chars, or contain
instruction-like text. Normalise whitespace. If the model is unsure, return
`null` / `none`.

### Endpoint evolution

Keep `GET /api/destination-image?name=` for compatibility, and add `credit_url`
to its response. Later, add:

```text
GET /api/place-image?name=<subject>&kind=<kind>
```

with the full `ImageRef` shape. A `limit`/gallery variant can come after the
one-image policy is validated.

## Architecture options

### A. Client-lazy (recommended for Phase 1)

1. Backend returns `image_query` / `image_kind` with the answer.
2. Frontend checks the subject against the per-thread seen-set.
3. If new, it calls the image endpoint and renders the image when it arrives.
4. Text appears immediately; a missing image is invisible.

Pros: no added chat latency, easy dedupe, easy to disable. Cons: a small visual
pop-in; one extra request per new subject.

### B. Server-inline

Resolve the image during the graph run and include the URL in the response.

Pros: no pop-in, single round trip. Cons: adds up to 6 seconds to a slow path;
caches must be warm; image failures become answer failures unless carefully
isolated.

Recommendation: **A now, with an optional prefetch for the plan destination**
(which is known before the itinerary finishes). The prefetch can run in parallel
with the research agents and be included in the final plan payload, so the main
plan hero is instant without delaying the answer.

### C. Full gallery

Multiple images per destination (neighbourhoods, food, landmarks) would need a
Commons search API, ranking, and a much stronger quality filter. This is a
different feature with a different cost profile. Do it after the one-image
policy is proven.

## UI placement

- **Plan header (`TripHeader`)**: a bleed-to-edge 16:9 or 3:1 band above the
  title, with a subtle gradient and an attribution pill. Only on the first plan
  of a thread.
- **Conversational answer**: a compact "postcard" at the bottom of the answer
  card, above the follow-up suggestions. Avoid pushing the text the user is
  reading. On desktop it can sit beside the text if the card is wide enough;
  bottom is simpler and more robust.
- **Entity thumbnails**: not inline in markdown. Add a structured image strip
  under the answer, capped at 3, with captions. Inline markdown images are hard
  to control, style, attribute, and de-duplicate.
- **Trip tabs**: destination image can reappear in the overview tab as a small
  thumbnail; that is a different surface, not a chat repetition.

Details:

- fixed aspect ratio (`aspect-[16/9]`) to avoid layout shift;
- `loading="lazy"`, `decoding="async"`, `object-cover`;
- `onError` hides the image and leaves a typographic fallback;
- alt text that describes the place, not "destination image";
- caption + attribution link, `target="_blank"` with `rel="noopener"`;
- no image behind text unless contrast is tested.

## Failure and edge cases

- **No Wikipedia article** -> no image. Do not substitute a generic stock photo.
- **Flag/map/logo** -> reject via filename guard.
- **Slow lookup** -> client timeout, then no image; text unaffected.
- **Image 404/hotlink blocked** -> hide, remove from seen so it can retry later.
- **Same subject in two messages** -> first successful render wins.
- **Restored transcript** -> reset seen, show the first plan hero only.
- **Off-topic / needs details** -> no image fields.
- **Local trip (origin == destination)** -> one destination image, no origin.
- **Multi-city trip** -> use the primary city for the hero; later day-trip
  places can appear as new subjects.
- **Privacy** -> loading Wikimedia images reveals the destination to Wikimedia;
  acceptable for this product, but note it in the privacy copy if needed.

## Phased plan

### Phase 1 - destination, once (smallest useful slice)

1. Add `credit_url` to the image endpoint.
2. Frontend `getPlaceImage(name)` + module cache.
3. `TripHeader` optional hero image.
4. Per-thread seen-set in `App`; reset on new/load.
5. Plan responses use `destination_title` as the subject.
6. No advice images yet, so no LLM change.

This proves the placement, caching, and dedupe with almost no risk.

### Phase 2 - topic-aware advice images

1. Add `image_query` / `image_kind` to `Advice` and the prompt.
2. Return them through `runner` and the API types.
3. Render a compact postcard for new food/landmark/destination subjects.
4. Add filename quality guards and negative caching.
5. Add tests for the model coercion and the seen-set logic.

### Phase 3 - entity imagery

1. Choose a provider (Google Places / Tripadvisor / Unsplash) and key.
2. Match hotels/restaurants to provider IDs; never use fuzzy Wikipedia lookup.
3. Render 1-3 entity thumbnails with attribution.
4. Gate behind a flag until match quality is measured.

### Phase 4 - origin and galleries (only if data says so)

- Origin thumbnail inside the transit route card.
- Optional 2-3 image destination gallery.
- Server-side prefetch and persisted seen-state if pop-in or repeat issues
  remain.

## Decisions needed

1. Is "once per subject per thread" the right repetition rule, or should the
   user be able to tap "show photo" to reveal it again?
2. Do we want images in chat at all for hotel/restaurant questions, or keep chat
   visual only for places/food and leave properties to the Stays tab?
3. Is Wikimedia acceptable for launch, or do we need a licensed provider before
   showing user-facing travel imagery?
4. Should the plan hero be a single image (Phase 1) or a 3-image collage from
   the start?

My default answers: yes, places/food only in chat, Wikimedia for the demo, one
hero first.

## Phase 1 implementation status

Implemented in this worktree:

- `GET /api/destination-image` now returns `alt`, `credit`, and `credit_url`
  alongside `image`, and rejects flags/maps/logos in the resolver.
- `PlaceImage` renders the hero with a fade-in, honest caption, and a quiet
  fallback when the file cannot load.
- `TripHeader` accepts an optional `heroImage`; `ResultsViewer`,
  `AssistantMessageCard`, `SharedTripPage`, and `PrintablePlan` pass one through.
- `App` derives which plan message owns each destination photo by walking the
  transcript in order. The first plan per destination gets the hero; later
  refinements do not. This makes the dedupe deterministic without shared mutable
  state or timing races.
- `useDestinationImage` + `loadDestinationImage` keep one in-flight/result
  promise per normalised subject and drop failed lookups so a later turn can
  retry.
- Tests cover URL normalisation, attribution URLs, quality rejection, cache
  dedupe, and retry after a failed lookup.

Still open: topic-aware advice images (`image_query` / `image_kind`), entity
photos, origin imagery, and server-side prefetch.
