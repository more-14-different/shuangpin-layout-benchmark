"""Regression and semantic-invariant tests for the curated 21x21 & 23x23
toned same-column CKT 6.1 v7 frontier database and published R11 configs.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2323_common import (
    COLUMN_FAMILIES_23,
    SOUND_KEYS_21,
    SOUND_KEYS_23,
    TONE_REGIONS_21,
    TONE_REGIONS_23,
    memory_2323,
    state_hash,
)

CURATED_PATH = ROOT / "research/config/toned-2121-2323-curated-frontiers.json"
PUB21_PATH = ROOT / "research/config/toned-2121-wsx4-nv-qr.json"
PUB23_PATH = ROOT / "research/config/toned-2323-wsx5p-g9-m14-d1.json"


def test_auxiliary_semantics_roundtrip():
    """Verify AVUIO <-> IVUAO paired invariant (42310) via tools/auxiliary_semantics.js."""
    res = subprocess.run(
        [
            "node",
            "-e",
            "const aux = require('./tools/auxiliary_semantics.js'); "
            "if (aux.shapeKeysFromToneKeys('IVUAO') !== 'AVUIO') throw new Error('shape mismatch'); "
            "if (aux.toneKeysFromShapeKeys('AVUIO') !== 'IVUAO') throw new Error('tone mismatch');",
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert res.returncode == 0


def test_curated_database_integrity_and_invariants():
    data = json.loads(CURATED_PATH.read_text(encoding="utf8"))
    c = data["contract"]
    assert c["auxiliaryKeySet"] == "AVUIO"
    assert c["shapeKeysByMeaning"] == "AVUIO"
    assert c["toneKeysByTone"] == "IVUAO"
    assert c["toneDigitsByShapeMeaning"] == "42310"

    s21 = data["schemes21x21"]
    s23 = data["schemes23x23"]
    assert len(s21) == 4
    assert len(s23) == 10

    seen = set()
    for item in s21:
        st = item["state"]
        assert state_hash(st) == item["hash"]
        assert item["hash"] not in seen
        seen.add(item["hash"])
        assert item["capacity"] == [21, 21]
        assert set(st["firstKeys"]) <= set(SOUND_KEYS_21)
        for r in range(3):
            assert set(st["groupKeys"][r]) <= set(TONE_REGIONS_21[r])
        m = memory_2323(st)
        assert m["valid"] is True
        assert m["lower"] == item["memory"]["lower"] == 15
        assert m["D"] == item["memory"]["D"] == 2
        assert item["frozen"]["score1x"] < 9.10

    for item in s23:
        st = item["state"]
        assert state_hash(st) == item["hash"]
        assert item["hash"] not in seen
        seen.add(item["hash"])
        assert item["capacity"] == [23, 23]
        assert set(st["firstKeys"]) <= set(SOUND_KEYS_23)
        for r in range(3):
            assert set(st["groupKeys"][r]) <= set(TONE_REGIONS_23[r])
        m = memory_2323(st)
        assert m["valid"] is True
        assert m["lower"] == item["memory"]["lower"]
        assert m["guard"] == item["memory"]["guard"]
        assert m["D"] == item["memory"]["D"]
        assert item["frozen"]["score1x"] < 9.02


def test_published_flagships_match_curated_entries():
    curated = json.loads(CURATED_PATH.read_text(encoding="utf8"))
    pub21 = json.loads(PUB21_PATH.read_text(encoding="utf8"))
    pub23 = json.loads(PUB23_PATH.read_text(encoding="utf8"))

    e21 = next(x for x in curated["schemes21x21"] if x["hash"] == "2debfa9400679525")
    assert pub21["id"] == "T2121-WSX4-G8-M15-NV-QR"
    assert state_hash(pub21["state"]) == e21["hash"]
    assert pub21["wordAuxiliaryPolicy"] == {"word2": "21", "word3": "231", "word4": "41"}
    assert abs(pub21["ckt61"]["score"] - 9.080426086358633) < 1e-12
    assert e21["closed"] is True
    assert e21["ergonomics"]["rpPeak4"] <= 0.041
    triples21 = {tuple(e21["state"]["groupKeys"][r][g] for r in range(3)) for g in range(8)}
    for col in (("W", "S", "X"), ("E", "D", "C"), ("T", "G", "B"), ("Y", "H", "N"), ("R", "F", "N"), ("Q", "L", "Z")):
        assert col in triples21

    e23 = next(x for x in curated["schemes23x23"] if x["hash"] == "ec5d877c3915b4b7")
    assert pub23["id"] == "T2323-WSX5P-G9-M14-D1"
    assert state_hash(pub23["state"]) == e23["hash"]
    assert pub23["wordAuxiliaryPolicy"] == {"word2": "21", "word3": "231", "word4": "41"}
    assert abs(pub23["ckt61"]["score"] - 8.858649132258664) < 1e-12
    assert e23["closed"] is True
    assert e23["ergonomics"]["rpPeak4"] <= 0.075
    m23 = memory_2323(e23["state"])
    assert m23["familyMatches"]["wsx4_pcol"] == 5
    triples23 = {tuple(e23["state"]["groupKeys"][r][g] for r in range(3)) for g in range(9)}
    for col in COLUMN_FAMILIES_23["wsx4_pcol"]:
        assert col in triples23
    assert ("R", "F", "N") in triples23


def test_saturation_d0_to_d3_monotonic():
    curated = json.loads(CURATED_PATH.read_text(encoding="utf8"))
    sat = curated["saturationD0ToD3"]
    for tr in ("rp45_wsx4", "rp55_wsx4", "rp75_wsx4", "unr_wsx4"):
        row = sat[tr]
        assert row["D0"]["score1x"] > row["D1"]["score1x"] > row["D2"]["score1x"] > row["D3"]["score1x"]
