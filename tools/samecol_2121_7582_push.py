"""Ultra-Deep Push & 2-Hop Closure (`[C]`) on `75827805` (9.0721 / 21/231/41=9.0697,
5x=8.4770, B=429/441, WSX4, M=15/20, D=2) + High Same-Column Density (6-col & 7-col
out of 8 groups on 21x21 counting 3-key WSX/EDC/TGB/YHN + 2-key R-F, Q-Z, J-M!).

Physical QWERTY same-column alignments on 21 sound keys (BCDEFGHJKLMNPQRSTWXYZ):
  - 3-key full columns (4): W-S-X, E-D-C, T-G-B, Y-H-N
  - 2-key partial columns (3): R-F (upper+home), Q-Z (upper+lower), J-M (home+lower)
  -> Maximum possible same-column groups = 7 / 8! (ba4a54c4 / 2d0c7948 have 6 / 8: WSX4 + R-F + Q-Z)

Tracks (all strictly 21x21, G=8, usedRows=[7,8,6], merges=3, D<=2, M<=15/20):
  1. p7582_wsx4_rp50       : WSX4,                   LP4<=9.05%, RP4<=5.00% (unconstrained 2-key cols)
  2. p7582_6col_qzrf_rp50  : WSX4 + R-F + Q-Z (6/8), LP4<=9.05%, RP4<=5.00% (exact Liandao 6-col set!)
  3. p7582_6col_qzrf_lp94  : WSX4 + R-F + Q-Z (6/8), LP4<=9.40%, RP4<=5.00% (check Q-L-Z with n/e/ei!)
  4. p7582_6col_any_rp50   : WSX4 + >=2 of {RF,QZ,JM} (6/8), LP4<=9.05%, RP4<=5.00% (unlocks R-F + J-M!)
  5. p7582_7col_rp50       : WSX4 + R-F + Q-Z + J-M (7/8!),  LP4<=9.05%, RP4<=5.00% (7 out of 8 cols!)
  6. p7582_6col_any_rp45   : WSX4 + >=2 of {RF,QZ,JM} (6/8), LP4<=9.05%, RP4<=4.50% (strict RP<=4.5%!)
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

from samecol_2121_ba4a_push import (
    SOUND_KEYS_21,
    TONE_REGIONS_21,
    WSX4_COLS,
    enumerate_top_21_onsets,
    gen_onset_21,
    map_partition_to_slots,
    memory_2121 as _base_mem21,
)
from samecol_2323_common import (
    META_PATH,
    WorkerPool,
    canonicalize_state,
    state_hash,
)
from samecol_2323_d12_lib import (
    EvalLedger,
    audit_finalists_frozen_and_v5,
    load_syllable_stats,
    occupied_buckets,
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

BA4A_FRONTIER = ROOT / "research/config/toned-2121-ba4a-deep-frontier.json"
OUT_7582 = ROOT / "research/config/toned-2121-7582-samecol-frontier.json"


def mem21_ext(state: dict) -> dict[str, Any]:
    m = _base_mem21(state)
    if not m.get("valid"):
        return m
    gk = state["groupKeys"]
    g = len(gk[0])
    has_jm = any(gk[1][i] == "J" and gk[2][i] == "M" for i in range(g))
    m["hasJM"] = has_jm
    m["pairCols"] = int(m["hasRF"]) + int(m["hasQZ"]) + int(has_jm)
    m["sameColTotal"] = m["wsx4"] + m["pairCols"]
    return m


SPECS_7582: list[dict[str, Any]] = [
    {"name": "p7582_wsx4_rp50",      "req_qz": False, "req_rf": False, "req_jm": False, "min_pairs": 0, "lp_cap": 0.0905, "rp_cap": 0.0500, "priority": 5},
    {"name": "p7582_6col_qzrf_rp50", "req_qz": True,  "req_rf": True,  "req_jm": False, "min_pairs": 2, "lp_cap": 0.0905, "rp_cap": 0.0500, "priority": 5},
    {"name": "p7582_6col_qzrf_lp94", "req_qz": True,  "req_rf": True,  "req_jm": False, "min_pairs": 2, "lp_cap": 0.0940, "rp_cap": 0.0500, "priority": 3},
    {"name": "p7582_6col_any_rp50",  "req_qz": False, "req_rf": False, "req_jm": False, "min_pairs": 2, "lp_cap": 0.0905, "rp_cap": 0.0500, "priority": 5},
    {"name": "p7582_7col_rp50",      "req_qz": True,  "req_rf": True,  "req_jm": True,  "min_pairs": 3, "lp_cap": 0.0905, "rp_cap": 0.0500, "priority": 4},
    {"name": "p7582_6col_any_rp45",  "req_qz": False, "req_rf": False, "req_jm": False, "min_pairs": 2, "lp_cap": 0.0905, "rp_cap": 0.0450, "priority": 4},
]
SPEC_MAP = {s["name"]: s for s in SPECS_7582}


def sat_col_only(m: dict, sp: dict) -> bool:
    if not m["valid"] or m["g"] != 8 or m["wy"] != 0 or m["carriers"] != 1 or m["usedRows"] != [7, 8, 6] or m["merges"] != 3:
        return False
    if m["D"] > 2 or m["lower"] > 15 or m["guard"] > 20 or m["wsx4"] < 4:
        return False
    if sp["req_qz"] and not m["hasQZ"]:
        return False
    if sp["req_rf"] and not m["hasRF"]:
        return False
    if sp["req_jm"] and not m["hasJM"]:
        return False
    if m["pairCols"] < sp["min_pairs"]:
        return False
    return True


def sat_spec(rec: dict, sp: dict) -> bool:
    if not sat_col_only(rec["m21"], sp):
        return False
    e = rec["ergonomics"]
    return e["lpPeak4"] <= sp["lp_cap"] and e["rpPeak4"] <= sp["rp_cap"]


def pen_spec(rec: dict, sp: dict) -> float:
    m = rec["m21"]
    e = rec["ergonomics"]
    v = rec["score1x"]
    if m["lower"] > 15:
        v += 0.05 * (m["lower"] - 15) + 0.02
    if sp["req_qz"] and not m["hasQZ"]:
        v += 0.03
    if sp["req_rf"] and not m["hasRF"]:
        v += 0.03
    if sp["req_jm"] and not m["hasJM"]:
        v += 0.03
    if m["pairCols"] < sp["min_pairs"]:
        v += 0.03 * (sp["min_pairs"] - m["pairCols"])
    if e["lpPeak4"] > sp["lp_cap"]:
        v += 35.0 * (e["lpPeak4"] - sp["lp_cap"]) + 0.02
    if e["rpPeak4"] > sp["rp_cap"]:
        v += 35.0 * (e["rpPeak4"] - sp["rp_cap"]) + 0.02
    return v


def locked_wsx4(state: dict) -> set[int]:
    gk = state["groupKeys"]
    cols = set(WSX4_COLS)
    return {i for i in range(len(gk[0])) if (gk[0][i], gk[1][i], gk[2][i]) in cols}


def gen_rhyme_ext21(state: dict, sp: dict) -> list[dict]:
    gk, p, fk = state["groupKeys"], state["partition"], state["firstKeys"]
    g = len(gk[0])
    locked = locked_wsx4(state)
    unlocked = [i for i in range(g) if i not in locked]
    out: list[dict] = []

    def try_add(st: dict):
        st = canonicalize_state(st)
        if sat_col_only(mem21_ext(st), sp):
            out.append(st)

    counts = [p.count(i) for i in range(g)]
    for r in range(18):
        if counts[p[r]] < 2:
            continue
        for dst in range(g):
            if dst != p[r]:
                p2 = list(p); p2[r] = dst
                try_add({"firstKeys": list(fk), "groupKeys": [list(rr) for rr in gk], "partition": p2})
    for r1 in range(18):
        for r2 in range(r1 + 1, 18):
            if p[r1] != p[r2]:
                p2 = list(p); p2[r1], p2[r2] = p2[r2], p2[r1]
                try_add({"firstKeys": list(fk), "groupKeys": [list(rr) for rr in gk], "partition": p2})
    for g1 in range(g):
        for g2 in range(g1 + 1, g):
            p2 = [g2 if x == g1 else (g1 if x == g2 else x) for x in p]
            if p2 != p:
                try_add({"firstKeys": list(fk), "groupKeys": [list(rr) for rr in gk], "partition": p2})
    for gi in unlocked:
        for row in range(3):
            for nk in TONE_REGIONS_21[row]:
                if nk != gk[row][gi]:
                    gk2 = [list(rr) for rr in gk]; gk2[row][gi] = nk
                    try_add({"firstKeys": list(fk), "groupKeys": gk2, "partition": list(p)})
    for row in range(3):
        for i_idx in range(len(unlocked)):
            for j_idx in range(i_idx + 1, len(unlocked)):
                g1, g2 = unlocked[i_idx], unlocked[j_idx]
                if gk[row][g1] != gk[row][g2]:
                    gk2 = [list(rr) for rr in gk]
                    gk2[row][g1], gk2[row][g2] = gk2[row][g2], gk2[row][g1]
                    try_add({"firstKeys": list(fk), "groupKeys": gk2, "partition": list(p)})
    return out


def gen_se_ext21(state: dict, sp: dict) -> list[dict]:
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
                    if sat_col_only(mem21_ext(st), sp):
                        h = state_hash(st)
                        if h not in seen:
                            seen.add(h)
                            out.append(st)
    return out


def gen_dm_ext21(state: dict, sp: dict) -> list[dict]:
    gk, p, fk = state["groupKeys"], state["partition"], state["firstKeys"]
    g = len(gk[0])
    locked = locked_wsx4(state)
    unlocked = [i for i in range(g) if i not in locked]
    out: list[dict] = []
    seen: set[str] = set()
    for row in (0, 2):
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
                    if sat_col_only(mem21_ext(st), sp):
                        h = state_hash(st)
                        if h not in seen:
                            seen.add(h)
                            out.append(st)
    return out


def build_seeds_7582(stats: dict, rstats: dict, smoke: bool = False) -> list[tuple[dict, str]]:
    seeds: list[tuple[dict, str]] = []
    rf = rstats["rootFreq"]
    bf = json.loads(BA4A_FRONTIER.read_text(encoding="utf8"))
    by_h = {e["hash"][:8]: e["state"] for e in bf["finalists"]}
    s75 = by_h["75827805"]
    s2d = by_h["2d0c7948"]
    seeds.append((s75, "anc_75827805"))
    seeds.append((s2d, "anc_2d0c7948"))

    # Surgical grafts directly around 75827805 & 2d0c7948 to obtain 6-col (Q-Z+R-F, R-F+J-M) & 7-col (Q-Z+R-F+J-M)!
    for bname, base in (("7582", s75), ("2d0c", s2d)):
        gk = base["groupKeys"]
        # Map group index by home key
        h2g = {gk[1][i]: i for i in range(8)}
        gK, gL, gJ, gF = h2g["K"], h2g["L"], h2g["J"], h2g["F"]

        # 1. Swap Q <-> P on 75827805 -> instant Q-L-Z + R-F-N (6-col!)
        c1 = copy.deepcopy(base)
        c1["groupKeys"][0][gK], c1["groupKeys"][0][gL] = c1["groupKeys"][0][gL], c1["groupKeys"][0][gK]
        seeds.append((canonicalize_state(c1), f"{bname}_qp"))

        # 2. Give J lower key M (W-J-M -> J-M 2-key col!) while K keeps M (or moves to B/N/C/X)!
        for k_low in ("M", "B", "N", "C", "X"):
            for f_low in ("N", "B", "C", "M"):
                for swap_qp in (False, True):
                    c = copy.deepcopy(base)
                    if swap_qp:
                        c["groupKeys"][0][gK], c["groupKeys"][0][gL] = c["groupKeys"][0][gL], c["groupKeys"][0][gK]
                    c["groupKeys"][2][gJ] = "M"
                    c["groupKeys"][2][gK] = k_low
                    c["groupKeys"][2][gF] = f_low
                    c = canonicalize_state(c)
                    m = mem21_ext(c)
                    if m["valid"] and m["usedRows"] == [7, 8, 6] and m["merges"] == 3 and m["wsx4"] == 4:
                        seeds.append((c, f"{bname}_jm_{k_low}_{f_low}_{int(swap_qp)}"))

        # 3. Also test swapping upper merge key for J (W, E, T, Y, R, Q, P) on 6-col & 7-col!
        for j_up in ("W", "E", "T", "Y", "R"):
            for k_low in ("M", "B", "N"):
                c = copy.deepcopy(base)
                # Ensure Q-L-Z & P-K-* & W-J-M & R-F-N
                c["groupKeys"][0][gL] = "Q"
                c["groupKeys"][2][gL] = "Z"
                c["groupKeys"][0][gK] = "P"
                c["groupKeys"][2][gK] = k_low
                c["groupKeys"][0][gJ] = j_up
                c["groupKeys"][2][gJ] = "M"
                c["groupKeys"][0][gF] = "R"
                c["groupKeys"][2][gF] = "B" if k_low == "N" else "N"
                c = canonicalize_state(c)
                m = mem21_ext(c)
                if m["valid"] and m["usedRows"] == [7, 8, 6] and m["merges"] == 3 and m["sameColTotal"] == 7:
                    seeds.append((c, f"{bname}_7c_{j_up}_{k_low}"))

    # Top 21-key onsets grafted onto 75827805 + its 6-col/7-col derivatives!
    top_onsets = enumerate_top_21_onsets(stats, top_k=6 if smoke else 24)
    for fk, otag in top_onsets:
        for bname, base in (("75", s75), ("2d", s2d)):
            s2 = canonicalize_state({"firstKeys": list(fk), "groupKeys": base["groupKeys"], "partition": base["partition"]})
            if mem21_ext(s2)["valid"]:
                seeds.append((s2, f"o_{bname}_{otag}"))

    # Global top G=8 r=5 partitions grafted onto 7-col & 6-col templates!
    glob_r5 = [pt for _, _, pt in discover_globally_optimal_lowrule_partitions(rstats, 8, 5, n_trials=4000 if smoke else 22000, top_k=4 if smoke else 24, seed=2026122375)]
    tmpls = [
        # 7-col: WSX, EDC, TGB, YHN, RFN, QLZ, WJM, PKM (merges: W upper; N, M lower -> 7/8 cols!)
        ("7c_pkm", [["W", "E", "T", "Y", "R", "Q", "W", "P"], ["S", "D", "G", "H", "F", "L", "J", "K"], ["X", "C", "B", "N", "N", "Z", "M", "M"]], [2, 3, 1, 0, 4, 7, 6, 5]),
        # 7-col: WSX, EDC, TGB, YHN, RFN, QLZ, WJM, PKB (merges: W upper; N, B lower -> 7/8 cols!)
        ("7c_pkb", [["W", "E", "T", "Y", "R", "Q", "W", "P"], ["S", "D", "G", "H", "F", "L", "J", "K"], ["X", "C", "B", "N", "N", "Z", "M", "B"]], [2, 3, 1, 0, 4, 7, 6, 5]),
        # 7-col: WSX, EDC, TGB, YHN, RFB, QLZ, YJM, PKN (merges: Y upper; B, N lower -> 7/8 cols!)
        ("7c_yjm", [["W", "E", "T", "Y", "R", "Q", "Y", "P"], ["S", "D", "G", "H", "F", "L", "J", "K"], ["X", "C", "B", "N", "B", "Z", "M", "N"]], [2, 3, 1, 0, 4, 7, 6, 5]),
        # 6-col (R-F + J-M, like 75827805 with J-M!): WSX, EDC, TGB, YHN, RFN, PLZ, WJM, QKM
        ("6c_rfjm", [["W", "E", "T", "Y", "R", "P", "W", "Q"], ["S", "D", "G", "H", "F", "L", "J", "K"], ["X", "C", "B", "N", "N", "Z", "M", "M"]], [2, 3, 1, 0, 4, 7, 6, 5]),
        # 6-col (Q-Z + R-F, exact Liandao geometry): WSX, EDC, TGB, YHN, RFN, QLZ, WJB, PKM
        ("6c_qzrf", [["W", "E", "T", "Y", "R", "Q", "W", "P"], ["S", "D", "G", "H", "F", "L", "J", "K"], ["X", "C", "B", "N", "N", "Z", "B", "M"]], [2, 3, 1, 0, 4, 7, 6, 5]),
    ]
    key_fks = [(s75["firstKeys"], "fk75")] + top_onsets[: (1 if smoke else 2)]
    for p_idx, pt in enumerate(glob_r5):
        for tname, gk, slot_ord in tmpls:
            pt_al = map_partition_to_slots(pt, rf, slot_ord)
            use_fks = key_fks[: (2 if p_idx < 6 else 1)]
            for fk, ft in use_fks:
                s = canonicalize_state({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": pt_al})
                m = mem21_ext(s)
                if m["valid"] and m["usedRows"] == [7, 8, 6] and m["merges"] == 3 and m["lower"] <= 15:
                    seeds.append((s, f"g_{tname}_{ft}_{p_idx}"))

    dedup = {}
    for s, tag in seeds:
        h = state_hash(s)
        if h not in dedup:
            dedup[h] = (s, tag)
    return list(dedup.values())


def enrich(recs: list[dict], triples: list):
    for r in recs:
        if "m21" not in r or "sameColTotal" not in r["m21"]:
            r["m21"] = mem21_ext(r["state"])
        if "buckets" not in r:
            r["buckets"] = occupied_buckets(r["state"], triples)


def sd_ext(ledger: EvalLedger, start_rec: dict, sp: dict, stats: dict, deadline: float, max_rounds: int = 24, max_alt_onset: int = 80) -> tuple[dict, bool]:
    triples = stats["sylTriples"]
    cur = start_rec
    enrich([cur], triples)
    for _ in range(max_rounds):
        if time.monotonic() >= deadline:
            return cur, False
        nbs = gen_rhyme_ext21(cur["state"], sp)
        nbs.extend([st for st in gen_onset_21(cur["state"], 2, stats, max_alt=max_alt_onset) if sat_col_only(mem21_ext(st), sp)])
        recs = ledger.eval_batch([(st, f"sd75a:{sp['name']}") for st in nbs])
        enrich(recs, triples)
        cur_sat = sat_spec(cur, sp)
        if cur_sat:
            better = [r for r in recs if sat_spec(r, sp) and r["score1x"] < cur["score1x"] - 1e-7]
            if better:
                cur = min(better, key=lambda r: r["score1x"])
                continue
        else:
            sat_now = [r for r in recs if sat_spec(r, sp)]
            if sat_now:
                cur = min(sat_now, key=lambda r: r["score1x"])
                continue
            cp = pen_spec(cur, sp)
            bp = [r for r in recs if pen_spec(r, sp) < cp - 1e-7]
            if bp:
                cur = min(bp, key=lambda r: pen_spec(r, sp))
                continue

        if time.monotonic() >= deadline:
            return cur, False
        nbs_b = gen_se_ext21(cur["state"], sp) + gen_dm_ext21(cur["state"], sp)
        recs_b = ledger.eval_batch([(st, f"sd75b:{sp['name']}") for st in nbs_b])
        enrich(recs_b, triples)
        if cur_sat:
            better_b = [r for r in recs_b if sat_spec(r, sp) and r["score1x"] < cur["score1x"] - 1e-7]
            if better_b:
                cur = min(better_b, key=lambda r: r["score1x"])
                continue
        else:
            sat_now = [r for r in recs_b if sat_spec(r, sp)]
            if sat_now:
                cur = min(sat_now, key=lambda r: r["score1x"])
                continue
            cp = pen_spec(cur, sp)
            bp = [r for r in recs_b if pen_spec(r, sp) < cp - 1e-7]
            if bp:
                cur = min(bp, key=lambda r: pen_spec(r, sp))
                continue
        return cur, True
    return cur, False


def compose_ext(base: dict, s1: dict, s2: dict, sp: dict) -> dict | None:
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
    if sat_col_only(mem21_ext(cand), sp):
        return cand
    return None


def two_hop_ext(ledger: EvalLedger, cur: dict, sp: dict, stats: dict, deadline: float, top_k_near: int = 36, max_pairs: int = 900) -> tuple[dict, bool, int, dict]:
    triples = stats["sylTriples"]
    imp = 0
    cert: dict[str, Any] = {"hop1Evaluated": 0, "hop2Evaluated": 0, "hop1RunnerUpDelta": None, "hop2RunnerUpDelta": None}
    while time.monotonic() < deadline:
        cur2, cl1 = sd_ext(ledger, cur, sp, stats, deadline, max_rounds=24, max_alt_onset=90)
        if cur2["hash"] != cur["hash"]:
            cur = cur2
            imp += 1
        if not cl1 or time.monotonic() >= deadline:
            return cur, False, imp, cert

        nbs = gen_rhyme_ext21(cur["state"], sp)
        nbs_on = [st for st in gen_onset_21(cur["state"], 2, stats, max_alt=90) if sat_col_only(mem21_ext(st), sp)]
        nbs.extend(nbs_on)
        nbs.extend(gen_se_ext21(cur["state"], sp))
        nbs.extend(gen_dm_ext21(cur["state"], sp))
        recs1 = ledger.eval_batch([(st, f"75_2h1:{sp['name']}") for st in nbs])
        enrich(recs1, triples)
        valid1 = [r for r in recs1 if r["hash"] != cur["hash"] and sat_col_only(r["m21"], sp)]
        feas1 = [r for r in valid1 if sat_spec(r, sp)]
        cert["hop1Evaluated"] = len(valid1)
        if feas1:
            b1 = min(feas1, key=lambda r: r["score1x"])
            cert["hop1RunnerUpDelta"] = round(b1["score1x"] - cur["score1x"], 6)
            if b1["score1x"] < cur["score1x"] - 1e-7:
                cur = b1
                imp += 1
                continue

        by_raw = sorted(valid1, key=lambda r: r["score1x"])[: top_k_near // 2]
        by_pen = sorted(valid1, key=lambda r: pen_spec(r, sp))[: top_k_near // 2]
        on_h = {state_hash(canonicalize_state(st)) for st in nbs_on}
        by_on = sorted([r for r in valid1 if r["hash"] in on_h], key=lambda r: pen_spec(r, sp))[:8]
        near = list({r["hash"]: r for r in by_raw + by_pen + by_on}.values())

        cand2: dict[str, dict] = {}
        for i in range(len(near)):
            for j in range(i + 1, len(near)):
                c = compose_ext(cur["state"], near[i]["state"], near[j]["state"], sp)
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
        print(f"    [2-hop verify] {sp['name']} ({cur['hash'][:8]} {cur['score1x']:.6f}): testing {len(cand2_list)} pairs...", flush=True)
        r2s = ledger.eval_batch([(st, f"75_2h2:{sp['name']}") for st in cand2_list])
        enrich(r2s, triples)
        feas2 = [r for r in r2s if r["hash"] != cur["hash"] and sat_spec(r, sp)]
        cert["hop2Evaluated"] = len(r2s)
        if feas2:
            b2 = min(feas2, key=lambda r: r["score1x"])
            cert["hop2RunnerUpDelta"] = round(b2["score1x"] - cur["score1x"], 6)
            if b2["score1x"] < cur["score1x"] - 1e-7:
                print(
                    f"    [2-HOP BREAKTHROUGH!] {sp['name']}: {cur['score1x']:.6f} -> {b2['score1x']:.6f} "
                    f"(5x={b2['scenarios']['5']:.4f}, cols={b2['m21']['sameColTotal']}/8, LP4={100*b2['ergonomics']['lpPeak4']:.2f}%, RP4={100*b2['ergonomics']['rpPeak4']:.2f}%)",
                    flush=True,
                )
                cur = b2
                imp += 1
                continue
        return cur, True, imp, cert
    return cur, False, imp, cert


def perturb_ext(state: dict, sp: dict, rng: random.Random, kicks: int = 3) -> dict:
    cur = state
    for _ in range(kicks):
        r = rng.random()
        if r < 0.45:
            cands = gen_se_ext21(cur, sp)
        elif r < 0.70:
            cands = gen_dm_ext21(cur, sp)
        else:
            cands = gen_rhyme_ext21(cur, sp)
        if cands:
            cur = rng.choice(cands)
    return cur


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=28.0)
    parser.add_argument("--workers", type=int, default=14)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()

    t0 = time.monotonic()
    total_s = args.budget_minutes * 60.0
    dl_s2 = t0 + total_s * 0.34
    dl_s3 = t0 + total_s * 0.56
    dl_s4 = t0 + total_s * 0.94

    rng = random.Random(2026122375)
    stats = load_syllable_stats()
    triples = stats["sylTriples"]
    rstats = load_rhyme_collision_stats()

    seeds = build_seeds_7582(stats, rstats, smoke=args.smoke)
    print(f"=== Deep 75827805 Push & 6/7-Col 21x21 Hunt (WSX4 + RF/QZ/JM) | budget={args.budget_minutes:.1f}m | seeds={len(seeds)} ===", flush=True)

    pool = WorkerPool(n_workers=args.workers)
    ledger = EvalLedger(pool)
    bests: dict[str, dict] = {}
    closed: dict[str, bool] = {}
    certs: dict[str, dict] = {}

    def absorb(recs: list[dict]):
        enrich(recs, triples)
        for r in recs:
            for sp in SPECS_7582:
                if sat_spec(r, sp):
                    nm = sp["name"]
                    if nm not in bests or r["score1x"] < bests[nm]["score1x"] - 1e-7:
                        bests[nm] = r
                        closed[nm] = False

    def print_board(title: str):
        print(f"\n--- {title} (evals={ledger.new_evals}, t={time.monotonic()-t0:.1f}s) ---", flush=True)
        for sp in SPECS_7582:
            nm = sp["name"]
            if nm in bests:
                r = bests[nm]
                m, e = r["m21"], r["ergonomics"]
                tags = ("RF" if m["hasRF"] else "..") + ("QZ" if m["hasQZ"] else "..") + ("JM" if m["hasJM"] else "..")
                cf = "[C]" if closed.get(nm) else "   "
                print(
                    f"  {nm:21s} {r['hash'][:8]} {m['sameColTotal']}/8({tags}) B={r['buckets']} | "
                    f"1x={r['score1x']:.6f} 5x={r['scenarios']['5']:.4f} | LP4={100*e['lpPeak4']:5.2f}% RP4={100*e['rpPeak4']:4.2f}% H5={100*e['homeQ5']:5.2f}% SFBc={100*e['sfbChar']:4.2f}% {cf} | {onset_summary(r['state']['firstKeys'])}",
                    flush=True,
                )
            else:
                print(f"  {nm:21s} (none yet)", flush=True)

    try:
        recs = ledger.eval_batch(seeds)
        absorb(recs)
        print_board("After Stage 1 (Seed + 6/7-Col Graft Scan)")

        print(f"\n[Stage 2] Multi-start sd_ext across all 6 tracks...", flush=True)
        ordered = sorted(SPECS_7582, key=lambda s: s["priority"], reverse=True)
        rem_p = sum(s["priority"] for s in ordered)
        for sp in ordered:
            nm = sp["name"]
            rem = dl_s2 - time.monotonic()
            if rem <= 4.0:
                break
            alloc = rem * (sp["priority"] / max(1, rem_p))
            rem_p -= sp["priority"]
            cands = [r for r in ledger.records.values() if sat_col_only(r["m21"], sp)]
            cands.sort(key=lambda r: r["score1x"] if sat_spec(r, sp) else pen_spec(r, sp))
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
                res, cl = sd_ext(ledger, sr, sp, stats, min(dl_s2, time.monotonic() + per), max_rounds=22, max_alt_onset=80)
                absorb([res])
                print(f"  [S2] {nm:21s} #{idx+1}: {sr['score1x']:.6f} -> {res['score1x']:.6f} (5x={res['scenarios']['5']:.4f}, cols={res['m21']['sameColTotal']}/8, LP4={100*res['ergonomics']['lpPeak4']:.2f}%, RP4={100*res['ergonomics']['rpPeak4']:.2f}%, cl1={cl})", flush=True)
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
                kicked = perturb_ext(bests[nm]["state"], sp, rng, kicks=2 + (kicks % 2))
                kr = ledger.eval_batch([(kicked, f"75_ils:{nm}")])[0]
                ri, _ = sd_ext(ledger, kr, sp, stats, tr_dl, max_rounds=16, max_alt_onset=70)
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
            before = bests[nm]["score1x"]
            cur, is_cl, n_imp, cinfo = two_hop_ext(
                ledger, bests[nm], sp, stats, min(dl_s4, time.monotonic() + alloc),
                top_k_near=12 if args.smoke else 36,
                max_pairs=100 if args.smoke else 900,
            )
            absorb([cur])
            certs[nm] = cinfo
            if cur["hash"] == bests[nm]["hash"] and is_cl:
                closed[nm] = True
            print(f"  [S4] {nm:21s}: {before:.6f} -> {bests[nm]['score1x']:.6f} (imp={n_imp}, closed={closed.get(nm, False)}, cert={cinfo})", flush=True)
        absorb(list(ledger.records.values()))
        print_board("FINAL 75827805 & 6/7-COL FRONTIER")
    finally:
        pool.close()

    if args.smoke:
        print(f"\n[SMOKE TEST PASSED] totalEvaluated={ledger.new_evals}, elapsed={time.monotonic()-t0:.1f}s", flush=True)
        return

    finalist_map: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in SPECS_7582:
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
        e["m21"] = mem21_ext(e["state"])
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
        "version": "toned-2121-7582-samecol-frontier-ckt61-v7-v1",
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
    OUT_7582.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf8")
    print(f"\n=== Saved {OUT_7582} ({len(entries)} unique finalists, {ledger.new_evals} evals, {(time.monotonic()-t0)/60:.1f}m) ===", flush=True)
    for e in entries:
        m, eg, f, v = e["m21"], e["ergonomics"], e["frozen"], e["latestUpstreamV5"]
        cl = "C" if e["closed"] else "."
        tags = ("RF" if m["hasRF"] else "..") + ("QZ" if m["hasQZ"] else "..") + ("JM" if m["hasJM"] else "..")
        print(
            f"  [{cl}] {','.join(e['tracks']):36s} ({e['hash'][:8]}) {m['sameColTotal']}/8({tags}) D{m['D']}/r{m['rules']} M={m['lower']}/{m['guard']} B={e['occupiedBuckets']}/441 | "
            f"1x={f['score1x']:.6f} 5x={f['scenarios']['5']:.4f} v5={v['score1x']:.6f} | "
            f"LP4={100*eg['lpPeak4']:5.2f}% RP4={100*eg['rpPeak4']:4.2f}% LI4={100*eg['liPeak4']:5.2f}% RI4={100*eg['riPeak4']:5.2f}% H5={100*eg['homeQ5']:5.2f}% SFBc={100*eg['sfbChar']:4.2f}% | {e['onset']}",
            flush=True,
        )
        print(e["diagram"])
        print()


if __name__ == "__main__":
    main()
