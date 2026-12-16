import json
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTIER_JSON = ROOT / "research" / "notes" / "2026-12-01-samecol-2121-frontier.json"

COLUMN_FAMILIES = {
    "wsx4": ("WSX", "EDC", "TGB", "YHN"),
    "wsz4": ("WSZ", "EDX", "RFC", "YHB"),
    "center4": ("EDX", "RFC", "TGB", "YHN"),
    "vsplit5": ("WSZ", "EDX", "RFC", "TGB", "YHN"),
}


class SameCol2121FrontierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(FRONTIER_JSON.read_text(encoding="utf-8"))
        cls.by_id = {row["id"]: row for row in cls.data["frontier"]}

    def test_auxiliary_semantics_roundtrip(self):
        script = (
            "const a = require('./tools/auxiliary_semantics');"
            "const s = a.auxiliarySemantics('IVUAO');"
            "console.log(JSON.stringify({"
            "  shape: s.shapeKeysByMeaning,"
            "  tone: s.toneKeysByTone,"
            "  digits: s.toneDigitsByShapeMeaning,"
            "  backTone: a.toneKeysFromShapeKeys(s.shapeKeysByMeaning),"
            "  backShape: a.shapeKeysFromToneKeys(s.toneKeysByTone)"
            "}));"
        )
        out = subprocess.check_output(["node", "-e", script], cwd=str(ROOT), text=True)
        res = json.loads(out)
        self.assertEqual(res["shape"], "AVUIO")
        self.assertEqual(res["tone"], "IVUAO")
        self.assertEqual(res["digits"], "42310")
        self.assertEqual(res["backTone"], "IVUAO")
        self.assertEqual(res["backShape"], "AVUIO")

        aux_meta = self.data["contract"]["auxiliarySemantics"]
        self.assertEqual(aux_meta["shapeKeysByMeaning"], "AVUIO")
        self.assertEqual(aux_meta["toneKeysByTone"], "IVUAO")
        self.assertEqual(aux_meta["toneDigitsByShapeMeaning"], "42310")

    def test_all_frontier_layouts_satisfy_hard_constraints_and_js_precision(self):
        js_meta = self.data["explorationSummary"]["jsVerification"]
        self.assertEqual(js_meta["verifiedCount"], len(self.data["frontier"]) + 1)
        self.assertLess(js_meta["maxScoreDiff"], 1e-12)
        self.assertLess(js_meta["maxErgoDiff"], 1e-12)

        for row in self.data["frontier"]:
            mem = row["memory"]
            self.assertLessEqual(mem["lower"], 21, f"{row['id']} M_lower > 21")
            self.assertLessEqual(mem["guard"], 24, f"{row['id']} M_guard > 24")
            self.assertLessEqual(mem["D"], 2, f"{row['id']} D > 2")
            self.assertEqual(mem["wy"], 0, f"{row['id']} wy != 0")
            self.assertLess(row["scores"]["jsDiff"], 1e-12, f"{row['id']} jsDiff too large")

            gk = row["state"]["groupKeys"]
            triples = {gk[0][i] + gk[1][i] + gk[2][i] for i in range(len(gk[0]))}
            req_cols = set(COLUMN_FAMILIES[row["family"]])
            self.assertGreaterEqual(len(req_cols), 4)
            self.assertTrue(req_cols.issubset(triples), f"{row['id']} missing {req_cols - triples}")

    def test_champions_beat_liandao_on_both_v52_and_v51(self):
        base = self.data["baseline"]["scores"]
        for cid in (
            "vsplit5_pure_5col",
            "wsz4_pure_5col_dbl",
            "wsx4_pure_lp_4col",
            "center4_lp_4col",
            "vsplit5_g9_lowM_5col",
            "vsplit5_lp_5col",
        ):
            sc = self.by_id[cid]["scores"]
            self.assertLess(sc["cktV52"], base["cktV52"], f"{cid} did not beat baseline on v5.2")
            self.assertLess(sc["cktV51"], base["cktV51"], f"{cid} did not beat baseline on v5.1")

        # Main pure champions beat baseline by > 0.019 on v5.2 and > 0.016 on v5.1
        for cid in ("vsplit5_pure_5col", "wsz4_pure_5col_dbl", "wsx4_pure_lp_4col"):
            sc = self.by_id[cid]["scores"]
            self.assertGreater(base["cktV52"] - sc["cktV52"], 0.019)
            self.assertGreater(base["cktV51"] - sc["cktV51"], 0.016)

        # Balanced wsx4 beats baseline on v5.2 with right pinky <= 6.5%
        bal = self.by_id["wsx4_balanced_4col"]
        self.assertLess(bal["scores"]["cktV52"], base["cktV52"])
        self.assertLessEqual(bal["ergonomics"]["rightPinkyPeak"], 0.065)

        # Low-memory vsplit5 achieves M=18/22
        self.assertEqual(self.by_id["vsplit5_g9_lowM_5col"]["memory"]["lower"], 18)
        self.assertEqual(self.by_id["vsplit5_g9_lowM_5col"]["memory"]["guard"], 22)

    def test_strict_ergo_frontier_respects_all_liandao_ceilings(self):
        base_e = self.data["baseline"]["ergonomics"]
        for cid in ("center4_ergoStrict_4col", "vsplit5_ergoStrict_5col"):
            ergo = self.by_id[cid]["ergonomics"]
            self.assertLessEqual(ergo["leftPinkyPeak"], base_e["leftPinkyPeak"] + 1e-12)
            self.assertLessEqual(ergo["rightPinkyPeak"], base_e["rightPinkyPeak"] + 1e-12)
            self.assertLessEqual(ergo["maxFingerPeak"], base_e["maxFingerPeak"] + 1e-12)
            self.assertLessEqual(ergo["s2SameFinger"], base_e["s2SameFinger"] + 1e-12)

    def test_vsplit5_low_memory_siblings_meet_m18_contract(self):
        sib_block = self.data["vsplit5LowMemorySiblings"]
        self.assertLess(sib_block["jsMaxScoreDiff"], 1e-12)
        self.assertLess(sib_block["jsMaxErgoDiff"], 1e-12)
        sib_by_id = {r["id"]: r for r in sib_block["siblings"]}
        base = self.data["baseline"]
        req_cols = set(COLUMN_FAMILIES["vsplit5"])

        for row in sib_block["siblings"]:
            mem = row["memory"]
            self.assertLessEqual(mem["lower"], 18, f"{row['id']} M > 18")
            self.assertLessEqual(mem["guard"], 22, f"{row['id']} guard > 22")
            self.assertLessEqual(mem["D"], 2, f"{row['id']} D > 2")
            self.assertEqual(mem["wy"], 0)
            self.assertLess(row["scores"]["jsDiff"], 1e-12)
            gk = row["state"]["groupKeys"]
            triples = {gk[0][i] + gk[1][i] + gk[2][i] for i in range(len(gk[0]))}
            self.assertTrue(req_cols.issubset(triples))

        # Pure/dbl and lp siblings both beat liandao on v5.2 at M=18/22
        self.assertLess(sib_by_id["vsplit5_g9_pure_dbl"]["scores"]["cktV52"], base["scores"]["cktV52"])
        self.assertLess(sib_by_id["vsplit5_g9_pure_dbl"]["scores"]["cktV51"], base["scores"]["cktV51"])
        self.assertLess(sib_by_id["vsplit5_g9_lp"]["scores"]["cktV52"], base["scores"]["cktV52"])
        self.assertLessEqual(sib_by_id["vsplit5_g9_lp"]["ergonomics"]["leftPinkyPeak"], 0.0907)
        self.assertEqual(sib_by_id["vsplit5_g9_m17"]["memory"]["lower"], 17)
        self.assertEqual(sib_by_id["vsplit5_g9_d1"]["memory"]["D"], 1)
        self.assertLessEqual(sib_by_id["vsplit5_g9_sfb"]["ergonomics"]["s2SameFinger"], base["ergonomics"]["s2SameFinger"])

    def test_lowm_low_right_pinky_frontier(self):
        blk = self.data["lowMLowRightPinkyFrontier"]
        self.assertLess(blk["jsMaxScoreDiff"], 1e-12)
        self.assertLess(blk["jsMaxErgoDiff"], 1e-12)
        base = self.data["baseline"]
        by_id = {r["id"]: r for r in blk["layouts"]}
        for row in blk["layouts"]:
            self.assertLessEqual(row["memory"]["lower"], 20)
            self.assertLessEqual(row["memory"]["guard"], 24)
            self.assertLessEqual(row["memory"]["D"], 2)
            self.assertEqual(row["memory"]["wy"], 0)
            self.assertLess(row["scores"]["jsDiff"], 1e-12)
            gk = row["state"]["groupKeys"]
            triples = {gk[0][i] + gk[1][i] + gk[2][i] for i in range(len(gk[0]))}
            self.assertTrue(set(COLUMN_FAMILIES[row["family"]]).issubset(triples))
        # zh->P at M=20/24 beats liandao on BOTH v5.2 and v5.1 with rp=6.37%
        zp = by_id["vsplit5_zhP_m20_rp637"]
        self.assertLess(zp["scores"]["cktV52"], base["scores"]["cktV52"])
        self.assertLess(zp["scores"]["cktV51"], base["scores"]["cktV51"])
        self.assertLess(zp["ergonomics"]["rightPinkyPeak"], 0.064)
        # ch->P strictly beats liandao rightPinky (<= 5.33%)
        for cid in ("vsplit5_chP_m20_rp439", "vsplit5_chP_m18_rp439", "vsplit5_chP_m18_bothPinky", "wsx4_chP_m20_rp481"):
            self.assertLessEqual(by_id[cid]["ergonomics"]["rightPinkyPeak"], base["ergonomics"]["rightPinkyPeak"] + 1e-12)

    def test_ultra_low_dm_low_right_pinky_frontier(self):
        blk = self.data["ultraLowDMLowRightPinkyFrontier"]
        self.assertLess(blk["jsMaxScoreDiff"], 1e-12)
        self.assertLess(blk["jsMaxErgoDiff"], 1e-12)
        base = self.data["baseline"]
        by_id = {r["id"]: r for r in blk["layouts"]}
        for row in blk["layouts"]:
            self.assertLessEqual(row["memory"]["lower"], 20)
            self.assertLessEqual(row["memory"]["guard"], 23)
            self.assertLessEqual(row["memory"]["D"], 2)
            self.assertEqual(row["memory"]["wy"], 0)
            self.assertLess(row["scores"]["jsDiff"], 1e-12)
            gk = row["state"]["groupKeys"]
            triples = {gk[0][i] + gk[1][i] + gk[2][i] for i in range(len(gk[0]))}
            self.assertTrue(set(COLUMN_FAMILIES[row["family"]]).issubset(triples))
        # M<=17 checks
        for cid in ("vsplit5_m17_rp636", "wsx4_m17_rp476", "vsplit5_m17_rp439", "wsx4_d1_m17_rp522", "vsplit5_d1_m17_rp522"):
            self.assertLessEqual(by_id[cid]["memory"]["lower"], 17)
        # D<=1 checks
        for cid in ("vsplit5_d1_m20_rp636", "vsplit5_d1_m20_rp505", "wsx4_d1_m17_rp522", "vsplit5_d1_m17_rp522"):
            self.assertLessEqual(by_id[cid]["memory"]["D"], 1)
        # D=0 checks
        for cid in ("vsplit5_d0_m19_rp509", "wsx4_d0_m16_rp522"):
            self.assertEqual(by_id[cid]["memory"]["D"], 0)
        # wsx4_m17_rp476 beats liandao on rp, mf, and sfb simultaneously at M=17/22
        wm = by_id["wsx4_m17_rp476"]["ergonomics"]
        self.assertLess(wm["rightPinkyPeak"], base["ergonomics"]["rightPinkyPeak"])
        self.assertLess(wm["maxFingerPeak"], base["ergonomics"]["maxFingerPeak"])
        self.assertLess(wm["s2SameFinger"], base["ergonomics"]["s2SameFinger"])

    def test_both_pinky_low_superiors_beat_wsx4_m17_rp476(self):
        blk = self.data["bothPinkyLowSuperiors"]
        self.assertLess(blk["jsMaxScoreDiff"], 1e-12)
        self.assertLess(blk["jsMaxErgoDiff"], 1e-12)
        base = self.data["baseline"]
        ref_old = {r["id"]: r for r in self.data["ultraLowDMLowRightPinkyFrontier"]["layouts"]}["wsx4_m17_rp476"]
        by_id = {r["id"]: r for r in blk["layouts"]}
        for row in blk["layouts"]:
            self.assertLessEqual(row["memory"]["lower"], 21)
            self.assertLessEqual(row["memory"]["guard"], 24)
            self.assertLessEqual(row["memory"]["D"], 2)
            self.assertEqual(row["memory"]["wy"], 0)
            self.assertLess(row["scores"]["jsDiff"], 1e-12)
            self.assertLessEqual(row["ergonomics"]["leftPinkyPeak"], 0.0910)
            self.assertLessEqual(row["ergonomics"]["rightPinkyPeak"], base["ergonomics"]["rightPinkyPeak"] + 1e-12)
            gk = row["state"]["groupKeys"]
            triples = {gk[0][i] + gk[1][i] + gk[2][i] for i in range(len(gk[0]))}
            self.assertTrue(set(COLUMN_FAMILIES[row["family"]]).issubset(triples))
        # Direct M=17 upgrade and M=20/M=21 upgrades all beat wsx4_m17_rp476 on BOTH v5.2 and v5.1
        for cid in ("wsx4_m17_bothPinky_9159", "wsx4_m20_bothPinky_9152", "center4_m21_bothPinky_9145"):
            self.assertLess(by_id[cid]["scores"]["cktV52"], ref_old["scores"]["cktV52"])
            self.assertLess(by_id[cid]["scores"]["cktV51"], ref_old["scores"]["cktV51"])
        self.assertEqual(by_id["wsx4_m17_bothPinky_9159"]["memory"]["lower"], 17)
        self.assertLessEqual(by_id["wsx4_m17_bothPinky_9159"]["ergonomics"]["rightPinkyPeak"], ref_old["ergonomics"]["rightPinkyPeak"])
        self.assertLessEqual(by_id["wsx4_m20_bothPinky_9152"]["memory"]["lower"], 20)
        self.assertLessEqual(by_id["wsx4_m20_bothPinky_9152"]["ergonomics"]["s2SameFinger"], base["ergonomics"]["s2SameFinger"])

    def test_m17_deep_both_pinky_exploration_frontier(self):
        blk = self.data["m17DeepBothPinkyExploration"]
        self.assertTrue(blk["m17SpeedCeilingConfirmed"])
        self.assertLess(blk["jsMaxScoreDiff"], 1e-12)
        self.assertLess(blk["jsMaxErgoDiff"], 1e-12)
        base = self.data["baseline"]
        ref_9159 = {r["id"]: r for r in self.data["bothPinkyLowSuperiors"]["layouts"]}["wsx4_m17_bothPinky_9159"]
        ref_9152 = {r["id"]: r for r in self.data["bothPinkyLowSuperiors"]["layouts"]}["wsx4_m20_bothPinky_9152"]
        by_id = {r["id"]: r for r in blk["layouts"]}

        for row in blk["layouts"]:
            self.assertLessEqual(row["memory"]["lower"], 20)
            self.assertLessEqual(row["memory"]["guard"], 24)
            self.assertLessEqual(row["memory"]["D"], 2)
            self.assertEqual(row["memory"]["wy"], 0)
            self.assertLess(row["scores"]["jsDiff"], 1e-12)
            self.assertLessEqual(row["ergonomics"]["leftPinkyPeak"], 0.0906)
            self.assertLessEqual(row["ergonomics"]["rightPinkyPeak"], base["ergonomics"]["rightPinkyPeak"] + 1e-12)
            gk = row["state"]["groupKeys"]
            triples = {gk[0][i] + gk[1][i] + gk[2][i] for i in range(len(gk[0]))}
            self.assertTrue(set(COLUMN_FAMILIES[row["family"]]).issubset(triples))

        # wsx4_m20_bothPinky_9146 beats old wsx4_m20_bothPinky_9152 on BOTH v5.2 and v5.1 with lower left pinky
        w20 = by_id["wsx4_m20_bothPinky_9146"]
        self.assertLess(w20["scores"]["cktV52"], ref_9152["scores"]["cktV52"])
        self.assertLess(w20["scores"]["cktV51"], ref_9152["scores"]["cktV51"])
        self.assertLess(w20["ergonomics"]["leftPinkyPeak"], ref_9152["ergonomics"]["leftPinkyPeak"])

        # wsx4_m18_r5_9159 beats 9159 on error-table-free v5.1, doubled v5.2, occupiedBuckets, and sfb
        w18 = by_id["wsx4_m18_r5_9159"]
        self.assertLess(w18["scores"]["cktV51"], ref_9159["scores"]["cktV51"])
        self.assertLess(w18["scores"]["doubledV52"], ref_9159["scores"]["doubledV52"])
        self.assertGreater(w18["memory"]["occupiedBuckets"], ref_9159["memory"]["occupiedBuckets"])
        self.assertLess(w18["ergonomics"]["s2SameFinger"], ref_9159["ergonomics"]["s2SameFinger"])

        # wsx4_m17_lowRpSfb_9167 achieves rp < 4.40% and sfb < 5.15% at M=17/22
        lsfb = by_id["wsx4_m17_lowRpSfb_9167"]
        self.assertEqual(lsfb["memory"]["lower"], 17)
        self.assertLess(lsfb["ergonomics"]["rightPinkyPeak"], 0.0440)
        self.assertLess(lsfb["ergonomics"]["s2SameFinger"], 0.0515)

        # wsz4_m16_bothPinky_9183 achieves M=16/22
        self.assertEqual(by_id["wsz4_m16_bothPinky_9183"]["memory"]["lower"], 16)
        self.assertEqual(by_id["wsz4_m16_bothPinky_9183"]["memory"]["guard"], 22)

        # Strict ALL-4 ergonomics <= liandao at M=17/22 and M=18/22
        base_e = base["ergonomics"]
        for cid, max_m in (("wsx4_m18_ergoAll4_9185", 18), ("wsx4_m17_ergoAll4_9198", 17)):
            row = by_id[cid]
            self.assertLessEqual(row["memory"]["lower"], max_m)
            self.assertLessEqual(row["memory"]["guard"], 22)
            ergo = row["ergonomics"]
            self.assertLessEqual(ergo["leftPinkyPeak"], base_e["leftPinkyPeak"] + 1e-12)
            self.assertLessEqual(ergo["rightPinkyPeak"], base_e["rightPinkyPeak"] + 1e-12)
            self.assertLessEqual(ergo["maxFingerPeak"], base_e["maxFingerPeak"] + 1e-12)
            self.assertLessEqual(ergo["s2SameFinger"], base_e["s2SameFinger"] + 1e-12)

    def test_m16_deep_memory_trench_frontier(self):
        blk = self.data["m16DeepMemoryTrench"]
        self.assertTrue(blk["m16BothPinkyPeakConfirmed"])
        self.assertLess(blk["jsMaxScoreDiff"], 1e-12)
        self.assertLess(blk["jsMaxErgoDiff"], 1e-12)
        base = self.data["baseline"]
        base_e = base["ergonomics"]
        by_id = {r["id"]: r for r in blk["layouts"]}

        for row in blk["layouts"]:
            self.assertLessEqual(row["memory"]["lower"], 16)
            self.assertLessEqual(row["memory"]["guard"], 22)
            self.assertLessEqual(row["memory"]["D"], 2)
            self.assertEqual(row["memory"]["wy"], 0)
            self.assertLess(row["scores"]["jsDiff"], 1e-12)
            self.assertLessEqual(row["ergonomics"]["leftPinkyPeak"], 0.0908)
            self.assertLessEqual(row["ergonomics"]["rightPinkyPeak"], base_e["rightPinkyPeak"] + 1e-12)
            gk = row["state"]["groupKeys"]
            triples = {gk[0][i] + gk[1][i] + gk[2][i] for i in range(len(gk[0]))}
            self.assertTrue(set(COLUMN_FAMILIES[row["family"]]).issubset(triples))

        # D=1 M=16/21 check
        d1 = by_id["wsx4_d1_m16_bp_9198"]
        self.assertEqual(d1["memory"]["D"], 1)
        self.assertEqual(d1["memory"]["lower"], 16)
        self.assertEqual(d1["memory"]["guard"], 21)

        # G=8 M=16/20 and M=15/20 checks
        g8_16 = by_id["wsx4_g8_m16_20_9203"]
        self.assertEqual(g8_16["memory"]["g"], 8)
        self.assertEqual(g8_16["memory"]["lower"], 16)
        self.assertEqual(g8_16["memory"]["guard"], 20)

        g8_15 = by_id["wsx4_g8_m15_20_9208"]
        self.assertEqual(g8_15["memory"]["g"], 8)
        self.assertEqual(g8_15["memory"]["lower"], 15)
        self.assertEqual(g8_15["memory"]["guard"], 20)

        # Strict all-4 ergonomics at M=16/22
        e4 = by_id["wsz4_m16_ergoAll4_9229"]["ergonomics"]
        self.assertLessEqual(e4["leftPinkyPeak"], base_e["leftPinkyPeak"] + 1e-12)
        self.assertLessEqual(e4["rightPinkyPeak"], base_e["rightPinkyPeak"] + 1e-12)
        self.assertLessEqual(e4["maxFingerPeak"], base_e["maxFingerPeak"] + 1e-12)
        self.assertLessEqual(e4["s2SameFinger"], base_e["s2SameFinger"] + 1e-12)

    def test_vsplit5_g8_ultra_low_memory_frontier(self):
        blk = self.data["vsplit5G8UltraLowMemory"]
        self.assertLess(blk["jsMaxScoreDiff"], 1e-12)
        self.assertLess(blk["jsMaxErgoDiff"], 1e-12)
        base_e = self.data["baseline"]["ergonomics"]
        ref_m17 = {r["id"]: r for r in self.data["vsplit5LowMemorySiblings"]["siblings"]}["vsplit5_g9_m17"]
        ref_wsz = {r["id"]: r for r in self.data["m17DeepBothPinkyExploration"]["layouts"]}["wsz4_m16_bothPinky_9183"]
        by_id = {r["id"]: r for r in blk["layouts"]}
        req_cols = set(COLUMN_FAMILIES["vsplit5"])

        for row in blk["layouts"]:
            self.assertEqual(row["family"], "vsplit5")
            self.assertEqual(row["memory"]["g"], 8)
            self.assertLessEqual(row["memory"]["lower"], 16)
            self.assertEqual(row["memory"]["guard"], 20)
            self.assertLessEqual(row["memory"]["D"], 2)
            self.assertEqual(row["memory"]["wy"], 0)
            self.assertLess(row["scores"]["jsDiff"], 1e-12)
            gk = row["state"]["groupKeys"]
            triples = {gk[0][i] + gk[1][i] + gk[2][i] for i in range(len(gk[0]))}
            self.assertTrue(req_cols.issubset(triples))

        # Both M=16/20 and M=15/20 5-col pure speed beat old M=17/22 vsplit5_g9_m17!
        self.assertLess(by_id["vsplit5_g8_m16_pure_9138"]["scores"]["cktV52"], ref_m17["scores"]["cktV52"])
        self.assertLess(by_id["vsplit5_g8_m15_pure_9142"]["scores"]["cktV52"], ref_m17["scores"]["cktV52"])
        self.assertEqual(by_id["vsplit5_g8_m15_pure_9142"]["memory"]["lower"], 15)

        # ch->P variants have rp < 4.40% and beat wsz4_m16_bothPinky_9183 on BOTH v5.2 and v5.1!
        for cid in ("vsplit5_g8_m16_chP_9179", "vsplit5_g8_m15_chP_9182"):
            row = by_id[cid]
            self.assertLess(row["ergonomics"]["rightPinkyPeak"], 0.0440)
            self.assertLess(row["scores"]["cktV52"], ref_wsz["scores"]["cktV52"])
            self.assertLess(row["scores"]["cktV51"], ref_wsz["scores"]["cktV51"])

        # Strict all-4 ergonomics <= liandao at M=15/20
        e4 = by_id["vsplit5_g8_m15_ergoAll4_9243"]
        self.assertEqual(e4["memory"]["lower"], 15)
        self.assertLessEqual(e4["ergonomics"]["leftPinkyPeak"], base_e["leftPinkyPeak"] + 1e-12)
        self.assertLessEqual(e4["ergonomics"]["rightPinkyPeak"], base_e["rightPinkyPeak"] + 1e-12)
        self.assertLessEqual(e4["ergonomics"]["maxFingerPeak"], base_e["maxFingerPeak"] + 1e-12)
        self.assertLessEqual(e4["ergonomics"]["s2SameFinger"], base_e["s2SameFinger"] + 1e-12)

    def test_vsplit5_m15_both_pinky_frontier(self):
        blk = self.data["vsplit5M15BothPinkyFrontier"]
        self.assertLess(blk["jsMaxScoreDiff"], 1e-12)
        self.assertLess(blk["jsMaxErgoDiff"], 1e-12)
        base_e = self.data["baseline"]["ergonomics"]
        ref_4col = {r["id"]: r for r in self.data["m16DeepMemoryTrench"]["layouts"]}["wsx4_g8_m15_20_9208"]
        by_id = {r["id"]: r for r in blk["layouts"]}
        req_cols = set(COLUMN_FAMILIES["vsplit5"])

        for row in blk["layouts"]:
            self.assertEqual(row["family"], "vsplit5")
            self.assertEqual(row["memory"]["g"], 8)
            self.assertLessEqual(row["memory"]["lower"], 15)
            self.assertLessEqual(row["memory"]["guard"], 20)
            self.assertLessEqual(row["memory"]["D"], 2)
            self.assertEqual(row["memory"]["wy"], 0)
            self.assertLess(row["scores"]["jsDiff"], 1e-12)
            self.assertLessEqual(row["ergonomics"]["leftPinkyPeak"], 0.0906)
            self.assertLessEqual(row["ergonomics"]["rightPinkyPeak"], base_e["rightPinkyPeak"] + 1e-12)
            gk = row["state"]["groupKeys"]
            triples = {gk[0][i] + gk[1][i] + gk[2][i] for i in range(len(gk[0]))}
            self.assertTrue(req_cols.issubset(triples))

        # 5-col M=15/20 beats 4-col wsx4_g8_m15_20_9208 on error-table-free v5.1, doubled v5.2, and right pinky!
        w15 = by_id["vsplit5_g8_m15_bothPinky_9210"]
        self.assertLess(w15["scores"]["cktV51"], ref_4col["scores"]["cktV51"])
        self.assertLess(w15["scores"]["doubledV52"], ref_4col["scores"]["doubledV52"])
        self.assertLess(w15["ergonomics"]["rightPinkyPeak"], 0.0440)

        # Ultra-low rp & sfb brother achieves rp < 4.26% and sfb < 5.50%
        lsfb = by_id["vsplit5_g8_m15_lowRpSfb_9224"]
        self.assertLess(lsfb["ergonomics"]["rightPinkyPeak"], 0.0426)
        self.assertLess(lsfb["ergonomics"]["s2SameFinger"], 0.0550)

        # M=14/20 and D=1 M=14/19 checks
        self.assertEqual(by_id["vsplit5_g8_m14_bothPinky_9226"]["memory"]["lower"], 14)
        self.assertEqual(by_id["vsplit5_g8_m14_bothPinky_9226"]["memory"]["guard"], 20)
        self.assertEqual(by_id["vsplit5_g8_d1_m14_19_9243"]["memory"]["D"], 1)
        self.assertEqual(by_id["vsplit5_g8_d1_m14_19_9243"]["memory"]["lower"], 14)
        self.assertEqual(by_id["vsplit5_g8_d1_m14_19_9243"]["memory"]["guard"], 19)

    def test_m15_d2_exhaustive_frontier(self):
        blk = self.data["m15D2ExhaustiveFrontier"]
        self.assertLess(blk["jsVerification"]["maxScoreDiff"], 1e-12)
        self.assertLess(blk["jsVerification"]["maxErgoDiff"], 1e-12)
        by_id = {r["id"]: r for r in blk["layouts"]}
        wsx5_plm_cols = {"WSX", "EDC", "TGB", "YHN", "PLM"}
        for row in blk["layouts"]:
            self.assertEqual(row["memory"]["g"], 8)
            self.assertEqual(row["memory"]["lower"], 15)
            self.assertEqual(row["memory"]["guard"], 20)
            self.assertEqual(row["memory"]["D"], 2)
            self.assertEqual(row["memory"]["wy"], 0)
            if row["family"] == "wsx5_plm":
                gk = row["state"]["groupKeys"]
                triples = {gk[0][i] + gk[1][i] + gk[2][i] for i in range(len(gk[0]))}
                self.assertTrue(wsx5_plm_cols.issubset(triples))
        # Key verified milestones
        f9160 = by_id["free0_m15_bp_9160"]
        self.assertLess(f9160["scores"]["cktV52"], 9.160)
        self.assertGreaterEqual(f9160["memory"]["occupiedBuckets"], 436)
        self.assertLess(f9160["ergonomics"]["leftPinkyPeak"], 0.0905)
        self.assertLess(f9160["ergonomics"]["rightPinkyPeak"], 0.0445)
        w9188 = by_id["wsx5_plm_m15_bp_9188"]
        self.assertLess(w9188["scores"]["cktV52"], 9.1885)
        self.assertLess(w9188["ergonomics"]["rightPinkyPeak"], 0.0440)
        self.assertLess(w9188["ergonomics"]["s2SameFinger"], 0.0550)
        w9163 = by_id["wsx5_plm_m15_rp64_9163"]
        self.assertLess(w9163["scores"]["cktV52"], 9.163)
        self.assertLess(w9163["ergonomics"]["leftPinkyPeak"], 0.0906)


if __name__ == "__main__":
    unittest.main()
