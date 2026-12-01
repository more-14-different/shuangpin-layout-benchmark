"""Automated regression & verification tests for the curated 21x26 same-column-same-rhyme (4~7 cols) portfolio."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from samecol_2126_common import (
    FIRST_KEYS,
    TONE_REGIONS,
    Toned2126Space,
    is_admissible,
)


class TestSamecol2126(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.space = Toned2126Space()
        notes = ROOT / "research/notes"
        cls.stage0 = json.loads((notes / "2026-12-01-samecol-2126-stage0-calibration.json").read_text(encoding="utf8"))
        cls.portfolio = json.loads((notes / "2026-12-01-samecol-2126-curated-portfolio.json").read_text(encoding="utf8"))
        cls.js_ver = json.loads((notes / "2026-12-01-samecol-2126-curated-js-verification.json").read_text(encoding="utf8"))
        cls.pert = json.loads((notes / "2026-12-01-samecol-2126-curated-perturbations.json").read_text(encoding="utf8"))

    def test_stage0_baseline_parity(self):
        b = self.stage0["baseline"]
        self.assertLess(b["jsDiffV52"], 1e-12)
        self.assertLess(b["jsDiffDoubleV52"], 1e-12)
        self.assertLess(b["jsDiffV51"], 1e-12)
        self.assertEqual(b["memory"]["lower"], 18)
        self.assertEqual(b["memory"]["guard"], 21)
        self.assertEqual(b["memory"]["D"], 2)

    def test_curated_portfolio_structure_uniqueness_and_memory_bounds(self):
        cands = self.portfolio["candidates"]
        self.assertEqual(len(cands), 19)
        seen_keys = set()
        for item in cands:
            st = item["state"]
            sk = self.space.state_key(st)
            self.assertNotIn(sk, seen_keys, f"Duplicate layout state: {item['id']}")
            seen_keys.add(sk)
            mem = self.space.memory(st, require_full_rows=True)
            self.assertTrue(is_admissible(mem, max_lower=18, max_guard=21, max_d=2), f"{item['id']}: {mem}")
            self.assertEqual(set(st["firstKeys"]), set(FIRST_KEYS), item["id"])
            for r in range(3):
                self.assertEqual(set(st["groupKeys"][r]), set(TONE_REGIONS[r]), f"{item['id']} row {r}")
            fam = item.get("family")
            if fam:
                self.assertTrue(self.space.has_family(st, fam), f"{item['id']} missing {fam}")

    def test_independent_js_verification_parity(self):
        self.assertEqual(self.js_ver["verifiedCount"], len(self.portfolio["candidates"]))
        self.assertLess(self.js_ver["maxScoreDiff"], 1e-9)
        self.assertLess(self.js_ver["maxDoubleDiff"], 1e-9)
        self.assertLess(self.js_ver["maxV51Diff"], 1e-9)
        self.assertLess(self.js_ver["maxErgoDiff"], 1e-12)

    def test_key_milestones_beat_huandao(self):
        by_id = {r["id"]: r for r in self.js_ver["results"]}
        pert_by_id = {r["id"]: r for r in self.pert["rows"]}
        base = by_id["baseline_huandao_ec60a3637a99"]

        # 1. All 18 curated keepers beat Huandao on CKT v5.2 and CKT v5.1
        for cid, row in by_id.items():
            if cid == "baseline_huandao_ec60a3637a99":
                continue
            self.assertLess(row["cktV52"], base["cktV52"], f"{cid} did not beat Huandao v5.2")
            self.assertLess(row["cktV51"], base["cktV51"], f"{cid} did not beat Huandao v5.1")

        # 2. World-record 7-col qaz7_best_v52 beats Huandao by > 0.080 and wins 729/729
        self.assertLess(by_id["qaz7_best_v52"]["cktV52"], base["cktV52"] - 0.080)
        self.assertEqual(pert_by_id["qaz7_best_v52"]["winVsHuandao729"], 729)

        # 3. R11-published M=15/19 low-rp flagship s8_qaz7_m15_rp34
        r11 = by_id["s8_qaz7_m15_rp34"]
        self.assertEqual((r11["memoryLower"], r11["memoryGuard"], r11["D"]), (15, 19, 2))
        self.assertLess(r11["rightPinkyPeak"], 0.035)
        self.assertLess(r11["cktV52"], base["cktV52"])

        # 4. 7-column M=17/19 all-ergo grand-slam unicorn s7_qaz7_m17_all_ergo_win
        u = by_id["s7_qaz7_m17_all_ergo_win"]
        self.assertEqual((u["memoryLower"], u["memoryGuard"], u["D"]), (17, 19, 2))
        self.assertEqual(pert_by_id["s7_qaz7_m17_all_ergo_win"]["winVsHuandao729"], 729)
        self.assertLessEqual(u["leftPinkyPeak"], base["leftPinkyPeak"])
        self.assertLessEqual(u["rightPinkyPeak"], base["rightPinkyPeak"])
        self.assertGreaterEqual(u["minHome"], base["minHome"])
        self.assertLessEqual(u["charSFB"], base["charSFB"])


if __name__ == "__main__":
    unittest.main()
