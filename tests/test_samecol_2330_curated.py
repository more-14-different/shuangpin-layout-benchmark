"""Regression and semantic-invariant tests for the compacted 23x30 D=0..D=3
curated Pareto database and published R11 flagship (T2330-COL10-M11-D1-RP75).
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2330_common import INITIAL_KEYS_23, TONE_REGIONS_2330, memory_2330, state_hash

CURATED_PATH = ROOT / "research/config/toned-2330-curated-frontiers.json"
PUB_SPEC_PATH = ROOT / "research/config/toned-2330-col10-m11-d1-rp75.json"
PUB_NOTE_PATH = ROOT / "research/notes/2026-12-24-col10-2330-c44cc8c9-r11-publication.json"


def test_auxiliary_semantics_roundtrip():
    """Verify AEUIO <-> IEUAO paired invariant (42310) via tools/auxiliary_semantics.js."""
    res = subprocess.run(
        [
            "node",
            "-e",
            "const aux = require('./tools/auxiliary_semantics.js'); "
            "if (aux.shapeKeysFromToneKeys('IEUAO') !== 'AEUIO') throw new Error('shape mismatch'); "
            "if (aux.toneKeysFromShapeKeys('AEUIO') !== 'IEUAO') throw new Error('tone mismatch');",
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert res.returncode == 0


def test_curated_2330_database_invariants():
    db = json.loads(CURATED_PATH.read_text(encoding="utf8"))
    assert len(db["champions"]) == 8
    assert db["closureAudit65d5"]["strict10ColBeaten"] is False
    c = db["contract"]
    assert c["auxiliaryKeySet"] == "AEUIO"
    assert c["shapeKeysByMeaning"] == "AEUIO"
    assert c["toneKeysByTone"] == "IEUAO"
    assert c["toneDigitsByShapeMeaning"] == "42310"

    by_id = {x["id"]: x for x in db["champions"]}
    seen_hashes = set()
    for cid, item in by_id.items():
        st = item["state"]
        assert state_hash(st) == item["hash"], cid
        assert item["hash"] not in seen_hashes, cid
        seen_hashes.add(item["hash"])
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

    assert by_id["d1_rp75_published"]["robustPolicy"]["score"] < 8.084
    assert by_id["d2_rp55_flagship"]["robustPolicy"]["score"] < by_id["d1_rp55_flagship"]["robustPolicy"]["score"] - 0.05
    assert by_id["d2_rp55_8col_KA"]["robustPolicy"]["score"] < by_id["d2_rp55_flagship"]["robustPolicy"]["score"] - 0.03
    assert by_id["d2_unr_ceiling"]["robustPolicy"]["score"] < 8.00


def test_d3_saturation_and_tone_row_optimality():
    db = json.loads(CURATED_PATH.read_text(encoding="utf8"))

    # Confirm D=0 > D=1 > D=2 > D=3 monotonic progression and D=2 -> D=3 saturation (< 0.01) across all 5 tiers
    sat = db["saturationD0ToD3"]
    assert len(sat) == 5
    for tier, row in sat.items():
        assert row["D0"]["score1x"] > row["D1"]["score1x"] > row["D2"]["score1x"] > row["D3"]["score1x"], tier
        assert 0.0 <= row["gainD2ToD3"] < 0.010, (tier, row["gainD2ToD3"])

    # Confirm Huandao tone-row permutation [0, 1, 2] (t23=Upper, t4=Home, t15=Lower) is strictly #1 out of all 6
    for label, rows in db["toneRowAblation"].items():
        assert len(rows) == 6, label
        assert rows[0]["perm"] == [0, 1, 2], (label, rows[0])
        assert rows[1]["delta"] > 0.04, label


def test_r11_published_col10_flagship_matches_curated():
    db = json.loads(CURATED_PATH.read_text(encoding="utf8"))
    spec = json.loads(PUB_SPEC_PATH.read_text(encoding="utf8"))
    pub = json.loads(PUB_NOTE_PATH.read_text(encoding="utf8"))

    cur_entry = next(x for x in db["champions"] if x["id"] == "d1_rp75_published")
    assert spec["id"] == "T2330-COL10-M11-D1-RP75"
    assert spec["layoutHash"] == cur_entry["hash"]
    assert state_hash(spec["state"]) == cur_entry["hash"]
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
    assert abs(pub["scores"]["v61"] - cur_entry["robustPolicy"]["score"]) < 1e-12
    assert pub["scores"]["v61"] < 8.084
    assert pub["scores"]["v52"] < 8.49
