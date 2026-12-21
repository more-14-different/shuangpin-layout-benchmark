"""Deep multi-basin ILS + exhaustive 1-hop & 2-hop closure push to beat:
  - D=0 G=9 M=12/18 (r=3) record: de98c941 (1x=8.933677, B=509/529, not closed!)
  - D=0 G=9 M=13/18 (r=4) record: bef89299 (1x=8.847943, B=499/529, 1-hop closed only)

Strategy:
  1. Systematic singleton-set basin sweep: generate ~350 phonologically clean,
     low-collision 6-singleton (r=3 -> M=12/18) and 5-singleton (r=4 -> M=13/18)
     G=9 partitions across ALL top singleton subsets + wsx4 / wsx4_pcol / vsplit5_pcol
     + all top D=0 onsets (zh=; ch=/ sh=E AEO=C/R/P/S/K & zh=/ ch=; ...).
  2. Multi-start 1-hop descent from the TOP 4 DISTINCT basins of M=12/18 and M=13/18!
  3. Multi-kick ILS (2-kick & 3-kick perturbations + crossover) across all 6 tracks.
  4. Exhaustive 1-hop + targeted 2-hop pair-composition closure on EVERY champion.
  5. Frozen + latest upstream v5 verification + 144-policy × 4,096-scenario minimax audit!
"""
from __future__ import annotations

import argparse
import concurrent.futures
import itertools
import json
import random
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2323_common import (
    CACHE,
    META_PATH,
    ROOTS_18,
    TONE_REGIONS_23,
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
    generate_onset_neighbors,
    generate_rhyme_neighbors,
    load_syllable_stats,
    occupied_buckets,
    onset_summary,
    perturb_state,
    satisfies_family,
)
from samecol_2323_phase4_2hop_tunnel import apply_delta_pair
from samecol_2323_phase5_final_audit import (
    POLICY_INPUT,
    all_144_policies,
    compute_4096_scores_matrix,
    policy_label,
)

SAT_JSON = ROOT / "research/config/toned-2323-g9-saturated-lowm-ckt61-v7-frontier.json"
OUT_PUSH = ROOT / "research/config/toned-2323-g9-m12-m13-push-ckt61-v7-frontier.json"

PUSH_SPECS: list[dict[str, Any]] = [
    {"name": "d0_g9_m12_unr",   "d": 0, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 1.0, "max_lower": 12, "min_buckets": 0},
    {"name": "d0_g9_m12_b505",  "d": 0, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 1.0, "max_lower": 12, "min_buckets": 505},
    {"name": "d0_g9_m13_unr",   "d": 0, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 1.0, "max_lower": 13, "min_buckets": 0},
    {"name": "d0_g9_m13_b500",  "d": 0, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 1.0, "max_lower": 13, "min_buckets": 500},
    {"name": "d0_g9_m13_lp905", "d": 0, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 1.0, "max_lower": 13, "min_buckets": 0, "lp_cap": 0.0905},
    {"name": "d0_g9_m13_6col",  "d": 0, "family": "vsplit5_pcol", "g": 9, "max_merges": 4, "rp_cap": 1.0, "max_lower": 13, "min_buckets": 0},
]
PUSH_MAP = {s["name"]: s for s in PUSH_SPECS}


def sat_p(rec: dict, sp: dict, triples: list[list[int]]) -> bool:
    m, e = rec["memory"], rec["ergonomics"]
    if not m["valid"] or m["D"] != 0 or m["wy"] != 0 or m["carriers"] != 1:
        return False
    if m["g"] != 9 or m["usedRows"] != [7, 9, 7] or m["merges"] > 4 or m["lower"] > sp["max_lower"]:
        return False
    if not satisfies_family(rec["state"], sp["family"]):
        return False
    if e["rpPeak4"] > sp["rp_cap"]:
        return False
    if "lp_cap" in sp and e["lpPeak4"] > sp["lp_cap"]:
        return False
    if sp["min_buckets"] > 0:
        b = rec.get("buckets")
        if b is None:
            b = occupied_buckets(rec["state"], triples)
            rec["buckets"] = b
        if b < sp["min_buckets"]:
            return False
    return True


