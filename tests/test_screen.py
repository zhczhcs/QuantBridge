import json
import unittest
from dataclasses import replace
from pathlib import Path
from threading import Thread
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer

from quantbridge.feed import sample
from quantbridge.screen import screen
from quantbridge.__main__ import Handler


def symbol(result, name):
    return next(row for row in result["rows"] if row["symbol"] == name)


class ScreenTests(unittest.TestCase):
    def test_partition_and_causes(self):
        r = screen({})
        self.assertEqual(r["counts"], {"match": 3, "miss": 6, "unknown": 3})
        for name, reason in [
            ("ELMR", "gap_in_session"),
            ("JUNO", "incomplete_history"),
            ("LUMA", "missing_current_bar"),
        ]:
            item = symbol(r, name)
            self.assertEqual(item["issues"], [reason])
            self.assertIsNone(item["rvol"])

    def test_unit_invariance(self):
        feed = [replace(b, volume=b.shares, unit="shares") for b in sample()]
        self.assertEqual(screen({}, feed), screen({}))

    def test_same_time_only(self):
        row = symbol(screen({"slot": 3, "detail": True}), "AURX")
        totals = [
            sum(
                b.shares
                for b in sample()
                if b.symbol == "AURX" and b.slot <= 3 and b.day == d
            )
            for d in range(-5, 0)
        ]
        self.assertEqual(row["evidence"]["prior_shares"], totals)

    def test_no_lookahead(self):
        feed = [b for b in sample() if b.day < 0 or b.slot <= 9]
        self.assertEqual(screen({"slot": 9}, feed), screen({"slot": 9}))

    def test_gap_only_matters_when_reached(self):
        self.assertIsNotNone(symbol(screen({"slot": 11}), "ELMR")["rvol"])
        self.assertIsNone(symbol(screen({"slot": 12}), "ELMR")["rvol"])

    def test_zero_baseline(self):
        feed = [replace(b, volume=0) if b.day < 0 else b for b in sample()]
        self.assertIn("zero_baseline", symbol(screen({}, feed), "AURX")["issues"])

    def test_inclusive_cutoff(self):
        r = screen({"min_change_pct": 3.89, "min_rvol": 1.81})
        self.assertEqual(symbol(r, "AURX")["status"], "match")

    def test_reject_malformed_input(self):
        for args in [
            {"slot": 0},
            {"slot": 25},
            {"slot": True},
            {"min_rvol": float("nan")},
            {"detail": 1},
            {"min_rvol": -1},
            {"other": 42},
            [],
        ]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                screen(args)

    def test_compact_and_detail_agree(self):
        for slot in range(1, 25):
            detailed = screen({"detail": True, "slot": slot})["rows"]
            for row in detailed:
                del row["evidence"]
            self.assertEqual(detailed, screen({"slot": slot})["rows"])

    def test_browser_export(self):
        path = Path(__file__).resolve().parents[1] / "docs" / "replay.js"
        frames = json.loads(path.read_text().split("=", 1)[1].strip().rstrip(";"))
        self.assertEqual(
            frames, [screen({"detail": True, "slot": s}) for s in range(1, 25)]
        )

    def test_http(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                with urlopen(base + "/tool", timeout=3) as res:
                    self.assertEqual(json.load(res)["name"], "screen_stocks")
                with urlopen(
                    Request(base + "/screen", b'{"slot":5}'), timeout=3
                ) as res:
                    self.assertEqual(json.load(res), screen({"slot": 5}))
                with self.assertRaises(HTTPError) as err:
                    urlopen(Request(base + "/screen", b'{"slot":0}'), timeout=3)
                self.assertEqual(err.exception.code, 400)
            finally:
                server.shutdown()
                worker.join()
