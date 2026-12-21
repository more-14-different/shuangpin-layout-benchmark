"""Targeted deep hunt for M=10/16, M=10/17, M=11/17, M=12/18 (and B~490..505 high-bucket!)
23x23 same-column CKT 6.1 v7 layouts with multi-start ILS + 1-hop + 2-hop closure,
frozen + latest upstream v5 verification, and 144-policy × 4,096-scenario audit.

Outputs:
  research/config/toned-2323-m10-m11-highbucket-ckt61-v7-frontier.json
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
    build_first_keys,
    generate_onset_neighbors,
    generate_rhyme_neighbors,
    load_syllable_stats,
    occupied_buckets,
    onset_summary,
    perturb_state,
    satisfies_family,
)
from samecol_2323_phase5_final_audit import (
    POLICY_INPUT,
    all_144_policies,
    compute_4096_scores_matrix,
    policy_label,
)

OUT_JSON = ROOT / "research/config/toned-2323-m10-m11-highbucket-ckt61-v7-frontier.json"

SPECS: list[dict[str, Any]] = [
    # M=10/16 (D=0, G=7, zero merges)
    {"name": "d0_g7_m10_fast", "d": 0, "family": "wsx4", "g": 7, "max_merges": 0, "rp_cap": 1.0,   "max_lower": 10, "min_buckets": 0},
    {"name": "d0_g7_m10_b468", "d": 0, "family": "wsx4", "g": 7, "max_merges": 0, "rp_cap": 1.0,   "max_lower": 10, "min_buckets": 468},
    # M=10/17 (D=0, G=8, rules=3 -> 5 singletons + 3 groups, 22 final keys -> ~485-496 buckets!)
    {"name": "d0_g8_m10_fast", "d": 0, "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 1.0,   "max_lower": 10, "min_buckets": 0},
    # M=11/17 (D=0, G=8, rules=4 -> 4 singletons + 4 groups -> ~488-498 buckets!)
    {"name": "d0_g8_m11_fast", "d": 0, "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 1.0,   "max_lower": 11, "min_buckets": 0},
    {"name": "d0_g8_m11_b490", "d": 0, "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 1.0,   "max_lower": 11, "min_buckets": 490},
    {"name": "d0_g8_m11_rp75", "d": 0, "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 0.075, "max_lower": 11, "min_buckets": 0},
    # M=11/17 (D=1, G=7, zero merges!)
    {"name": "d1_g7_m11_fast", "d": 1, "family": "wsx4", "g": 7, "max_merges": 0, "rp_cap": 1.0,   "max_lower": 11, "min_buckets": 0},
    {"name": "d1_g7_m11_rp75", "d": 1, "family": "wsx4", "g": 7, "max_merges": 0, "rp_cap": 0.075, "max_lower": 11, "min_buckets": 0},
    # M=12/17 (D=0, G=8, high bucket >= 492!)
    {"name": "d0_g8_m12_b492", "d": 0, "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 1.0,   "max_lower": 12, "min_buckets": 492},
    # M=12/18 (D=1, G=8, rules=4) & (D=0, G=9, rules=3 -> ~500+ buckets!)
    {"name": "d1_g8_m12_fast", "d": 1, "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 1.0,   "max_lower": 12, "min_buckets": 0},
    {"name": "d0_g9_m12_b500", "d": 0, "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 1.0,   "max_lower": 12, "min_buckets": 498},
    {"name": "d0_g9_m13_b500", "d": 0, "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 1.0,   "max_lower": 13, "min_buckets": 500},
]
SPEC_MAP = {s["name"]: s for s in SPECS}


def sat_spec(rec: dict, sp: dict, syl_triples: list[list[int]]) -> bool:
    m, e = rec["memory"], rec["ergonomics"]
    if not m["valid"] or m["D"] != sp["d"] or m["wy"] != 0 or m["carriers"] != 1:
        return False
    if m["g"] != sp["g"] or m["merges"] > sp["max_merges"] or m["lower"] > sp["max_lower"]:
        return False
    if not satisfies_family(rec["state"], sp["family"]):
        return False
    if e["rpPeak4"] > sp["rp_cap"]:
        return False
    if sp["min_buckets"] > 0:
        b = rec.get("buckets")
        if b is None:
            b = occupied_buckets(rec["state"], syl_triples)
            rec["buckets"] = b
        if b < sp["min_buckets"]:
            return False
    return True


def pen_spec(rec: dict, sp: dict, syl_triples: list[list[int]]) -> float:
    m, e = rec["memory"], rec["ergonomics"]
    pen = 0.0
    if m["lower"] > sp["max_lower"]:
        pen += 0.045 * (m["lower"] - sp["max_lower"]) + 0.025
    if e["rpPeak4"] > sp["rp_cap"]:
        pen += 35.0 * (e["rpPeak4"] - sp["rp_cap"]) + 0.02
    if sp["min_buckets"] > 0:
        b = rec.get("buckets")
        if b is None:
            b = occupied_buckets(rec["state"], syl_triples)
            rec["buckets"] = b
        if b < sp["min_buckets"]:
            pen += 0.008 * (sp["min_buckets"] - b) + 0.015
    return rec["score1x"] + pen


def sd_custom(
    ledger: EvalLedger,
    start_rec: dict,
    sp: dict,
    stats: dict,
    deadline: float,
    max_rounds: int = 20,
) -> tuple[dict, bool]:
    triples = stats["sylTriples"]
    cur = start_rec
    cur_f = sat_spec(cur, sp, triples)
    cur_obj = cur["score1x"] if cur_f else pen_spec(cur, sp, triples)
    d_val = sp["d"]
    for _ in range(max_rounds):
        if time.monotonic() >= deadline:
            return cur, False
        nbs = generate_rhyme_neighbors(cur["state"], sp["family"], sp["max_merges"], True, True, True)
        nbs.extend(generate_onset_neighbors(cur["state"], d_val, stats, max_alt_moves=45 if d_val >= 1 else 0))
        recs = ledger.eval_batch([(st, f"m1011:{sp['name']}") for st in nbs])
        best, bf, bo = cur, cur_f, cur_obj
        for r in recs:
            if r["memory"]["D"] != d_val:
                continue
            rf = sat_spec(r, sp, triples)
            if rf and not bf:
                best, bf, bo = r, True, r["score1x"]
            elif rf and bf and r["score1x"] < bo - 1e-7:
                best, bf, bo = r, True, r["score1x"]
            elif (not rf) and (not bf):
                ob = pen_spec(r, sp, triples)
                if ob < bo - 1e-7:
                    best, bf, bo = r, False, ob
        if best["hash"] == cur["hash"]:
            return cur, True
        cur, cur_f, cur_obj = best, bf, bo
    return cur, False


def build_high_bucket_partitions(g_val: int, target_rules: int, gk: list[list[str]], fk: list[str], triples: list[list[int]], rng: random.Random, n_pick: int = 6) -> list[list[int]]:
    """Synthesize diverse high-bucket partitions with EXACTLY `target_rules` multi-root groups
    (so `g_val - target_rules` singleton groups, giving exact low M_lower = common + target_rules!).
    Uses fast Python occupied-bucket hill climbing across random starts.
    """
    # High-combinatorial-degree roots make the BEST singletons (they combine with 18-20 initials!)
    # ROOTS_18: 0:a 1:ai 2:an 3:ang 4:ao 5:e 6:ei 7:en 8:eng 9:er 10:i 11:n 12:ng 13:o 14:ong 15:ou 16:u 17:v
    good_singletons = [0, 2, 3, 4, 5, 10, 15, 16, 1, 7, 8, 14]
    n_sing = g_val - target_rules
    candidates: list[tuple[int, list[int]]] = []
    seen = set()
    for _ in range(120):
        sings = rng.sample(good_singletons[: min(len(good_singletons), n_sing + 5)], n_sing)
        rest = [i for i in range(18) if i not in sings]
        rng.shuffle(rest)
        pt = [0] * 18
        # Assign singletons to distinct groups (try random group order!)
        grp_order = list(range(g_val))
        rng.shuffle(grp_order)
        for idx, r_i in enumerate(sings):
            pt[r_i] = grp_order[idx]
        multi_grps = grp_order[n_sing:]
        # Ensure each multi_grp gets >= 2 roots
        for idx, mg in enumerate(multi_grps):
            pt[rest[2 * idx]] = mg
            pt[rest[2 * idx + 1]] = mg
        for r_i in rest[2 * len(multi_grps) :]:
            pt[r_i] = rng.choice(multi_grps)

        # Quick local ascent on occupied_buckets while preserving exact rules <= target_rules!
        cur_b = occupied_buckets({"firstKeys": fk, "groupKeys": gk, "partition": pt}, triples)
        for _step in range(25):
            improved = False
            for r_i in rest:
                old_g = pt[r_i]
                if pt.count(old_g) <= 2:
                    continue
                for mg in multi_grps:
                    if mg == old_g:
                        continue
                    pt[r_i] = mg
                    nb = occupied_buckets({"firstKeys": fk, "groupKeys": gk, "partition": pt}, triples)
                    if nb > cur_b:
                        cur_b = nb
                        improved = True
                        break
                    pt[r_i] = old_g
            if not improved:
                break
        sig = tuple(pt)
        if sig not in seen:
            seen.add(sig)
            candidates.append((cur_b, pt))
    candidates.sort(key=lambda x: x[0], reverse=True)
    return [pt for _, pt in candidates[:n_pick]]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=16.0)
    parser.add_argument("--workers", type=int, default=14)
    args = parser.parse_args()

    t0 = time.monotonic()
    total_s = args.budget_minutes * 60.0
    dl_sd = t0 + total_s * 0.72
    dl_ils = t0 + total_s * 0.90

    rng = random.Random(2026122188)
    stats = load_syllable_stats()
    triples = stats["sylTriples"]

    # Gather key templates for G=7, G=8, G=9
    u_data = json.loads((ROOT / "research/config/toned-2323-ultralow-m-g7-g8-ckt61-v7-frontier.json").read_text(encoding="utf8"))
    d0_data = json.loads((ROOT / "research/config/toned-2323-d0-samecol-ckt61-v7-frontier.json").read_text(encoding="utf8"))

    gk_g7_list = [
        [ # omits J and ;
            ["W", "E", "T", "Y", "Q", "P", "R"],
            ["S", "D", "G", "H", "L", "K", "F"],
            ["X", "C", "B", "N", "Z", "M", "/"],
        ],
        [ # omits F and ; (uses J!)
            ["W", "E", "T", "Y", "Q", "P", "R"],
            ["S", "D", "G", "H", "L", "K", "J"],
            ["X", "C", "B", "N", "Z", "M", "/"],
        ],
        [ # 5-col P;/ zero-merge! omits J and K
            ["W", "E", "T", "Y", "P", "Q", "R"],
            ["S", "D", "G", "H", ";", "L", "F"],
            ["X", "C", "B", "N", "/", "Z", "M"],
        ],
    ]
    gk_g8_list = [
        [ # omits ; (used in c6f9206f & 42c0ad40)
            ["W", "E", "T", "Y", "Q", "P", "R", "W"],
            ["S", "D", "G", "H", "L", "K", "F", "J"],
            ["X", "C", "B", "N", "Z", "M", "/", "B"],
        ],
        [ # 5-col P;/ G=8 (omits K)
            ["W", "E", "T", "Y", "P", "Q", "R", "W"],
            ["S", "D", "G", "H", ";", "L", "F", "J"],
            ["X", "C", "B", "N", "/", "Z", "M", "B"],
        ],
    ]
    gk_g9_list = [
        [ # full 9 home keys!
            ["W", "E", "T", "Y", "Q", "P", "R", "W", "R"],
            ["S", "D", "G", "H", "L", "K", "F", "J", ";"],
            ["X", "C", "B", "N", "Z", "M", "N", "B", "/"],
        ],
        [ # 5-col P;/ G=9
            ["W", "E", "T", "Y", "P", "Q", "R", "W", "E"],
            ["S", "D", "G", "H", ";", "L", "F", "J", "K"],
            ["X", "C", "B", "N", "/", "Z", "N", "B", "M"],
        ],
    ]

    d0_on = [
        build_d0_first_keys(";", "/", "E", "C"),
        build_d0_first_keys(";", "/", "E", "P"),
        build_d0_first_keys(";", "/", "E", "R"),
        build_d0_first_keys("K", ";", "E", "/"),
        build_d0_first_keys("K", "/", "E", ";"),
    ]
    d1_on = [
        build_first_keys({"p": "S"}, ";", "P", "E", "/"),
        build_first_keys({"p": "S"}, "P", ";", "E", "/"),
        build_first_keys({"k": "/"}, "K", ";", "E", "C"),
        build_first_keys({"k": "S"}, "K", ";", "E", "/"),
        build_first_keys({"k": ";"}, "K", "S", "E", "/"),
        build_first_keys({"b": "/"}, ";", "B", "E", "C"),
    ]

    seeds: list[tuple[dict, str]] = []
    # 1. Existing ultra-low-M and D=0 finalists
    for e in u_data["finalists"] + d0_data["finalists"]:
        seeds.append((e["state"], "existing"))

    # 2. High-bucket exact-rules synthetic seeds!
    # G=7 rules=5 (M=10/16)
    for gk in gk_g7_list:
        pts = build_high_bucket_partitions(7, 5, gk, d0_on[0], triples, rng, n_pick=6)
        for pt in pts:
            for fk in d0_on[:3]:
                seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, "hb_d0_g7_r5"))
            for fk in d1_on[:4]:
                seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, "hb_d1_g7_r5"))

    # G=8 rules=3 (M=10/17!), rules=4 (M=11/17!), rules=5 (M=12/17!)
    for gk in gk_g8_list:
        for rr, n_p in ((3, 5), (4, 8), (5, 5)):
            pts = build_high_bucket_partitions(8, rr, gk, d0_on[0], triples, rng, n_pick=n_p)
            for pt in pts:
                for fk in d0_on[:4]:
                    seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, f"hb_d0_g8_r{rr}"))
                if rr == 4:
                    for fk in d1_on[:3]:
                        seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, "hb_d1_g8_r4"))

    # G=9 rules=3 (M=12/18, B~500!), rules=4 (M=13/18, B~505!)
    for gk in gk_g9_list:
        for rr, n_p in ((3, 6), (4, 6)):
            pts = build_high_bucket_partitions(9, rr, gk, d0_on[0], triples, rng, n_pick=n_p)
            for pt in pts:
                for fk in d0_on[:3]:
                    seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, f"hb_d0_g9_r{rr}"))

    print(f"=== M=10/16 & M=11/17 High-Bucket Deep Hunt | budget={args.budget_minutes:.1f}m | seeds={len(seeds)} ===", flush=True)
    pool = WorkerPool(n_workers=args.workers)
    ledger = EvalLedger(pool)
    bests: dict[str, dict] = {}
    closed: dict[str, bool] = {}

    def absorb(recs: list[dict]):
        for r in recs:
            if "buckets" not in r:
                r["buckets"] = occupied_buckets(r["state"], triples)
            for sp in SPECS:
                if sat_spec(r, sp, triples):
                    nm = sp["name"]
                    if nm not in bests or r["score1x"] < bests[nm]["score1x"] - 1e-7:
                        bests[nm] = r
                        closed[nm] = False

    try:
        # Stage 1: Evaluate all high-bucket seeds
        recs = ledger.eval_batch(seeds)
        absorb(recs)
        print(f"[Stage 1] Seed scan done: {len(bests)}/{len(SPECS)} feasible ({ledger.new_evals} evals, {time.monotonic()-t0:.1f}s)", flush=True)
        for sp in SPECS:
            nm = sp["name"]
            if nm in bests:
                r = bests[nm]
                print(f"  seed {nm:15s}: 1x={r['score1x']:.6f} B={r['buckets']} M={r['memory']['lower']}/{r['memory']['guard']} RP4={100*r['ergonomics']['rpPeak4']:.2f}%", flush=True)

        # Stage 2: Full joint 1-hop steepest descent across ALL 12 tracks
        print(f"\n[Stage 2] Exhaustive joint 1-hop closure across all {len(SPECS)} tracks...", flush=True)
        per_tr = max(35.0, (dl_sd - time.monotonic()) / len(SPECS))
        for sp in SPECS:
            nm = sp["name"]
            if time.monotonic() >= dl_sd:
                break
            if nm in bests:
                start_r = bests[nm]
            else:
                cands = [
                    r for r in ledger.records.values()
                    if r["memory"]["D"] == sp["d"] and r["memory"]["g"] == sp["g"]
                    and r["memory"]["merges"] <= sp["max_merges"]
                    and satisfies_family(r["state"], sp["family"])
                ]
                if not cands:
                    continue
                start_r = min(cands, key=lambda r: pen_spec(r, sp, triples))

            before = bests[nm]["score1x"] if nm in bests else 99.0
            end_r, is_cl = sd_custom(ledger, start_r, sp, stats, min(dl_sd, time.monotonic() + per_tr * 1.15), max_rounds=18)
            absorb([end_r])
            if nm in bests and end_r["hash"] == bests[nm]["hash"]:
                closed[nm] = is_cl
            after = bests[nm]["score1x"] if nm in bests else 99.0
            b_after = bests[nm]["buckets"] if nm in bests else 0
            print(f"  [1-hop] {nm:15s}: {before:.6f} -> {after:.6f} (B={b_after}, closed={closed.get(nm, False)}, evals={ledger.new_evals}, t={time.monotonic()-t0:.0f}s)", flush=True)

        # Stage 3: Multi-kick ILS basin escape on the 6 most important tracks!
        ils_targets = ["d0_g7_m10_fast", "d0_g7_m10_b468", "d0_g8_m11_fast", "d0_g8_m11_b490", "d0_g8_m10_fast", "d0_g9_m12_b500", "d1_g7_m11_fast"]
        print(f"\n[Stage 3] Multi-kick ILS escape on key M=10..12 high-bucket tracks...", flush=True)
        rnd = 0
        while time.monotonic() < dl_ils:
            rnd += 1
            for nm in ils_targets:
                if time.monotonic() >= dl_ils or nm not in bests:
                    break
                sp = SPEC_MAP[nm]
                kicked = perturb_state(bests[nm]["state"], sp["family"], sp["max_merges"], sp["d"], rng, kicks=2, stats=stats)
                ev = ledger.eval_batch([(kicked, f"ils:{nm}:r{rnd}")])
                if not ev:
                    continue
                end_r, is_cl = sd_custom(ledger, ev[0], sp, stats, min(dl_ils, time.monotonic() + 30.0), max_rounds=10)
                before = bests[nm]["score1x"]
                absorb([end_r])
                if bests[nm]["score1x"] < before - 1e-6:
                    print(f"  [ILS HIT!] {nm:15s}: {before:.6f} -> {bests[nm]['score1x']:.6f} (B={bests[nm]['buckets']}, M={bests[nm]['memory']['lower']}/{bests[nm]['memory']['guard']})", flush=True)
                    # Re-close immediately
                    fin_r, is_cl2 = sd_custom(ledger, bests[nm], sp, stats, min(dl_ils, time.monotonic() + 40.0), max_rounds=15)
                    absorb([fin_r])
                    if fin_r["hash"] == bests[nm]["hash"]:
                        closed[nm] = is_cl2

        absorb(list(bests.values()))
    finally:
        pool.close()

    # Stage 4: Frozen + Latest Upstream v5 verification!
    fmap: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in SPECS:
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

    print(f"\n=== M=10/16 & M=11/17 HIGH-BUCKET FRONTIER ({len(entries)} layouts, evals={ledger.new_evals}, t={(time.monotonic()-t0)/60:.1f}m) ===", flush=True)
    for e in entries:
        m, eg, f, v = e["memory"], e["ergonomics"], e["frozen"], e["latestUpstreamV5"]
        cl = "C" if e["closed"] else "."
        print(
            f"  [{cl}] {','.join(e['tracks']):28s} ({e['hash'][:8]}) | D{m['D']} G{m['g']} m={m['merges']} M={m['lower']:2d}/{m['guard']:2d} B={e['occupiedBuckets']:3d}/529 | "
            f"1x={f['score1x']:.6f}({f['deltaVsLiandao']:+.4f}) 5x={f['scenarios']['5']:.5f} v5Δ={v['deltaVsLiandao']:+.4f} | "
            f"LP4={100*eg['lpPeak4']:4.2f}% RP4={100*eg['rpPeak4']:5.2f}% LI4={100*eg['liPeak4']:5.2f}% RI4={100*eg['riPeak4']:5.2f}% SFBc={100*eg['sfbChar']:4.2f}% | {e['onset']}",
            flush=True,
        )

    payload = {
        "version": "toned-2323-m10-m11-highbucket-ckt61-v7-v1",
        "contract": {
            "capacity": [23, 23],
            "soundKeys": "BCDEFGHJKLMNPQRSTWXYZ;/",
            "auxiliaryKeySet": "AVUIO",
            "shapeKeysByMeaning": "AVUIO",
            "toneKeysByTone": "IVUAO",
            "toneDigitsByShapeMeaning": "42310",
            "toneRegions": {"tone4_upper": "QWERTYP", "tone23_home": "SDFGHJKL;", "tone15_lower": "ZXCBNM/"},
            "wordAuxiliaryPolicy": {"word2": "21", "word3": "231", "word4": "14"},
            "ckt61Version": "ckt61-progressive-annealing-v7-pair-merge",
            "profile": "21x21-toned",
        },
        "baselineLiandao": baseline,
        "totalEvaluated": ledger.new_evals,
        "elapsedSeconds": round(time.monotonic() - t0, 1),
        "finalists": entries,
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"\nSaved -> {OUT_JSON}", flush=True)


if __name__ == "__main__":
    main()
