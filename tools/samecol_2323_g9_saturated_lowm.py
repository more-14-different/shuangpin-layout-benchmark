"""Huandao-inspired G=9 FULL-SATURATION (usedRows=[7,9,7], ZERO empty final keys on all 3 rows!)
Ultra-Low-Rule (rules=3 -> M=12/18, rules=4 -> M=13/18 at D=0; M=13..14/19 at D=1; M=14..15/20 at D=2)
High-Bucket (~500-515 buckets!) CKT 6.1 v7 Campaign.

Why this works:
  Just like 鹮道 (21x26, G=10, usedRows=[10,9,7], rules=4 -> M=15/19), using 5-6 high-frequency
  standalone singleton roots (i, u, an, ang, ou, a/ao) + only 3-4 clean merged groups saturates
  ALL 23 final keys (including all 9 Home-row keys SDFGHJKL;!) with ZERO empty final keys,
  500+ occupied syllable buckets, AND ultra-low M=12..14!

Outputs:
  research/config/toned-2323-g9-saturated-lowm-ckt61-v7-frontier.json
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import random
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2323_common import (
    CACHE,
    META_PATH,
    ROOTS_18,
    WorkerPool,
    build_d0_first_keys,
    canonicalize_state,
    format_layout_diagram,
    memory_2323,
    state_hash,
)
from samecol_2323_d12_lib import (
    EvalLedger,
    audit_finalists_frozen_and_v5,
    build_first_keys,
    generate_onset_neighbors,
    generate_rhyme_neighbors,
    load_syllable_stats,
    occupied_buckets,
    onset_summary,
    perturb_state,
    satisfies_family,
)
from samecol_2323_phase4_2hop_tunnel import targeted_2hop_closure
from samecol_2323_phase5_final_audit import (
    POLICY_INPUT,
    all_144_policies,
    compute_4096_scores_matrix,
    policy_label,
)

OUT_JSON = ROOT / "research/config/toned-2323-g9-saturated-lowm-ckt61-v7-frontier.json"

# 12 surgical G=9 FULL-SATURATION (usedRows == [7, 9, 7], 0 empty final keys!) low-rule tracks
SAT_SPECS: list[dict[str, Any]] = [
    # D=0, G=9, M=12/18 (rules=3: 6 singletons + 3 merged groups, ALL 23 keys saturated!)
    {"name": "d0_g9_m12_unr",   "d": 0, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 1.0,   "max_lower": 12},
    {"name": "d0_g9_m12_rp75",  "d": 0, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.075, "max_lower": 12},
    # D=0, G=9, M=13/18 (rules=4: Huandao-exact 5 singletons + 4 merged groups!)
    {"name": "d0_g9_m13_unr",   "d": 0, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 1.0,   "max_lower": 13},
    {"name": "d0_g9_m13_rp75",  "d": 0, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.075, "max_lower": 13},
    {"name": "d0_g9_m13_rp55",  "d": 0, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.055, "max_lower": 13},
    {"name": "d0_g9_m13_rp45",  "d": 0, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.045, "max_lower": 13},
    {"name": "d0_g9_m13_pcol",  "d": 0, "family": "wsx4_pcol", "g": 9, "max_merges": 4, "rp_cap": 0.075, "max_lower": 13},
    # D=1, G=9, M=13/19 (rules=3) & M=14/19 (rules=4 — lower M than Huandao 15/19!)
    {"name": "d1_g9_m13_unr",   "d": 1, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 1.0,   "max_lower": 13},
    {"name": "d1_g9_m14_unr",   "d": 1, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 1.0,   "max_lower": 14},
    {"name": "d1_g9_m14_rp75",  "d": 1, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.075, "max_lower": 14},
    {"name": "d1_g9_m14_rp55",  "d": 1, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.055, "max_lower": 14},
    # D=2, G=9, M=15/20 (rules=4 — exact same M=15/20 as Liandao, ALL 23 keys saturated!)
    {"name": "d2_g9_m15_unr",   "d": 2, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 1.0,   "max_lower": 15},
]
SAT_MAP = {s["name"]: s for s in SAT_SPECS}


def sat_full(rec: dict, sp: dict) -> bool:
    m, e = rec["memory"], rec["ergonomics"]
    if not m["valid"] or m["D"] != sp["d"] or m["wy"] != 0 or m["carriers"] != 1:
        return False
    if m["g"] != 9 or m["usedRows"] != [7, 9, 7] or m["merges"] > 4:
        return False
    if m["lower"] > sp["max_lower"]:
        return False
    if not satisfies_family(rec["state"], sp["family"]):
        return False
    if e["rpPeak4"] > sp["rp_cap"]:
        return False
    return True


def pen_full(rec: dict, sp: dict) -> float:
    m, e = rec["memory"], rec["ergonomics"]
    pen = 0.0
    if m["usedRows"] != [7, 9, 7]:
        pen += 0.20 * (23 - sum(m["usedRows"])) + 0.05
    if m["lower"] > sp["max_lower"]:
        pen += 0.045 * (m["lower"] - sp["max_lower"]) + 0.025
    if e["rpPeak4"] > sp["rp_cap"]:
        pen += 35.0 * (e["rpPeak4"] - sp["rp_cap"]) + 0.02
    return rec["score1x"] + pen


def sd_sat(ledger: EvalLedger, start_rec: dict, sp: dict, stats: dict, deadline: float, max_rounds: int = 18) -> tuple[dict, bool]:
    cur = start_rec
    cur_f = sat_full(cur, sp)
    cur_obj = cur["score1x"] if cur_f else pen_full(cur, sp)
    d_val = sp["d"]
    for _ in range(max_rounds):
        if time.monotonic() >= deadline:
            return cur, False
        nbs = generate_rhyme_neighbors(cur["state"], sp["family"], 4, True, True, True)
        nbs.extend(generate_onset_neighbors(cur["state"], d_val, stats, max_alt_moves=45 if d_val >= 1 else 0))
        recs = ledger.eval_batch([(st, f"sat9:{sp['name']}") for st in nbs])
        best, bf, bo = cur, cur_f, cur_obj
        for r in recs:
            if r["memory"]["D"] != d_val:
                continue
            rf = sat_full(r, sp)
            if rf and not bf:
                best, bf, bo = r, True, r["score1x"]
            elif rf and bf and r["score1x"] < bo - 1e-7:
                best, bf, bo = r, True, r["score1x"]
            elif (not rf) and (not bf):
                ob = pen_full(r, sp)
                if ob < bo - 1e-7:
                    best, bf, bo = r, False, ob
        if best["hash"] == cur["hash"]:
            return cur, True
        cur, cur_f, cur_obj = best, bf, bo
    return cur, False


def build_huandao_inspired_g9_seeds() -> list[tuple[dict, str]]:
    """Build rich Huandao-inspired G=9 (usedRows=[7,9,7]) seeds with rules=3 (6 singletons)
    and rules=4 (5 singletons), plus compressed versions of our best G=9 D=0/1/2 champions!
    """
    ridx = {r: i for i, r in enumerate(ROOTS_18)}

    def part_from_groups(groups: list[list[str]]) -> list[int]:
        assert len(groups) == 9
        pt = [-1] * 18
        for gi, grp in enumerate(groups):
            for r in grp:
                pt[ridx[r]] = gi
        assert all(x >= 0 for x in pt)
        return pt

    # Clean, phonologically balanced Huandao-inspired G=9 partitions!
    # Format aligns with groupKeys order:
    #   0:WSX, 1:EDC, 2:TGB, 3:YHN, 4:QLZ, 5:PKM(or RKM), 6:WJB(or WJ/), 7:RFN, 8:P;/(or R;/)
    huandao_r4_parts = [
        # H1 (rules=4! 5 singletons: i, u, an, ou, ang! Exact Huandao twin adapted from G=10 -> G=9!)
        part_from_groups([
            ["a", "er", "ong"],        # 0: WSX (rule 1)
            ["ao", "eng", "v"],        # 1: EDC (rule 2)
            ["i"],                     # 2: TGB (sing)
            ["ang"],                   # 3: YHN (sing)
            ["e", "ei"],               # 4: QLZ (rule 3)
            ["ai", "en", "n", "ng", "o"], # 5: PKM (rule 4)
            ["u"],                     # 6: WJ/ (sing)
            ["an"],                    # 7: RFN (sing)
            ["ou"],                    # 8: P;/ (sing)
        ]),
        # H2 (rules=4! 5 singletons: i, u, an, ou, a! Merge ai/ang, ao/eng/v, e/ei/er, en/n/ng/o/ong!)
        part_from_groups([
            ["a"],                     # 0: WSX (sing)
            ["ao", "eng", "er", "v"],  # 1: EDC (rule 1)
            ["i"],                     # 2: TGB (sing)
            ["ai", "ang"],             # 3: YHN (rule 2)
            ["e", "ei"],               # 4: QLZ (rule 3)
            ["en", "n", "ng", "o", "ong"], # 5: PKM (rule 4)
            ["u"],                     # 6: WJ/ (sing)
            ["an"],                    # 7: RFN (sing)
            ["ou"],                    # 8: P;/ (sing)
        ]),
        # H3 (rules=4! 5 singletons: i, u, an, ou, ao! Exact Huandao ao-singleton + e/ei/eng!)
        part_from_groups([
            ["a", "er", "ong"],        # 0: WSX (rule 1)
            ["ao"],                    # 1: EDC (sing)
            ["i"],                     # 2: TGB (sing)
            ["ai", "ang"],             # 3: YHN (rule 2)
            ["e", "ei", "eng"],        # 4: QLZ (rule 3)
            ["en", "n", "ng", "o", "v"], # 5: PKM (rule 4)
            ["u"],                     # 6: WJ/ (sing)
            ["an"],                    # 7: RFN (sing)
            ["ou"],                    # 8: P;/ (sing)
        ]),
        # H4 (rules=4! 5 singletons: i, u, an, ou, e! Keep ei in QLZ or merge ei+ai!)
        part_from_groups([
            ["a", "er", "ong"],        # 0: WSX (rule 1)
            ["ao", "eng", "v"],        # 1: EDC (rule 2)
            ["i"],                     # 2: TGB (sing)
            ["ai", "ang", "ei"],       # 3: YHN (rule 3)
            ["e"],                     # 4: QLZ (sing)
            ["en", "n", "ng", "o"],    # 5: PKM (rule 4)
            ["u"],                     # 6: WJ/ (sing)
            ["an"],                    # 7: RFN (sing)
            ["ou"],                    # 8: P;/ (sing)
        ]),
        # H5 (rules=4! 5 singletons: i, u, an, ou, en! Move en solo, merge a/ong, ao/eng/er/v, ai/ang, e/ei/n/ng/o)
        part_from_groups([
            ["a", "er", "ong"],        # 0: WSX (rule 1)
            ["ao", "eng", "v"],        # 1: EDC (rule 2)
            ["i"],                     # 2: TGB (sing)
            ["ai", "ang"],             # 3: YHN (rule 3)
            ["e", "ei", "n", "ng", "o"], # 4: QLZ (rule 4)
            ["en"],                    # 5: PKM (sing)
            ["u"],                     # 6: WJ/ (sing)
            ["an"],                    # 7: RFN (sing)
            ["ou"],                    # 8: P;/ (sing)
        ]),
    ]

    # Huandao-inspired rules=3 partitions (6 singletons + 3 merged groups -> M = 12/18 at D=0!!)
    huandao_r3_parts = [
        # R3_1: 6 singletons (a, i, u, an, ou, ao) + 3 merged groups (ai/ang/eng/er/v, e/ei, en/n/ng/o/ong)
        part_from_groups([
            ["a"],                           # 0: WSX (sing)
            ["ao"],                          # 1: EDC (sing)
            ["i"],                           # 2: TGB (sing)
            ["ai", "ang", "eng", "er", "v"], # 3: YHN (rule 1)
            ["e", "ei"],                     # 4: QLZ (rule 2)
            ["en", "n", "ng", "o", "ong"],   # 5: PKM (rule 3)
            ["u"],                           # 6: WJ/ (sing)
            ["an"],                          # 7: RFN (sing)
            ["ou"],                          # 8: P;/ (sing)
        ]),
        # R3_2: 6 singletons (a, i, u, an, ou, ang) + 3 merged groups (ao/eng/er/v, e/ei/ai, en/n/ng/o/ong)
        part_from_groups([
            ["a"],                           # 0: WSX (sing)
            ["ao", "eng", "er", "v"],        # 1: EDC (rule 1)
            ["i"],                           # 2: TGB (sing)
            ["ang"],                         # 3: YHN (sing)
            ["ai", "e", "ei"],               # 4: QLZ (rule 2)
            ["en", "n", "ng", "o", "ong"],   # 5: PKM (rule 3)
            ["u"],                           # 6: WJ/ (sing)
            ["an"],                          # 7: RFN (sing)
            ["ou"],                          # 8: P;/ (sing)
        ]),
        # R3_3: 6 singletons (a, i, u, an, ou, e) + 3 merged groups (ao/eng/er/v, ai/ang/ei, en/n/ng/o/ong)
        part_from_groups([
            ["a"],                           # 0: WSX (sing)
            ["ao", "eng", "er", "v"],        # 1: EDC (rule 1)
            ["i"],                           # 2: TGB (sing)
            ["ai", "ang", "ei"],             # 3: YHN (rule 2)
            ["e"],                           # 4: QLZ (sing)
            ["en", "n", "ng", "o", "ong"],   # 5: PKM (rule 3)
            ["u"],                           # 6: WJ/ (sing)
            ["an"],                          # 7: RFN (sing)
            ["ou"],                          # 8: P;/ (sing)
        ]),
        # R3_4: 6 singletons (i, u, an, ou, ao, e) + 3 merged groups (a/er/ong, ai/ang/ei, en/eng/n/ng/o/v)
        part_from_groups([
            ["a", "er", "ong"],              # 0: WSX (rule 1)
            ["ao"],                          # 1: EDC (sing)
            ["i"],                           # 2: TGB (sing)
            ["ai", "ang", "ei"],             # 3: YHN (rule 2)
            ["e"],                           # 4: QLZ (sing)
            ["en", "eng", "n", "ng", "o", "v"], # 5: PKM (rule 3)
            ["u"],                           # 6: WJ/ (sing)
            ["an"],                          # 7: RFN (sing)
            ["ou"],                          # 8: P;/ (sing)
        ]),
    ]

    # Clean G=9 key tables (ALL with usedRows == [7, 9, 7], ZERO empty final keys!)
    gk_pcol_heavyP = [ # 5-col P;/, P also on en/n/ng/o (great for unr/rp75)
        ["W", "E", "T", "Y", "Q", "P", "W", "R", "P"],
        ["S", "D", "G", "H", "L", "K", "J", "F", ";"],
        ["X", "C", "B", "N", "Z", "M", "B", "N", "/"],
    ]
    gk_pcol_lightP = [ # 5-col P;/ ONLY on ou! en/n/ng/o on EKM (great for rp45/rp55!)
        ["W", "E", "T", "Y", "Q", "E", "W", "R", "P"],
        ["S", "D", "G", "H", "L", "K", "J", "F", ";"],
        ["X", "C", "B", "N", "Z", "M", "B", "N", "/"],
    ]
    gk_wsx_slash_u = [ # 4-col, u on WJ/, ou on R;B (great for rp55/rp75)
        ["W", "E", "T", "Y", "Q", "P", "W", "R", "R"],
        ["S", "D", "G", "H", "L", "K", "J", "F", ";"],
        ["X", "C", "B", "N", "Z", "M", "/", "N", "B"],
    ]
    gk_wsx_unr = [ # 4-col, an on RF/, u on WJB, ou on P;N (matching d3f4e970!)
        ["W", "E", "T", "Y", "Q", "P", "W", "R", "P"],
        ["S", "D", "G", "H", "L", "K", "J", "F", ";"],
        ["X", "C", "B", "N", "Z", "M", "B", "/", "N"],
    ]

    d0_on = [
        build_d0_first_keys(";", "/", "E", "C"),
        build_d0_first_keys(";", "/", "E", "R"),
        build_d0_first_keys("K", "/", "E", ";"),
        build_d0_first_keys("K", ";", "E", "/"),
        build_d0_first_keys("K", "S", "E", ";"),
    ]
    d1_on = [
        build_first_keys({"p": "S"}, "P", ";", "E", "/"),
        build_first_keys({"k": "S"}, "K", ";", "E", "/"),
        build_first_keys({"k": ";"}, "K", "S", "E", "/"),
        build_first_keys({"k": ";"}, "K", "S", "E", "C"),
        build_first_keys({"k": "/"}, "K", ";", "E", "C"),
    ]
    d2_on = [
        build_first_keys({"b": "K", "k": "B"}, ";", "/", "E", "C"),
        build_first_keys({"k": ";", "s": "/"}, "K", "S", "E", "C"),
        build_first_keys({"k": ";", "z": "S"}, "K", "Z", "E", "C"),
    ]

    seeds: list[tuple[dict, str]] = []
    # Pair Huandao-inspired partitions with clean G=9 key tables across D=0, D=1, D=2!
    for fk in d0_on:
        for gk in (gk_pcol_heavyP, gk_pcol_lightP, gk_wsx_slash_u, gk_wsx_unr):
            for pt in huandao_r4_parts[:3] + huandao_r3_parts[:3]:
                seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, "huandao_d0"))
    for fk in d1_on:
        for gk in (gk_pcol_heavyP, gk_pcol_lightP, gk_wsx_unr):
            for pt in huandao_r4_parts[:3] + huandao_r3_parts[:2]:
                seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, "huandao_d1"))
    for fk in d2_on:
        for gk in (gk_wsx_unr, gk_pcol_heavyP):
            for pt in huandao_r4_parts[:3]:
                seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, "huandao_d2"))

    # Also include existing G=9 D=0/1/2 champions as compression starting points (for penalized -> rules<=4)
    for fn in (
        "research/config/toned-2323-d0-samecol-ckt61-v7-frontier.json",
        "research/config/toned-2323-d1-samecol-ckt61-v7-frontier.json",
        "research/config/toned-2323-d2-samecol-ckt61-v7-frontier.json",
    ):
        for fin in json.loads((ROOT / fn).read_text(encoding="utf8"))["finalists"]:
            if fin["memory"]["g"] == 9 and fin["memory"]["usedRows"] == [7, 9, 7]:
                seeds.append((fin["state"], "existing_g9"))

    return seeds


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=18.0)
    parser.add_argument("--workers", type=int, default=14)
    args = parser.parse_args()

    t0 = time.monotonic()
    total_s = args.budget_minutes * 60.0
    dl_1hop = t0 + total_s * 0.68
    dl_2hop = t0 + total_s * 0.88

    stats = load_syllable_stats()
    triples = stats["sylTriples"]
    seeds = build_huandao_inspired_g9_seeds()

    print(f"=== G=9 Full-Saturation (usedRows=[7,9,7], 0 empty final keys!) Low-Rule M=12..15 Campaign | budget={args.budget_minutes:.1f}m | seeds={len(seeds)} ===", flush=True)
    pool = WorkerPool(n_workers=args.workers)
    ledger = EvalLedger(pool)
    bests: dict[str, dict] = {}
    closed: dict[str, bool] = {}

    def absorb(recs: list[dict]):
        for r in recs:
            for sp in SAT_SPECS:
                if sat_full(r, sp):
                    nm = sp["name"]
                    if nm not in bests or r["score1x"] < bests[nm]["score1x"] - 1e-7:
                        bests[nm] = r
                        closed[nm] = False

    try:
        # Stage 1: Evaluate all Huandao-inspired G=9 seeds
        recs = ledger.eval_batch(seeds)
        absorb(recs)
        print(f"[Stage 1] Seed scan done: {len(bests)}/{len(SAT_SPECS)} feasible ({ledger.new_evals} evals, {time.monotonic()-t0:.1f}s)", flush=True)
        for sp in SAT_SPECS:
            nm = sp["name"]
            if nm in bests:
                r = bests[nm]
                b = occupied_buckets(r["state"], triples)
                print(f"  seed {nm:15s}: 1x={r['score1x']:.6f} B={b}/529 M={r['memory']['lower']}/{r['memory']['guard']} RP4={100*r['ergonomics']['rpPeak4']:.2f}%", flush=True)

        # Stage 2: Fair time-sliced joint 1-hop steepest descent across ALL 12 tracks (NO starvation!)
        print(f"\n[Stage 2] Fair time-sliced joint 1-hop closure across all {len(SAT_SPECS)} tracks...", flush=True)
        rem_1hop = max(120.0, dl_1hop - time.monotonic())
        per_tr = rem_1hop / len(SAT_SPECS)
        for sp in SAT_SPECS:
            nm = sp["name"]
            if time.monotonic() >= dl_1hop:
                break
            if nm in bests:
                start_r = bests[nm]
            else:
                cands = [
                    r for r in ledger.records.values()
                    if r["memory"]["D"] == sp["d"] and r["memory"]["g"] == 9
                    and satisfies_family(r["state"], sp["family"])
                ]
                if not cands:
                    continue
                start_r = min(cands, key=lambda r: pen_full(r, sp))

            before = bests[nm]["score1x"] if nm in bests else 99.0
            end_r, is_cl = sd_sat(ledger, start_r, sp, stats, min(dl_1hop, time.monotonic() + per_tr), max_rounds=15)
            absorb([end_r])
            if nm in bests and end_r["hash"] == bests[nm]["hash"]:
                closed[nm] = is_cl
            after = bests[nm]["score1x"] if nm in bests else 99.0
            b = occupied_buckets(bests[nm]["state"], triples) if nm in bests else 0
            print(f"  [1-hop] {nm:15s}: {before:.6f} -> {after:.6f} (B={b}, closed={closed.get(nm, False)}, evals={ledger.new_evals}, t={time.monotonic()-t0:.0f}s)", flush=True)

        # Stage 3: Extra polish pass + targeted 2-hop closure on the top 6 flagship saturated tracks!
        top_polish = ["d0_g9_m12_unr", "d0_g9_m13_unr", "d0_g9_m13_rp75", "d0_g9_m13_rp55", "d1_g9_m14_rp75", "d1_g9_m14_unr", "d2_g9_m15_unr"]
        print(f"\n[Stage 3] Deep closure & 2-hop check on top saturated low-M G=9 champions...", flush=True)
        rem_2hop = max(40.0, dl_2hop - time.monotonic())
        per_p = rem_2hop / len(top_polish)
        for nm in top_polish:
            if nm not in bests or time.monotonic() >= dl_2hop:
                continue
            sp = SAT_MAP[nm]
            before = bests[nm]["score1x"]
            # First finish 1-hop if not closed yet
            if not closed.get(nm, False):
                end_r, is_cl = sd_sat(ledger, bests[nm], sp, stats, min(dl_2hop, time.monotonic() + per_p), max_rounds=12)
                absorb([end_r])
                if end_r["hash"] == bests[nm]["hash"]:
                    closed[nm] = is_cl
            else:
                end_r, cl2, imp = targeted_2hop_closure(ledger, bests[nm], sp, sp["d"], stats, min(dl_2hop, time.monotonic() + per_p), top_k_near=18)
                absorb([end_r])
                if end_r["hash"] == bests[nm]["hash"]:
                    closed[nm] = cl2
            b = occupied_buckets(bests[nm]["state"], triples)
            print(f"  [polish] {nm:15s}: {before:.6f} -> {bests[nm]['score1x']:.6f} (B={b}, closed={closed.get(nm, False)}, evals={ledger.new_evals})", flush=True)

        absorb(list(bests.values()))
    finally:
        pool.close()

    # Stage 4: Frozen + Latest upstream v5 audit!
    fmap: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in SAT_SPECS:
        nm = sp["name"]
        if nm not in bests:
            continue
        r = bests[nm]
        h = r["hash"]
        if h not in fmap:
            fmap[h] = ([nm], r, closed.get(nm, False))
        else:
            fmap[h][0].append(nm)

    baseline, entries = audit_finalists_frozen_and_v5(fmap, triples, n_workers=10)

    # Stage 5: 144-policy × 4,096-scenario audit on top 5 saturated low-M G=9 champions!
    print("\n[Stage 5] Running 144-policy × 4,096-scenario minimax audit on top 5 G=9 saturated low-M winners...", flush=True)
    pol_targets = ["d0_g9_m12_unr", "d0_g9_m13_unr", "d0_g9_m13_rp75", "d1_g9_m14_rp75", "d2_g9_m15_unr"]
    audit_items = []
    seen_h = set()
    for nm in pol_targets:
        if nm in bests and bests[nm]["hash"] not in seen_h:
            seen_h.add(bests[nm]["hash"])
            audit_items.append((nm, bests[nm]["state"]))

    policies = all_144_policies()
    default_pol = {"word2": "21", "word3": "231", "word4": "14"}
    default_idx = policies.index(default_pol)
    meta = json.loads(META_PATH.read_text(encoding="utf8"))
    pol_audit = []
    if POLICY_INPUT.exists() and audit_items:
        pool_pol = WorkerPool(n_workers=args.workers, atomic_input=POLICY_INPUT)
        try:
            for label, st in audit_items:
                with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
                    futs = [ex.submit(pool_pol.evaluate_state, st, f"{label}:{policy_label(pol)}", pol) for pol in policies]
                    pol_res = [f.result() for f in futs]
                mat = compute_4096_scores_matrix(pol_res, meta)
                best_s = mat.min(axis=0, keepdims=True)
                rel_reg = (mat - best_s) / best_s
                max_reg = rel_reg.max(axis=1)
                order = sorted(range(len(policies)), key=lambda i: (float(max_reg[i]), float(rel_reg.mean(axis=1)[i])))
                rob_i = order[0]
                rec = {
                    "label": label,
                    "hash": state_hash(st),
                    "default1x": pol_res[default_idx]["score"],
                    "default5x": pol_res[default_idx]["scenarios"]["5"],
                    "defaultMaxRelRegret": float(max_reg[default_idx]),
                    "robustPolicy": policy_label(policies[rob_i]),
                    "robust1x": pol_res[rob_i]["score"],
                    "robust5x": pol_res[rob_i]["scenarios"]["5"],
                    "robustMaxRelRegret": float(max_reg[rob_i]),
                }
                pol_audit.append(rec)
                print(
                    f"  [144-POL] {label:15s} | def(21/231/14)={rec['default1x']:.6f}(maxReg={100*rec['defaultMaxRelRegret']:.3f}%) | "
                    f"robust={rec['robustPolicy']} 1x={rec['robust1x']:.6f}(maxReg={100*rec['robustMaxRelRegret']:.3f}%)",
                    flush=True,
                )
        finally:
            pool_pol.close()

    print(f"\n=== G=9 FULL-SATURATION (usedRows=[7,9,7], ZERO EMPTY FINAL KEYS!) LOW-M FRONTIER ({len(entries)} layouts, evals={ledger.new_evals}, t={(time.monotonic()-t0)/60:.1f}m) ===", flush=True)
    for e in entries:
        m, eg, f, v = e["memory"], e["ergonomics"], e["frozen"], e["latestUpstreamV5"]
        cl = "C" if e["closed"] else "."
        print(
            f"  [{cl}] {','.join(e['tracks']):28s} ({e['hash'][:8]}) | D{m['D']} G{m['g']} r={m['rules']} M={m['lower']:2d}/{m['guard']:2d} B={e['occupiedBuckets']:3d}/529 | "
            f"1x={f['score1x']:.6f}({f['deltaVsLiandao']:+.4f}) 5x={f['scenarios']['5']:.5f} v5Δ={v['deltaVsLiandao']:+.4f} | "
            f"LP4={100*eg['lpPeak4']:4.2f}% RP4={100*eg['rpPeak4']:5.2f}% LI4={100*eg['liPeak4']:5.2f}% RI4={100*eg['riPeak4']:5.2f}% H5={100*eg['homeQ5']:5.2f}% SFBc={100*eg['sfbChar']:4.2f}% | {e['onset']}",
            flush=True,
        )

    payload = {
        "version": "toned-2323-g9-saturated-lowm-ckt61-v7-v1",
        "contract": {
            "capacity": [23, 23],
            "soundKeys": "BCDEFGHJKLMNPQRSTWXYZ;/",
            "auxiliaryKeySet": "AVUIO",
            "shapeKeysByMeaning": "AVUIO",
            "toneKeysByTone": "IVUAO",
            "toneDigitsByShapeMeaning": "42310",
            "toneRegions": {"tone4_upper": "QWERTYP", "tone23_home": "SDFGHJKL;", "tone15_lower": "ZXCBNM/"},
            "usedRows": [7, 9, 7],
            "wordAuxiliaryPolicy": {"word2": "21", "word3": "231", "word4": "14"},
            "ckt61Version": "ckt61-progressive-annealing-v7-pair-merge",
            "profile": "21x21-toned",
        },
        "baselineLiandao": baseline,
        "totalEvaluated": ledger.new_evals,
        "elapsedSeconds": round(time.monotonic() - t0, 1),
        "policyAudit144x4096": pol_audit,
        "finalists": entries,
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"\nSaved -> {OUT_JSON}", flush=True)


if __name__ == "__main__":
    main()
