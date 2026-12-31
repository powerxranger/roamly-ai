"""Integrity checks for the single canonical Roamly eval suite."""

import json
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
EVAL_DIR = REPO_ROOT / "eval"
SUITE_PATH = EVAL_DIR / "roamly-suite.json"


class CanonicalEvalSuiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.suite = json.loads(SUITE_PATH.read_text(encoding="utf-8"))
        cls.tasks = cls.suite["tasks"]
        cls.by_id = {task["id"]: task for task in cls.tasks}

    def test_eval_folder_has_one_canonical_suite_file(self):
        suite_files = sorted(path.name for path in EVAL_DIR.glob("*suite*.json"))
        self.assertEqual(suite_files, ["roamly-suite.json"])

    def test_suite_shape_and_task_count(self):
        self.assertEqual(self.suite["name"], "roamly-travel")
        self.assertEqual(len(self.tasks), 50)
        self.assertEqual(len(self.by_id), len(self.tasks))
        self.assertEqual(
            self.suite["tiers"]["smoke"],
            [
                "rome-weekend-3d",
                "iceland-ring-road-6d",
                "tokyo-clarify-then-plan",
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

    def test_tiers_reference_existing_tasks(self):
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
            {"plan": 34, "conversation": 6, "multi_turn": 8, "infeasible": 2},
        )

    def test_merged_plan_tasks_are_present(self):
        for task_id in (
            "blue-ridge-roadtrip-5d",
            "norway-fjords-6d",
            "lisbon-sintra-4d",
            "queenstown-7d",
            "central-europe-rail-7d",
            "azores-6d",
            "kenya-safari-6d",
        ):
            self.assertIn(task_id, self.by_id)


if __name__ == "__main__":
    unittest.main()
