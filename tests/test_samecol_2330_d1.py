"""Regression tests for the 23x30 D=1 same-column CKT 6.1 v7 frontier."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2330_common import INITIAL_KEYS_23, TONE_REGIONS_2330, memory_2330, state_hash

D0_PATH = ROOT / "research/config/toned-2330-d0-samecol-ckt61-v7-frontier.json"
D1_PATH = ROOT / "research/config/toned-2330-d1-samecol-ckt61-v7-frontier.json"


def test_d1_frontier_contract_and_dominance():
    d0 = json.loads(D0_PATH.read_text(encoding="utf8"))
    d1 = json.loads(D1_PATH.read_text(encoding="utf8"))
    hd_frozen = d1["huandaoBaseline"]["frozen"]["score"]
    hd_v5 = d1["huandaoBaseline"]["v5"]["score"]
    assert len(d1["tracks"]) == 9

    for tid, entry in d1["tracks"].items():
        tr = entry["track"]
        w = entry["winner"]
        st = w["state"]
        assert entry["closed1Hop"] is True, tid
        assert state_hash(st) == w["hash"], tid

        m = memory_2330(st)
        assert m["valid"], tid
        assert m["D"] + m["wy"] <= 1 and m["carriers"] == 1, tid
        assert m["g"] == 10 and m["merges"] == 0 and m["samecol10"] == 10, tid
        assert m["guard"] <= 14, tid
        assert m["rules"] <= tr["max_r"], tid
        assert set(st["firstKeys"]) <= set(INITIAL_KEYS_23), tid
        assert not (set(st["firstKeys"]) & set(",.AEUIO")), tid
        for r in range(3):
            assert set(st["groupKeys"][r]) <= set(TONE_REGIONS_2330[r]), (tid, r)

        e = w["erg"]
        assert e["rpPeak4"] <= tr["rp4"] + 1e-9, tid
        assert e["lpPeak4"] <= tr["lp4"] + 1e-9, tid
        assert e["liPeak4"] <= tr["li4"] + 1e-9, tid
        assert e["riPeak4"] <= tr["ri4"] + 1e-9, tid
        assert w["score"] < hd_frozen - 0.10, (tid, w["score"])
        assert entry["v5"]["score"] < hd_v5 - 0.12, (tid, entry["v5"]["score"])

    # Verify D=1 strictly beats D=0 by wide margins on every matched tier
    assert d1["tracks"]["d1_rp35_ergo"]["winner"]["score"] < d0["tracks"]["rp35_ergo"]["winner"]["score"] - 0.10
    assert d1["tracks"]["d1_rp45_strict"]["winner"]["score"] < d0["tracks"]["rp45_strict"]["winner"]["score"] - 0.12
    assert d1["tracks"]["d1_rp55_std"]["winner"]["score"] < d0["tracks"]["rp55_std"]["winner"]["score"] - 0.07
    assert d1["tracks"]["d1_unr"]["winner"]["score"] < d0["tracks"]["unr_d0"]["winner"]["score"] - 0.07
