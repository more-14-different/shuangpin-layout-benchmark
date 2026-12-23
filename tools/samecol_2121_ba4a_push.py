"""Ultra-Deep 21x21 Hunt & 2-Hop Closure (`[C]`) to Beat or Certify `ba4a54c4`
(Q<->P swapped Liandao: 9.099258, 5x=8.5101, v5=9.2395, LP4=9.03%, RP4=4.28%,
SFBc=7.46%, M=15/20, D=2, B=426/441, WSX4 + Q-L-Z + R-F-N + W-J-B).

Tracks (all strictly 21x21 sound keys BCDEFGHJKLMNPQRSTWXYZ, G=8, usedRows=[7,8,6], merges=3):
  1. strict_wsx4_qz_rp45 : WSX4 + Q-Z same-group, D<=2, M<=15/20, LP4<=9.05%, RP4<=4.50% (1x)
  2. strict_wsx4_rp45    : WSX4,                  D<=2, M<=15/20, LP4<=9.05%, RP4<=4.50% (1x)
  3. wsx4_rp50           : WSX4,                  D<=2, M<=15/20, LP4<=9.05%, RP4<=5.00% (1x)
  4. wsx4_lowM14_rp50    : WSX4,                  D<=2, M<=14/20, LP4<=9.05%, RP4<=5.00% (1x)
  5. wsx4_qz_5x_rp45     : WSX4 + Q-Z same-group, D<=2, M<=15/20, LP4<=9.05%, RP4<=4.50% (5x!)
  6. free_col_m15_rp45   : No column lock,        D<=2, M<=15/20, LP4<=9.05%, RP4<=4.50% (1x)

Full frozen + latest upstream v5 + 144x4,096 wide-perturbation audit!
"""
from __future__ import annotations

import argparse
import concurrent.futures
import copy
import json
import random
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2323_common import (
    ATOM_IDX,
    ATOM_NAMES,
    META_PATH,
    NATURAL_FIRST_KEYS,
    ORDINARY_INDICES,
    ROOTS_18,
    WorkerPool,
    canonicalize_state,
    format_layout_diagram,
    state_hash,
)
from samecol_2323_d12_lib import (
    EvalLedger,
    audit_finalists_frozen_and_v5,
    build_first_keys,
    fast_onset_score,
    load_syllable_stats,
    occupied_buckets,
    onset_moves,
    onset_summary,
)
from samecol_2323_lowrule_lib import (
    discover_globally_optimal_lowrule_partitions,
    load_rhyme_collision_stats,
)
from samecol_2323_phase5_final_audit import (
    POLICY_INPUT,
    all_144_policies,
    compute_4096_scores_matrix,
    policy_label,
)

SOUND_KEYS_21 = "BCDEFGHJKLMNPQRSTWXYZ"
SOUND_SET_21 = set(SOUND_KEYS_21)
TONE_REGIONS_21 = ("QWERTYP", "SDFGHJKL", "ZXCBNM")
WSX4_COLS = (("W", "S", "X"), ("E", "D", "C"), ("T", "G", "B"), ("Y", "H", "N"))
ORDINARY_NAMES = [ATOM_NAMES[i] for i in ORDINARY_INDICES]

LIANDAO_CFG = ROOT / "research/config/toned-2121-wsx4-nv-qr.json"
OUT_2121 = ROOT / "research/config/toned-2121-ba4a-deep-frontier.json"


def memory_2121(state: dict) -> dict[str, Any]:
    fk = state["firstKeys"]
    gk = state["groupKeys"]
    p = state["partition"]
    g = len(gk[0])
    if len(fk) != 26 or len(gk) != 3 or len(p) != 18:
        return {"valid": False}
    if any(len(row) != g for row in gk):
        return {"valid": False}
    if set(p) != set(range(g)):
        return {"valid": False}
    if not (set(fk) <= SOUND_SET_21):
        return {"valid": False}
    for r in range(3):
        if not (set(gk[r]) <= set(TONE_REGIONS_21[r])):
            return {"valid": False}
    triples = [(gk[0][i], gk[1][i], gk[2][i]) for i in range(g)]
    if len(set(triples)) != g:
        return {"valid": False}

    ordinary = sum(fk[i] != ATOM_NAMES[i].upper() for i in ORDINARY_INDICES)
    wy = int(fk[ATOM_IDX["zero-W"]] != "W") + int(fk[ATOM_IDX["zero-Y"]] != "Y")
    carriers = len({fk[ATOM_IDX["zero-" + v]] for v in "AEO"})
    merges = sum(g - len(set(row)) for row in gk)
    rules = sum(p.count(i) > 1 for i in range(g))
    links = 18 - g
    common = 3 + carriers + ordinary + wy + 1 + merges
    tset = set(triples)
    wsx4 = sum(col in tset for col in WSX4_COLS)
    used_rows = [len(set(row)) for row in gk]
    return {
        "valid": True,
        "g": g,
        "D": ordinary,
        "wy": wy,
        "carriers": carriers,
        "merges": merges,
        "rules": rules,
        "links": links,
        "lower": common + rules,
        "guard": common + links,
        "usedRows": used_rows,
        "wsx4": wsx4,
        "hasQZ": any(gk[0][i] == "Q" and gk[2][i] == "Z" for i in range(g)),
        "hasRF": any(gk[0][i] == "R" and gk[1][i] == "F" for i in range(g)),
    }


