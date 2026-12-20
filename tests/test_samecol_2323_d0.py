"""Regression & contract verification tests for the 23x23 D=0 same-column CKT 6.1 v7 frontier."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2323_common import (
    COLUMN_FAMILIES_23,
    SOUND_KEYS_23,
    TONE_REGIONS_23,
    memory_2323,
    state_hash,
)

FRONTIER_PATH = ROOT / "research/config/toned-2323-d0-samecol-ckt61-v7-frontier.json"


def test_auxiliary_semantics_roundtrip():
    """Verify AVUIO <-> IVUAO paired invariant (42310) via tools/auxiliary_semantics.js."""
    res = subprocess.run(
        [
            "node",
            "-e",
            "const aux = require('./tools/auxiliary_semantics.js'); "
            "const r = aux.shapeKeysFromToneKeys('IVUAO'); "
            "if (r !== 'AVUIO') throw new Error('expected AVUIO, got ' + r); "
            "if (aux.toneKeysFromShapeKeys('AVUIO') !== 'IVUAO') throw new Error('roundtrip failed');",
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert res.returncode == 0


def test_frontier_contract_and_ledger():
    data = json.loads(FRONTIER_PATH.read_text(encoding="utf8"))
    c = data["contract"]
    assert c["capacity"] == [23, 23]
    assert c["soundKeys"] == SOUND_KEYS_23
    assert c["shapeKeysByMeaning"] == "AVUIO"
    assert c["toneKeysByTone"] == "IVUAO"
    assert c["toneDigitsByShapeMeaning"] == "42310"
    assert c["D"] == 0 and c["wy"] == 0 and c["carriers"] == 1
    assert c["wordAuxiliaryPolicy"] == {"word2": "21", "word3": "231", "word4": "14"}

    finalists = data["finalists"]
    assert len(finalists) >= 10

    seen_hashes = set()
    for f in finalists:
        st = f["state"]
        assert state_hash(st) == f["hash"]
        assert f["hash"] not in seen_hashes
        seen_hashes.add(f["hash"])

        m = memory_2323(st)
        assert m["valid"] is True
        assert m["D"] == 0
        assert m["wy"] == 0
        assert m["carriers"] == 1
        assert m["lower"] == f["memory"]["lower"]
        assert m["guard"] == f["memory"]["guard"]
        assert m["g"] == f["memory"]["g"]
        assert m["g"] in (8, 9, 10)
        assert set(st["firstKeys"]) <= set(SOUND_KEYS_23)
        for r in range(3):
            assert set(st["groupKeys"][r]) <= set(TONE_REGIONS_23[r])
        # Every finalist satisfies at least one 4/5/6-column family
        assert any(m["familyMatches"][fam] == len(cols) for fam, cols in COLUMN_FAMILIES_23.items())

        # Verify tier bounds on ergonomics
        erg = f["ergonomics"]
        for tr in f["tracks"]:
            if tr.startswith("rp45"):
                assert erg["rpPeak4"] <= 0.045 + 1e-12
            elif tr.startswith("rp55"):
                assert erg["rpPeak4"] <= 0.055 + 1e-12
            elif tr.startswith("rp75"):
                assert erg["rpPeak4"] <= 0.075 + 1e-12
            if tr.endswith("wsx4_pcol"):
                assert m["familyMatches"]["wsx4_pcol"] == 5
            elif tr.endswith("vsplit5_pcol"):
                assert m["familyMatches"]["vsplit5_pcol"] == 6
            elif tr.endswith("vsplit5"):
                assert m["familyMatches"]["vsplit5"] == 5
            elif "wsx4" in tr:
                assert m["familyMatches"]["wsx4"] == 4


def test_frontier_beats_liandao_in_both_tables():
    data = json.loads(FRONTIER_PATH.read_text(encoding="utf8"))
    by_track = {}
    for f in data["finalists"]:
        for t in f["tracks"]:
            by_track[t] = f
    # Key breakthroughs verified in both frozen and latest upstream v5 tables
    for t in ("rp55_wsx4", "rp55_wsx4_pcol", "rp55_g8_lowM", "rp75_wsx4", "unr_wsx4", "unr_vsplit5_pcol", "unr_g8_lowM"):
        assert by_track[t]["frozen"]["deltaVsLiandao"] < 0
        assert by_track[t]["latestUpstreamV5"]["deltaVsLiandao"] < 0
    # Strict rp45_wsx4 beats Liandao on 5x and on latest upstream v5 1x
    assert by_track["rp45_wsx4"]["frozen"]["scenarios"]["5"] < data["baselineLiandao"]["frozen"]["scenarios"]["5"]
    assert by_track["rp45_wsx4"]["latestUpstreamV5"]["deltaVsLiandao"] < 0
