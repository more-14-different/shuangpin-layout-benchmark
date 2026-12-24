"""Regression tests for the curated 23x30 D=0..D=3 Pareto database and saturation ablations."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2330_common import INITIAL_KEYS_23, TONE_REGIONS_2330, memory_2330, state_hash

CURATED_PATH = ROOT / "research/config/toned-2330-curated-frontiers.json"
SAT_PATH = ROOT / "research/config/toned-2330-d3-saturation-and-ablations.json"
D2_PATH = ROOT / "research/config/toned-2330-d2-samecol-ckt61-v7-frontier.json"


def test_curated_2330_database_invariants():
    db = json.loads(CURATED_PATH.read_text(encoding="utf8"))
    assert len(db["champions"]) == 13
    c = db["contract"]
    assert c["shapeKeysByMeaning"] == "AEUIO"
    assert c["toneKeysByTone"] == "IEUAO"
    assert c["toneDigitsByShapeMeaning"] == "42310"

    by_id = {x["id"]: x for x in db["champions"]}
    for cid, item in by_id.items():
        st = item["state"]
        assert state_hash(st) == item["hash"], cid
        m = memory_2330(st)
        assert m["valid"] and m["g"] == 10 and m["merges"] == 0, cid
        assert set(st["firstKeys"]) <= set(INITIAL_KEYS_23), cid
        assert not (set(st["firstKeys"]) & set(",.AEUIO")), cid
        for r in range(3):
            assert set(st["groupKeys"][r]) <= set(TONE_REGIONS_2330[r]), (cid, r)
        if item["certification"] == "8/10":
            assert m["samecol10"] == 8, cid
        else:
            assert m["samecol10"] == 10, cid
        assert item["v5Robust"]["deltaVsHuandao"] < -0.04, cid
        assert len(item["robustPolicy"]["top5"]) == 5, cid

    # Verify flagship progression & 8/10 K<->A improvement
    assert by_id["d2_rp55_flagship"]["robustPolicy"]["score"] < by_id["d1_rp55_flagship"]["robustPolicy"]["score"] - 0.05
    assert by_id["d2_rp55_8col_KA"]["robustPolicy"]["score"] < by_id["d2_rp55_flagship"]["robustPolicy"]["score"] - 0.03
    assert by_id["d2_unr_ceiling"]["robustPolicy"]["score"] < 8.00


def test_d3_saturation_and_tone_row_optimality():
    sat = json.loads(SAT_PATH.read_text(encoding="utf8"))
    d2 = json.loads(D2_PATH.read_text(encoding="utf8"))

    # Confirm D=2 -> D=3 gain is < 0.01 across ALL 5 tiers (saturation knee at D=2)
    for tid, entry in sat["d3Tracks"].items():
        d2_sc = d2["tracks"][entry["track"]["d2_ref"]]["winner"]["score"]
        gain = d2_sc - entry["winner"]["score"]
        assert 0.0 <= gain < 0.010, (tid, gain)

    # Confirm Huandao tone-row permutation [0, 1, 2] (t23=Upper, t4=Home, t15=Lower) is strictly #1 out of all 6!
    for label, rows in sat["toneRowAblation"].items():
        assert len(rows) == 6, label
        assert rows[0]["perm"] == [0, 1, 2], (label, rows[0])
        assert rows[1]["score"] - rows[0]["score"] > 0.04, label


def test_r11_published_col10_c44_spec_and_note():
    spec_path = ROOT / "research/config/toned-2330-col10-m11-d1-rp75.json"
    pub_path = ROOT / "research/notes/2026-12-24-col10-2330-c44cc8c9-r11-publication.json"
    spec = json.loads(spec_path.read_text(encoding="utf8"))
    pub = json.loads(pub_path.read_text(encoding="utf8"))
    assert spec["id"] == "T2330-COL10-M11-D1-RP75"
    assert spec["layoutHash"].startswith("65d506a4")
    assert spec["shapeKeysByMeaning"] == "AEUIO"
    assert spec["toneKeysByTone"] == "IEUAO"
    assert spec["toneDigitsByShapeMeaning"] == "42310"
    assert spec["wordAuxiliaryPolicy"] == {"word2": "21", "word3": "21", "word4": "13"}
    m = memory_2330(spec["state"])
    assert (m["lower"], m["guard"], m["D"], m["samecol10"], m["buckets"]) == (11, 14, 1, 10, 626)
    assert pub["id"] == spec["id"]
    assert pub["rows"] == 289644
    assert abs(pub["scores"]["v61"] - spec["ckt61"]["score"]) < 1e-12
    assert pub["scores"]["v61"] < 8.084
    assert pub["scores"]["v52"] < 8.49