SPECS_21: list[dict[str, Any]] = [
    {"name": "strict_wsx4_qz_rp45", "wsx4": True,  "require_qz": True,  "max_d": 2, "max_lower": 15, "max_guard": 20, "lp_cap": 0.0905, "rp_cap": 0.0450, "obj": "1x", "priority": 5},
    {"name": "strict_wsx4_rp45",    "wsx4": True,  "require_qz": False, "max_d": 2, "max_lower": 15, "max_guard": 20, "lp_cap": 0.0905, "rp_cap": 0.0450, "obj": "1x", "priority": 5},
    {"name": "wsx4_rp50",           "wsx4": True,  "require_qz": False, "max_d": 2, "max_lower": 15, "max_guard": 20, "lp_cap": 0.0905, "rp_cap": 0.0500, "obj": "1x", "priority": 3},
    {"name": "wsx4_lowM14_rp50",    "wsx4": True,  "require_qz": False, "max_d": 2, "max_lower": 14, "max_guard": 20, "lp_cap": 0.0905, "rp_cap": 0.0500, "obj": "1x", "priority": 4},
    {"name": "wsx4_qz_5x_rp45",     "wsx4": True,  "require_qz": True,  "max_d": 2, "max_lower": 15, "max_guard": 20, "lp_cap": 0.0905, "rp_cap": 0.0450, "obj": "5x", "priority": 4},
    {"name": "free_col_m15_rp45",   "wsx4": False, "require_qz": False, "max_d": 2, "max_lower": 15, "max_guard": 20, "lp_cap": 0.0905, "rp_cap": 0.0450, "obj": "1x", "priority": 4},
]
SPEC_MAP = {s["name"]: s for s in SPECS_21}


def obj_val(rec: dict, sp: dict) -> float:
    return rec["scenarios"]["5"] if sp["obj"] == "5x" else rec["score1x"]


def sat_21(rec: dict, sp: dict) -> bool:
    m = rec["m21"]
    e = rec["ergonomics"]
    if not m["valid"] or m["g"] != 8 or m["wy"] != 0 or m["carriers"] != 1 or m["usedRows"] != [7, 8, 6] or m["merges"] != 3:
        return False
    if m["D"] > sp["max_d"] or m["lower"] > sp["max_lower"] or m["guard"] > sp["max_guard"]:
        return False
    if sp["wsx4"] and m["wsx4"] < 4:
        return False
    if sp["require_qz"] and not m["hasQZ"]:
        return False
    if e["lpPeak4"] > sp["lp_cap"] or e["rpPeak4"] > sp["rp_cap"]:
        return False
    return True


def pen_21(rec: dict, sp: dict) -> float:
    m = rec["m21"]
    e = rec["ergonomics"]
    v = obj_val(rec, sp)
    if m["lower"] > sp["max_lower"]:
        v += 0.05 * (m["lower"] - sp["max_lower"]) + 0.02
    if m["guard"] > sp["max_guard"]:
        v += 0.05 * (m["guard"] - sp["max_guard"]) + 0.02
    if sp["wsx4"] and m["wsx4"] < 4:
        v += 0.05 * (4 - m["wsx4"])
    if sp["require_qz"] and not m["hasQZ"]:
        v += 0.03
    if e["lpPeak4"] > sp["lp_cap"]:
        v += 35.0 * (e["lpPeak4"] - sp["lp_cap"]) + 0.02
    if e["rpPeak4"] > sp["rp_cap"]:
        v += 35.0 * (e["rpPeak4"] - sp["rp_cap"]) + 0.02
    return v


def locked_21(state: dict, wsx4: bool) -> set[int]:
    if not wsx4:
        return set()
    gk = state["groupKeys"]
    cols = set(WSX4_COLS)
    return {i for i in range(len(gk[0])) if (gk[0][i], gk[1][i], gk[2][i]) in cols}


def gen_rhyme_21(state: dict, wsx4: bool, max_lower: int | None = None, require_qz: bool = False) -> list[dict]:
    gk, p, fk = state["groupKeys"], state["partition"], state["firstKeys"]
    g = len(gk[0])
    locked = locked_21(state, wsx4)
    unlocked = [i for i in range(g) if i not in locked]
    out: list[dict] = []

    def try_add(st: dict):
        st = canonicalize_state(st)
        m = memory_2121(st)
        if not (m["valid"] and m["g"] == 8 and m["usedRows"] == [7, 8, 6] and m["merges"] == 3):
            return
        if wsx4 and m["wsx4"] < 4:
            return
        if require_qz and not m["hasQZ"]:
            return
        if max_lower is not None and m["lower"] > max_lower:
            return
        out.append(st)

    # 1. Single-root moves
    counts = [p.count(i) for i in range(g)]
    for r in range(18):
        if counts[p[r]] < 2:
            continue
        for dst in range(g):
            if dst != p[r]:
                p2 = list(p); p2[r] = dst
                try_add({"firstKeys": list(fk), "groupKeys": [list(rr) for rr in gk], "partition": p2})
    # 2. All 2-root swaps
    for r1 in range(18):
        for r2 in range(r1 + 1, 18):
            if p[r1] != p[r2]:
                p2 = list(p); p2[r1], p2[r2] = p2[r2], p2[r1]
                try_add({"firstKeys": list(fk), "groupKeys": [list(rr) for rr in gk], "partition": p2})
    # 3. Whole-group bundle swaps
    for g1 in range(g):
        for g2 in range(g1 + 1, g):
            p2 = [g2 if x == g1 else (g1 if x == g2 else x) for x in p]
            if p2 != p:
                try_add({"firstKeys": list(fk), "groupKeys": [list(rr) for rr in gk], "partition": p2})
    # 4. Unlocked single-key reassignments (changes upper/lower merge targets!)
    for gi in unlocked:
        for row in range(3):
            for nk in TONE_REGIONS_21[row]:
                if nk != gk[row][gi]:
                    gk2 = [list(rr) for rr in gk]; gk2[row][gi] = nk
                    try_add({"firstKeys": list(fk), "groupKeys": gk2, "partition": list(p)})
    # 5. Unlocked same-row swaps (e.g. Q<->P, K<->L, Z<->M, R<->Q, etc.!)
    for row in range(3):
        for i_idx in range(len(unlocked)):
            for j_idx in range(i_idx + 1, len(unlocked)):
                g1, g2 = unlocked[i_idx], unlocked[j_idx]
                if gk[row][g1] != gk[row][g2]:
                    gk2 = [list(rr) for rr in gk]
                    gk2[row][g1], gk2[row][g2] = gk2[row][g2], gk2[row][g1]
                    try_add({"firstKeys": list(fk), "groupKeys": gk2, "partition": list(p)})
    return out


