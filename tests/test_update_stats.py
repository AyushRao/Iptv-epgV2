import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import update_stats as us  # noqa: E402


class TestUpdateStats(unittest.TestCase):
    def _sample_releases(self, ww_ts: str, ww_n: int, jio_ts: str, jio_n: int) -> list[dict]:
        return [
            {
                "tag_name": "Worldwide",
                "assets": [
                    {"name": "worldwide.xml.gz", "updated_at": ww_ts, "download_count": ww_n},
                    {"name": "manifest.json", "updated_at": ww_ts, "download_count": 999},
                ],
            },
            {
                "tag_name": "EpgForGo",
                "assets": [
                    {"name": "epg.xml.gz", "updated_at": jio_ts, "download_count": jio_n},
                    {"name": "unknown.bin", "updated_at": jio_ts, "download_count": 50},
                ],
            },
        ]

    def test_seed_then_same_cycle_then_clobber(self) -> None:
        t0 = dt.datetime(2026, 12, 31, 11, 45, tzinfo=dt.timezone.utc)
        s1 = us.merge_release_stats(
            None,
            self._sample_releases("2026-12-31T05:30:00Z", 15, "2026-12-31T05:30:10Z", 5),
            t0,
        )
        # manifest.json and unknown.bin are ignored
        self.assertEqual(s1["total_fetches"], 20)
        self.assertEqual(s1["totals"]["worldwide"], 15)
        self.assertEqual(s1["totals"]["jiotv"], 5)
        self.assertEqual(s1["started_at_utc"], "2026-12-31T05:30:00Z")
        self.assertEqual(len(s1["history"]), 1)

        # Same updated_at (no clobber) -> only incremental delta added
        t1 = t0 + dt.timedelta(hours=1)
        s2 = us.merge_release_stats(
            s1,
            self._sample_releases("2026-12-31T05:30:00Z", 18, "2026-12-31T05:30:10Z", 5),
            t1,
        )
        self.assertEqual(s2["total_fetches"], 23)
        self.assertEqual(s2["totals"]["worldwide"], 18)
        self.assertEqual(s2["history"][-1]["delta_total"], 3)

        # After --clobber (new updated_at) -> full new count added
        t2 = t1 + dt.timedelta(hours=12)
        s3 = us.merge_release_stats(
            s2,
            self._sample_releases("2026-12-31T17:30:00Z", 7, "2026-12-31T17:30:10Z", 4),
            t2,
        )
        self.assertEqual(s3["total_fetches"], 34)
        self.assertEqual(s3["totals"]["worldwide"], 25)
        self.assertEqual(s3["totals"]["jiotv"], 9)
        self.assertEqual(s3["history"][-1]["delta_total"], 11)

    def test_history_capped(self) -> None:
        state = None
        for i in range(65):
            now = dt.datetime(2026, 12, 1, 0, 0, tzinfo=dt.timezone.utc) + dt.timedelta(hours=12 * i)
            ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")
            state = us.merge_release_stats(state, self._sample_releases(ts, 1, ts, 1), now)
        self.assertEqual(len(state["history"]), us.MAX_HISTORY)
        self.assertEqual(state["total_fetches"], 130)


if __name__ == "__main__":
    unittest.main()
