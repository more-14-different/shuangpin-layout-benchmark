"""Automated regression & verification tests for 21x26 same-column-same-rhyme (4~7 cols) finalists."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from samecol_2126_common import (
    COLUMN_FAMILIES,
    FIRST_KEYS,
    TONE_REGIONS,
    Toned2126Space,
    is_admissible,
)


class TestSamecol2126(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.space = Toned2126Space()
        cls.stage0 = json.loads(
            (ROOT / "research/notes/2026-12-01-samecol-2126-stage0-calibration.json").read_text(encoding="utf8")
        )
        cls.bundle = json.loads(
            (ROOT / "research/notes/2026-12-01-samecol-2126-finalists-bundle.json").read_text(encoding="utf8")
        )
        cls.js_ver = json.loads(
            (ROOT / "research/notes/2026-12-01-samecol-2126-js-verification.json").read_text(encoding="utf8")
        )

    def test_stage0_baseline_parity(self):
        b = self.stage0["baseline"]
        self.assertLess(b["jsDiffV52"], 1e-12)
        self.assertLess(b["jsDiffDoubleV52"], 1e-12)
        self.assertLess(b["jsDiffV51"], 1e-12)
        self.assertEqual(b["memory"]["lower"], 18)
        self.assertEqual(b["memory"]["guard"], 21)
        self.assertEqual(b["memory"]["D"], 2)

    def test_all_finalists_structural_and_memory_bounds(self):
        self.assertGreaterEqual(len(self.bundle["candidates"]), 9)
        for item in self.bundle["candidates"]:
            st = item["state"]
            mem = self.space.memory(st, require_full_rows=True)
            self.assertTrue(is_admissible(mem, max_lower=18, max_guard=21, max_d=2), f"{item['id']}: {mem}")
            self.assertEqual(set(st["firstKeys"]), set(FIRST_KEYS), item["id"])
            for r in range(3):
                self.assertEqual(set(st["groupKeys"][r]), set(TONE_REGIONS[r]), f"{item['id']} row {r}")
            fam = item.get("family")
            if fam:
                self.assertTrue(self.space.has_family(st, fam), f"{item['id']} missing {fam}")

    def test_independent_js_verification_parity(self):
        self.assertEqual(self.js_ver["verifiedCount"], len(self.bundle["candidates"]))
        self.assertLess(self.js_ver["maxScoreDiff"], 1e-9)
        self.assertLess(self.js_ver["maxDoubleDiff"], 1e-9)
        self.assertLess(self.js_ver["maxV51Diff"], 1e-9)
        self.assertLess(self.js_ver["maxErgoDiff"], 1e-12)

    def test_all_column_tiers_beat_huandao(self):
        base_v52 = self.stage0["baseline"]["cktV52"]
        base_v51 = self.stage0["baseline"]["cktV51"]
        by_fam = {}
        for row in self.js_ver["results"]:
            fam = row.get("family")
            if fam and row.get("role") == "best_cktV52":
                by_fam[fam] = row
        for fam in ("qaz7", "wsz7", "wsx6", "vsplit6", "wsx5", "vsplit5", "wsx4", "wsz4"):
            self.assertIn(fam, by_fam, f"missing verified champion for {fam}")
            self.assertLess(by_fam[fam]["cktV52"], base_v52, f"{fam} did not beat huandao v5.2")
            self.assertLess(by_fam[fam]["cktV51"], base_v51, f"{fam} did not beat huandao v5.1")

    def test_stage6_m16_siblings_parity_and_bounds(self):
        s6_bundle = json.loads(
            (ROOT / "research/notes/2026-12-01-samecol-2126-stage6-m16-bundle.json").read_text(encoding="utf8")
        )
        s6_js = json.loads(
            (ROOT / "research/notes/2026-12-01-samecol-2126-stage6-m16-js-verification.json").read_text(encoding="utf8")
        )
        self.assertEqual(s6_js["verifiedCount"], len(s6_bundle["candidates"]))
        self.assertLess(s6_js["maxScoreDiff"], 1e-9)
        self.assertLess(s6_js["maxDoubleDiff"], 1e-9)
        self.assertLess(s6_js["maxV51Diff"], 1e-9)
        self.assertLess(s6_js["maxErgoDiff"], 1e-12)
        for item in s6_bundle["candidates"]:
            if item["id"] == "baseline_huandao_ec60a3637a99":
                continue
            mem = self.space.memory(item["state"], require_full_rows=True)
            self.assertTrue(is_admissible(mem, max_lower=16, max_guard=19, max_d=2), f"{item['id']}: {mem}")
            self.assertTrue(self.space.has_family(item["state"], "qaz7"), f"{item['id']} missing qaz7")

    def test_stage7_low_rp_parity_and_all_ergo_unicorn(self):
        s7_bundle = json.loads(
            (ROOT / "research/notes/2026-12-01-samecol-2126-stage7-low-rp-bundle.json").read_text(encoding="utf8")
        )
        s7_js = json.loads(
            (ROOT / "research/notes/2026-12-01-samecol-2126-stage7-low-rp-js-verification.json").read_text(encoding="utf8")
        )
        self.assertEqual(s7_js["verifiedCount"], len(s7_bundle["candidates"]))
        self.assertLess(s7_js["maxScoreDiff"], 1e-9)
        self.assertLess(s7_js["maxDoubleDiff"], 1e-9)
        self.assertLess(s7_js["maxV51Diff"], 1e-9)
        self.assertLess(s7_js["maxErgoDiff"], 1e-12)
        by_id = {r["id"]: r for r in s7_js["results"]}
        base = by_id["baseline_huandao_ec60a3637a99"]
        for r in s7_js["results"]:
            if r["id"] == "baseline_huandao_ec60a3637a99":
                continue
            self.assertLessEqual(r["rightPinkyPeak"], base["rightPinkyPeak"] + 1e-9, r["id"])
        # Verify the 7-column M=17/19 all-ergo unicorn beats Huandao on 1x, 2x, v51, M, and all 5 ergo!
        u = by_id["s7_qaz7_m17_all_ergo_win"]
        self.assertLess(u["cktV52"], base["cktV52"])
        self.assertLess(u["doubleScoreV52"], base["doubleScoreV52"])
        self.assertLess(u["cktV51"], base["cktV51"])
        self.assertLessEqual(u["memoryLower"], 17)
        self.assertLessEqual(u["memoryGuard"], 19)
        self.assertLessEqual(u["leftPinkyPeak"], base["leftPinkyPeak"])
        self.assertLessEqual(u["rightPinkyPeak"], base["rightPinkyPeak"])
        self.assertGreaterEqual(u["minHome"], base["minHome"])
        self.assertLessEqual(u["charSFB"], base["charSFB"])

    def test_stage8_m15_rp_frontier_parity(self):
        s8_bundle = json.loads(
            (ROOT / "research/notes/2026-12-01-samecol-2126-stage8-m15-rp-bundle.json").read_text(encoding="utf8")
        )
        s8_js = json.loads(
            (ROOT / "research/notes/2026-12-01-samecol-2126-stage8-m15-rp-js-verification.json").read_text(encoding="utf8")
        )
        self.assertEqual(s8_js["verifiedCount"], len(s8_bundle["candidates"]))
        self.assertLess(s8_js["maxScoreDiff"], 1e-9)
        self.assertLess(s8_js["maxDoubleDiff"], 1e-9)
        self.assertLess(s8_js["maxV51Diff"], 1e-9)
        self.assertLess(s8_js["maxErgoDiff"], 1e-12)
        for item in s8_bundle["candidates"]:
            if item["id"] == "baseline_huandao_ec60a3637a99":
                continue
            mem = self.space.memory(item["state"], require_full_rows=True)
            self.assertTrue(is_admissible(mem, max_lower=16, max_guard=19, max_d=2), f"{item['id']}: {mem}")


if __name__ == "__main__":
    unittest.main()