def gen_singleton_exchange_21(state: dict, wsx4: bool, max_lower: int, require_qz: bool = False) -> list[dict]:
    """Atomic singleton-exchange: merges a singleton into a multi-root group AND extracts
    one root from a >=3-root group into the vacated singleton slot, preserving rules == target!
    """
    gk, p, fk = state["groupKeys"], state["partition"], state["firstKeys"]
    g = len(gk[0])
    counts = [p.count(i) for i in range(g)]
    singles = [i for i in range(g) if counts[i] == 1]
    bigs = [i for i in range(g) if counts[i] >= 3]
    multis = [i for i in range(g) if counts[i] >= 2]
    out: list[dict] = []
    seen: set[str] = set()
    for s_grp in singles:
        r_s = p.index(s_grp)
        for dst in multis:
            for b_grp in bigs:
                for r_b in [r for r in range(18) if p[r] == b_grp]:
                    p2 = list(p)
                    p2[r_s] = dst
                    p2[r_b] = s_grp
                    st = canonicalize_state({"firstKeys": list(fk), "groupKeys": [list(rr) for rr in gk], "partition": p2})
                    m = memory_2121(st)
                    if m["valid"] and m["lower"] <= max_lower and (not wsx4 or m["wsx4"] >= 4) and (not require_qz or m["hasQZ"]):
                        h = state_hash(st)
                        if h not in seen:
                            seen.add(h)
                            out.append(st)
    return out


def gen_dual_rewire_21(state: dict, wsx4: bool, require_qz: bool = False) -> list[dict]:
    """Simultaneously change unlocked upper/lower merge keys while keeping usedRows=[7,8,6]."""
    gk, p, fk = state["groupKeys"], state["partition"], state["firstKeys"]
    g = len(gk[0])
    locked = locked_21(state, wsx4)
    unlocked = [i for i in range(g) if i not in locked]
    out: list[dict] = []
    seen: set[str] = set()
    for row in (0, 2):
        # Find pairs of unlocked groups to rewire merge target
        for g1 in unlocked:
            for g2 in unlocked:
                if g1 == g2:
                    continue
                for k1 in TONE_REGIONS_21[row]:
                    if k1 == gk[row][g1]:
                        continue
                    gk2 = [list(rr) for rr in gk]
                    gk2[row][g1] = k1
                    gk2[row][g2] = gk[row][g1]
                    st = canonicalize_state({"firstKeys": list(fk), "groupKeys": gk2, "partition": list(p)})
                    m = memory_2121(st)
                    if m["valid"] and m["usedRows"] == [7, 8, 6] and m["merges"] == 3 and (not wsx4 or m["wsx4"] >= 4) and (not require_qz or m["hasQZ"]):
                        h = state_hash(st)
                        if h not in seen:
                            seen.add(h)
                            out.append(st)
    return out


def gen_onset_21(state: dict, max_d: int, stats: dict, max_alt: int = 75) -> list[dict]:
    """21-key onset neighborhood keeping D <= max_d, wy=0, carriers=1, all keys in SOUND_KEYS_21."""
    fk, gk, p = state["firstKeys"], state["groupKeys"], state["partition"]
    cur_moves = dict(onset_moves(fk))
    zh, ch, sh, aeo = fk[25], fk[2], fk[16], fk[20]
    seen: set[tuple[str, ...]] = {tuple(fk)}
    out: list[dict] = []

    def add_fk(fk2: list[str]):
        if not (set(fk2) <= SOUND_SET_21):
            return
        d_val = sum(fk2[i] != ATOM_NAMES[i].upper() for i in ORDINARY_INDICES)
        if d_val > max_d:
            return
        t = tuple(fk2)
        if t in seen:
            return
        seen.add(t)
        out.append({"firstKeys": fk2, "groupKeys": [list(r) for r in gk], "partition": list(p)})

    # 1. Move any one of zh, ch, sh, AEO to all 21 sound keys
    for k in SOUND_KEYS_21:
        add_fk(build_first_keys(cur_moves, k, ch, sh, aeo))
        add_fk(build_first_keys(cur_moves, zh, k, sh, aeo))
        add_fk(build_first_keys(cur_moves, zh, ch, k, aeo))
        add_fk(build_first_keys(cur_moves, zh, ch, sh, k))
    # 2. Swap pairs among zh, ch, sh, AEO
    spec = [zh, ch, sh, aeo]
    for i in range(4):
        for j in range(i + 1, 4):
            s2 = list(spec); s2[i], s2[j] = s2[j], s2[i]
            add_fk(build_first_keys(cur_moves, *s2))
    # 3. Retarget or remove any currently moved ordinary initial, or swap with spec
    for a, dst in list(cur_moves.items()):
        # Remove move (D -> D-1!)
        m_rm = {k: v for k, v in cur_moves.items() if k != a}
        add_fk(build_first_keys(m_rm, zh, ch, sh, aeo))
        # Retarget move
        for k in SOUND_KEYS_21:
            if k != a.upper() and k != dst:
                m2 = dict(cur_moves); m2[a] = k
                add_fk(build_first_keys(m2, zh, ch, sh, aeo))
        # Swap dst with zh/ch/sh/AEO
        for si in range(4):
            s2 = list(spec)
            if s2[si] != a.upper():
                m2 = dict(cur_moves); m2[a] = s2[si]; s2[si] = dst
                add_fk(build_first_keys(m2, *s2))
    # 4. Replace one moved ordinary initial (or add one if D < max_d) with top fast-screened moves
    alt_cands = []
    base_rm_list = [({k: v for k, v in cur_moves.items() if k != a}, a) for a in cur_moves]
    if len(cur_moves) < max_d:
        base_rm_list.append((dict(cur_moves), None))
    for base_m, removed in base_rm_list:
        for a in ORDINARY_NAMES:
            if a in base_m or a == removed:
                continue
            for k in SOUND_KEYS_21:
                if k == a.upper():
                    continue
                m2 = dict(base_m); m2[a] = k
                fk2 = build_first_keys(m2, zh, ch, sh, aeo)
                ev = fast_onset_score(fk2, stats)
                if ev["rp_init"] <= 0.052 and ev["lp_init"] <= 0.095:
                    alt_cands.append((ev["coll"] + 0.3 * ev["rp_init"], fk2))
    alt_cands.sort(key=lambda x: x[0])
    for _, fk2 in alt_cands[:max_alt]:
        add_fk(fk2)
    return out


