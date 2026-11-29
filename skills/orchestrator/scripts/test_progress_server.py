import json
import runpy
import tempfile
import unittest
from pathlib import Path


SERVER = runpy.run_path(str(Path(__file__).with_name("progress-server.py")))


class RecentWavesTests(unittest.TestCase):
    def test_sorts_by_instant_before_limiting_and_keeps_restart_ties(self):
        waves = [
            {"wave": 12, "ts": "2026-11-26T04:00:00-08:00", "commit_subject": "Latest"},
            {"wave": 13, "ts": "2026-11-26T10:00:00Z"},
            {"wave": 1, "ts": "2026-11-26T11:00:00Z"},
            {"wave": 2, "ts": "2026-11-26T12:00:00+01:00"},
            {"wave": 3, "ts": "invalid"},
        ]
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / "metrics.jsonl").write_text(
                "\n".join([json.dumps(waves[0]), "malformed", *map(json.dumps, waves[1:])])
            )
            recent = SERVER["wave_metrics"](root, limit=3, newest_first=True)

        self.assertEqual([wave["wave"] for wave in recent], [12, 2, 1])
        self.assertEqual(recent[0]["ts_iso"], "2026-11-26T12:00:00.000+00:00")
        self.assertEqual(recent[0]["commit_subject"], "Latest")


class DelayedRequestsTests(unittest.TestCase):
    def test_create_edit_delete_unread_and_lock_after_read_receipt(self):
        with tempfile.TemporaryDirectory() as name:
            run_dir = Path(name)
            r1 = SERVER["create_delayed_request"](run_dir, "Fix mobile drawer", "reply")
            r2 = SERVER["create_delayed_request"](run_dir, "Run full lint", "complete_only")
            self.assertEqual(r1["status"], "pending")
            self.assertIsNone(r1["viewed_at"])

            # Unread messages can be edited and deleted
            edited = SERVER["edit_delayed_request"](run_dir, r1["id"], text="Fix iOS safe area", response_mode="complete_only")
            self.assertEqual(edited["text"], "Fix iOS safe area")
            self.assertEqual(edited["response_mode"], "complete_only")
            deleted = SERVER["delete_delayed_request"](run_dir, r2["id"])
            self.assertEqual(deleted["id"], r2["id"])

            # One-way read receipt marks pending -> viewed and locks edit/delete
            active = SERVER["mark_requests_viewed"](run_dir, "gemini (W4)")
            self.assertEqual(len(active), 1)
            self.assertEqual(active[0]["status"], "viewed")
            self.assertEqual(active[0]["viewed_by"], "gemini (W4)")
            self.assertIsNotNone(active[0]["viewed_at"])

            with self.assertRaises(PermissionError):
                SERVER["edit_delayed_request"](run_dir, r1["id"], text="Too late")
            with self.assertRaises(PermissionError):
                SERVER["delete_delayed_request"](run_dir, r1["id"])

            # Model-facing inbox never leaks read receipt metadata
            inbox_md = (run_dir / "pending-user-requests.md").read_text(encoding="utf-8")
            self.assertIn("Fix iOS safe area", inbox_md)
            self.assertNotIn("viewed_at", inbox_md)
            self.assertNotIn("viewed_by", inbox_md)
            self.assertNotIn("read receipt", inbox_md.lower())

            # Resolving complete_only clears reply and removes from pending inbox
            done = SERVER["resolve_delayed_request"](run_dir, r1["id"], response="ignored", responder="gemini")
            self.assertEqual(done["status"], "completed")
            self.assertIsNone(done["response"])
            self.assertFalse((run_dir / "pending-user-requests.md").exists())

    def test_reply_mode_preserves_model_response(self):
        with tempfile.TemporaryDirectory() as name:
            run_dir = Path(name)
            r = SERVER["create_delayed_request"](run_dir, "Summarize test coverage", "reply")
            done = SERVER["resolve_delayed_request"](run_dir, r["id"], response="All 14 tests passing.", responder="sol")
            self.assertEqual(done["status"], "completed")
            self.assertEqual(done["response"], "All 14 tests passing.")
            self.assertEqual(done["completed_by"], "sol")


if __name__ == "__main__":
    unittest.main()
