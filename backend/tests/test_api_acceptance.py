"""HTTP acceptance tests for the public API surface."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

import main
from src.db import trips as trips_db
from src.utils.rate_limit import planning_limiter


def _plan():
    return {
        "destination_title": "Jaipur",
        "origin": "Delhi",
        "duration_label": "3 Days",
        "estimated_budget": "₹12,000",
        "currency_code": "INR",
        "overview_summary": "Forts, bazaars, and food.",
        "budget_items": [
            {"category": "stays", "label": "stays", "amount": 2400.0},
            {"category": "food", "label": "food", "amount": 1500.0},
        ],
        "followup_suggestions": [],
    }


class ApiAcceptanceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        await trips_db.close_trips_db()
        await trips_db.init_trips_db(str(Path(self.tmp.name) / "trips.sqlite"))
        await main.message_limiter.reset()
        await main.image_limiter.reset()
        await planning_limiter.reset()
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app),
            base_url="http://test",
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        await trips_db.close_trips_db()
        await main.message_limiter.reset()
        await main.image_limiter.reset()
        await planning_limiter.reset()
        self.tmp.cleanup()

    async def _guest(self) -> dict[str, str]:
        response = await self.client.post("/api/guest")
        self.assertEqual(response.status_code, 200)
        token = response.json()["token"]
        return {"Authorization": f"Bearer {token}"}

    async def test_guest_auth_and_ownership_boundaries(self):
        headers = await self._guest()
        other_headers = await self._guest()

        self.assertEqual((await self.client.get("/api/trips")).status_code, 401)
        self.assertEqual(
            (
                await self.client.get(
                    "/api/trips", headers={"Authorization": "Bearer nope"}
                )
            ).status_code,
            401,
        )
        listed = await self.client.get("/api/trips", headers=headers)
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json(), {"success": True, "trips": []})

        # Another valid guest cannot read a trip it does not own.
        await trips_db.save_trip_from_result(
            {
                "thread_id": "owned-thread",
                "query": "Plan Jaipur",
                "answer": "Here.",
                "plan": _plan(),
                "response_type": "plan",
                "llm_calls": 2,
            },
            "usr_owner",
        )
        other = await self.client.get("/api/trips/owned-thread", headers=other_headers)
        self.assertEqual(other.status_code, 404)

    async def test_sse_plan_persists_and_share_lifecycle_round_trips(self):
        headers = await self._guest()
        plan = _plan()

        async def fake_stream(user_input, thread_id=None, user_id=None, **kwargs):
            resolved = thread_id or "thread-http"
            yield {"event": "start", "thread_id": resolved}
            yield {
                "event": "node_complete",
                "node": "router",
                "intent_type": "new_trip",
                "needs_flights": True,
                "needs_hotels": True,
                "needs_weather": True,
                "needs_itinerary": True,
                "needs_essentials": True,
            }
            result = {
                "success": True,
                "thread_id": resolved,
                "response_type": "plan",
                "query": user_input,
                "answer": "Here is your Jaipur plan.",
                "plan": plan,
                "destination": "Jaipur",
                "flight_results": "train",
                "itinerary": "Day 1",
                "followup_suggestions": [],
                "image_query": None,
                "image_kind": "none",
                "llm_calls": 3,
            }
            await trips_db.save_trip_from_result(result, user_id)
            yield {"event": "complete", "result": result}

        with patch("main.stream_travel_agent", new=fake_stream):
            response = await self.client.post(
                "/api/travel/stream",
                headers=headers,
                json={"message": "Plan Jaipur from Delhi"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("text/event-stream"))
        events = [
            json.loads(line.removeprefix("data: ").strip())
            for line in response.text.splitlines()
            if line.startswith("data: ")
        ]
        self.assertEqual(events[0]["event"], "start")
        self.assertEqual(events[-1]["event"], "complete")
        self.assertEqual(events[-1]["result"]["thread_id"], "thread-http")

        trip_response = await self.client.get(
            "/api/trips/thread-http", headers=headers
        )
        self.assertEqual(trip_response.status_code, 200)
        trip = trip_response.json()["trip"]
        self.assertEqual(trip["plan"]["destination_title"], "Jaipur")
        self.assertEqual(len(trip["messages"]), 2)

        # Browser JSON.stringify turns whole floats into integers; sharing must
        # still match the stored snapshot.
        browser_plan = json.loads(json.dumps(plan))
        browser_plan["budget_items"][0]["amount"] = 2400
        browser_plan["budget_items"][1]["amount"] = 1500
        share_payload = {"plan": browser_plan}

        first = await self.client.post(
            "/api/trips/thread-http/share", headers=headers, json=share_payload
        )
        self.assertEqual(first.status_code, 200)
        token = first.json()["share_token"]

        repeat = await self.client.post(
            "/api/trips/thread-http/share", headers=headers, json=share_payload
        )
        self.assertEqual(repeat.json()["share_token"], token)

        public = await self.client.get(f"/api/share/{token}")
        self.assertEqual(public.status_code, 200)
        shared = public.json()["trip"]
        self.assertEqual(shared["plan"]["destination_title"], "Jaipur")
        self.assertNotIn("thread_id", shared)
        self.assertNotIn("user_id", shared)
        self.assertNotIn("messages", shared)

        listed = await self.client.get(
            "/api/trips/thread-http/share", headers=headers
        )
        self.assertEqual([link["token"] for link in listed.json()["links"]], [token])

        other_headers = await self._guest()
        forbidden = await self.client.post(
            "/api/trips/thread-http/share", headers=other_headers, json=share_payload
        )
        self.assertEqual(forbidden.status_code, 404)

        revoked = await self.client.delete(
            f"/api/trips/thread-http/share/{token}", headers=headers
        )
        self.assertEqual(revoked.status_code, 200)
        self.assertEqual((await self.client.get(f"/api/share/{token}")).status_code, 404)

        token2 = (
            await self.client.post(
                "/api/trips/thread-http/share", headers=headers, json=share_payload
            )
        ).json()["share_token"]
        deleted = await self.client.delete("/api/trips/thread-http", headers=headers)
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(
            (await self.client.get(f"/api/share/{token2}")).status_code, 404
        )

    async def test_empty_message_and_length_validation_do_not_consume_quota(self):
        headers = await self._guest()

        empty = await self.client.post(
            "/api/travel", headers=headers, json={"message": "   "}
        )
        self.assertEqual(empty.status_code, 400)
        self.assertFalse(
            any(str(key).startswith("message-") for key in main.message_limiter._hits)
        )

        too_long = await self.client.post(
            "/api/travel",
            headers=headers,
            json={"message": "x" * (main.MAX_TRAVEL_MESSAGE_CHARS + 1)},
        )
        self.assertEqual(too_long.status_code, 422)
        self.assertFalse(
            any(str(key).startswith("message-") for key in main.message_limiter._hits)
        )

    async def test_destination_image_endpoint_is_throttled(self):
        lookup = AsyncMock(return_value=None)
        with patch.object(main, "RATE_LIMIT_ENABLED", True), patch.object(
            main, "RATE_LIMIT_IMAGE_REQUESTS", 1
        ), patch.object(main, "RATE_LIMIT_IMAGE_WINDOW", 60), patch(
            "main.fetch_destination_image_details", new=lookup
        ):
            first = await self.client.get("/api/destination-image?name=Jaipur")
            second = await self.client.get("/api/destination-image?name=Jaipur")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 429)
        self.assertEqual(lookup.await_count, 1)

    async def test_stream_error_event_shape(self):
        headers = await self._guest()

        async def failing_stream(**_kwargs):
            raise RuntimeError("provider returned 429")
            yield {}  # pragma: no cover

        with patch("main.stream_travel_agent", new=failing_stream):
            response = await self.client.post(
                "/api/travel/stream",
                headers=headers,
                json={"message": "Plan a trip"},
            )
        payload = json.loads(
            next(
                line.removeprefix("data: ").strip()
                for line in response.text.splitlines()
                if line.startswith("data: ")
            )
        )
        self.assertEqual(payload["event"], "error")
        self.assertEqual(payload["status_code"], 429)
        self.assertIn("AI rate limit", payload["error"])

    async def test_destination_image_null_then_success(self):
        image = {
            "url": "https://example.com/jaipur.jpg",
            "alt": "Jaipur",
            "credit": "Wikimedia Commons",
            "credit_url": "https://commons.wikimedia.org/wiki/File:Jaipur.jpg",
        }
        lookup = AsyncMock(side_effect=[None, image])
        with patch("main.fetch_destination_image_details", new=lookup):
            first = await self.client.get("/api/destination-image?name=Jaipur")
            second = await self.client.get("/api/destination-image?name=Jaipur")

        self.assertIsNone(first.json()["image"])
        self.assertEqual(second.json()["image"], image["url"])
        self.assertEqual(second.json()["credit"], "Wikimedia Commons")

    async def test_eval_endpoint_requires_key_over_http(self):
        payload = {"input": {"message": "Plan Kyoto"}}
        with patch.object(main, "EVAL_API_KEY", "secret-key"):
            missing = await self.client.post("/api/eval", json=payload)
            wrong = await self.client.post(
                "/api/eval", json=payload, headers={"X-Eval-Key": "wrong"}
            )
        self.assertEqual(missing.status_code, 401)
        self.assertEqual(wrong.status_code, 401)

        with patch.object(main, "EVAL_API_KEY", ""):
            unconfigured = await self.client.post("/api/eval", json=payload)
        self.assertEqual(unconfigured.status_code, 503)

        with patch.object(main, "EVAL_API_KEY", "secret-key"), patch(
            "main.run_eval", new=AsyncMock(return_value={"output": "ok"})
        ):
            ok = await self.client.post(
                "/api/eval",
                json=payload,
                headers={"X-Eval-Key": "secret-key"},
            )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json(), {"output": "ok"})


if __name__ == "__main__":
    unittest.main()