def enumerate_top_21_onsets(stats: dict, top_k: int = 24) -> list[tuple[list[str], str]]:
    """Fast pre-screen of low-collision 21-key D=1 & D=2 ergonomic onsets."""
    cands = []
    seen = set()
    # High-value zh/ch/sh/AEO patterns on 21 keys (keeping RP low: at most ch or AEO on P, never zh/sh!)
    patterns = [
        ("K", "P", "E", "R"),
        ("K", "R", "E", "P"),
        ("K", "S", "E", "R"),
        ("K", "C", "E", "R"),
        ("K", "X", "E", "R"),
        ("K", "B", "E", "R"),
        ("K", "M", "E", "R"),
        ("E", "P", "K", "R"),
        ("S", "P", "E", "R"),
        ("R", "P", "E", "K"),
        ("K", "P", "R", "E"),
        ("K", "P", "S", "R"),
    ]
    # Single ordinary moves (D=1) + key D=2 pairs around k/p/r/s/c/f/q/x/b
    hot_atoms = ["k", "p", "s", "r", "c", "f", "b", "x", "q", "z", "m", "n", "g", "d", "l"]
    hot_dsts = ["S", "C", "R", "P", "K", "E", "X", "B", "M", "F", "Z", "J"]
    for zh, ch, sh, aeo in patterns:
        # D=1
        for a in ORDINARY_NAMES:
            for dk in hot_dsts:
                if dk == a.upper():
                    continue
                fk = build_first_keys({a: dk}, zh, ch, sh, aeo)
                t = tuple(fk)
                if t in seen:
                    continue
                seen.add(t)
                ev = fast_onset_score(fk, stats)
                if ev["rp_init"] <= 0.042 and ev["lp_init"] <= 0.092:
                    cands.append((ev["coll"] + 0.4 * ev["rp_init"], fk, f"d1_{a}>{dk}_{zh}{ch}{sh}{aeo}"))
    # D=2 focused around best 4 patterns
    for zh, ch, sh, aeo in patterns[:4]:
        for i, a1 in enumerate(hot_atoms[:9]):
            for d1 in ["S", "C", "R", "P", "X", "B", "K", "E"]:
                if d1 == a1.upper():
                    continue
                for a2 in hot_atoms[i + 1 : 10]:
                    for d2 in ["S", "C", "R", "P", "X", "B", "K", "E"]:
                        if d2 == a2.upper():
                            continue
                        fk = build_first_keys({a1: d1, a2: d2}, zh, ch, sh, aeo)
                        t = tuple(fk)
                        if t in seen:
                            continue
                        seen.add(t)
                        ev = fast_onset_score(fk, stats)
                        if ev["rp_init"] <= 0.042 and ev["lp_init"] <= 0.092:
                            cands.append((ev["coll"] + 0.4 * ev["rp_init"], fk, f"d2_{a1}>{d1}_{a2}>{d2}_{zh}{ch}{sh}{aeo}"))
    cands.sort(key=lambda x: x[0])
    return [(fk, tag) for _, fk, tag in cands[:top_k]]


def map_partition_to_slots(pt: list[int], rf: list[float], slot_order: list[int]) -> list[int]:
    g = len(slot_order)
    g_freq = [0.0] * g
    for r, grp in enumerate(pt):
        g_freq[grp] += rf[r]
    ranked = sorted(range(g), key=lambda x: g_freq[x], reverse=True)
    g2s = {grp: slot_order[rank] for rank, grp in enumerate(ranked)}
    return [g2s[grp] for grp in pt]


