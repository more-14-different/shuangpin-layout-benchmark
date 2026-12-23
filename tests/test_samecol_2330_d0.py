"""Regression tests for the 23x30 D=0 same-column CKT 6.1 v7 frontier."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2330_common import (
    INITIAL_KEYS_23,
    TONE_REGIONS_2330,
    memory_2330,
    state_hash,
)

FRONTIER_PATH = ROOT / "research/config/toned-2330-d0-samecol-ckt61-v7-frontier.json"


def test_frontier_exists_and_contract_semantics():
    data = json.loads(FRONTIER_PATH.read_text(encoding="utf8"))
    c = data["contract"]
    assert c["keyDomain"] == "23x30"
    assert c["initialKeys"] == INITIAL_KEYS_23
    assert c["shapeKeysByMeaning"] == "AEUIO"
    assert c["toneKeysByTone"] == "IEUAO"
    assert c["toneDigitsByShapeMeaning"] == "42310"
    assert c["toneRowsByTone"] == {"1": 2, "2": 0, "3": 0, "4": 1, "5": 2}
    assert c["wordAuxiliaryPolicy"] == {"word2": "21", "word3": "12", "word4": "42"}


def test_all_tracks_closed_d0_10col_and_ergonomics():
    data = json.loads(FRONTIER_PATH.read_text(encoding="utf8"))
    hd_frozen = data["huandaoBaseline"]["frozen"]["score"]
    hd_v5 = data["huandaoBaseline"]["v5"]["score"]
    assert abs(hd_frozen - 8.321063) < 1e-5
    assert len(data["tracks"]) == 8

    for tid, entry in data["tracks"].items():
        tr = entry["track"]
        w = entry["winner"]
        st = w["state"]
        assert entry["closed1Hop"] is True, tid
        assert state_hash(st) == w["hash"], tid

        m = memory_2330(st)
        assert m["valid"], tid
        assert m["D"] == 0 and m["wy"] == 0 and m["carriers"] == 1, tid
        assert m["g"] == 10 and m["merges"] == 0 and m["samecol10"] == 10, tid
        assert m["guard"] == 13, tid
        assert m["rules"] <= tr["max_r"], tid
        assert m["lower"] == w["mem"]["lower"], tid
        assert m["buckets"] == w["mem"]["buckets"], tid

        # Verify , and . never appear as initials, and AEUIO never appear as initials
        assert set(st["firstKeys"]) <= set(INITIAL_KEYS_23), tid
        assert not (set(st["firstKeys"]) & set(",.AEUIO")), tid
        # Verify tone rows stay strictly in their 10-key regions
        for r in range(3):
            assert set(st["groupKeys"][r]) <= set(TONE_REGIONS_2330[r]), (tid, r)

        e = w["erg"]
        assert e["rpPeak4"] <= tr["rp4"] + 1e-9, tid
        assert e["lpPeak4"] <= tr["lp4"] + 1e-9, tid
        assert e["liPeak4"] <= tr["li4"] + 1e-9, tid
        assert e["riPeak4"] <= tr["ri4"] + 1e-9, tid

        # Every single closed 23x30 D=0 track beats production D=2 Huandao on latest upstream v5!
        assert entry["v5"]["score"] < hd_v5, (tid, entry["v5"]["score"], hd_v5)

    # Core balanced track beats Huandao by > 0.11 on frozen 1x and > 0.12 on v5
    rp55 = data["tracks"]["rp55_lowM"]
    assert rp55["winner"]["score"] < hd_frozen - 0.11
    assert rp55["v5"]["deltaVsHuandao"] < -0.12
    # Huandao-pinky-envelope track beats Huandao on frozen 1x
    assert data["tracks"]["rp35_hd_lp"]["winner"]["score"] < hd_frozen - 0.025


def test_g9_ablation_recorded_and_dominated():
    data = json.loads(FRONTIER_PATH.read_text(encoding="utf8"))
    g9 = data["g9NoPcolAblation"]["winner"]
    m = memory_2330(g9["state"])
    assert m["valid"] and m["g"] == 9 and m["merges"] == 0 and not m["usesPcol"]
    assert g9["score"] > data["tracks"]["rp35_ergo"]["winner"]["score"] + 0.10