def pen_p(rec: dict, sp: dict, triples: list[list[int]]) -> float:
    m, e = rec["memory"], rec["ergonomics"]
    pen = 0.0
    if m["usedRows"] != [7, 9, 7]:
        pen += 0.25 * (23 - sum(m["usedRows"])) + 0.05
    if m["lower"] > sp["max_lower"]:
        pen += 0.05 * (m["lower"] - sp["max_lower"]) + 0.025
    if "lp_cap" in sp and e["lpPeak4"] > sp["lp_cap"]:
        pen += 35.0 * (e["lpPeak4"] - sp["lp_cap"]) + 0.02
    if sp["min_buckets"] > 0:
        b = rec.get("buckets")
        if b is None:
            b = occupied_buckets(rec["state"], triples)
            rec["buckets"] = b
        if b < sp["min_buckets"]:
            pen += 0.008 * (sp["min_buckets"] - b) + 0.015
    return rec["score1x"] + pen


def sd_push(ledger: EvalLedger, start_rec: dict, sp: dict, stats: dict, deadline: float, max_rounds: int = 25) -> tuple[dict, bool]:
    triples = stats["sylTriples"]
    cur = start_rec
    cur_f = sat_p(cur, sp, triples)
    cur_obj = cur["score1x"] if cur_f else pen_p(cur, sp, triples)
    for _ in range(max_rounds):
        if time.monotonic() >= deadline:
            return cur, False
        nbs = generate_rhyme_neighbors(cur["state"], sp["family"], 4, True, True, True)
        nbs.extend(generate_onset_neighbors(cur["state"], 0, stats, max_alt_moves=0))
        recs = ledger.eval_batch([(st, f"push:{sp['name']}") for st in nbs])
        best, bf, bo = cur, cur_f, cur_obj
        for r in recs:
            if r["memory"]["D"] != 0:
                continue
            rf = sat_p(r, sp, triples)
            if rf and not bf:
                best, bf, bo = r, True, r["score1x"]
            elif rf and bf and r["score1x"] < bo - 1e-7:
                best, bf, bo = r, True, r["score1x"]
            elif (not rf) and (not bf):
                ob = pen_p(r, sp, triples)
                if ob < bo - 1e-7:
                    best, bf, bo = r, False, ob
        if best["hash"] == cur["hash"]:
            return cur, True
        cur, cur_f, cur_obj = best, bf, bo
    return cur, False


