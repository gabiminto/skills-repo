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


if __name__ == "__main__":
    unittest.main()
