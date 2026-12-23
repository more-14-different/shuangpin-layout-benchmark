"""Regression and semantic-invariant tests across 23x23 D=0 / D=1 / D=2 frontiers."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2323_common import COLUMN_FAMILIES_23, memory_2323, state_hash


def _validate_frontier_file(path: Path, expected_d: int):
    data = json.loads(path.read_text(encoding="utf8"))
    c = data["contract"]
    assert c["capacity"] == [23, 23]
    assert c["auxiliaryKeySet"] == "AVUIO"
    assert c["shapeKeysByMeaning"] == "AVUIO"
    assert c["toneKeysByTone"] == "IVUAO"
    assert c["toneDigitsByShapeMeaning"] == "42310"
    assert c["D"] == expected_d
    assert c["wy"] == 0
    assert c["carriers"] == 1
    assert len(data["finalists"]) >= 10

    for entry in data["finalists"]:
        st = entry["state"]
        assert state_hash(st) == entry["hash"]
        m = memory_2323(st)
        assert m["valid"]
        assert m["D"] == expected_d
        assert m["wy"] == 0
        assert m["carriers"] == 1
        assert m["lower"] == entry["memory"]["lower"]
        assert m["guard"] == entry["memory"]["guard"]
        assert entry["frozen"]["score1x"] < 9.30
        assert entry["latestUpstreamV5"]["score1x"] < 9.50
        # Verify column-family membership matches declared track names
        triples = {(st["groupKeys"][0][i], st["groupKeys"][1][i], st["groupKeys"][2][i]) for i in range(m["g"])}
        for tr in entry["tracks"]:
            if "vsplit5_pcol" in tr:
                assert all(col in triples for col in COLUMN_FAMILIES_23["vsplit5_pcol"])
            elif "vsplit5" in tr:
                assert all(col in triples for col in COLUMN_FAMILIES_23["vsplit5"])
            elif "wsx4_pcol" in tr:
                assert all(col in triples for col in COLUMN_FAMILIES_23["wsx4_pcol"])
            elif "wsx4" in tr:
                assert all(col in triples for col in COLUMN_FAMILIES_23["wsx4"])


def test_d1_frontier_integrity_and_gains():
    p_d0 = ROOT / "research/config/toned-2323-d0-samecol-ckt61-v7-frontier.json"
    p_d1 = ROOT / "research/config/toned-2323-d1-samecol-ckt61-v7-frontier.json"
    _validate_frontier_file(p_d0, expected_d=0)
    _validate_frontier_file(p_d1, expected_d=1)

    d1 = json.loads(p_d1.read_text(encoding="utf8"))
    by_tr = {}
    for e in d1["finalists"]:
        for tr in e["tracks"]:
            if tr not in by_tr or e["frozen"]["score1x"] < by_tr[tr]["frozen"]["score1x"]:
                by_tr[tr] = e

    # Key D=1 milestones verified
    assert by_tr["rp45_wsx4"]["frozen"]["score1x"] < 9.01
    assert by_tr["rp45_wsx4"]["ergonomics"]["rpPeak4"] <= 0.045
    assert by_tr["rp55_wsx4"]["frozen"]["score1x"] < 8.95
    assert by_tr["rp55_wsx4"]["ergonomics"]["rpPeak4"] <= 0.055
    assert by_tr["rp75_wsx4"]["frozen"]["score1x"] < 8.86
    assert by_tr["unr_vsplit5_pcol"]["frozen"]["score1x"] < 8.82


def test_d2_frontier_if_present():
    p_d2 = ROOT / "research/config/toned-2323-d2-samecol-ckt61-v7-frontier.json"
    assert p_d2.exists()
    _validate_frontier_file(p_d2, expected_d=2)

    d2 = json.loads(p_d2.read_text(encoding="utf8"))
    by_tr = {}
    for e in d2["finalists"]:
        for tr in e["tracks"]:
            if tr not in by_tr or e["frozen"]["score1x"] < by_tr[tr]["frozen"]["score1x"]:
                by_tr[tr] = e

    # Key D=2 milestones verified
    assert by_tr["rp45_wsx4"]["frozen"]["score1x"] < 8.99
    assert by_tr["rp45_wsx4"]["ergonomics"]["rpPeak4"] <= 0.045
    assert by_tr["ergo_all4_rp45"]["frozen"]["score1x"] < 9.00
    assert by_tr["ergo_all4_rp45"]["ergonomics"]["lpPeak4"] <= 0.0905
    assert by_tr["ergo_all4_rp45"]["ergonomics"]["rpPeak4"] <= 0.045
    assert by_tr["rp55_wsx4"]["frozen"]["score1x"] < 8.91
    assert by_tr["rp55_wsx4"]["ergonomics"]["rpPeak4"] <= 0.055
    assert by_tr["ergo_dual_pinky"]["frozen"]["score1x"] < 8.99
    assert by_tr["ergo_dual_pinky"]["ergonomics"]["lpPeak4"] <= 0.082
    assert by_tr["ergo_dual_pinky"]["ergonomics"]["rpPeak4"] <= 0.050
    assert by_tr["ergo_all4_strict"]["frozen"]["score1x"] < 8.98
    assert by_tr["unr_wsx4"]["frozen"]["score1x"] < 8.78
    assert by_tr["unr_vsplit5_pcol"]["frozen"]["score1x"] < 8.79


def test_master_frontier_saturation_and_144_policy_audit():
    p_master = ROOT / "research/config/toned-2323-d0-d1-d2-samecol-ckt61-v7-frontier.json"
    assert p_master.exists()
    m = json.loads(p_master.read_text(encoding="utf8"))
    c = m["contract"]
    assert c["shapeKeysByMeaning"] == "AVUIO"
    assert c["toneKeysByTone"] == "IVUAO"
    assert c["toneDigitsByShapeMeaning"] == "42310"

    sat = m["saturationD0ToD3"]
    # Monotonic improvement D0 > D1 > D2 > D3 on core tracks
    for tr in ("rp45_wsx4", "rp55_wsx4", "rp75_wsx4", "unr_wsx4"):
        row = sat[tr]
        assert row["D0"]["score1x"] > row["D1"]["score1x"] > row["D2"]["score1x"] > row["D3"]["score1x"]

    # 144-policy x 4096-scenario audit invariants
    aud = m["policyAudit144x4096"]
    assert len(aud) >= 16
    li = next(x for x in aud if x["label"] == "Liandao_21x21_D2")
    assert li["robustPolicy"] == "21/231/14"
    # Every 23x23 flagship has < 0.15% worst-case relative regret under Liandao's 21/231/14 policy across all 4,096 fee points
    for rec in aud:
        assert rec["defaultMaxRelRegret"] < 0.0015
        assert rec["robustMaxRelRegret"] <= rec["defaultMaxRelRegret"] + 1e-12


def test_ultralow_m_and_reversed_tone_ablation():
    p_u = ROOT / "research/config/toned-2323-ultralow-m-g7-g8-ckt61-v7-frontier.json"
    p_r = ROOT / "research/config/toned-2323-reversed-tones-ckt61-v7-frontier.json"
    assert p_u.exists() and p_r.exists()
    u = json.loads(p_u.read_text(encoding="utf8"))
    r = json.loads(p_r.read_text(encoding="utf8"))
    assert u["contract"]["shapeKeysByMeaning"] == "AVUIO"
    assert r["contract"]["toneKeysByTone"] == "IVUAO"

    by_u = {tr: e for e in u["finalists"] for tr in e["tracks"]}
    by_r = {tr: e for e in r["finalists"] for tr in e["tracks"]}

    # Zero-merge G=7 M=10/16 beats 8.96, D=0 G=8 M=12/17 beats 5216eec2 (8.9112), D=1 G=8 rp75 beats 8.90
    assert by_u["d0_g7_m10_unr"]["memory"]["merges"] == 0
    assert by_u["d0_g7_m10_unr"]["memory"]["lower"] == 10
    assert by_u["d0_g7_m10_unr"]["frozen"]["score1x"] < 8.96
    assert by_u["d0_g8_m12_unr"]["frozen"]["score1x"] < 8.905
    assert by_u["d1_g8_m13_rp75"]["frozen"]["score1x"] < 8.90
    assert by_u["d1_g8_m13_rp75"]["ergonomics"]["rpPeak4"] <= 0.075

    # Standard (Line A) strictly beats reversed (Line B) on matched head-to-head tracks
    for tr in ("d0_g7_m10_unr", "d0_g8_m12_unr", "d1_g8_m13_rp75"):
        assert by_u[tr]["frozen"]["score1x"] < by_r[tr]["frozen"]["score1x"] - 0.08

    # High-bucket M=10/16 & M=11/17 frontier verification
    p_hb = ROOT / "research/config/toned-2323-m10-m11-highbucket-ckt61-v7-frontier.json"
    assert p_hb.exists()
    hb = json.loads(p_hb.read_text(encoding="utf8"))
    by_hb = {tr: e for e in hb["finalists"] for tr in e["tracks"]}
    assert by_hb["d1_g7_m11_fast"]["frozen"]["score1x"] < 8.93
    assert by_hb["d1_g7_m11_fast"]["memory"]["merges"] == 0
    assert by_hb["d0_g8_m11_fast"]["occupiedBuckets"] >= 484
    assert by_hb["d0_g8_m11_fast"]["frozen"]["score1x"] < 8.96

    # G=9 full-saturation (usedRows=[7,9,7], 0 empty final keys!) low-rule frontier
    p_sat = ROOT / "research/config/toned-2323-g9-saturated-lowm-ckt61-v7-frontier.json"
    assert p_sat.exists()
    sat = json.loads(p_sat.read_text(encoding="utf8"))
    by_sat = {tr: e for e in sat["finalists"] for tr in e["tracks"]}
    for e in sat["finalists"]:
        assert e["memory"]["g"] == 9
        assert e["memory"]["usedRows"] == [7, 9, 7]
    assert by_sat["d0_g9_m12_unr"]["memory"]["lower"] == 12
    assert by_sat["d0_g9_m12_unr"]["occupiedBuckets"] >= 505
    assert by_sat["d0_g9_m12_unr"]["frozen"]["score1x"] < 8.94
    assert by_sat["d0_g9_m13_unr"]["memory"]["lower"] == 13
    assert by_sat["d0_g9_m13_unr"]["occupiedBuckets"] >= 499
    assert by_sat["d0_g9_m13_unr"]["frozen"]["score1x"] < 8.85

    # Deep push on D=0 M=12/18 and M=13/18
    p_push = ROOT / "research/config/toned-2323-g9-m12-m13-push-ckt61-v7-frontier.json"
    assert p_push.exists()
    push = json.loads(p_push.read_text(encoding="utf8"))
    by_p = {tr: e for e in push["finalists"] for tr in e["tracks"]}
    assert by_p["d0_g9_m12_unr"]["memory"]["lower"] == 12
    assert by_p["d0_g9_m12_unr"]["occupiedBuckets"] >= 503
    assert by_p["d0_g9_m12_unr"]["frozen"]["score1x"] < 8.91
    assert by_p["d0_g9_m13_unr"]["closed"] is True
    assert by_p["d0_g9_m13_b500"]["occupiedBuckets"] >= 503
    assert by_p["d0_g9_m13_b500"]["ergonomics"]["lpPeak4"] <= 0.0905


def test_g9_lowrule_batchA_d0_frontier():
    p_a = ROOT / "research/config/toned-2323-g9-lowrule-d0-frontier.json"
    assert p_a.exists()
    data = json.loads(p_a.read_text(encoding="utf8"))
    c = data["contract"]
    assert c["shapeKeysByMeaning"] == "AVUIO"
    assert c["toneKeysByTone"] == "IVUAO"
    assert c["toneDigitsByShapeMeaning"] == "42310"
    assert c["usedRows"] == [7, 9, 7]

    by_tr = {tr: e for e in data["finalists"] for tr in e["tracks"]}
    for e in data["finalists"]:
        st = e["state"]
        assert state_hash(st) == e["hash"]
        m = memory_2323(st)
        assert m["valid"] and m["D"] == 0 and m["g"] == 9 and m["usedRows"] == [7, 9, 7] and m["merges"] <= 4

    # Batch A broke BOTH D=0 M=12/18 (< 8.90, closed!) and D=0 M=13/18 (< 8.835!) records
    assert by_tr["d0_m12_unr"]["memory"]["lower"] == 12
    assert by_tr["d0_m12_unr"]["frozen"]["score1x"] < 8.895
    assert by_tr["d0_m12_unr"]["closed"] is True
    assert by_tr["d0_m12_b505"]["occupiedBuckets"] >= 505
    assert by_tr["d0_m12_b505"]["frozen"]["score1x"] < 8.90
    assert by_tr["d0_m12_b509"]["occupiedBuckets"] >= 509
    assert by_tr["d0_m12_b509"]["frozen"]["score1x"] < 8.915
    assert by_tr["d0_m12_lp905"]["ergonomics"]["lpPeak4"] <= 0.0905
    assert by_tr["d0_m12_lp905"]["frozen"]["score1x"] < 8.905
    assert by_tr["d0_m12_rp75"]["ergonomics"]["rpPeak4"] <= 0.075
    assert by_tr["d0_m12_rp75"]["frozen"]["score1x"] < 8.99
    assert by_tr["d0_m13_unr"]["memory"]["lower"] == 13
    assert by_tr["d0_m13_unr"]["frozen"]["score1x"] < 8.835
    assert by_tr["d0_m13_b500"]["occupiedBuckets"] >= 500
    assert by_tr["d0_m13_b500"]["frozen"]["score1x"] < 8.84
    assert by_tr["d0_m13_lp905"]["ergonomics"]["lpPeak4"] <= 0.0905
    assert by_tr["d0_m13_lp905"]["frozen"]["score1x"] < 8.845
    assert by_tr["d0_m13_rp75"]["ergonomics"]["rpPeak4"] <= 0.075
    assert by_tr["d0_m13_rp75"]["frozen"]["score1x"] < 8.955
    assert by_tr["d0_m13_6col"]["occupiedBuckets"] >= 500
    assert by_tr["d0_m13_6col"]["frozen"]["score1x"] < 8.87


def test_g9_lowrule_batchB_d1_frontier():
    p_b = ROOT / "research/config/toned-2323-g9-lowrule-d1-frontier.json"
    assert p_b.exists()
    data = json.loads(p_b.read_text(encoding="utf8"))
    c = data["contract"]
    assert c["shapeKeysByMeaning"] == "AVUIO"
    assert c["toneKeysByTone"] == "IVUAO"
    assert c["toneDigitsByShapeMeaning"] == "42310"
    assert c["usedRows"] == [7, 9, 7]

    by_tr = {tr: e for e in data["finalists"] for tr in e["tracks"]}
    for e in data["finalists"]:
        st = e["state"]
        assert state_hash(st) == e["hash"]
        m = memory_2323(st)
        assert m["valid"] and m["D"] == 1 and m["g"] == 9 and m["usedRows"] == [7, 9, 7] and m["merges"] <= 4

    # Batch B D=1 ergonomics-first breakthroughs (zh/ch evacuated off right pinky!)
    assert by_tr["d1_m13_rp75"]["ergonomics"]["rpPeak4"] <= 0.075
    assert by_tr["d1_m13_rp75"]["frozen"]["score1x"] < 8.915
    assert by_tr["d1_m13_rp55"]["ergonomics"]["rpPeak4"] <= 0.055
    assert by_tr["d1_m13_rp55"]["frozen"]["score1x"] < 8.995
    assert by_tr["d1_m13_all4_rp55"]["ergonomics"]["lpPeak4"] <= 0.0905
    assert by_tr["d1_m13_all4_rp55"]["ergonomics"]["rpPeak4"] <= 0.055
    assert by_tr["d1_m14_rp75"]["ergonomics"]["rpPeak4"] <= 0.075
    assert by_tr["d1_m14_rp75"]["frozen"]["score1x"] < 8.855
    assert by_tr["d1_m14_rp75"]["closed"] is True
    assert by_tr["d1_m14_b500_rp75"]["occupiedBuckets"] >= 500
    assert by_tr["d1_m14_b500_rp75"]["frozen"]["score1x"] < 8.865
    assert by_tr["d1_m14_rp55"]["ergonomics"]["rpPeak4"] <= 0.055
    assert by_tr["d1_m14_rp55"]["frozen"]["score1x"] < 8.94
    assert by_tr["d1_m14_all4_rp55"]["ergonomics"]["lpPeak4"] <= 0.0905
    assert by_tr["d1_m14_all4_rp55"]["ergonomics"]["rpPeak4"] <= 0.055
    assert by_tr["d1_m14_all4_rp55"]["ergonomics"]["liPeak4"] <= 0.2295
    assert by_tr["d1_m14_all4_rp55"]["ergonomics"]["riPeak4"] <= 0.2625
    assert by_tr["d1_m14_all4_rp55"]["frozen"]["score1x"] < 8.955
    assert by_tr["d1_m14_rp45"]["ergonomics"]["rpPeak4"] <= 0.045
    assert by_tr["d1_m14_rp45"]["frozen"]["score1x"] < 9.02
    assert by_tr["d1_m14_unr"]["frozen"]["score1x"] < 8.805


def test_g9_lowrule_batchC_d2_frontier():
    p_c = ROOT / "research/config/toned-2323-g9-lowrule-d2-frontier.json"
    assert p_c.exists()
    data = json.loads(p_c.read_text(encoding="utf8"))
    c = data["contract"]
    assert c["shapeKeysByMeaning"] == "AVUIO"
    assert c["toneKeysByTone"] == "IVUAO"
    assert c["toneDigitsByShapeMeaning"] == "42310"
    assert c["usedRows"] == [7, 9, 7]

    by_tr = {tr: e for e in data["finalists"] for tr in e["tracks"]}
    for e in data["finalists"]:
        st = e["state"]
        assert state_hash(st) == e["hash"]
        m = memory_2323(st)
        assert m["valid"] and m["D"] == 2 and m["g"] == 9 and m["usedRows"] == [7, 9, 7] and m["merges"] <= 4

    # Batch C D=2 dual-evacuation ergonomic breakthroughs (both zh & ch off right pinky!)
    assert by_tr["d2_m15_all4_rp45"]["ergonomics"]["rpPeak4"] <= 0.045
    assert by_tr["d2_m15_all4_rp45"]["ergonomics"]["lpPeak4"] <= 0.0905
    assert by_tr["d2_m15_all4_rp45"]["ergonomics"]["liPeak4"] <= 0.2295
    assert by_tr["d2_m15_all4_rp45"]["ergonomics"]["riPeak4"] <= 0.2625
    assert by_tr["d2_m15_all4_rp45"]["frozen"]["score1x"] < 9.015
    assert by_tr["d2_m15_rp45"]["ergonomics"]["rpPeak4"] <= 0.045
    assert by_tr["d2_m15_rp45"]["frozen"]["score1x"] < 9.00
    assert by_tr["d2_m15_dual_pinky"]["ergonomics"]["lpPeak4"] <= 0.0825
    assert by_tr["d2_m15_dual_pinky"]["ergonomics"]["rpPeak4"] <= 0.050
    assert by_tr["d2_m15_dual_pinky"]["frozen"]["score1x"] < 8.98
    assert by_tr["d2_m15_rp55"]["ergonomics"]["rpPeak4"] <= 0.055
    assert by_tr["d2_m15_rp55"]["frozen"]["score1x"] < 8.925
    assert by_tr["d2_m15_b500_rp55"]["occupiedBuckets"] >= 500
    assert by_tr["d2_m15_b500_rp55"]["ergonomics"]["rpPeak4"] <= 0.055
    assert by_tr["d2_m15_b500_rp55"]["frozen"]["score1x"] < 8.94
    assert by_tr["d2_m15_rp75"]["ergonomics"]["rpPeak4"] <= 0.075
    assert by_tr["d2_m15_rp75"]["frozen"]["score1x"] < 8.84
    assert by_tr["d2_m14_rp75"]["occupiedBuckets"] >= 500
    assert by_tr["d2_m14_rp75"]["frozen"]["score1x"] < 8.895
    assert by_tr["d2_m14_5col_rp45"]["ergonomics"]["rpPeak4"] <= 0.045
    assert by_tr["d2_m14_5col_rp45"]["frozen"]["score1x"] < 9.05


def test_g9_lowrule_batchD_unified_frontier():
    p_d = ROOT / "research/config/toned-2323-g9-lowrule-d0-d1-d2-unified-frontier.json"
    assert p_d.exists()
    data = json.loads(p_d.read_text(encoding="utf8"))
    c = data["contract"]
    assert c["shapeKeysByMeaning"] == "AVUIO"
    assert c["toneKeysByTone"] == "IVUAO"
    assert c["toneDigitsByShapeMeaning"] == "42310"
    assert c["usedRows"] == [7, 9, 7]

    by_tr = {tr: e for e in data["finalists"] for tr in e["tracks"]}
    for e in data["finalists"]:
        st = e["state"]
        assert state_hash(st) == e["hash"]
        m = memory_2323(st)
        assert m["valid"] and m["g"] == 9 and m["usedRows"] == [7, 9, 7] and m["merges"] <= 4

    # Batch D breakthroughs & unified closure across D=0, D=1, D=2 + r=5 saturation probes
    assert by_tr["d0_m12_unr"]["frozen"]["score1x"] < 8.89
    assert by_tr["d0_m12_b505"]["occupiedBuckets"] >= 505
    assert by_tr["d0_m12_b505"]["frozen"]["score1x"] < 8.898
    assert by_tr["d0_m13_unr"]["frozen"]["score1x"] < 8.831
    assert by_tr["d0_m13_unr"]["occupiedBuckets"] >= 502
    assert by_tr["d0_m13_unr"]["closed"] is True
    assert by_tr["d1_m14_rp75"]["closed"] is True
    assert by_tr["d1_m14_all4_rp55"]["closed"] is True
    assert by_tr["d2_m15_dual_pinky"]["closed"] is True
    assert by_tr["d2_m15_b500_rp55"]["closed"] is True
    assert by_tr["d2_m15_all4_rp45"]["closed"] is True
    assert by_tr["probe_d1_r5_rp55"]["closed"] is True
    assert by_tr["probe_d2_r5_all4"]["frozen"]["score1x"] < 9.00
    assert by_tr["probe_d2_r5_all4"]["closed"] is True

    # Batch E final certification: ALL 21/21 unique champions 100% closed + 144x4096 minimax policy audit!
    cs = data["campaignSummary"]
    assert cs["allClosedCount"] == cs["uniqueFinalistsCount"] == len(data["finalists"])
    assert cs["totalExactEvaluations"] > 130000
    for e in data["finalists"]:
        assert e["closed"] is True

    pol = data["policyAudit144x4096"]
    assert len(pol) == len(data["finalists"]) + 1
    for rec in pol:
        assert rec["defaultPolicy"] == "21/231/14"
        assert rec["defaultMaxRelRegret"] < 0.0015
        assert rec["robustMaxRelRegret"] <= rec["defaultMaxRelRegret"] + 1e-12

    # Verify r=3 -> r=4 -> r=5 saturation knee & D=0 -> D=1 -> D=2 ergonomic ROI
    roi = data["roiCurves"]
    r_d1 = roi["ruleSaturationG9"]["d1_rp55"]
    assert (r_d1["r3_M13"] - r_d1["r4_M14"]) > 0.045
    assert (r_d1["r4_M14"] - r_d1["r5_M15"]) < 0.015
    d_rp75 = roi["dProgressionG9_r4"]["rp75"]
    assert (d_rp75["D0_M13"] - d_rp75["D1_M14"]) > 0.095
    assert (d_rp75["D1_M14"] - d_rp75["D2_M15"]) < 0.025


def test_d1_m14_rp75_proof_or_falsify():
    p_pf = ROOT / "research/config/toned-2323-d1-m14-rp75-proof-or-falsify.json"
    assert p_pf.exists()
    data = json.loads(p_pf.read_text(encoding="utf8"))
    assert data["verdictStrictContract"] == "SURVIVED_STRICT_CERTIFIED"
    assert data["totalEvaluated"] > 10000
    by_tr = {tr: e for e in data["finalists"] for tr in e["tracks"]}
    # 95602158 survived strict wsx4 AND column-free (family="none") relaxation!
    assert by_tr["strict_d1_m14_rp75"]["hash"].startswith("95602158")
    assert by_tr["free_col_rp75"]["hash"].startswith("95602158")
    assert by_tr["strict_d1_m14_rp75"]["closed"] is True
    # Surgical Pareto companions
    assert by_tr["dominate_lp905"]["ergonomics"]["lpPeak4"] <= 0.0905
    assert by_tr["dominate_lp905"]["frozen"]["score1x"] < 8.875
    assert by_tr["dominate_rp68"]["ergonomics"]["rpPeak4"] <= 0.068
    assert by_tr["dominate_rp68"]["frozen"]["score1x"] < 8.875
    assert by_tr["dominate_b500"]["occupiedBuckets"] >= 500
    assert by_tr["dominate_b500"]["frozen"]["score1x"] < 8.865


def test_rp66_f6c6756a_push_frontier():
    p_f = ROOT / "research/config/toned-2323-rp66-f6c6756a-push-frontier.json"
    assert p_f.exists()
    data = json.loads(p_f.read_text(encoding="utf8"))
    assert data["totalEvaluated"] > 10000
    by_tr = {tr: e for e in data["finalists"] for tr in e["tracks"]}
    for e in data["finalists"]:
        st = e["state"]
        assert state_hash(st) == e["hash"]
        m = memory_2323(st)
        assert m["valid"] and m["g"] == 9 and m["usedRows"] == [7, 9, 7] and m["merges"] <= 4
        assert e["ergonomics"]["rpPeak4"] <= 0.066

    # Three distinct ways that strictly beat f6c6756a (8.871408):
    # 1. Strict D=1 M=14/19 wsx4: 50d4a72c (< 8.870, B=497, SFBc=5.78%!)
    assert by_tr["d1_m14_rp66"]["frozen"]["score1x"] < 8.871408
    assert by_tr["d1_m14_rp66"]["occupiedBuckets"] >= 497
    # 2. D=1 M=14/19 wsx3 (Q<->W swap): 550487f8 (< 8.863, LP4<=9.05%, strictly dominates f6c6756a on speed+ergo+SFB!)
    assert by_tr["d1_m14_rp66_free"]["frozen"]["score1x"] < 8.865
    assert by_tr["d1_m14_rp66_free"]["ergonomics"]["lpPeak4"] <= 0.0905
    # 3. D=2 M=15/20 wsx4: 40fabb5e (< 8.849 — beats even 95602158 at RP4=6.56%!)
    assert by_tr["d2_m15_rp66"]["frozen"]["score1x"] < 8.849899
    assert by_tr["d2_m15_rp66"]["ergonomics"]["rpPeak4"] <= 0.066
    # RP4 <= 6.0% frontier
    assert by_tr["d1_m14_rp60"]["ergonomics"]["rpPeak4"] <= 0.060
    assert by_tr["d1_m14_rp60"]["frozen"]["score1x"] < 8.915
    assert by_tr["d2_m15_rp60"]["ergonomics"]["rpPeak4"] <= 0.060
    assert by_tr["d2_m15_rp60"]["frozen"]["score1x"] < 8.895


def test_rp66_5504_50d4_deep_frontier():
    p_dp = ROOT / "research/config/toned-2323-rp66-5504-50d4-deep-frontier.json"
    assert p_dp.exists()
    data = json.loads(p_dp.read_text(encoding="utf8"))
    by_tr = {tr: e for e in data["finalists"] for tr in e["tracks"]}
    for e in data["finalists"]:
        st = e["state"]
        assert state_hash(st) == e["hash"]
        m = memory_2323(st)
        assert m["valid"] and m["g"] == 9 and m["usedRows"] == [7, 9, 7] and m["merges"] <= 4
        assert e["ergonomics"]["rpPeak4"] <= 0.066

    # All 3 strict 4-col wsx4 tracks are [C] certified!
    assert by_tr["d1_rp66_wsx4_1x"]["hash"].startswith("50d4a72c")
    assert by_tr["d1_rp66_wsx4_1x"]["closed"] is True
    assert by_tr["d1_rp66_wsx4_bal5x"]["frozen"]["scenarios"]["5"] < 8.145
    assert by_tr["d1_rp66_wsx4_bal5x"]["closed"] is True
    assert by_tr["d1_rp66_wsx4_lp905"]["ergonomics"]["lpPeak4"] <= 0.0905
    assert by_tr["d1_rp66_wsx4_lp905"]["closed"] is True
    # Column-relaxed breakthroughs: D=1 2-col 3ae00738 (< 8.845!), D=2 3-col c8a5a346 (< 8.838, 5x < 8.116!)
    assert by_tr["d1_rp66_free"]["frozen"]["score1x"] < 8.846
    assert by_tr["d1_rp66_free"]["ergonomics"]["lpPeak4"] <= 0.0905
    assert by_tr["d2_rp66_free"]["frozen"]["score1x"] < 8.839
    assert by_tr["d2_rp66_free"]["frozen"]["scenarios"]["5"] < 8.117
    assert by_tr["d2_rp66_free"]["ergonomics"]["lpPeak4"] <= 0.0905


def test_5col_rp66_rp75_frontier():
    p_5c = ROOT / "research/config/toned-2323-5col-rp66-rp75-frontier.json"
    assert p_5c.exists()
    data = json.loads(p_5c.read_text(encoding="utf8"))
    by_tr = {tr: e for e in data["finalists"] for tr in e["tracks"]}
    for e in data["finalists"]:
        st = e["state"]
        assert state_hash(st) == e["hash"]
        m = memory_2323(st)
        assert m["valid"] and m["g"] == 9 and m["usedRows"] == [7, 9, 7] and m["merges"] <= 4

    # wsx_rfc5 (5 full vertical cols: WSX/EDC/RFC/TGB/YHN) approaches 50d4a72c (8.8697) with much better 5x & B>500!
    assert by_tr["d1_wsx_rfc5_rp75"]["frozen"]["score1x"] < 8.872
    assert by_tr["d1_wsx_rfc5_rp75"]["frozen"]["scenarios"]["5"] < 8.130
    assert by_tr["d1_wsx_rfc5_rp75"]["occupiedBuckets"] >= 501
    assert by_tr["d2_wsx_rfc5_rp66"]["frozen"]["score1x"] < 8.875
    assert by_tr["d2_wsx_rfc5_rp66"]["occupiedBuckets"] >= 504
    assert by_tr["d2_wsx_rfc5_rp66"]["ergonomics"]["rpPeak4"] <= 0.066
    assert by_tr["d1_wsx_rfc5_rp66"]["frozen"]["score1x"] < 8.895
    assert by_tr["d1_wsx_rfc5_rp66"]["closed"] is True
    assert by_tr["d1_wsx4pcol_rp66"]["frozen"]["score1x"] < 8.920


def test_5col_6col_push_frontier():
    p_56 = ROOT / "research/config/toned-2323-5col-6col-push-frontier.json"
    assert p_56.exists()
    data = json.loads(p_56.read_text(encoding="utf8"))
    by_tr = {tr: e for e in data["finalists"] for tr in e["tracks"]}
    for e in data["finalists"]:
        st = e["state"]
        assert state_hash(st) == e["hash"]
        m = memory_2323(st)
        assert m["valid"] and m["g"] == 9 and m["usedRows"] == [7, 9, 7] and m["merges"] <= 4

    # Part 1: Strict improvements over e2dd4b97 (8.870549) & 0c95e6a6 (8.917874) + wsx4_pcol rp75 smash!
    assert by_tr["d1_wsx_rfc5_rp75"]["frozen"]["score1x"] < 8.870549
    assert by_tr["d1_wsx_rfc5_rp75"]["occupiedBuckets"] >= 503
    assert by_tr["d2_wsx_rfc5_rp66"]["closed"] is True
    assert by_tr["d1_wsx4pcol_rp66"]["frozen"]["score1x"] < 8.910
    assert by_tr["d1_wsx4pcol_rp75"]["frozen"]["score1x"] < 8.866
    assert by_tr["d1_wsx4pcol_rp75"]["frozen"]["scenarios"]["5"] < 8.140
    assert by_tr["d2_wsx4pcol_rp66"]["frozen"]["score1x"] < 8.900
    # Part 2: Low-LP4 6-col (wsx_rfc_pcol6) crushes vsplit5_pcol on BOTH speed & LP4 (< 9.5% vs 12.3%!)
    assert by_tr["d1_rfc_pcol6_rp75"]["frozen"]["score1x"] < 8.890
    assert by_tr["d1_rfc_pcol6_rp75"]["ergonomics"]["lpPeak4"] < 0.095
    assert by_tr["d2_rfc_pcol6_rp66"]["frozen"]["score1x"] < 8.912
    assert by_tr["d2_rfc_pcol6_rp66"]["occupiedBuckets"] >= 505
    assert by_tr["d2_rfc_pcol6_rp66"]["ergonomics"]["lpPeak4"] < 0.095
    assert by_tr["d1_rfc_pcol6_rp66"]["frozen"]["score1x"] < 8.922
    assert by_tr["d1_rfc_pcol6_rp66"]["occupiedBuckets"] >= 501
    assert by_tr["d1_rfc_pcol6_rp66"]["ergonomics"]["lpPeak4"] < 0.095


def test_5col_closure_frontier():
    p_cl = ROOT / "research/config/toned-2323-5col-closure-frontier.json"
    assert p_cl.exists()
    data = json.loads(p_cl.read_text(encoding="utf8"))
    c = data["contract"]
    assert c["shapeKeysByMeaning"] == "AVUIO"
    assert c["toneKeysByTone"] == "IVUAO"
    assert c["toneDigitsByShapeMeaning"] == "42310"
    assert c["usedRows"] == [7, 9, 7]

    by_tr = {tr: e for e in data["finalists"] for tr in e["tracks"]}
    for e in data["finalists"]:
        st = e["state"]
        assert state_hash(st) == e["hash"]
        m = memory_2323(st)
        assert m["valid"] and m["D"] == 1 and m["g"] == 9 and m["usedRows"] == [7, 9, 7] and m["merges"] <= 4
        assert e["closed"] is True
        assert e["rfColumn"]["rfSameFinal"] is True

    # 2-hop breakthrough on strictly disjoint 5-col wsx4_pcol + pure Liandao R-F-N = an!
    wp = by_tr["d1_wsx4pcol_rp75"]
    assert wp["hash"].startswith("ec5d877c")
    assert wp["hash"] == by_tr["d1_wsx4pcol_rf_rp75"]["hash"]
    assert wp["rfColumn"]["rfExactPure"] is True
    assert wp["rfColumn"]["rfTriples"] == ["R-F-N"]
    assert wp["frozen"]["score1x"] < 8.861
    assert wp["frozen"]["scenarios"]["5"] < 8.133
    assert wp["latestUpstreamV5"]["deltaVsLiandao"] < -0.250
    assert wp["occupiedBuckets"] >= 498
    assert wp["ergonomics"]["rpPeak4"] <= 0.075
    assert wp["ergonomics"]["sfbChar"] < 0.060

    # Certified 2-hop local optimum on wsx_rfc5 (b5a51d83 [C], B=503, R-F-C = an)
    rfc = by_tr["d1_wsx_rfc5_rp75"]
    assert rfc["hash"].startswith("b5a51d83")
    assert rfc["rfColumn"]["rfTriples"] == ["R-F-C"]
    assert rfc["frozen"]["score1x"] < 8.8705
    assert rfc["occupiedBuckets"] >= 503
    assert rfc["ergonomics"]["rpPeak4"] <= 0.075


def test_wsx5p_2323_r11_publication():
    cfg_p = ROOT / "research/config/toned-2323-wsx5p-g9-m14-d1.json"
    pub_p = ROOT / "research/notes/2026-12-23-wsx5p-2323-ec5d877c-r11-publication.json"
    assert cfg_p.exists() and pub_p.exists()
    cfg = json.loads(cfg_p.read_text(encoding="utf8"))
    pub = json.loads(pub_p.read_text(encoding="utf8"))
    assert cfg["id"] == "T2323-WSX5P-G9-M14-D1"
    assert cfg["shapeKeysByMeaning"] == "AVUIO"
    assert cfg["toneKeysByTone"] == "IVUAO"
    assert cfg["toneDigitsByShapeMeaning"] == "42310"
    assert cfg["wordAuxiliaryPolicy"] == {"word2": "21", "word3": "231", "word4": "41"}
    assert state_hash(cfg["state"]) == cfg["layoutHash"]
    assert cfg["ckt61"]["score"] < 8.859
    assert cfg["ckt61"]["scenarios"]["5"] < 8.133
    assert cfg["latestUpstreamV5"]["score1x"] < 8.996
    assert pub["id"] == "T2323-WSX5P-G9-M14-D1"
    assert pub["rows"] == 289644
    assert pub["policy"] == {"word2": "21", "word3": "231", "word4": "41"}
    assert pub["scores"]["v61"] < 8.859
    assert pub["scores"]["v52"] < 9.045
    assert pub["scores"]["fa"] > 99.99


def test_2121_ba4a_deep_frontier():
    p_21 = ROOT / "research/config/toned-2121-ba4a-deep-frontier.json"
    assert p_21.exists()
    data = json.loads(p_21.read_text(encoding="utf8"))
    c = data["contract"]
    assert c["capacity"] == [21, 21]
    assert c["shapeKeysByMeaning"] == "AVUIO"
    assert c["toneKeysByTone"] == "IVUAO"
    assert c["toneDigitsByShapeMeaning"] == "42310"
    assert c["usedRows"] == [7, 8, 6]

    by_tr = {tr: e for e in data["finalists"] for tr in e["tracks"]}
    for e in data["finalists"]:
        assert state_hash(e["state"]) == e["hash"]
        assert e["m21"]["valid"] and e["m21"]["g"] == 8 and e["m21"]["usedRows"] == [7, 8, 6]

    # Strict same-constraint 2-hop certified winner beating ba4a54c4 (9.099258)!
    s1 = by_tr["strict_wsx4_rp45"]
    assert s1["hash"].startswith("2d0c7948")
    assert s1["closed"] is True
    assert s1["m21"]["hasQZ"] is True and s1["m21"]["hasRF"] is True
    assert s1["frozen"]["score1x"] < 9.093
    assert s1["ergonomics"]["rpPeak4"] <= 0.045
    assert s1["occupiedBuckets"] >= 428

    # WSX4 RP<=5.0% breakthrough: 75827805 breaks 9.073 (9.0697 under 21/231/41!) & 5x < 8.48!
    s2 = by_tr["wsx4_rp50"]
    assert s2["hash"].startswith("75827805")
    assert s2["frozen"]["score1x"] < 9.073
    assert s2["frozen"]["scenarios"]["5"] < 8.478
    assert s2["ergonomics"]["rpPeak4"] <= 0.050
    assert s2["occupiedBuckets"] >= 429

    # Column-relaxed RP<=4.5% winner: ec5cc733 (< 9.075, SFBc < 6.25%!)
    s3 = by_tr["free_col_m15_rp45"]
    assert s3["hash"].startswith("ec5cc733")
    assert s3["frozen"]["score1x"] < 9.075
    assert s3["ergonomics"]["rpPeak4"] <= 0.045
    assert s3["ergonomics"]["sfbChar"] < 0.063


def test_2121_7582_samecol_frontier():
    p_75 = ROOT / "research/config/toned-2121-7582-samecol-frontier.json"
    assert p_75.exists()
    data = json.loads(p_75.read_text(encoding="utf8"))
    c = data["contract"]
    assert c["capacity"] == [21, 21]
    assert c["shapeKeysByMeaning"] == "AVUIO"
    assert c["toneKeysByTone"] == "IVUAO"
    assert c["toneDigitsByShapeMeaning"] == "42310"

    by_tr = {tr: e for e in data["finalists"] for tr in e["tracks"]}
    for e in data["finalists"]:
        assert state_hash(e["state"]) == e["hash"]
        assert e["m21"]["valid"] and e["m21"]["wsx4"] == 4

    # 2d6f97c8 improves 75827805 on BOTH 1x (9.0720) & 5x (8.4709) with B=429!
    assert by_tr["p7582_wsx4_rp50"]["frozen"]["score1x"] < 9.0721
    assert by_tr["p7582_wsx4_rp50"]["frozen"]["scenarios"]["5"] < 8.472
    assert by_tr["p7582_wsx4_rp50"]["occupiedBuckets"] >= 429
    # 6/8 same-col (RF+QZ) with LP4<=9.40%: 472c3258 (9.0824, 21/231/41=9.0801, RP4=4.02%!)
    c6_lp = by_tr["p7582_6col_qzrf_lp94"]
    assert c6_lp["m21"]["sameColTotal"] == 6 and c6_lp["m21"]["hasRF"] and c6_lp["m21"]["hasQZ"]
    assert c6_lp["frozen"]["score1x"] < 9.083
    assert c6_lp["ergonomics"]["rpPeak4"] < 0.041
    # 6/8 same-col (RF+JM) with strict LP4<=9.05%: 66af1354 (9.0860, LI4=22.65%)
    c6_any = by_tr["p7582_6col_any_rp50"]
    assert c6_any["m21"]["sameColTotal"] == 6 and c6_any["m21"]["hasRF"] and c6_any["m21"]["hasJM"]
    assert c6_any["frozen"]["score1x"] < 9.087
    assert c6_any["ergonomics"]["lpPeak4"] <= 0.0905
    # Strict 6/8 (RF+QZ) & LP4<=9.05% certified [C] at 2d0c7948 (9.0922)
    assert by_tr["p7582_6col_qzrf_rp50"]["hash"].startswith("2d0c7948")
    assert by_tr["p7582_6col_qzrf_rp50"]["closed"] is True
    # 7/8 same-col (WSX4 + RF + QZ + JM): f652031e
    assert by_tr["p7582_7col_rp50"]["m21"]["sameColTotal"] == 7
    assert by_tr["p7582_7col_rp50"]["frozen"]["score1x"] < 9.110


def test_2121_472c_closure_frontier():
    p_47 = ROOT / "research/config/toned-2121-472c-closure-frontier.json"
    assert p_47.exists()
    data = json.loads(p_47.read_text(encoding="utf8"))
    by_tr = {tr: e for e in data["finalists"] for tr in e["tracks"]}
    for e in data["finalists"]:
        assert state_hash(e["state"]) == e["hash"]
        assert e["closed"] is True
        assert e["m21"]["sameColTotal"] == 6 and e["m21"]["hasRF"] and e["m21"]["hasQZ"]
    assert by_tr["c472_lp935_rp45"]["hash"].startswith("472c3258")
    assert by_tr["c472_lp950_rp50"]["hash"].startswith("472c3258")
    assert by_tr["c472_lp935_5x"]["hash"].startswith("2debfa94")
    assert by_tr["c472_lp935_5x"]["frozen"]["scenarios"]["5"] < 8.484
    assert by_tr["c472_lp935_5x"]["latestUpstreamV5"]["score1x"] < 9.222