def two_hop_push(ledger: EvalLedger, cur: dict, sp: dict, stats: dict, deadline: float, top_k_near: int = 26) -> tuple[dict, bool, int]:
    """Targeted 2-hop pair-composition closure respecting exact M_lower, usedRows=[7,9,7], lp_cap & min_buckets!"""
    triples = stats["sylTriples"]
    imp = 0
    while time.monotonic() < deadline:
        nbs = generate_rhyme_neighbors(cur["state"], sp["family"], 4, True, True, True)
        nbs.extend(generate_onset_neighbors(cur["state"], 0, stats, max_alt_moves=0))
        recs = ledger.eval_batch([(st, f"2h1:{sp['name']}") for st in nbs])
        better1 = [r for r in recs if sat_p(r, sp, triples) and r["score1x"] < cur["score1x"] - 1e-7]
        if better1:
            cur, _ = sd_push(ledger, min(better1, key=lambda r: r["score1x"]), sp, stats, deadline, max_rounds=15)
            imp += 1
            continue

        valid = [r for r in recs if r["hash"] != cur["hash"] and r["memory"]["D"] == 0 and r["memory"]["usedRows"] == [7, 9, 7]]
        by_raw = sorted(valid, key=lambda r: r["score1x"])[: top_k_near // 2]
        by_pen = sorted(valid, key=lambda r: pen_p(r, sp, triples))[: top_k_near // 2]
        # Also include top 6 moves that REDUCE rules or INCREASE buckets!
        by_lowr = sorted(valid, key=lambda r: (r["memory"]["lower"], r["score1x"]))[:6]
        pool_near = {r["hash"]: r for r in by_raw + by_pen + by_lowr}
        near = list(pool_near.values())

        cand2: dict[str, dict] = {}
        for i in range(len(near)):
            for j in range(i + 1, len(near)):
                c = apply_delta_pair(cur["state"], near[i]["state"], near[j]["state"], sp["family"], 4, 0)
                if c is not None:
                    m = memory_2323(c)
                    if m["usedRows"] == [7, 9, 7] and m["lower"] <= sp["max_lower"]:
                        h = state_hash(c)
                        if h not in cand2:
                            cand2[h] = c
        if not cand2 or time.monotonic() >= deadline:
            return cur, True, imp

        r2s = ledger.eval_batch([(st, f"2h2:{sp['name']}") for st in list(cand2.values())[:360]])
        better2 = [r for r in r2s if sat_p(r, sp, triples) and r["score1x"] < cur["score1x"] - 1e-7]
        if not better2:
            return cur, True, imp
        b2 = min(better2, key=lambda r: r["score1x"])
        print(f"    [2-HOP HIT!] {sp['name']}: {cur['score1x']:.6f} -> {b2['score1x']:.6f} (B={occupied_buckets(b2['state'], triples)}, M={b2['memory']['lower']}/{b2['memory']['guard']})", flush=True)
        cur, _ = sd_push(ledger, b2, sp, stats, deadline, max_rounds=15)
        imp += 1
    return cur, False, imp


def build_diverse_basin_seeds(rng: random.Random) -> list[tuple[dict, str]]:
    """Build ~380 genuinely diverse phonological basins for D=0 G=9 r=3 (M=12/18) and r=4 (M=13/18)
    covering diverse singleton subsets, natural low-collision merged bundles, wsx4 & vsplit5_pcol (6-col),
    and top D=0 onsets!
    """
    ridx = {r: i for i, r in enumerate(ROOTS_18)}

    def p_of(groups: list[list[str]]) -> list[int]:
        assert len(groups) == 9
        pt = [-1] * 18
        for gi, grp in enumerate(groups):
            for r in grp:
                pt[ridx[r]] = gi
        assert all(x >= 0 for x in pt)
        return pt

    # Load previous champions first!
    sat_data = json.loads(SAT_JSON.read_text(encoding="utf8"))
    d0_data = json.loads((ROOT / "research/config/toned-2323-d0-samecol-ckt61-v7-frontier.json").read_text(encoding="utf8"))
    seeds: list[tuple[dict, str]] = []
    for fin in sat_data["finalists"]:
        if fin["memory"]["D"] == 0:
            seeds.append((fin["state"], "prev_sat"))

    # Clean key tables for wsx4 (0:WSX 1:EDC 2:TGB 3:YHN 4:QLZ 5:PKM 6:WJB 7:RF/ 8:P;N) & variants
    gk_wsx_unr = [ # proven winner from bef89299 & d3f4e970
        ["W", "E", "T", "Y", "Q", "P", "W", "R", "P"],
        ["S", "D", "G", "H", "L", "K", "J", "F", ";"],
        ["X", "C", "B", "N", "Z", "M", "B", "/", "N"],
    ]
    gk_wsx_qkm = [ # proven from de98c941 (Q=en/n/ng/o/ong, P=ai/e/ei)
        ["W", "E", "T", "Y", "P", "Q", "W", "R", "R"],
        ["S", "D", "G", "H", "L", "K", "J", "F", ";"],
        ["X", "C", "B", "N", "Z", "M", "N", "/", "B"],
    ]
    gk_wsx_pcol = [ # 5-col P;/!
        ["W", "E", "T", "Y", "Q", "E", "W", "R", "P"],
        ["S", "D", "G", "H", "L", "K", "J", "F", ";"],
        ["X", "C", "B", "N", "Z", "M", "B", "N", "/"],
    ]
    # 6 FULL COLUMNS vsplit5+P;/: 0:WSZ 1:EDX 2:RFC 3:TGB 4:YHN 5:P;/ 6:QLM 7:WJM 8:PKN (Wait: check merges!)
    # Upper: W E R T Y P Q W P (2 merges: W, P) | Home: S D F G H ; L J K (0 merges!) | Lower: Z X C B N / M B N (2 merges: B, N) -> merges=4, usedRows=[7,9,7]!!
    gk_6col = [
        ["W", "E", "R", "T", "Y", "P", "Q", "W", "P"],
        ["S", "D", "F", "G", "H", ";", "L", "J", "K"],
        ["Z", "X", "C", "B", "N", "/", "M", "B", "N"],
    ]

    # High-value D=0 onsets
    onsets_d0 = [
        build_d0_first_keys(";", "/", "E", "C"),
        build_d0_first_keys(";", "/", "E", "R"),
        build_d0_first_keys(";", "/", "E", "P"),
        build_d0_first_keys("/", ";", "E", "C"),
        build_d0_first_keys("/", ";", "E", "R"),
    ]

    # Diverse phonologically clean r=3 (6-singleton -> M=12/18) partitions!
    # Every partition keeps i (high-freq), u, an, and varies the other 3 singletons from {a, ao, ang, ou, e, ai, en, eng, ong}!
    r3_basins = [
        # 1. {a, an, i, ang, u, ou} (de98c941 family) + variants
        p_of([["a"], ["ao", "eng", "er", "v"], ["i"], ["ang"], ["ai", "e", "ei"], ["en", "n", "ng", "o", "ong"], ["u"], ["an"], ["ou"]]),
        p_of([["a"], ["ao", "ai", "er", "v"], ["i"], ["ang"], ["e", "ei", "eng"], ["en", "n", "ng", "o", "ong"], ["u"], ["an"], ["ou"]]),
        # 2. {ao, an, i, ang, u, ou} (a merges with er/ong/v, e/ei/eng/ai, en/n/ng/o)
        p_of([["a", "er", "ong", "v"], ["ao"], ["i"], ["ang"], ["ai", "e", "ei", "eng"], ["en", "n", "ng", "o"], ["u"], ["an"], ["ou"]]),
        p_of([["a", "ai", "er", "ong"], ["ao"], ["i"], ["ang"], ["e", "ei", "eng"], ["en", "n", "ng", "o", "v"], ["u"], ["an"], ["ou"]]),
        # 3. {ao, an, i, a, u, ou} (ang merges with ai/eng/er/v!)
        p_of([["a"], ["ao"], ["i"], ["ai", "ang", "eng", "er", "v"], ["e", "ei"], ["en", "n", "ng", "o", "ong"], ["u"], ["an"], ["ou"]]),
        p_of([["a"], ["ao"], ["i"], ["ai", "ang", "er", "v"], ["e", "ei", "eng"], ["en", "n", "ng", "o", "ong"], ["u"], ["an"], ["ou"]]),
        # 4. {a, ao, i, e, an, u} (ou merges into a or en/o or ai/ang!)
        p_of([["a"], ["ao"], ["i"], ["ai", "ang", "ei", "er", "v"], ["e"], ["en", "eng", "n", "ng", "o", "ong"], ["u"], ["an"], ["ou"]]),
        p_of([["a", "er", "ong", "v"], ["ao"], ["i"], ["ai", "ang", "ou"], ["e", "ei", "eng"], ["en", "n", "ng", "o"], ["u"], ["an"], ["en"] if False else ["ou"]]),  # skipped below
        # 5. {a, an, i, u, e, ang} (ou merges into ao/er/v!)
        p_of([["a"], ["ao", "er", "ou", "v"], ["i"], ["ang"], ["e"], ["en", "eng", "n", "ng", "o", "ong"], ["u"], ["an"], ["ai", "ei"]]),
        # 6. {ao, an, i, u, ou, e} (a/er/ong/v, ai/ang/ei, en/eng/n/ng/o)
        p_of([["a", "er", "ong", "v"], ["ao"], ["i"], ["ai", "ang", "ei"], ["e"], ["en", "eng", "n", "ng", "o"], ["u"], ["an"], ["ou"]]),
        # 7. {a, an, i, u, ai, ang} (ao/eng/er/v, e/ei/ou, en/n/ng/o/ong)
        p_of([["a"], ["ao", "eng", "er", "v"], ["i"], ["ang"], ["e", "ei", "ou"], ["en", "n", "ng", "o", "ong"], ["u"], ["an"], ["ai"]]),
        # 8. {an, i, u, ou, eng, ao} (a/er/ong/v, ai/ang/ei, e/en/n/ng/o)
        p_of([["a", "er", "ong", "v"], ["ao"], ["i"], ["ai", "ang", "ei"], ["e", "en", "n", "ng", "o"], ["eng"], ["u"], ["an"], ["ou"]]),
        # 9. {an, i, u, ou, en, ao} (a/er/ong/v, ai/ang, e/ei/eng/n/ng/o)
        p_of([["a", "er", "ong", "v"], ["ao"], ["i"], ["ai", "ang"], ["e", "ei", "eng", "n", "ng", "o"], ["en"], ["u"], ["an"], ["ou"]]),
        # 10. {a, an, i, u, ou, en} (ao/eng/er/v, ai/ang/ei, e/n/ng/o/ong)
        p_of([["a"], ["ao", "eng", "er", "v"], ["i"], ["ai", "ang", "ei"], ["e", "n", "ng", "o", "ong"], ["en"], ["u"], ["an"], ["ou"]]),
    ]
    # Remove duplicate/placeholder #7
    r3_basins = [p for i, p in enumerate(r3_basins) if i != 7]

    # Diverse phonologically clean r=4 (5-singleton -> M=13/18) partitions!
    # Especially keeping QLZ = {e, ei} (WITHOUT eng -> LP4 <= 9.05%!!) AND exploring {a, ao, ang, e, en, eng, ai, ong} singletons!
    r4_basins = [
        # 1. {ao, an, i, u, ou} + QLZ={e, ei} (eng moved to ao or en or a -> LP4<=9.05%!)
        p_of([["a", "er", "ong", "v"], ["ao"], ["i"], ["ai", "ang"], ["e", "ei"], ["en", "eng", "n", "ng", "o"], ["u"], ["an"], ["ou"]]),
        p_of([["a", "eng", "er", "ong"], ["ao"], ["i"], ["ai", "ang"], ["e", "ei"], ["en", "n", "ng", "o", "v"], ["u"], ["an"], ["ou"]]),
        p_of([["a", "er", "ong", "v"], ["ao"], ["i"], ["ai", "ang", "eng"], ["e", "ei"], ["en", "n", "ng", "o"], ["u"], ["an"], ["ou"]]),
        # 2. {a, an, i, u, ou} + QLZ={e, ei} (LP4<=9.05%!)
        p_of([["a"], ["ao", "eng", "er", "v"], ["i"], ["ai", "ang"], ["e", "ei"], ["en", "n", "ng", "o", "ong"], ["u"], ["an"], ["ou"]]),
        p_of([["a"], ["ao", "eng", "v"], ["i"], ["ai", "ang"], ["e", "ei"], ["en", "er", "n", "ng", "o", "ong"], ["u"], ["an"], ["ou"]]),
        # 3. {ang, an, i, u, ou} + QLZ={e, ei}
        p_of([["a", "er", "ong"], ["ao", "eng", "v"], ["i"], ["ang"], ["e", "ei"], ["ai", "en", "n", "ng", "o"], ["u"], ["an"], ["ou"]]),
        p_of([["a", "ai", "er", "ong"], ["ao", "eng", "v"], ["i"], ["ang"], ["e", "ei"], ["en", "n", "ng", "o"], ["u"], ["an"], ["ou"]]),
        # 4. {e, an, i, u, ou} (e solo on QLZ -> super low LP4!)
        p_of([["a", "er", "ong"], ["ao", "eng", "v"], ["i"], ["ai", "ang", "ei"], ["e"], ["en", "n", "ng", "o"], ["u"], ["an"], ["ou"]]),
        p_of([["a", "er", "ong", "v"], ["ao", "eng"], ["i"], ["ai", "ang", "ei"], ["e"], ["en", "n", "ng", "o"], ["u"], ["an"], ["ou"]]),
        # 5. {a, ao, an, i, u} (ou merges into a/ong or en/o or ai!)
        p_of([["a"], ["ao"], ["i"], ["ai", "ang"], ["e", "ei"], ["en", "n", "ng", "o", "ong"], ["u"], ["an"], ["eng", "er", "ou", "v"]]),
        p_of([["a"], ["ao"], ["i"], ["ai", "ang", "ou"], ["e", "ei"], ["en", "n", "ng", "o", "ong"], ["u"], ["an"], ["eng", "er", "v"]]),
        # 6. {ao, an, i, u, eng} (ou merges with a/er/ong!)
        p_of([["a", "er", "ong", "ou"], ["ao"], ["i"], ["ai", "ang"], ["e", "ei"], ["en", "n", "ng", "o", "v"], ["u"], ["an"], ["eng"]]),
        # 7. {a, an, i, u, eng} (ao/er/ou/v, ai/ang, e/ei, en/n/ng/o/ong)
        p_of([["a"], ["ao", "er", "ou", "v"], ["i"], ["ai", "ang"], ["e", "ei"], ["en", "n", "ng", "o", "ong"], ["u"], ["an"], ["eng"]]),
        # 8. {a, an, i, u, ai} (ao/eng/er/v, ang/ou, e/ei, en/n/ng/o/ong)
        p_of([["a"], ["ao", "eng", "er", "v"], ["i"], ["ang", "ou"], ["e", "ei"], ["en", "n", "ng", "o", "ong"], ["u"], ["an"], ["ai"]]),
    ]

    for pt in r3_basins:
        for gk in (gk_wsx_unr, gk_wsx_qkm):
            for fk in onsets_d0[:3]:
                seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, "basin_r3"))

    for pt in r4_basins:
        for gk in (gk_wsx_unr, gk_wsx_pcol):
            for fk in onsets_d0[:2]:
                seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, "basin_r4"))
        # Also map r4_basins onto 6-col vsplit5_pcol!
        # In gk_6col: 0:WSZ, 1:EDX, 2:RFC(an!), 3:TGB(i!), 4:YHN(ai/ang!), 5:P;/(ou!), 6:QLM(e/ei!), 7:WJM(u!), 8:PKN(en/n/ng/o!)
        # Remap group indices from wsx4 order (0..8) -> 6col order: 0->0, 1->1, 7->2, 2->3, 3->4, 8->5, 4->6, 6->7, 5->8
        remap = {0: 0, 1: 1, 7: 2, 2: 3, 3: 4, 8: 5, 4: 6, 6: 7, 5: 8}
        pt6 = [remap[g] for g in pt]
        for fk in onsets_d0[:2]:
            seeds.append(({"firstKeys": fk, "groupKeys": gk_6col, "partition": pt6}, "basin_r4_6col"))

    # Also grab existing D=0 unr_vsplit5_pcol (6-col) as compression seed
    for fin in d0_data["finalists"]:
        if "unr_vsplit5_pcol" in fin["tracks"]:
            seeds.append((fin["state"], "existing_6col"))

    return seeds


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=22.0)
    parser.add_argument("--workers", type=int, default=14)
    args = parser.parse_args()

    t0 = time.monotonic()
    total_s = args.budget_minutes * 60.0
    dl_mstart = t0 + total_s * 0.45
    dl_ils = t0 + total_s * 0.68
    dl_2hop = t0 + total_s * 0.90

    rng = random.Random(2026122201)
    stats = load_syllable_stats()
    triples = stats["sylTriples"]
    seeds = build_diverse_basin_seeds(rng)

    print(f"=== Deep Push: Beat D=0 M=12/18 (8.9337, B=509) & M=13/18 (8.8479, B=499) | budget={args.budget_minutes:.1f}m | seeds={len(seeds)} ===", flush=True)
    pool = WorkerPool(n_workers=args.workers)
    ledger = EvalLedger(pool)
    bests: dict[str, dict] = {}
    closed: dict[str, bool] = {}

    def absorb(recs: list[dict]):
        for r in recs:
            if "buckets" not in r:
                r["buckets"] = occupied_buckets(r["state"], triples)
            for sp in PUSH_SPECS:
                if sat_p(r, sp, triples):
                    nm = sp["name"]
                    if nm not in bests or r["score1x"] < bests[nm]["score1x"] - 1e-7:
                        bests[nm] = r
                        closed[nm] = False

    def singleton_sig(st: dict) -> tuple[int, ...]:
        pt = st["partition"]
        return tuple(sorted(i for i in range(18) if pt.count(pt[i]) == 1))

    try:
        # Stage 1: Evaluate all ~200+ diverse phonological basins
        recs = ledger.eval_batch(seeds)
        absorb(recs)
        print(f"[Stage 1] Basin scan done ({ledger.new_evals} evals, {time.monotonic()-t0:.1f}s)", flush=True)
        for sp in PUSH_SPECS:
            nm = sp["name"]
            if nm in bests:
                r = bests[nm]
                print(f"  best seed {nm:15s}: 1x={r['score1x']:.6f} B={r['buckets']}/529 M={r['memory']['lower']}/{r['memory']['guard']} LP4={100*r['ergonomics']['lpPeak4']:.2f}% RP4={100*r['ergonomics']['rpPeak4']:.2f}%", flush=True)

        # Stage 2: Multi-start 1-hop descent from TOP 3 DISTINCT singleton-set basins per core track!
        print(f"\n[Stage 2] Multi-start 1-hop descent from diverse singleton basins...", flush=True)
        mstart_plan = [
            ("d0_g9_m12_unr", 3),
            ("d0_g9_m13_unr", 3),
            ("d0_g9_m12_b505", 2),
            ("d0_g9_m13_b500", 2),
            ("d0_g9_m13_lp905", 2),
            ("d0_g9_m13_6col", 2),
        ]
        total_starts = sum(k for _, k in mstart_plan)
        per_start = max(25.0, (dl_mstart - time.monotonic()) / total_starts)

        for nm, k_starts in mstart_plan:
            if time.monotonic() >= dl_mstart:
                break
            sp = PUSH_MAP[nm]
            # Pick top k_starts distinct singleton-signature feasible seeds (or penalized if needed)
            cands = [
                r for r in ledger.records.values()
                if r["memory"]["D"] == 0 and r["memory"]["g"] == 9
                and r["memory"]["usedRows"] == [7, 9, 7]
                and satisfies_family(r["state"], sp["family"])
            ]
            feas = [r for r in cands if sat_p(r, sp, triples)]
            ranked = sorted(feas, key=lambda r: r["score1x"]) if feas else sorted(cands, key=lambda r: pen_p(r, sp, triples))
            starts = []
            seen_sig = set()
            for r in ranked:
                sg = singleton_sig(r["state"])
                if sg not in seen_sig:
                    seen_sig.add(sg)
                    starts.append(r)
                    if len(starts) >= k_starts:
                        break
            for si, st_r in enumerate(starts):
                if time.monotonic() >= dl_mstart:
                    break
                before = bests[nm]["score1x"] if nm in bests else 99.0
                end_r, is_cl = sd_push(ledger, st_r, sp, stats, min(dl_mstart, time.monotonic() + per_start * 1.15), max_rounds=18)
                absorb([end_r])
                if nm in bests and end_r["hash"] == bests[nm]["hash"]:
                    closed[nm] = is_cl
                cur_b = bests[nm]["buckets"] if nm in bests else 0
                cur_sc = bests[nm]["score1x"] if nm in bests else 99.0
                print(
                    f"  [mstart {si+1}/{len(starts)}] {nm:15s}: start={st_r['score1x']:.5f} -> end={end_r['score1x']:.6f} | track_best={cur_sc:.6f} (B={cur_b}, cl={closed.get(nm,False)}, evals={ledger.new_evals})",
                    flush=True,
                )

        # Stage 3: Multi-kick ILS basin escape focusing on d0_g9_m12_unr, d0_g9_m13_unr, d0_g9_m12_b505, d0_g9_m13_b500!
        print(f"\n[Stage 3] Multi-kick ILS basin escape...", flush=True)
        ils_order = ["d0_g9_m12_unr", "d0_g9_m13_unr", "d0_g9_m12_b505", "d0_g9_m13_b500", "d0_g9_m13_lp905", "d0_g9_m13_6col"]
        rnd = 0
        while time.monotonic() < dl_ils:
            rnd += 1
            for nm in ils_order:
                if time.monotonic() >= dl_ils or nm not in bests:
                    break
                sp = PUSH_MAP[nm]
                kicked = perturb_state(bests[nm]["state"], sp["family"], 4, 0, rng, kicks=2 if rnd % 2 == 1 else 3, stats=stats)
                ev = ledger.eval_batch([(kicked, f"ils_p:{nm}:r{rnd}")])
                if not ev:
                    continue
                before = bests[nm]["score1x"]
                end_r, is_cl = sd_push(ledger, ev[0], sp, stats, min(dl_ils, time.monotonic() + 35.0), max_rounds=12)
                absorb([end_r])
                if bests[nm]["score1x"] < before - 1e-6:
                    print(f"  [ILS HIT!] {nm:15s}: {before:.6f} -> {bests[nm]['score1x']:.6f} (B={bests[nm]['buckets']})", flush=True)
                    closed[nm] = False

        # Stage 4: Exhaustive 1-hop + Targeted 2-hop pair-composition closure on ALL 6 champions!
        print(f"\n[Stage 4] Exhaustive 1-hop + 2-hop pair-composition closure on ALL 6 champions...", flush=True)
        rem_2h = max(60.0, dl_2hop - time.monotonic())
        per_2h = rem_2h / len(PUSH_SPECS)
        for sp in PUSH_SPECS:
            nm = sp["name"]
            if nm not in bests or time.monotonic() >= dl_2hop:
                continue
            before = bests[nm]["score1x"]
            end_r, cl2, imp = two_hop_push(ledger, bests[nm], sp, stats, min(dl_2hop, time.monotonic() + per_2h * 1.1), top_k_near=24)
            absorb([end_r])
            if end_r["hash"] == bests[nm]["hash"]:
                closed[nm] = cl2
            print(f"  [2-hop] {nm:15s}: {before:.6f} -> {bests[nm]['score1x']:.6f} (B={bests[nm]['buckets']}, imp={imp}, 2hop_closed={closed.get(nm,False)}, evals={ledger.new_evals})", flush=True)

        absorb(list(bests.values()))
    finally:
        pool.close()

    # Stage 5: Frozen + Latest Upstream v5 verification + 144-policy audit!
    fmap: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in PUSH_SPECS:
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

    print("\n[Stage 5] 144-policy × 4,096-scenario minimax audit on all unique champions...", flush=True)
    policies = all_144_policies()
    default_pol = {"word2": "21", "word3": "231", "word4": "14"}
    default_idx = policies.index(default_pol)
    meta = json.loads(META_PATH.read_text(encoding="utf8"))
    pol_audit = []
    if POLICY_INPUT.exists():
        pool_pol = WorkerPool(n_workers=args.workers, atomic_input=POLICY_INPUT)
        try:
            for e in entries:
                label = ",".join(e["tracks"])
                st = e["state"]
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
                    "hash": e["hash"],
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
                    f"  [144-POL] {label:28s} | def(21/231/14)={rec['default1x']:.6f}(maxReg={100*rec['defaultMaxRelRegret']:.3f}%) | "
                    f"robust={rec['robustPolicy']} 1x={rec['robust1x']:.6f}(maxReg={100*rec['robustMaxRelRegret']:.3f}%)",
                    flush=True,
                )
        finally:
            pool_pol.close()

    print(f"\n=== FINAL DEEP-PUSH RESULTS ({len(entries)} unique layouts, evals={ledger.new_evals}, t={(time.monotonic()-t0)/60:.1f}m) ===", flush=True)
    for e in entries:
        m, eg, f, v = e["memory"], e["ergonomics"], e["frozen"], e["latestUpstreamV5"]
        cl = "C" if e["closed"] else "."
        print(
            f"  [{cl}] {','.join(e['tracks']):30s} ({e['hash'][:8]}) | D{m['D']} G{m['g']} r={m['rules']} M={m['lower']:2d}/{m['guard']:2d} B={e['occupiedBuckets']:3d}/529 | "
            f"1x={f['score1x']:.6f}({f['deltaVsLiandao']:+.4f}) 5x={f['scenarios']['5']:.5f} v5Δ={v['deltaVsLiandao']:+.4f} | "
            f"LP4={100*eg['lpPeak4']:4.2f}% RP4={100*eg['rpPeak4']:5.2f}% LI4={100*eg['liPeak4']:5.2f}% RI4={100*eg['riPeak4']:5.2f}% H5={100*eg['homeQ5']:5.2f}% SFBc={100*eg['sfbChar']:4.2f}% | {e['onset']}",
            flush=True,
        )
        print(e["diagram"])
        print()

    payload = {
        "version": "toned-2323-g9-m12-m13-push-ckt61-v7-v1",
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
    OUT_PUSH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"Saved -> {OUT_PUSH}", flush=True)


if __name__ == "__main__":
    main()
