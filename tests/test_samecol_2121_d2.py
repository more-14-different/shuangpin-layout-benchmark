import json
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BREAKTHROUGH_JSON = ROOT / "research" / "notes" / "2026-11-30-samecol-2121-d2-breakthrough.json"
JS_VERIFY_JSON = ROOT / "research" / "notes" / "2026-11-30-samecol-2121-d2-js-verification.json"
STAGE4_JSON = ROOT / "research" / "notes" / "2026-12-01-samecol-2121-stage4-serial12h.json"
STAGE4_JS_VERIFY_JSON = ROOT / "research" / "notes" / "2026-12-01-samecol-2121-stage4-js-verification.json"

COLUMN_FAMILIES = {
    "wsx4": ("WSX", "EDC", "TGB", "YHN"),
    "wsz4": ("WSZ", "EDX", "RFC", "YHB"),
    "center4": ("EDX", "RFC", "TGB", "YHN"),
    "vsplit5": ("WSZ", "EDX", "RFC", "TGB", "YHN"),
}


class SameCol2121D2VerificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.breakthrough = json.loads(BREAKTHROUGH_JSON.read_text(encoding="utf-8"))
        cls.js_verify = json.loads(JS_VERIFY_JSON.read_text(encoding="utf-8"))
        cls.verified_by_id = {row["id"]: row for row in cls.js_verify["verified"]}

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

        aux_meta = self.js_verify["auxiliarySemantics"]
        self.assertEqual(aux_meta["shapeKeysByMeaning"], "AVUIO")
        self.assertEqual(aux_meta["toneKeysByTone"], "IVUAO")
        self.assertEqual(aux_meta["toneDigitsByShapeMeaning"], "42310")

    def test_all_finalists_meet_hard_constraints_and_match_js(self):
        self.assertLess(self.js_verify["maxScoreDiff"], 1e-12)
        self.assertLess(self.js_verify["maxErgoDiff"], 1e-12)

        for fam, group in self.breakthrough["families"].items():
            required_cols = set(COLUMN_FAMILIES[fam])
            self.assertGreaterEqual(len(required_cols), 4)
            for role, entry in group.items():
                if entry is None:
                    continue
                vid = f"{fam}:{role}"
                self.assertIn(vid, self.verified_by_id)
                v = self.verified_by_id[vid]
                m = entry["metrics"]

                # Strict M-T1 & D<=2 & wy=0 constraints
                self.assertLessEqual(m["m"], 21, f"{vid} M_lower > 21")
                self.assertLessEqual(m["guard"], 24, f"{vid} M_guard > 24")
                self.assertLessEqual(m["d"], 2, f"{vid} D > 2")
                self.assertEqual(m["wy"], 0, f"{vid} wy != 0")
                self.assertEqual(v["memory"]["lower"], m["m"])
                self.assertEqual(v["memory"]["guard"], m["guard"])
                self.assertEqual(v["memory"]["D"], m["d"])
                self.assertEqual(len(v["memory"]["audit"]["carrierMoves"]), 0)

                # Exact same-column geometry
                gk = entry["state"]["groupKeys"]
                triples = {gk[0][i] + gk[1][i] + gk[2][i] for i in range(len(gk[0]))}
                self.assertTrue(
                    required_cols.issubset(triples),
                    f"{vid} missing columns {required_cols - triples}",
                )

                # Exact JS match on CKT v5.2 and 5 ergonomic metrics
                self.assertAlmostEqual(v["cktV52"], m["cktV52"], delta=1e-12)
                self.assertAlmostEqual(v["ergonomics"]["leftPinkyPeak"], m["pinky"], delta=1e-12)
                self.assertAlmostEqual(v["ergonomics"]["rightPinkyPeak"], m["rightPinky"], delta=1e-12)
                self.assertAlmostEqual(v["ergonomics"]["maxFingerPeak"], m["maxFinger"], delta=1e-12)
                self.assertAlmostEqual(v["ergonomics"]["s2SameFinger"], m["sameFingerOther"], delta=1e-12)
                self.assertAlmostEqual(v["ergonomics"]["homeS2"], m["homeS2"], delta=1e-12)

    def test_champions_beat_liandao_on_both_v52_and_v51(self):
        base = self.verified_by_id["baseline_7e650f7a4c"]
        for fam in ("vsplit5", "center4", "wsx4", "wsz4"):
            champ = self.verified_by_id[f"{fam}:pure_d2_wy0"]
            self.assertLess(champ["cktV52"], base["cktV52"], f"{fam} did not beat baseline on v5.2")
            self.assertLess(champ["cktV51"], base["cktV51"], f"{fam} did not beat baseline on v5.1")

        # vsplit5 has 5 full vertical columns and beats baseline by > 0.02 on v5.2
        v5 = self.verified_by_id["vsplit5:pure_d2_wy0"]
        self.assertGreater(base["cktV52"] - v5["cktV52"], 0.020)
        self.assertGreater(base["cktV51"] - v5["cktV51"], 0.019)

    def test_strict_ergo_branch_respects_all_liandao_ceilings(self):
        base_e = self.verified_by_id["baseline_7e650f7a4c"]["ergonomics"]
        for fam in ("wsx4", "wsz4"):
            ergo = self.verified_by_id[f"{fam}:ergoStrict_d2_wy0"]["ergonomics"]
            self.assertLessEqual(ergo["leftPinkyPeak"], base_e["leftPinkyPeak"] + 1e-12)
            self.assertLessEqual(ergo["rightPinkyPeak"], base_e["rightPinkyPeak"] + 1e-12)
            self.assertLessEqual(ergo["maxFingerPeak"], base_e["maxFingerPeak"] + 1e-12)
            self.assertLessEqual(ergo["s2SameFinger"], base_e["s2SameFinger"] + 1e-12)

    def test_stage4_all_21_layouts_verified_and_consistent(self):
        s4 = json.loads(STAGE4_JSON.read_text(encoding="utf-8"))
        s4_js = json.loads(STAGE4_JS_VERIFY_JSON.read_text(encoding="utf-8"))
        self.assertLess(s4_js["maxScoreDiff"], 1e-12)
        self.assertLess(s4_js["maxErgoDiff"], 1e-12)
        s4_map = {row["id"]: row for row in s4_js["verified"]}
        base = s4_map["baseline_7e650f7a4c"]

        for fam, group in s4["families"].items():
            req_cols = set(COLUMN_FAMILIES[fam])
            for role, entry in group.items():
                if entry is None:
                    continue
                vid = f"{fam}:{role}"
                self.assertIn(vid, s4_map)
                v = s4_map[vid]
                m = entry["metrics"]
                self.assertLessEqual(m["m"], 21)
                self.assertLessEqual(m["guard"], 24)
                self.assertLessEqual(m["d"], 2)
                self.assertEqual(m["wy"], 0)
                self.assertEqual(v["memory"]["lower"], m["m"])
                self.assertEqual(v["memory"]["guard"], m["guard"])
                self.assertEqual(v["memory"]["D"], m["d"])
                self.assertEqual(len(v["memory"]["audit"]["carrierMoves"]), 0)
                gk = entry["state"]["groupKeys"]
                triples = {gk[0][i] + gk[1][i] + gk[2][i] for i in range(len(gk[0]))}
                self.assertTrue(req_cols.issubset(triples))
                self.assertAlmostEqual(v["cktV52"], m["cktV52"], delta=1e-12)
                self.assertAlmostEqual(v["ergonomics"]["leftPinkyPeak"], m["pinky"], delta=1e-12)
                self.assertAlmostEqual(v["ergonomics"]["rightPinkyPeak"], m["rightPinky"], delta=1e-12)

        # All 4 families beat baseline on both v5.2 and v5.1; wsz4 reaches 9.1120 and vsplit5 lpStrict beats baseline
        for fam in ("vsplit5", "wsz4", "wsx4", "center4"):
            ch = s4_map[f"{fam}:pure_d2_wy0"]
            self.assertLess(ch["cktV52"], base["cktV52"] - 0.019)
            self.assertLess(ch["cktV51"], base["cktV51"] - 0.016)
        self.assertLess(s4_map["vsplit5:lpStrict_d2_wy0"]["cktV52"], base["cktV52"])
        self.assertLess(s4_map["wsx4:balanced_d2_wy0"]["cktV52"], base["cktV52"])
        self.assertLess(s4_map["wsz4:lpStrict_d2_wy0"]["cktV52"], base["cktV52"])


if __name__ == "__main__":
    unittest.main()
