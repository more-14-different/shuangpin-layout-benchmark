"""Deep mining, ILS escape, 1-hop & 2-hop closure, latest upstream v5 verification,
and 144-policy × 4,096-scenario minimax audit for the 23x23 ULTRA-LOW-M frontier:
  - G=7 (ZERO row merges on all 3 rows! Guard=16 at D=0, 17 at D=1, 18 at D=2; M=10..13)
  - G=8 (2 row merges! Guard=17 at D=0, 18 at D=1; M=11..13)

Outputs:
  research/config/toned-2323-ultralow-m-g7-g8-ckt61-v7-frontier.json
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

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2323_common import (
    CACHE,
    META_PATH,
    WorkerPool,
    build_d0_first_keys,
    canonicalize_state,
    format_layout_diagram,
    memory_2323,
    state_hash,
)
from samecol_2323_d12_lib import (
    ERROR_V5,
    MOTOR_V5,
    EvalLedger,
    audit_finalists_frozen_and_v5,
    build_first_keys,
    load_syllable_stats,
    onset_summary,
    penalized_objective,
    perturb_state,
    satisfies_family,
    satisfies_track,
    steepest_descent_joint,
)
from samecol_2323_phase4_2hop_tunnel import targeted_2hop_closure
from samecol_2323_phase5_final_audit import (
    POLICY_INPUT,
    all_144_policies,
    compute_4096_scores_matrix,
    policy_label,
)

OUT_JSON = ROOT / "research/config/toned-2323-ultralow-m-g7-g8-ckt61-v7-frontier.json"

ULTRA_SPECS: list[dict[str, Any]] = [
    # D=0 G=7 ZERO-MERGE (Guard=16!)
    {"name": "d0_g7_m10_unr",  "d": 0, "family": "wsx4", "g": 7, "max_merges": 0, "rp_cap": 1.0,   "max_lower": 10},
    {"name": "d0_g7_m11_unr",  "d": 0, "family": "wsx4", "g": 7, "max_merges": 0, "rp_cap": 1.0,   "max_lower": 11},
    {"name": "d0_g7_m11_rp75", "d": 0, "family": "wsx4", "g": 7, "max_merges": 0, "rp_cap": 0.075, "max_lower": 11},
    {"name": "d0_g7_m11_rp55", "d": 0, "family": "wsx4", "g": 7, "max_merges": 0, "rp_cap": 0.055, "max_lower": 11},
    # D=0 G=8 (Guard=17!)
    {"name": "d0_g8_m11_unr",  "d": 0, "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 1.0,   "max_lower": 11},
    {"name": "d0_g8_m12_unr",  "d": 0, "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 1.0,   "max_lower": 12},
    {"name": "d0_g8_m12_rp75", "d": 0, "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 0.075, "max_lower": 12},
    {"name": "d0_g8_m12_rp55", "d": 0, "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 0.055, "max_lower": 12},
    {"name": "d0_g8_m12_pcol", "d": 0, "family": "wsx4_pcol", "g": 8, "max_merges": 2, "rp_cap": 1.0, "max_lower": 12},
    # D=1 G=7 ZERO-MERGE (Guard=17 — same Guard as 5216eec2!)
    {"name": "d1_g7_m11_unr",  "d": 1, "family": "wsx4", "g": 7, "max_merges": 0, "rp_cap": 1.0,   "max_lower": 11},
    {"name": "d1_g7_m12_unr",  "d": 1, "family": "wsx4", "g": 7, "max_merges": 0, "rp_cap": 1.0,   "max_lower": 12},
    {"name": "d1_g7_m12_rp75", "d": 1, "family": "wsx4", "g": 7, "max_merges": 0, "rp_cap": 0.075, "max_lower": 12},
    {"name": "d1_g7_m12_rp55", "d": 1, "family": "wsx4", "g": 7, "max_merges": 0, "rp_cap": 0.055, "max_lower": 12},
    # D=1 G=8 (M<=13/18 — strictly lower M & Guard than Liandao 15/20!)
    {"name": "d1_g8_m13_unr",  "d": 1, "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 1.0,   "max_lower": 13},
    {"name": "d1_g8_m13_rp75", "d": 1, "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 0.075, "max_lower": 13},
    {"name": "d1_g8_m13_rp55", "d": 1, "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 0.055, "max_lower": 13},
    # D=2 G=7 ZERO-MERGE (Guard=18!)
    {"name": "d2_g7_m12_unr",  "d": 2, "family": "wsx4", "g": 7, "max_merges": 0, "rp_cap": 1.0,   "max_lower": 12},
    {"name": "d2_g7_m13_rp75", "d": 2, "family": "wsx4", "g": 7, "max_merges": 0, "rp_cap": 0.075, "max_lower": 13},
]
ULTRA_MAP = {s["name"]: s for s in ULTRA_SPECS}


def build_seeds() -> list[tuple[dict, str]]:
    seeds: list[tuple[dict, str]] = []
    # Absorb prior probe winners if cached!
    probe_cache = CACHE / "ultra_low_m_5216_probe.json"
    if probe_cache.exists():
        for e in json.loads(probe_cache.read_text(encoding="utf8")):
            seeds.append((e["state"], "probe_seed"))

    # Absorb all G=8 layouts from D=0, D=1, D=2 frontiers
    g8_rhymes = []
    for fn in (
        "research/config/toned-2323-d0-samecol-ckt61-v7-frontier.json",
        "research/config/toned-2323-d1-samecol-ckt61-v7-frontier.json",
        "research/config/toned-2323-d2-samecol-ckt61-v7-frontier.json",
    ):
        for fin in json.loads((ROOT / fn).read_text(encoding="utf8"))["finalists"]:
            if fin["memory"]["g"] == 8:
                seeds.append((fin["state"], "existing_g8"))
                g8_rhymes.append((fin["state"]["groupKeys"], fin["state"]["partition"]))

    # Diverse onsets per D (covering unr, rp75, rp55!)
    d0_on = [
        build_d0_first_keys(";", "/", "E", "P"),
        build_d0_first_keys(";", "/", "E", "R"),
        build_d0_first_keys(";", "/", "E", "C"),
        build_d0_first_keys("/", ";", "E", "C"),
        build_d0_first_keys("K", ";", "E", "/"),
        build_d0_first_keys("K", "/", "E", ";"),
        build_d0_first_keys("K", "S", "E", ";"),
        build_d0_first_keys("K", ";", "E", "C"),
    ]
    d1_on = [
        build_first_keys({"p": "S"}, ";", "P", "E", "/"),
        build_first_keys({"p": "S"}, "P", ";", "E", "/"),
        build_first_keys({"k": "S"}, "K", ";", "E", "/"),
        build_first_keys({"k": ";"}, "K", "S", "E", "/"),
        build_first_keys({"k": ";"}, "K", "S", "E", "C"),
        build_first_keys({"k": "/"}, "K", ";", "E", "C"),
        build_first_keys({"k": "S"}, "K", ";", "E", "C"),
        build_first_keys({"k": ";"}, "K", "/", "E", "C"),
        build_first_keys({"b": "/"}, ";", "B", "E", "C"),
    ]
    d2_on = [
        build_first_keys({"b": "K", "k": "B"}, ";", "/", "E", "R"),
        build_first_keys({"b": "K", "k": "B"}, ";", "/", "E", "C"),
        build_first_keys({"k": ";", "s": "/"}, "K", "S", "E", "C"),
        build_first_keys({"k": ";", "s": "/"}, "K", "S", "E", "R"),
        build_first_keys({"k": "P", "p": "S"}, "K", ";", "E", "/"),
        build_first_keys({"k": ";", "z": "S"}, "K", "Z", "E", "C"),
    ]

    # G=7 ZERO-MERGE templates (all 7 Upper QWERTYP + 7 of 9 Home + all 7 Lower ZXCBNM/!)
    # Variant 1: Home omits J and ; (leaves ; empty for ch/zh!) -> WSX, EDC, TGB, YHN, QLZ, PKM, RF/
    gk_g7_1 = [
        ["W", "E", "T", "Y", "Q", "P", "R"],
        ["S", "D", "G", "H", "L", "K", "F"],
        ["X", "C", "B", "N", "Z", "M", "/"],
    ]
    # Variant 2: Home uses J instead of F, puts an on EDC! -> WSX, EDC, TGB, YHN, QLZ, PKM, RJ/
    gk_g7_2 = [
        ["W", "E", "T", "Y", "Q", "P", "R"],
        ["S", "D", "G", "H", "L", "K", "J"],
        ["X", "C", "B", "N", "Z", "M", "/"],
    ]
    # Variant 3: Light-P G=7 (P carries small an/ou, R carries en/n/ng/o/ong -> low RP4 for rp55/rp75!)
    gk_g7_lowP = [
        ["W", "E", "T", "Y", "Q", "R", "P"],
        ["S", "D", "G", "H", "L", "K", "F"],
        ["X", "C", "B", "N", "Z", "M", "/"],
    ]
    # Variant 4: P;/ 5-col G=7! -> WSX, EDC, TGB, YHN, P;/, QLZ, RFM (0 merges!)
    gk_g7_pcol = [
        ["W", "E", "T", "Y", "P", "Q", "R"],
        ["S", "D", "G", "H", ";", "L", "F"],
        ["X", "C", "B", "N", "/", "Z", "M"],
    ]

    # Partitions for G=7:
    # A (rules=5 -> M=10/16 at D=0): 0:a/ou/u, 1:ao/eng/er/v, 2:i, 3:ai/ang, 4:e/ei, 5:en/n/ng/o/ong, 6:an
    pt_g7_m10 = [0, 3, 6, 3, 1, 4, 4, 5, 1, 1, 2, 5, 5, 5, 5, 0, 0, 1]
    # B (rules=6 -> M=11/16 at D=0): 0:a/ou, 1:ao/eng/er/v, 2:i, 3:ai/ang, 4:e/ei, 5:en/n/ng/o/ong, 6:an/u
    pt_g7_m11 = [0, 3, 6, 3, 1, 4, 4, 5, 1, 1, 2, 5, 5, 5, 5, 0, 6, 1]
    # C (an on EDC=1, ao/eng/er/v on RF/=6): rules=5 -> M=10/16!
    pt_g7_edc_an = [0, 3, 1, 3, 6, 4, 4, 5, 6, 6, 2, 5, 5, 5, 5, 0, 0, 6]

    # G=8 5-col P;/ template (M=12/17)
    gk_g8_pcol = [
        ["W", "E", "T", "Y", "P", "Q", "W", "R"],
        ["S", "D", "G", "H", ";", "L", "J", "F"],
        ["X", "C", "B", "N", "/", "Z", "M", "N"],
    ]
    pt_g8_pcol = [0, 3, 7, 3, 1, 5, 5, 4, 1, 1, 2, 4, 4, 4, 4, 0, 6, 1]
    # G=8 5-col with P;/ = ou (ultra light RP!)
    pt_g8_pcol_ou = [0, 3, 7, 3, 1, 5, 5, 6, 1, 1, 2, 6, 6, 6, 6, 4, 6, 1]

    for fk in d0_on:
        for gk in (gk_g7_1, gk_g7_2, gk_g7_lowP, gk_g7_pcol):
            for pt in (pt_g7_m10, pt_g7_m11, pt_g7_edc_an):
                seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, "s_d0_g7"))
        seeds.append(({"firstKeys": fk, "groupKeys": gk_g8_pcol, "partition": pt_g8_pcol}, "s_d0_g8_pcol"))
        seeds.append(({"firstKeys": fk, "groupKeys": gk_g8_pcol, "partition": pt_g8_pcol_ou}, "s_d0_g8_pcol_ou"))
        for gk, pt in g8_rhymes[:4]:
            seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, "s_d0_g8_x"))

    for fk in d1_on:
        for gk in (gk_g7_1, gk_g7_2, gk_g7_lowP):
            for pt in (pt_g7_m10, pt_g7_m11, pt_g7_edc_an):
                seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, "s_d1_g7"))
        for gk, pt in g8_rhymes[:4]:
            seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, "s_d1_g8_x"))

    for fk in d2_on:
        for gk in (gk_g7_1, gk_g7_lowP):
            for pt in (pt_g7_m10, pt_g7_m11):
                seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, "s_d2_g7"))

    return seeds


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=18.0)
    parser.add_argument("--workers", type=int, default=14)
    args = parser.parse_args()

    t0 = time.monotonic()
    total_s = args.budget_minutes * 60.0
    dl_1hop = t0 + total_s * 0.62
    dl_2hop = t0 + total_s * 0.88

    rng = random.Random(2026122177)
    stats = load_syllable_stats()
    seeds = build_seeds()

    print(f"=== Ultra-Low-M (G=7 Zero-Merge & G=8) Deep Campaign | budget={args.budget_minutes:.1f}m | seeds={len(seeds)} ===", flush=True)
    pool = WorkerPool(n_workers=args.workers)
    ledger = EvalLedger(pool)
    bests: dict[str, dict] = {}
    closed: dict[str, bool] = {}

    def absorb(recs: list[dict]):
        for r in recs:
            for sp in ULTRA_SPECS:
                if satisfies_track(r, sp, target_d=sp["d"]):
                    nm = sp["name"]
                    if nm not in bests or r["score1x"] < bests[nm]["score1x"] - 1e-7:
                        bests[nm] = r
                        closed[nm] = False

    try:
        # 1. Seed scan
        recs = ledger.eval_batch(seeds)
        absorb(recs)
        print(f"[Stage 1] Seed scan done: {len(bests)}/{len(ULTRA_SPECS)} tracks seeded ({ledger.new_evals} evals, {time.monotonic()-t0:.1f}s)", flush=True)

        # 2. Full joint 1-hop closure across ALL 18 tracks (prioritizing highest-value tracks first)
        priority = [
            "d0_g8_m12_unr", "d0_g7_m10_unr", "d0_g7_m11_unr", "d1_g8_m13_rp75", "d1_g8_m13_unr",
            "d1_g7_m11_unr", "d1_g7_m12_unr", "d1_g7_m12_rp75", "d0_g8_m12_rp75", "d0_g7_m11_rp75",
            "d0_g8_m11_unr", "d2_g7_m12_unr", "d2_g7_m13_rp75", "d1_g8_m13_rp55",
            "d0_g8_m12_pcol", "d0_g8_m12_rp55", "d0_g7_m11_rp55", "d1_g7_m12_rp55",
        ]
        print(f"\n[Stage 2] Exhaustive joint 1-hop closure across all {len(priority)} ultra-low-M tracks...", flush=True)
        for nm in priority:
            if time.monotonic() >= dl_1hop:
                break
            sp = ULTRA_MAP[nm]
            d_val = sp["d"]
            if nm in bests:
                start_r = bests[nm]
            else:
                cands = [
                    r for r in ledger.records.values()
                    if r["memory"]["D"] == d_val and r["memory"]["g"] == sp["g"]
                    and r["memory"]["merges"] <= sp["max_merges"]
                    and satisfies_family(r["state"], sp["family"])
                ]
                if not cands:
                    continue
                start_r = min(cands, key=lambda r: penalized_objective(r, sp))

            before = bests[nm]["score1x"] if nm in bests else 99.0
            sub_dl = min(dl_1hop, time.monotonic() + 55.0)
            end_r, is_cl = steepest_descent_joint(
                ledger, start_r, sp, d_val, stats, max_rounds=18, deadline=sub_dl,
                include_onset_every=1, max_alt_onset_moves=45 if d_val >= 1 else 0, include_root_swaps=True,
            )
            absorb([end_r])
            if nm in bests and end_r["hash"] == bests[nm]["hash"]:
                closed[nm] = is_cl
            after = bests[nm]["score1x"] if nm in bests else 99.0
            print(f"  [1-hop] {nm:16s}: {before:.6f} -> {after:.6f} (closed={closed.get(nm, False)}, evals={ledger.new_evals}, t={time.monotonic()-t0:.0f}s)", flush=True)

        # 3. ILS kick + Targeted 2-hop closure on the top 8 flagship ultra-low-M champions!
        top_2hop = [
            "d0_g8_m12_unr", "d0_g7_m10_unr", "d0_g7_m11_unr", "d1_g8_m13_rp75",
            "d1_g8_m13_unr", "d1_g7_m12_unr", "d1_g7_m12_rp75", "d2_g7_m12_unr", "d0_g8_m12_rp75",
        ]
        print(f"\n[Stage 3] Targeted 2-hop pair-composition closure on top ultra-low-M champions...", flush=True)
        rem = max(30.0, dl_2hop - time.monotonic())
        per_t = rem / len(top_2hop)
        for nm in top_2hop:
            if nm not in bests or time.monotonic() >= dl_2hop:
                continue
            sp = ULTRA_MAP[nm]
            before = bests[nm]["score1x"]
            f_dl = min(dl_2hop, time.monotonic() + max(25.0, per_t))
            end_r, cl2, imp = targeted_2hop_closure(ledger, bests[nm], sp, sp["d"], stats, f_dl, top_k_near=20)
            absorb([end_r])
            if end_r["hash"] == bests[nm]["hash"]:
                closed[nm] = cl2
            print(f"  [2-hop] {nm:16s}: {before:.6f} -> {bests[nm]['score1x']:.6f} (imp={imp}, 2hop_closed={cl2}, evals={ledger.new_evals})", flush=True)

        # Cross-track dominance propagation
        absorb(list(bests.values()))
    finally:
        pool.close()

    # 4. Frozen + latest upstream v5 verification
    print("\n[Stage 4] Auditing all ultra-low-M champions on frozen + latest upstream v5 tables...", flush=True)
    fmap: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in ULTRA_SPECS:
        nm = sp["name"]
        if nm not in bests:
            continue
        r = bests[nm]
        h = r["hash"]
        if h not in fmap:
            fmap[h] = ([nm], r, closed.get(nm, False))
        else:
            fmap[h][0].append(nm)

    baseline, entries = audit_finalists_frozen_and_v5(fmap, stats["sylTriples"], n_workers=10)

    # 5. Full 144-policy × 4,096-scenario minimax audit on top 6 flagship ultra-low-M winners!
    print("\n[Stage 5] Running 144-policy × 4,096-scenario minimax audit on top 6 ultra-low-M champions...", flush=True)
    audit_tracks = ["d0_g8_m12_unr", "d0_g7_m10_unr", "d0_g7_m11_unr", "d1_g8_m13_rp75", "d1_g8_m13_unr", "d2_g7_m12_unr"]
    audit_items = []
    seen_ah = set()
    for nm in audit_tracks:
        if nm in bests and bests[nm]["hash"] not in seen_ah:
            seen_ah.add(bests[nm]["hash"])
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
                mean_reg = rel_reg.mean(axis=1)
                order = sorted(range(len(policies)), key=lambda i: (float(max_reg[i]), float(mean_reg[i])))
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
                    f"  [144-POL] {label:16s} | def(21/231/14)={rec['default1x']:.6f}(maxReg={100*rec['defaultMaxRelRegret']:.3f}%) | "
                    f"robust={rec['robustPolicy']} 1x={rec['robust1x']:.6f}(maxReg={100*rec['robustMaxRelRegret']:.3f}%)",
                    flush=True,
                )
        finally:
            pool_pol.close()

    # Print final summary
    print(f"\n=== ULTRA-LOW-M (G=7 & G=8) FINAL FRONTIER ({len(entries)} unique layouts, evals={ledger.new_evals}, t={(time.monotonic()-t0)/60:.1f}m) ===", flush=True)
    for e in entries:
        m, eg, f, v = e["memory"], e["ergonomics"], e["frozen"], e["latestUpstreamV5"]
        cl = "C" if e["closed"] else "."
        print(
            f"  [{cl}] {','.join(e['tracks']):30s} ({e['hash'][:8]}) | D{m['D']} G{m['g']} m={m['merges']} M={m['lower']:2d}/{m['guard']:2d} B={e['occupiedBuckets']} | "
            f"1x={f['score1x']:.6f}({f['deltaVsLiandao']:+.4f}) 5x={f['scenarios']['5']:.5f} v5Δ={v['deltaVsLiandao']:+.4f} | "
            f"LP4={100*eg['lpPeak4']:5.2f}% RP4={100*eg['rpPeak4']:5.2f}% LI4={100*eg['liPeak4']:5.2f}% RI4={100*eg['riPeak4']:5.2f}% H5={100*eg['homeQ5']:5.2f}% SFBc={100*eg['sfbChar']:4.2f}% | {e['onset']}",
            flush=True,
        )

    payload = {
        "version": "toned-2323-ultralow-m-g7-g8-ckt61-v7-v1",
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
        "policyAudit144x4096": pol_audit,
        "finalists": entries,
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"\nSaved ultra-low-M frontier -> {OUT_JSON}", flush=True)


if __name__ == "__main__":
    main()
