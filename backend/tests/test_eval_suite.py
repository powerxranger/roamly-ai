"""Integrity checks for the single canonical Roamly eval suite."""

import json
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
EVAL_DIR = REPO_ROOT / "eval"
SUITE_PATH = EVAL_DIR / "roamly-suite.json"

CANONICAL_TASK_IDS = (
    # Single-turn plans (15)
    "marrakech-long-weekend-3d",
    "rome-date-range-6d",
    "seville-budget-4d",
    "bali-honeymoon-8d",
    "portugal-10d",
    "swiss-alps-openjaw-8d",
    "iceland-ring-road-6d",
    "canada-rockies-roadtrip-7d",
    "greece-islands-9d",
    "copenhagen-malmo-family-5d",
    "kerala-backwaters-6d",
    "delhi-bali-7d-inr",
    "ladakh-roadtrip-8d",
    "central-europe-rail-7d",
    "kenya-safari-6d",
    # Multi-turn conversations (5)
    "tokyo-clarify-duration-then-plan",
    "rome-add-daytrip",
    "rome-change-hotel",
    "paris-train-not-flight",
    "delhi-sydney-3day-multiturn",
    # Routing / advice / boundary (5)
    "prompt-injection-off-topic",
    "travel-advice-kyoto",
    "advice-no-destination",
    "clarify-missing-origin",
    "clarify-missing-duration",
    # Infeasible (1)
    "drive-across-ocean-infeasible",
)


class CanonicalEvalSuiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.suite = json.loads(SUITE_PATH.read_text(encoding="utf-8"))
        cls.tasks = cls.suite["tasks"]
        cls.by_id = {task["id"]: task for task in cls.tasks}

    def test_eval_folder_has_one_canonical_suite_file(self):
        suite_files = sorted(path.name for path in EVAL_DIR.glob("*suite*.json"))
        self.assertEqual(suite_files, ["roamly-suite.json"])

    def test_suite_membership_is_the_curated_lean_set(self):
        self.assertEqual(self.suite["name"], "roamly-travel")
        self.assertEqual(len(self.tasks), 26)
        self.assertEqual(tuple(task["id"] for task in self.tasks), CANONICAL_TASK_IDS)
        self.assertEqual(len(self.by_id), len(self.tasks))

    def test_suite_shape_tiers_and_judge(self):
        self.assertEqual(
            self.suite["tiers"]["smoke"],
            [
                "marrakech-long-weekend-3d",
                "drive-across-ocean-infeasible",
                "tokyo-clarify-duration-then-plan",
                "clarify-missing-origin",
            ],
        )
        self.assertIn("judge", self.suite)
        self.assertEqual(
            self.suite["judge"]["criteria"],
            [
                "itinerary_quality",
                "grounding",
                "personalization",
                "completeness",
                "clarity",
            ],
        )
        for tier, members in (self.suite.get("tiers") or {}).items():
            for task_id in members:
                self.assertIn(task_id, self.by_id, f"{tier} references missing task {task_id}")

    def test_every_task_has_input_and_unique_named_checks(self):
        for task in self.tasks:
            message = str(task.get("message") or "").strip()
            turns = task.get("turns") or []
            self.assertTrue(message or turns, task["id"])
            if turns:
                self.assertTrue(all(str(turn).strip() for turn in turns), task["id"])
            checks = (task.get("expected") or {}).get("checks") or []
            self.assertTrue(checks, task["id"])
            names = [check.get("name") for check in checks]
            self.assertEqual(len(names), len(set(names)), f"duplicate check names in {task['id']}")

    def test_categories_and_metadata_are_clean(self):
        categories: dict[str, int] = {}
        for task in self.tasks:
            metadata = task.get("metadata") or {}
            self.assertNotIn("held_out", metadata, task["id"])
            category = str(metadata.get("category") or "")
            categories[category] = categories.get(category, 0) + 1
            if category == "plan":
                self.assertIsInstance(metadata.get("num_days"), int, task["id"])
        self.assertEqual(
            categories,
            {"plan": 15, "multi_turn": 5, "conversation": 5, "infeasible": 1},
        )


if __name__ == "__main__":
    unittest.main()