def build_seeds_21(stats: dict, rstats: dict, smoke: bool = False) -> list[tuple[dict, str]]:
    seeds: list[tuple[dict, str]] = []
    rf = rstats["rootFreq"]
    ba4a = json.loads(LIANDAO_CFG.read_text(encoding="utf8"))["state"]
    seeds.append((ba4a, "anchor_ba4a54c4"))

    # Also seed from existing 21x21 research schemes in a7_CKT_R11.html? Grab old 3adc870f + BP via Q<->P / R<->Q!
    s_old = copy.deepcopy(ba4a)
    s_old["groupKeys"][0][4], s_old["groupKeys"][0][5] = "Q", "P"
    seeds.append((s_old, "anchor_old_3adc"))

    # Systematic D=1 & D=2 onset sweep onto ba4a54c4's backbone!
    top_onsets = enumerate_top_21_onsets(stats, top_k=8 if smoke else 36)
    for fk, otag in top_onsets:
        s2 = canonicalize_state({"firstKeys": list(fk), "groupKeys": ba4a["groupKeys"], "partition": ba4a["partition"]})
        if memory_2121(s2)["valid"]:
            seeds.append((s2, f"osw_{otag}"))

    # Global top G=8 partitions (BOTH r=5 -> M=15/20 AND r=4 -> M=14/20!)
    glob_r5 = [pt for _, _, pt in discover_globally_optimal_lowrule_partitions(rstats, 8, 5, n_trials=4000 if smoke else 20000, top_k=4 if smoke else 22, seed=2026122321)]
    glob_r4 = [pt for _, _, pt in discover_globally_optimal_lowrule_partitions(rstats, 8, 4, n_trials=4000 if smoke else 20000, top_k=4 if smoke else 18, seed=2026122322)]

    # Diverse WSX4 + Q-L-Z & non-QZ 8-group templates on [7,8,6]
    tmpls = [
        # a) Exact ba4a54c4 geometry: WSX, EDC, TGB, YHN, PKM, QLZ, WJB, RFN
        ("ba4a_g", [["W", "E", "T", "Y", "P", "Q", "W", "R"], ["S", "D", "G", "H", "K", "L", "J", "F"], ["X", "C", "B", "N", "M", "Z", "B", "N"]], [2, 3, 1, 0, 7, 4, 6, 5]),
        # b) Merge E instead of W on upper, B+N on lower
        ("e_mrg",  [["W", "E", "T", "Y", "P", "Q", "E", "R"], ["S", "D", "G", "H", "K", "L", "J", "F"], ["X", "C", "B", "N", "M", "Z", "B", "N"]], [2, 3, 1, 0, 7, 4, 6, 5]),
        # c) Merge Y on upper, C+N on lower (R-F-C!)
        ("rfc_g",  [["W", "E", "T", "Y", "P", "Q", "Y", "R"], ["S", "D", "G", "H", "K", "L", "J", "F"], ["X", "C", "B", "N", "M", "Z", "N", "C"]], [2, 3, 1, 0, 7, 4, 6, 5]),
        # d) Merge R on upper, B+M on lower
        ("rbm_g",  [["W", "E", "T", "Y", "P", "Q", "R", "R"], ["S", "D", "G", "H", "K", "L", "J", "F"], ["X", "C", "B", "N", "M", "Z", "B", "M"]], [2, 3, 1, 0, 7, 4, 6, 5]),
        # e) Merge T on upper, M+N on lower
        ("tmn_g",  [["W", "E", "T", "Y", "P", "Q", "T", "R"], ["S", "D", "G", "H", "K", "L", "J", "F"], ["X", "C", "B", "N", "M", "Z", "M", "N"]], [2, 3, 1, 0, 7, 4, 6, 5]),
    ]
    key_fks = [(ba4a["firstKeys"], "fkba")] + top_onsets[: (1 if smoke else 4)]
    for tag_r, pts in (("r5", glob_r5), ("r4", glob_r4)):
        for p_idx, pt in enumerate(pts):
            for tname, gk, slot_ord in tmpls:
                pt_al = map_partition_to_slots(pt, rf, slot_ord)
                use_fks = key_fks[: (2 if p_idx < 6 else 1)]
                for fk, ft in use_fks:
                    s = canonicalize_state({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": pt_al})
                    m = memory_2121(s)
                    if m["valid"] and m["usedRows"] == [7, 8, 6] and m["merges"] == 3 and m["lower"] <= 15:
                        seeds.append((s, f"{tag_r}_{tname}_{ft}_{p_idx}"))

    dedup = {}
    for s, tag in seeds:
        h = state_hash(s)
        if h not in dedup:
            dedup[h] = (s, tag)
    return list(dedup.values())


def enrich(recs: list[dict], triples: list):
    for r in recs:
        if "m21" not in r:
            r["m21"] = memory_2121(r["state"])
        if "buckets" not in r:
            r["buckets"] = occupied_buckets(r["state"], triples)


def sd_21(ledger: EvalLedger, start_rec: dict, sp: dict, stats: dict, deadline: float, max_rounds: int = 24, max_alt_onset: int = 75) -> tuple[dict, bool]:
    triples = stats["sylTriples"]
    cur = start_rec
    enrich([cur], triples)
    for _ in range(max_rounds):
        if time.monotonic() >= deadline:
            return cur, False
        nbs = gen_rhyme_21(cur["state"], sp["wsx4"], max_lower=sp["max_lower"], require_qz=sp["require_qz"])
        nbs.extend(gen_onset_21(cur["state"], sp["max_d"], stats, max_alt=max_alt_onset))
        recs = ledger.eval_batch([(st, f"sd21a:{sp['name']}") for st in nbs])
        enrich(recs, triples)
        cur_sat = sat_21(cur, sp)
        if cur_sat:
            better = [r for r in recs if sat_21(r, sp) and obj_val(r, sp) < obj_val(cur, sp) - 1e-7]
            if better:
                cur = min(better, key=lambda r: obj_val(r, sp))
                continue
        else:
            sat_now = [r for r in recs if sat_21(r, sp)]
            if sat_now:
                cur = min(sat_now, key=lambda r: obj_val(r, sp))
                continue
            cp = pen_21(cur, sp)
            bp = [r for r in recs if pen_21(r, sp) < cp - 1e-7]
            if bp:
                cur = min(bp, key=lambda r: pen_21(r, sp))
                continue

        if time.monotonic() >= deadline:
            return cur, False
        nbs_b = gen_singleton_exchange_21(cur["state"], sp["wsx4"], sp["max_lower"], require_qz=sp["require_qz"])
        nbs_b.extend(gen_dual_rewire_21(cur["state"], sp["wsx4"], require_qz=sp["require_qz"]))
        recs_b = ledger.eval_batch([(st, f"sd21b:{sp['name']}") for st in nbs_b])
        enrich(recs_b, triples)
        if cur_sat:
            better_b = [r for r in recs_b if sat_21(r, sp) and obj_val(r, sp) < obj_val(cur, sp) - 1e-7]
            if better_b:
                cur = min(better_b, key=lambda r: obj_val(r, sp))
                continue
        else:
            sat_now = [r for r in recs_b if sat_21(r, sp)]
            if sat_now:
                cur = min(sat_now, key=lambda r: obj_val(r, sp))
                continue
            cp = pen_21(cur, sp)
            bp = [r for r in recs_b if pen_21(r, sp) < cp - 1e-7]
            if bp:
                cur = min(bp, key=lambda r: pen_21(r, sp))
                continue
        return cur, True
    return cur, False


def _compose_21(base: dict, s1: dict, s2: dict, wsx4: bool, max_d: int, max_lower: int, require_qz: bool) -> dict | None:
    g = len(base["groupKeys"][0])
    fk = list(base["firstKeys"])
    for i in range(26):
        b = base["firstKeys"][i]
        if s1["firstKeys"][i] != b:
            fk[i] = s1["firstKeys"][i]
        elif s2["firstKeys"][i] != b:
            fk[i] = s2["firstKeys"][i]
    gk = [list(r) for r in base["groupKeys"]]
    for r in range(3):
        for c in range(g):
            b = base["groupKeys"][r][c]
            if s1["groupKeys"][r][c] != b:
                gk[r][c] = s1["groupKeys"][r][c]
            elif s2["groupKeys"][r][c] != b:
                gk[r][c] = s2["groupKeys"][r][c]
    pt = list(base["partition"])
    for i in range(18):
        b = base["partition"][i]
        if s1["partition"][i] != b:
            pt[i] = s1["partition"][i]
        elif s2["partition"][i] != b:
            pt[i] = s2["partition"][i]
    cand = canonicalize_state({"firstKeys": fk, "groupKeys": gk, "partition": pt})
    hc = state_hash(cand)
    if hc in (state_hash(base), state_hash(s1), state_hash(s2)):
        return None
    m = memory_2121(cand)
    if m["valid"] and m["g"] == 8 and m["wy"] == 0 and m["carriers"] == 1 and m["usedRows"] == [7, 8, 6] and m["merges"] == 3 and m["D"] <= max_d and m["lower"] <= max_lower:
        if (not wsx4 or m["wsx4"] >= 4) and (not require_qz or m["hasQZ"]):
            return cand
    return None


def two_hop_21(ledger: EvalLedger, cur: dict, sp: dict, stats: dict, deadline: float, top_k_near: int = 34, max_pairs: int = 900) -> tuple[dict, bool, int, dict]:
    triples = stats["sylTriples"]
    imp = 0
    cert: dict[str, Any] = {"hop1Evaluated": 0, "hop2Evaluated": 0, "hop1RunnerUpDelta": None, "hop2RunnerUpDelta": None}
    while time.monotonic() < deadline:
        cur2, cl1 = sd_21(ledger, cur, sp, stats, deadline, max_rounds=24, max_alt_onset=95)
        if cur2["hash"] != cur["hash"]:
            cur = cur2
            imp += 1
        if not cl1 or time.monotonic() >= deadline:
            return cur, False, imp, cert

        nbs = gen_rhyme_21(cur["state"], sp["wsx4"], max_lower=sp["max_lower"], require_qz=sp["require_qz"])
        nbs_onset = gen_onset_21(cur["state"], sp["max_d"], stats, max_alt=95)
        nbs.extend(nbs_onset)
        nbs.extend(gen_singleton_exchange_21(cur["state"], sp["wsx4"], sp["max_lower"], require_qz=sp["require_qz"]))
        nbs.extend(gen_dual_rewire_21(cur["state"], sp["wsx4"], require_qz=sp["require_qz"]))
        recs1 = ledger.eval_batch([(st, f"21_2h1:{sp['name']}") for st in nbs])
        enrich(recs1, triples)
        valid1 = [r for r in recs1 if r["hash"] != cur["hash"] and r["m21"]["valid"] and r["m21"]["usedRows"] == [7, 8, 6]]
        feas1 = [r for r in valid1 if sat_21(r, sp)]
        cert["hop1Evaluated"] = len(valid1)
        if feas1:
            b1 = min(feas1, key=lambda r: obj_val(r, sp))
            cert["hop1RunnerUpDelta"] = round(obj_val(b1, sp) - obj_val(cur, sp), 6)
            if obj_val(b1, sp) < obj_val(cur, sp) - 1e-7:
                cur = b1
                imp += 1
                continue

        by_raw = sorted(valid1, key=lambda r: obj_val(r, sp))[: top_k_near // 2]
        by_pen = sorted(valid1, key=lambda r: pen_21(r, sp))[: top_k_near // 2]
        onset_h = {state_hash(canonicalize_state(st)) for st in nbs_onset}
        by_on = sorted([r for r in valid1 if r["hash"] in onset_h], key=lambda r: pen_21(r, sp))[:8]
        near = list({r["hash"]: r for r in by_raw + by_pen + by_on}.values())

        cand2: dict[str, dict] = {}
        for i in range(len(near)):
            for j in range(i + 1, len(near)):
                c = _compose_21(cur["state"], near[i]["state"], near[j]["state"], sp["wsx4"], sp["max_d"], sp["max_lower"], sp["require_qz"])
                if c is not None:
                    h = state_hash(c)
                    if h not in cand2:
                        cand2[h] = c
        if not cand2:
            cert["hop2Evaluated"] = 0
            return cur, True, imp, cert
        if time.monotonic() >= deadline:
            return cur, False, imp, cert

        cand2_list = list(cand2.values())[:max_pairs]
        print(f"    [2-hop verify] {sp['name']} ({cur['hash'][:8]} {obj_val(cur, sp):.6f}): testing {len(cand2_list)} pairs...", flush=True)
        r2s = ledger.eval_batch([(st, f"21_2h2:{sp['name']}") for st in cand2_list])
        enrich(r2s, triples)
        feas2 = [r for r in r2s if r["hash"] != cur["hash"] and sat_21(r, sp)]
        cert["hop2Evaluated"] = len(r2s)
        if feas2:
            b2 = min(feas2, key=lambda r: obj_val(r, sp))
            cert["hop2RunnerUpDelta"] = round(obj_val(b2, sp) - obj_val(cur, sp), 6)
            if obj_val(b2, sp) < obj_val(cur, sp) - 1e-7:
                print(
                    f"    [2-HOP BREAKTHROUGH!] {sp['name']}: {obj_val(cur, sp):.6f} -> {obj_val(b2, sp):.6f} "
                    f"(1x={b2['score1x']:.6f}, 5x={b2['scenarios']['5']:.4f}, LP4={100*b2['ergonomics']['lpPeak4']:.2f}%, RP4={100*b2['ergonomics']['rpPeak4']:.2f}%)",
                    flush=True,
                )
                cur = b2
                imp += 1
                continue
        return cur, True, imp, cert
    return cur, False, imp, cert


def perturb_21(state: dict, sp: dict, rng: random.Random, kicks: int = 3) -> dict:
    cur = state
    for _ in range(kicks):
        r = rng.random()
        if r < 0.45:
            cands = gen_singleton_exchange_21(cur, sp["wsx4"], sp["max_lower"], require_qz=sp["require_qz"])
        elif r < 0.70:
            cands = gen_dual_rewire_21(cur, sp["wsx4"], require_qz=sp["require_qz"])
        else:
            cands = gen_rhyme_21(cur, sp["wsx4"], max_lower=sp["max_lower"], require_qz=sp["require_qz"])
        if cands:
            cur = rng.choice(cands)
    return cur


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=26.0)
    parser.add_argument("--workers", type=int, default=14)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()

    t0 = time.monotonic()
    total_s = args.budget_minutes * 60.0
    dl_s2 = t0 + total_s * 0.34
    dl_s3 = t0 + total_s * 0.56
    dl_s4 = t0 + total_s * 0.94

    rng = random.Random(2026122321)
    stats = load_syllable_stats()
    triples = stats["sylTriples"]
    rstats = load_rhyme_collision_stats()

    seeds = build_seeds_21(stats, rstats, smoke=args.smoke)
    print(f"=== Deep 21x21 Hunt vs ba4a54c4 (9.099258 / 5x=8.5101 / LP4=9.03% / RP4=4.28%) | budget={args.budget_minutes:.1f}m | seeds={len(seeds)} ===", flush=True)

    pool = WorkerPool(n_workers=args.workers)
    ledger = EvalLedger(pool)
    bests: dict[str, dict] = {}
    closed: dict[str, bool] = {}
    certs: dict[str, dict] = {}

    def absorb(recs: list[dict]):
        enrich(recs, triples)
        for r in recs:
            for sp in SPECS_21:
                if sat_21(r, sp):
                    nm = sp["name"]
                    if nm not in bests or obj_val(r, sp) < obj_val(bests[nm], sp) - 1e-7:
                        bests[nm] = r
                        closed[nm] = False

    def print_board(title: str):
        print(f"\n--- {title} (evals={ledger.new_evals}, t={time.monotonic()-t0:.1f}s) ---", flush=True)
        for sp in SPECS_21:
            nm = sp["name"]
            if nm in bests:
                r = bests[nm]
                m, e = r["m21"], r["ergonomics"]
                qz = "QZ" if m["hasQZ"] else "  "
                rf = "RF" if m["hasRF"] else "  "
                cf = "[C]" if closed.get(nm) else "   "
                print(
                    f"  {nm:20s} {r['hash'][:8]} D{m['D']}/r{m['rules']} M={m['lower']}/{m['guard']} w{m['wsx4']} {qz}{rf} B={r['buckets']} | "
                    f"1x={r['score1x']:.6f} 5x={r['scenarios']['5']:.4f} | LP4={100*e['lpPeak4']:5.2f}% RP4={100*e['rpPeak4']:4.2f}% H5={100*e['homeQ5']:5.2f}% SFBc={100*e['sfbChar']:4.2f}% {cf} | {onset_summary(r['state']['firstKeys'])}",
                    flush=True,
                )
            else:
                print(f"  {nm:20s} (none yet)", flush=True)

    try:
        recs = ledger.eval_batch(seeds)
        absorb(recs)
        print_board("After Stage 1 (Seed + 21-Key Onset Sweep)")

        print(f"\n[Stage 2] Multi-start sd_21 across all 6 tracks...", flush=True)
        ordered = sorted(SPECS_21, key=lambda s: s["priority"], reverse=True)
        rem_p = sum(s["priority"] for s in ordered)
        for sp in ordered:
            nm = sp["name"]
            rem = dl_s2 - time.monotonic()
            if rem <= 4.0:
                break
            alloc = rem * (sp["priority"] / max(1, rem_p))
            rem_p -= sp["priority"]
            cands = [r for r in ledger.records.values() if r.get("m21", {}).get("valid") and (not sp["wsx4"] or r["m21"]["wsx4"] >= 4) and (not sp["require_qz"] or r["m21"]["hasQZ"])]
            cands.sort(key=lambda r: obj_val(r, sp) if sat_21(r, sp) else pen_21(r, sp))
            picked = []
            seen_sig = set()
            if nm in bests:
                picked.append(bests[nm])
                seen_sig.add((onset_summary(bests[nm]["state"]["firstKeys"]), tuple(bests[nm]["state"]["partition"])))
            ks = 1 if args.smoke else 4
            for r in cands:
                sig = (onset_summary(r["state"]["firstKeys"]), tuple(r["state"]["partition"]))
                if sig not in seen_sig:
                    picked.append(r)
                    seen_sig.add(sig)
                if len(picked) >= ks:
                    break
            per = alloc / max(1, len(picked))
            for idx, sr in enumerate(picked):
                if time.monotonic() >= dl_s2:
                    break
                res, cl = sd_21(ledger, sr, sp, stats, min(dl_s2, time.monotonic() + per), max_rounds=22, max_alt_onset=75)
                absorb([res])
                print(f"  [S2] {nm:20s} #{idx+1}: {obj_val(sr, sp):.6f} -> {obj_val(res, sp):.6f} (1x={res['score1x']:.6f}, 5x={res['scenarios']['5']:.4f}, LP4={100*res['ergonomics']['lpPeak4']:.2f}%, RP4={100*res['ergonomics']['rpPeak4']:.2f}%, cl1={cl})", flush=True)
        absorb(list(ledger.records.values()))
        print_board("After Stage 2 (Multi-Start Steepest Descent)")

        print(f"\n[Stage 3] Multi-kick ILS...", flush=True)
        rem_p = sum(s["priority"] for s in ordered if s["name"] in bests)
        for sp in ordered:
            nm = sp["name"]
            if nm not in bests:
                continue
            rem = dl_s3 - time.monotonic()
            if rem <= 4.0:
                break
            alloc = rem * (sp["priority"] / max(1, rem_p))
            rem_p -= sp["priority"]
            tr_dl = min(dl_s3, time.monotonic() + alloc)
            kicks = 0
            while time.monotonic() < tr_dl - 2.0 and kicks < (1 if args.smoke else 4):
                kicks += 1
                kicked = perturb_21(bests[nm]["state"], sp, rng, kicks=2 + (kicks % 2))
                kr = ledger.eval_batch([(kicked, f"21_ils:{nm}")])[0]
                ri, _ = sd_21(ledger, kr, sp, stats, tr_dl, max_rounds=16, max_alt_onset=65)
                absorb([ri])
        absorb(list(ledger.records.values()))
        print_board("After Stage 3 (ILS)")

        print(f"\n[Stage 4] Exhaustive 2-hop closure (`[C]`) on all tracks...", flush=True)
        rem_p = sum(s["priority"] for s in ordered if s["name"] in bests)
        for sp in ordered:
            nm = sp["name"]
            if nm not in bests:
                continue
            rem = dl_s4 - time.monotonic()
            if rem <= 4.0:
                break
            alloc = rem * (sp["priority"] / max(1, rem_p))
            rem_p -= sp["priority"]
            before = obj_val(bests[nm], sp)
            cur, is_cl, n_imp, cinfo = two_hop_21(
                ledger, bests[nm], sp, stats, min(dl_s4, time.monotonic() + alloc),
                top_k_near=12 if args.smoke else 34,
                max_pairs=100 if args.smoke else 900,
            )
            absorb([cur])
            certs[nm] = cinfo
            if cur["hash"] == bests[nm]["hash"] and is_cl:
                closed[nm] = True
            print(f"  [S4] {nm:20s}: {before:.6f} -> {obj_val(bests[nm], sp):.6f} (imp={n_imp}, closed={closed.get(nm, False)}, cert={cinfo})", flush=True)
        absorb(list(ledger.records.values()))
        print_board("FINAL 21x21 DEEP FRONTIER")
    finally:
        pool.close()

    if args.smoke:
        print(f"\n[SMOKE TEST PASSED] totalEvaluated={ledger.new_evals}, elapsed={time.monotonic()-t0:.1f}s", flush=True)
        return

    finalist_map: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in SPECS_21:
        nm = sp["name"]
        if nm not in bests:
            continue
        r = bests[nm]
        h = r["hash"]
        if h not in finalist_map:
            finalist_map[h] = ([nm], r, closed.get(nm, False))
        else:
            labels, rec0, cl0 = finalist_map[h]
            labels.append(nm)
            finalist_map[h] = (labels, rec0, cl0 or closed.get(nm, False))

    baseline, entries = audit_finalists_frozen_and_v5(finalist_map, triples, n_workers=min(args.workers, 10))
    for e in entries:
        e["m21"] = memory_2121(e["state"])
        e["closureCertificate"] = {t: certs.get(t, {}) for t in e["tracks"]}

    policies = all_144_policies()
    default_idx = policies.index({"word2": "21", "word3": "231", "word4": "14"})
    meta = json.loads(META_PATH.read_text(encoding="utf8"))
    pol_audit = []
    pool_pol = WorkerPool(n_workers=args.workers, atomic_input=POLICY_INPUT)
    try:
        for e in entries:
            label = ",".join(e["tracks"])
            with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
                futs = [ex.submit(pool_pol.evaluate_state, e["state"], f"{label}:{policy_label(pol)}", pol) for pol in policies]
                pol_res = [f.result() for f in futs]
            mat = compute_4096_scores_matrix(pol_res, meta)
            best_s = mat.min(axis=0, keepdims=True)
            rel_reg = (mat - best_s) / best_s
            max_reg = rel_reg.max(axis=1)
            mean_reg = rel_reg.mean(axis=1)
            order_grid = np.argsort(mat, axis=0, kind="stable")
            ranks = np.empty_like(order_grid, dtype=np.int32)
            for col in range(mat.shape[1]):
                ranks[order_grid[:, col], col] = np.arange(1, mat.shape[0] + 1)
            mean_rank = ranks.mean(axis=1)
            top1_rate = (ranks == 1).mean(axis=1)
            mm_i = min(range(len(policies)), key=lambda i: (float(max_reg[i]), float(mean_reg[i])))
            mr_i = min(range(len(policies)), key=lambda i: (float(mean_rank[i]), -float(top1_rate[i]), float(max_reg[i])))
            pol_audit.append({
                "label": label,
                "hash": e["hash"],
                "default1x": pol_res[default_idx]["score"],
                "default5x": pol_res[default_idx]["scenarios"]["5"],
                "defaultMaxRelRegret": float(max_reg[default_idx]),
                "robustPolicy": policy_label(policies[mm_i]),
                "robust1x": pol_res[mm_i]["score"],
                "robust5x": pol_res[mm_i]["scenarios"]["5"],
                "robustMaxRelRegret": float(max_reg[mm_i]),
                "meanRankPolicy": policy_label(policies[mr_i]),
                "meanRank1x": pol_res[mr_i]["score"],
                "meanRank5x": pol_res[mr_i]["scenarios"]["5"],
                "meanRankValue": float(mean_rank[mr_i]),
                "meanRankTop1Rate": float(top1_rate[mr_i]),
            })
    finally:
        pool_pol.close()

    out = {
        "version": "toned-2121-ba4a-deep-frontier-ckt61-v7-v1",
        "contract": {
            "capacity": [21, 21],
            "soundKeys": SOUND_KEYS_21,
            "auxiliaryKeySet": "AVUIO",
            "shapeKeysByMeaning": "AVUIO",
            "toneKeysByTone": "IVUAO",
            "toneDigitsByShapeMeaning": "42310",
            "usedRows": [7, 8, 6],
            "wordAuxiliaryPolicy": {"word2": "21", "word3": "231", "word4": "14"},
        },
        "totalEvaluated": ledger.new_evals,
        "elapsedSeconds": round(time.monotonic() - t0, 1),
        "baselineLiandao": baseline,
        "policyAudit144x4096": pol_audit,
        "finalists": entries,
    }
    OUT_2121.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf8")
    print(f"\n=== Saved {OUT_2121} ({len(entries)} unique finalists, {ledger.new_evals} evals, {(time.monotonic()-t0)/60:.1f}m) ===", flush=True)
    for e in entries:
        m, eg, f, v = e["m21"], e["ergonomics"], e["frozen"], e["latestUpstreamV5"]
        cl = "C" if e["closed"] else "."
        print(
            f"  [{cl}] {','.join(e['tracks']):36s} ({e['hash'][:8]}) D{m['D']}/r{m['rules']} M={m['lower']}/{m['guard']} w{m['wsx4']} QZ={m['hasQZ']} RF={m['hasRF']} B={e['occupiedBuckets']}/441 | "
            f"1x={f['score1x']:.6f} 5x={f['scenarios']['5']:.4f} v5={v['score1x']:.6f} | "
            f"LP4={100*eg['lpPeak4']:5.2f}% RP4={100*eg['rpPeak4']:4.2f}% LI4={100*eg['liPeak4']:5.2f}% RI4={100*eg['riPeak4']:5.2f}% H5={100*eg['homeQ5']:5.2f}% SFBc={100*eg['sfbChar']:4.2f}% | {e['onset']}",
            flush=True,
        )
        print(e["diagram"])
        print()


if __name__ == "__main__":
    main()
