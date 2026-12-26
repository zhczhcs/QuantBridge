import json
import unittest
import sqlite3
from pathlib import Path
from quantbridge.screen import screen
from quantbridge.fixtures import fixture, database, CODES
from quantbridge.security_screen import reader
from quantbridge.decision_brief import summarize_snapshot, screen_value
from quantbridge.replay import replay


class ScreenTests(unittest.TestCase):
    def test_rolling_window(self):
        row = next(r for r in screen({})["items"] if r["name"] == "AURX")
        check = row["checks"][1]
        self.assertEqual(check["volume_shares"], 110700)
        self.assertEqual(check["mean_volume_shares"], 68640)
        self.assertAlmostEqual(check["actual"], 100 * 110700 / 68640)

    def test_partial_truth(self):
        a = replay(24)["variants"]

        def status(key, name):
            return next(r["status"] for r in a[key]["rows"] if r["symbol"] == name)

        self.assertEqual(status("all-1", "JUNO"), "unknown")
        self.assertEqual(status("any-1", "JUNO"), "match")
        self.assertEqual(status("any-1", "LUMA"), "unknown")
        self.assertGreater(screen({"slot": 1})["not_matched"], 0)
        self.assertEqual(screen({"slot": 2})["conditions"][1]["covered"], 0)

    def test_gap_leaves_window(self):
        for i, available in [(14, False), (15, True)]:
            rows = replay(i)["variants"]["all-1"]["rows"]
            self.assertEqual(
                next(r for r in rows if r["symbol"] == "ELMR")["rvol"] is not None,
                available,
            )

    def test_local_readonly_and_capture_time(self):
        with fixture(24) as (root, now):
            with reader(root.parent / "live_minutes.db") as db:
                with self.assertRaises(sqlite3.OperationalError):
                    db.execute("DELETE FROM bars")
            before = screen({}, folder=root.parent, now=now)
            with database(root.parent, "live_minutes.db") as db:
                db.execute(
                    "UPDATE bar_value_seen SET captured_at=? WHERE code=? AND ts LIKE '%11:30:00'",
                    ("2026-06-12T11:31:00+08:00", CODES["AURX"]),
                )
            after = screen({}, folder=root.parent, now=now)
            self.assertEqual(before["matched"], after["matched"] + 1)
            self.assertEqual(before["unknown"] + 1, after["unknown"])

    def test_daily_and_ma(self):
        for field, op, value, count in [
            ("daily_relative_volume", "gte", "5:90", 12),
            ("above_min5_ma20", "eq", "true", 10),
        ]:
            condition = dict(field=field, op=op, value=screen_value(field, value))
            self.assertEqual(
                screen({"conditions": [condition]})["conditions"][0]["covered"], count
            )

    def test_page(self):
        a = screen({"conditions": [], "limit": 3})
        b = screen({"conditions": [], "offset": a["next_offset"]})
        self.assertEqual(a["items"] + b["items"], screen({"conditions": []})["items"])

    def test_reject(self):
        for args in [
            {"slot": True},
            {"data_dir": "."},
            {"market": "US"},
            {"conditions": [{"field": "private", "op": "eq", "value": 1}]},
        ]:
            with self.assertRaises(ValueError):
                screen(args)

    def test_snapshot(self):
        data = {
            "items": [{"close": 12, "is_final": True}, {"close": 13, "is_final": False}]
        }
        out = summarize_snapshot(
            {"sections": {"minute_bars": {"data": data}, "account": {"id": 42}}}
        )
        self.assertEqual(out["minute_bars"]["last_final_bar"]["close"], 12)
        self.assertNotIn("account", out)

    def test_static_export(self):
        js = (Path(__file__).resolve().parents[1] / "docs" / "replay.js").read_text(
            "utf8"
        )
        frames = json.loads(js.removeprefix("const frames=").strip().removesuffix(";"))
        self.assertEqual(len(frames), 24)
        for i, frame in enumerate(frames, 1):
            self.assertEqual(frame, replay(i))
            for v in frame["variants"].values():
                for label, key in [
                    ("match", "matched"),
                    ("miss", "not_matched"),
                    ("unknown", "unknown"),
                ]:
                    self.assertEqual(
                        sum(r["status"] == label for r in v["rows"]), v["response"][key]
                    )
