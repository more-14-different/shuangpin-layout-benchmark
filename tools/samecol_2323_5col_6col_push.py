"""Deep Push & 2-Hop Closure on:
  1. `e2dd4b97` (d1_wsx_rfc5_rp75: 8.870549, 5x=8.1271, B=501) + `333a6e10` (d2_wsx_rfc5_rp66) + LP4<=9.05%
  2. `0c95e6a6` (d1_wsx4pcol_rp66: 8.917874, RP4=6.15%) + wsx4_pcol at D1 RP4<=7.5% & D2 RP4<=6.6%
  3. 6-Column Frontier:
     - Low-LP4 6-col `wsx_rfc_pcol6` (WSX / EDC / RFC / TGB / YHN / P;/ — keeps Z free for Q-L-Z!)
       at D1 RP4<=6.6%, D1 RP4<=7.5%, D2 RP4<=6.6%
     - Strictly key-disjoint 6-col `vsplit5_pcol` (WSZ / EDX / RFC / TGB / YHN / P;/)
       at D1 RP4<=6.6% & D2 RP4<=6.6%
With full frozen + latest v5 + 144x4,096 wide-perturbation optimal aux policy audit!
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
    META_PATH,
    WorkerPool,
    canonicalize_state,
    memory_2323,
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
    generate_singleton_exchange_neighbors,
    load_rhyme_collision_stats,
    pen_lowrule_spec,
    perturb_lowrule,
    sat_ext_family,
    sat_lowrule_spec,
    sd_lowrule,
    two_hop_lowrule,
    _gen_rhyme_ext,
)
from samecol_2323_phase5_final_audit import (
    POLICY_INPUT,
    all_144_policies,
    compute_4096_scores_matrix,
    policy_label,
)

C5_JSON = ROOT / "research/config/toned-2323-5col-rp66-rp75-frontier.json"
F6_JSON = ROOT / "research/config/toned-2323-rp66-f6c6756a-push-frontier.json"
PROOF_JSON = ROOT / "research/config/toned-2323-d1-m14-rp75-proof-or-falsify.json"
OUT_56 = ROOT / "research/config/toned-2323-5col-6col-push-frontier.json"

SPECS_56: list[dict[str, Any]] = [
    # --- Part 1: Beat & Certify e2dd4b97 (wsx_rfc5) & 0c95e6a6 (wsx4_pcol) ---
    {"name": "d1_wsx_rfc5_rp75",  "d": 1, "family": "wsx_rfc5",      "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 14, "min_buckets": 0, "priority": 4},
    {"name": "d1_wsx_rfc5_lp905", "d": 1, "family": "wsx_rfc5",      "g": 9, "max_merges": 4, "rp_cap": 0.0750, "lp_cap": 0.0905, "max_lower": 14, "min_buckets": 0, "priority": 2},
    {"name": "d2_wsx_rfc5_rp66",  "d": 2, "family": "wsx_rfc5",      "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 15, "min_buckets": 0, "priority": 3},
    {"name": "d1_wsx4pcol_rp66",  "d": 1, "family": "wsx4_pcol",     "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 14, "min_buckets": 0, "priority": 4},
    {"name": "d1_wsx4pcol_rp75",  "d": 1, "family": "wsx4_pcol",     "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 14, "min_buckets": 0, "priority": 3},
    {"name": "d2_wsx4pcol_rp66",  "d": 2, "family": "wsx4_pcol",     "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 15, "min_buckets": 0, "priority": 3},
    # --- Part 2: 6-Column Frontier (Low-LP4 wsx_rfc_pcol6 vs Disjoint vsplit5_pcol) ---
    {"name": "d1_rfc_pcol6_rp66", "d": 1, "family": "wsx_rfc_pcol6", "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 14, "min_buckets": 0, "priority": 3},
    {"name": "d1_rfc_pcol6_rp75", "d": 1, "family": "wsx_rfc_pcol6", "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 14, "min_buckets": 0, "priority": 3},
    {"name": "d2_rfc_pcol6_rp66", "d": 2, "family": "wsx_rfc_pcol6", "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 15, "min_buckets": 0, "priority": 3},
    {"name": "d1_vsp_pcol6_rp66", "d": 1, "family": "vsplit5_pcol",  "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 14, "min_buckets": 0, "priority": 3},
    {"name": "d2_vsp_pcol6_rp66", "d": 2, "family": "vsplit5_pcol",  "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 15, "min_buckets": 0, "priority": 2},
]
SPEC_MAP = {s["name"]: s for s in SPECS_56}


def map_partition_to_slots(pt: list[int], rf: list[float], slot_order: list[int]) -> list[int]:
    g_freq = [0.0] * 9
    for r, g in enumerate(pt):
        g_freq[g] += rf[r]
    ranked = sorted(range(9), key=lambda g: g_freq[g], reverse=True)
    g2s = {g: slot_order[rank] for rank, g in enumerate(ranked)}
    return [g2s[g] for g in pt]


def build_seeds(rstats: dict[str, Any], smoke: bool = False) -> list[tuple[dict, str]]:
    seeds: list[tuple[dict, str]] = []
    rf = rstats["rootFreq"]
    c5_data = json.loads(C5_JSON.read_text(encoding="utf8"))
    f6_data = json.loads(F6_JSON.read_text(encoding="utf8"))
    pf_data = json.loads(PROOF_JSON.read_text(encoding="utf8"))

    by_h = {}
    for d in (c5_data, f6_data, pf_data):
        for e in d["finalists"]:
            by_h[e["hash"][:8]] = e["state"]

    fk_d1_rp66 = by_h["0c95e6a6"]["firstKeys"]   # k>; | zh=K ch=S sh=E AEO=/
    fk_d1_rp75 = by_h["e2dd4b97"]["firstKeys"]   # k>S | zh=K ch=; sh=E AEO=/
    fk_d1_rp75b = by_h["fc78647a"]["firstKeys"]  # k>R | zh=K ch=; sh=E AEO=/
    fk_d2_rp66 = by_h["333a6e10"]["firstKeys"]   # k>;,r>S | zh=K ch=R sh=E AEO=/
    fk_d2_rp66b = by_h["40fabb5e"]["firstKeys"]  # k>;,s>C | zh=K ch=S sh=E AEO=/
    fk_d2_rp55 = None
    p_u = ROOT / "research/config/toned-2323-g9-lowrule-d0-d1-d2-unified-frontier.json"
    if p_u.exists():
        ud = json.loads(p_u.read_text(encoding="utf8"))
        for e in ud["finalists"]:
            if e["hash"].startswith("f008dcb9"):
                fk_d2_rp55 = e["state"]["firstKeys"]  # k>;,s>/ | zh=K ch=S sh=E AEO=R

    all_d1_fks = [(fk_d1_rp66, "d1r66"), (fk_d1_rp75, "d1r75"), (fk_d1_rp75b, "d1r75b")]
    all_d2_fks = [(fk_d2_rp66, "d2r66"), (fk_d2_rp66b, "d2r66b")] + ([(fk_d2_rp55, "d2r55")] if fk_d2_rp55 else [])

    # 1. Seed directly from existing champions (e2dd4b97, 333a6e10, b91bbb4f, 0c95e6a6, plus 71c7372f & 7863985b & 35e52517!)
    for h8 in ("e2dd4b97", "333a6e10", "b91bbb4f", "0c95e6a6"):
        if h8 in by_h:
            st = by_h[h8]
            seeds.append((st, f"anchor_{h8}"))
            # Cross-graft across all D1 & D2 ergonomic onsets!
            for fk, ft in (all_d1_fks + all_d2_fks):
                s2 = canonicalize_state({"firstKeys": list(fk), "groupKeys": st["groupKeys"], "partition": st["partition"]})
                if memory_2323(s2)["valid"] and memory_2323(s2)["usedRows"] == [7, 9, 7]:
                    seeds.append((s2, f"x_{h8[:4]}_{ft}"))

    # Also grab prior 5-col & 6-col (vsplit5_pcol & wsx4_pcol) champions from Batches A/B/C/Unified!
    for src_fn in (
        ROOT / "research/config/toned-2323-g9-lowrule-d0-frontier.json",
        ROOT / "research/config/toned-2323-g9-lowrule-d1-frontier.json",
        ROOT / "research/config/toned-2323-g9-lowrule-d2-frontier.json",
    ):
        if src_fn.exists():
            sd = json.loads(src_fn.read_text(encoding="utf8"))
            for fin in sd.get("finalists", []):
                if any(k in t for t in fin.get("tracks", []) for k in ("6col", "5col", "b500_rp55", "all4_rp55")):
                    st0 = fin["state"]
                    for fk, ft in (all_d1_fks + all_d2_fks):
                        s2 = canonicalize_state({"firstKeys": list(fk), "groupKeys": st0["groupKeys"], "partition": st0["partition"]})
                        m2 = memory_2323(s2)
                        if m2["valid"] and m2["usedRows"] == [7, 9, 7] and m2["merges"] <= 4 and m2["rules"] <= 4:
                            seeds.append((s2, f"p_{fin['hash'][:5]}_{ft}"))

    # 2. Constructive Low-LP4 6-Column (`wsx_rfc_pcol6`) templates!
    #    Cols 0..5: WSX, EDC, RFC, TGB, YHN, P;/
    #    Slot 6: Q-L-Z (left pinky isolated on ONE low-freq group -> LP4 ~ 9.0-9.4%!)
    #    Slots 7, 8: J, K on Home; Upper merges 2 from {W,E,R,T,Y} (NOT P!); Lower has M + 1 merge from {B,N,M,X} (C already merged!)
    rfc_pcol6_tmpls = [
        # a) Upper merges R, Y (matching e2dd4b97!); Lower merges C (EDC+RFC) & M (J+K) -> Z solo on QLZ, B solo on TGB, N solo on YHN!
        (
            "rfcp6_a",
            [
                ["W", "E", "R", "T", "Y", "P", "Q", "Y", "R"],
                ["S", "D", "F", "G", "H", ";", "L", "J", "K"],
                ["X", "C", "C", "B", "N", "/", "Z", "M", "M"],
            ],
            # Best->worst: 3(TGB), 2(RFC), 4(YHN), 1(EDC), 0(WSX), 8(RKM), 7(YJM), 6(QLZ), 5(P;/)
            [3, 2, 4, 1, 0, 8, 7, 6, 5],
        ),
        # b) Upper merges W, E (like 0c95e6a6!); Lower merges C & N -> M solo on K, B solo on TGB, Z solo on QLZ!
        (
            "rfcp6_b",
            [
                ["W", "E", "R", "T", "Y", "P", "Q", "W", "E"],
                ["S", "D", "F", "G", "H", ";", "L", "J", "K"],
                ["X", "C", "C", "B", "N", "/", "Z", "N", "M"],
            ],
            [3, 2, 4, 1, 0, 8, 7, 6, 5],
        ),
        # c) Upper merges W, R; Lower merges C & B -> M solo on K, N solo on YHN, Z solo on QLZ!
        (
            "rfcp6_c",
            [
                ["W", "E", "R", "T", "Y", "P", "Q", "W", "R"],
                ["S", "D", "F", "G", "H", ";", "L", "J", "K"],
                ["X", "C", "C", "B", "N", "/", "Z", "B", "M"],
            ],
            [3, 2, 4, 1, 0, 8, 7, 6, 5],
        ),
        # d) Strictly disjoint 6-col `vsplit5_pcol` (WSZ, EDX, RFC, TGB, YHN, P;/) — Upper merges W,R (NOT P!), Lower merges B,N!
        (
            "vspp6_a",
            [
                ["W", "E", "R", "T", "Y", "P", "Q", "W", "R"],
                ["S", "D", "F", "G", "H", ";", "L", "J", "K"],
                ["Z", "X", "C", "B", "N", "/", "M", "B", "N"],
            ],
            [3, 2, 4, 1, 0, 8, 7, 6, 5],
        ),
        # e) Strictly disjoint 6-col `vsplit5_pcol` — Upper merges E,Y; Lower merges M,N!
        (
            "vspp6_b",
            [
                ["W", "E", "R", "T", "Y", "P", "Q", "Y", "E"],
                ["S", "D", "F", "G", "H", ";", "L", "J", "K"],
                ["Z", "X", "C", "B", "N", "/", "M", "N", "M"],
            ],
            [3, 2, 4, 1, 0, 8, 7, 6, 5],
        ),
    ]

    # Direct surgical graft of e2dd4b97 & 0c95e6a6 partitions onto wsx_rfc_pcol6!
    # In e2dd4b97: 0:WSX(a er ong), 1:EDC(ao), 2:TGB(i), 3:YHN(ai n u), 4:QLZ(e ei eng), 5:RFC(an), 6:YJ/(ang), 7:PKM(en ng o v), 8:R;N(ou)
    # Moving ou to P;/ (slot 5) and ang to YJM (slot 7) and en ng o v to RKM (slot 8) gives an INSTANT low-LP4 6-col seed!
    st_e2 = by_h["e2dd4b97"]
    gk_e2, pt_e2 = st_e2["groupKeys"], st_e2["partition"]
    # Identify groups by home key in e2dd4b97
    h2g = {gk_e2[1][i]: i for i in range(9)}
    # Map home keys S->0, D->1, F->2, G->3, H->4, ;->5, L->6, J->7, K->8
    hk_order = ["S", "D", "F", "G", "H", ";", "L", "J", "K"]
    old_to_new = {h2g[hk]: idx for idx, hk in enumerate(hk_order)}
    pt_e2_6 = [old_to_new[g] for g in pt_e2]
    for tname, gk, _ in rfc_pcol6_tmpls[:3]:
        for fk, ft in (all_d1_fks + all_d2_fks):
            s = canonicalize_state({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": pt_e2_6})
            if memory_2323(s)["valid"] and memory_2323(s)["usedRows"] == [7, 9, 7]:
                seeds.append((s, f"e2to6_{tname}_{ft}"))

    # Also graft 0c95e6a6's exact partition directly onto wsx_rfc_pcol6 (turning R-F-/ into R-F-C!)
    st_0c = by_h["0c95e6a6"]
    gk_0c, pt_0c = st_0c["groupKeys"], st_0c["partition"]
    h2g0 = {gk_0c[1][i]: i for i in range(9)}
    old2n0 = {h2g0[hk]: idx for idx, hk in enumerate(hk_order)}
    pt_0c_6 = [old2n0[g] for g in pt_0c]
    for tname, gk, _ in rfc_pcol6_tmpls[:3]:
        for fk, ft in (all_d1_fks + all_d2_fks):
            s = canonicalize_state({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": pt_0c_6})
            if memory_2323(s)["valid"] and memory_2323(s)["usedRows"] == [7, 9, 7]:
                seeds.append((s, f"0cto6_{tname}_{ft}"))

    # Add global top-18 r=4 partitions onto all 6-col templates!
    glob_r4 = [pt for _, _, pt in discover_globally_optimal_lowrule_partitions(rstats, 9, 4, n_trials=4000 if smoke else 16000, top_k=4 if smoke else 18, seed=2026122360)]
    for p_idx, pt in enumerate(glob_r4):
        for tname, gk, slot_ord in rfc_pcol6_tmpls:
            pt_al = map_partition_to_slots(pt, rf, slot_ord)
            use_fks = [(fk_d1_rp66, "d1r66"), (fk_d1_rp75, "d1r75"), (fk_d2_rp66, "d2r66")] if p_idx < (2 if smoke else 8) else [(fk_d1_rp66, "d1r66")]
            for fk, ft in use_fks:
                s = canonicalize_state({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": pt_al})
                m = memory_2323(s)
                if m["valid"] and m["usedRows"] == [7, 9, 7] and m["merges"] <= 4 and m["rules"] <= 4:
                    seeds.append((s, f"g6_{tname}_{ft}_{p_idx}"))

    # Deduplicate
    dedup: dict[str, tuple[dict, str]] = {}
    for s, tag in seeds:
        h = state_hash(s)
        if h not in dedup:
            dedup[h] = (s, tag)
    return list(dedup.values())


def soft_tunnel_56(ledger: EvalLedger, start_rec: dict, sp: dict, stats: dict, deadline: float, beam_w: int = 8) -> dict:
    triples = stats["sylTriples"]
    d_val = sp["d"]
    target_lower = sp["max_lower"]
    best = start_rec

    nbs1 = _gen_rhyme_ext(start_rec["state"], sp["family"], 4)
    r_up = [
        st for st in nbs1
        if (m := memory_2323(st))["valid"] and m["D"] == d_val and m["usedRows"] == [7, 9, 7] and m["lower"] <= target_lower + 1
    ]
    if not r_up or time.monotonic() >= deadline:
        return best

    r1_recs = ledger.eval_batch([(st, f"p56_t1:{sp['name']}") for st in r_up])
    sp_rel = {**sp, "max_lower": target_lower + 1, "rp_cap": sp["rp_cap"] + 0.009}
    r1_recs.sort(key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp_rel, triples) else pen_lowrule_spec(r, sp_rel, triples))
    stones = [r for r in r1_recs if r["hash"] != start_rec["hash"]][:beam_w]

    snap: dict[str, dict] = {}
    for st1 in stones:
        if time.monotonic() >= deadline:
            break
        nbs2 = _gen_rhyme_ext(st1["state"], sp["family"], 4, max_lower=target_lower, require_797=True)
        nbs2.extend(generate_singleton_exchange_neighbors(st1["state"], sp["family"], 4, target_lower, d_val))
        for st in nbs2:
            h = state_hash(st)
            if h != start_rec["hash"] and h not in snap:
                snap[h] = st

    if not snap or time.monotonic() >= deadline:
        return best

    snap_recs = ledger.eval_batch([(st, f"p56_td:{sp['name']}") for st in list(snap.values())[:440]])
    snap_recs.sort(key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp, triples) else pen_lowrule_spec(r, sp, triples))
    for ch in snap_recs[:2]:
        if time.monotonic() >= deadline:
            break
        res, _ = sd_lowrule(ledger, ch, sp, stats, deadline, max_rounds=18, max_alt_onset=45)
        if sat_lowrule_spec(res, sp, triples) and res["score1x"] < best["score1x"] - 1e-7:
            print(f"    [TUNNEL WIN!] {sp['name']}: {best['score1x']:.6f} -> {res['score1x']:.6f} (B={occupied_buckets(res['state'], triples)}, LP4={100*res['ergonomics']['lpPeak4']:.2f}%, RP4={100*res['ergonomics']['rpPeak4']:.2f}%)", flush=True)
            best = res
    return best


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=45.0)
    parser.add_argument("--workers", type=int, default=14)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()

    t0 = time.monotonic()
    total_s = args.budget_minutes * 60.0
    dl_s2 = t0 + total_s * 0.42
    dl_s3 = t0 + total_s * 0.68
    dl_s4 = t0 + total_s * 0.94

    rng = random.Random(2026122366)
    stats = load_syllable_stats()
    triples = stats["sylTriples"]
    rstats = load_rhyme_collision_stats()

    seeds = build_seeds(rstats, smoke=args.smoke)
    print(f"=== Deep 5-Col Push (e2dd4b97 & 0c95e6a6) + 6-Col Frontier (wsx_rfc_pcol6 & vsplit5_pcol) | budget={args.budget_minutes:.1f}m | seeds={len(seeds)} ===", flush=True)

    pool = WorkerPool(n_workers=args.workers)
    ledger = EvalLedger(pool)
    bests: dict[str, dict] = {}
    closed: dict[str, bool] = {}

    def absorb(recs: list[dict]):
        for r in recs:
            if "buckets" not in r:
                r["buckets"] = occupied_buckets(r["state"], triples)
            for sp in SPECS_56:
                if sat_lowrule_spec(r, sp, triples):
                    nm = sp["name"]
                    if nm not in bests or r["score1x"] < bests[nm]["score1x"] - 1e-7:
                        bests[nm] = r
                        closed[nm] = False

    def print_board(title: str):
        print(f"\n--- {title} (evals={ledger.new_evals}, t={time.monotonic()-t0:.1f}s) ---", flush=True)
        for sp in SPECS_56:
            nm = sp["name"]
            if nm in bests:
                r = bests[nm]
                m, e = r["memory"], r["ergonomics"]
                cf = "[C]" if closed.get(nm) else "   "
                print(
                    f"  {nm:18s} {r['hash'][:8]} D{m['D']} M={m['lower']}/{m['guard']} B={r['buckets']} | "
                    f"1x={r['score1x']:.6f} 5x={r['scenarios']['5']:.4f} | LP4={100*e['lpPeak4']:5.2f}% RP4={100*e['rpPeak4']:4.2f}% H5={100*e['homeQ5']:5.2f}% SFBc={100*e['sfbChar']:4.2f}% {cf} | {onset_summary(r['state']['firstKeys'])}",
                    flush=True,
                )
            else:
                print(f"  {nm:18s} (none yet)", flush=True)

    try:
        recs = ledger.eval_batch(seeds)
        absorb(recs)
        print_board("After Stage 1 (Seed Scan)")

        print(f"\n[Stage 2] Multi-start sd_lowrule across all 11 5-col & 6-col tracks...", flush=True)
        ordered = sorted(SPECS_56, key=lambda s: s["priority"], reverse=True)
        rem_p = sum(s["priority"] for s in ordered)
        for sp in ordered:
            nm = sp["name"]
            rem = dl_s2 - time.monotonic()
            if rem <= 5.0:
                break
            alloc = rem * (sp["priority"] / max(1, rem_p))
            rem_p -= sp["priority"]

            cands = [
                r for r in ledger.records.values()
                if r["memory"]["D"] == sp["d"] and r["memory"]["g"] == 9 and r["memory"]["usedRows"] == [7, 9, 7]
                and sat_ext_family(r["state"], sp["family"])
            ]
            cands.sort(key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp, triples) else pen_lowrule_spec(r, sp, triples))
            ks = 1 if args.smoke else (3 if sp["priority"] >= 3 else 2)
            picked = cands[:ks]
            if nm in bests and all(p["hash"] != bests[nm]["hash"] for p in picked):
                picked.insert(0, bests[nm])
                picked = picked[:ks]
            per = alloc / max(1, len(picked))
            for idx, sr in enumerate(picked):
                if time.monotonic() >= dl_s2:
                    break
                res, cl = sd_lowrule(ledger, sr, sp, stats, min(dl_s2, time.monotonic() + per), max_rounds=22, max_alt_onset=45)
                absorb([res])
                print(f"  [S2] {nm:18s} #{idx+1}: {sr['score1x']:.6f} -> {res['score1x']:.6f} (5x={res['scenarios']['5']:.4f}, B={res.get('buckets')}, LP4={100*res['ergonomics']['lpPeak4']:.2f}%, RP4={100*res['ergonomics']['rpPeak4']:.2f}%, cl1={cl})", flush=True)
        absorb(list(ledger.records.values()))
        print_board("After Stage 2 (Multi-Start sd_lowrule)")

        print(f"\n[Stage 3] Soft-rule tunneling + ILS...", flush=True)
        rem_p = sum(s["priority"] for s in ordered if s["name"] in bests)
        for sp in ordered:
            nm = sp["name"]
            if nm not in bests:
                continue
            rem = dl_s3 - time.monotonic()
            if rem <= 5.0:
                break
            alloc = rem * (sp["priority"] / max(1, rem_p))
            rem_p -= sp["priority"]
            tr_dl = min(dl_s3, time.monotonic() + alloc)
            rt = soft_tunnel_56(ledger, bests[nm], sp, stats, min(tr_dl, time.monotonic() + alloc * 0.60), beam_w=2 if args.smoke else 9)
            absorb([rt])
            kicks = 0
            while time.monotonic() < tr_dl - 2.0 and kicks < (1 if args.smoke else 3):
                kicks += 1
                kicked = perturb_lowrule(bests[nm]["state"], sp["family"], 4, sp["max_lower"], sp["d"], rng, kicks=2 + (kicks % 2))
                kr = ledger.eval_batch([(kicked, f"p56_ils:{nm}")])[0]
                ri, _ = sd_lowrule(ledger, kr, sp, stats, tr_dl, max_rounds=14, max_alt_onset=40)
                absorb([ri])
        absorb(list(ledger.records.values()))
        print_board("After Stage 3 (Tunneling + ILS)")

        print(f"\n[Stage 4] Exhaustive two_hop_lowrule closure on ALL 11 tracks...", flush=True)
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
            cur, is_cl, n_imp = two_hop_lowrule(ledger, bests[nm], sp, stats, min(dl_s4, time.monotonic() + alloc), top_k_near=12 if args.smoke else 34)
            absorb([cur])
            if cur["hash"] == bests[nm]["hash"] and is_cl:
                closed[nm] = True
            print(f"  [S4] {nm:18s}: {before:.6f} -> {bests[nm]['score1x']:.6f} (imp={n_imp}, closed={closed.get(nm, False)}, B={bests[nm]['buckets']})", flush=True)
        absorb(list(ledger.records.values()))
        print_board("FINAL 5-COL + 6-COL BOARD")
    finally:
        pool.close()

    if args.smoke:
        print(f"\n[SMOKE TEST PASSED] totalEvaluated={ledger.new_evals}, elapsed={time.monotonic()-t0:.1f}s", flush=True)
        return

    finalist_map: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in SPECS_56:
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

    # Full 144-policy x 4,096 wide-perturbation audit (both MinMaxRegret & MeanRank!)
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
        "version": "toned-2323-5col-6col-push-ckt61-v7-v1",
        "contract": {
            "capacity": [23, 23],
            "soundKeys": "BCDEFGHJKLMNPQRSTWXYZ;/",
            "auxiliaryKeySet": "AVUIO",
            "shapeKeysByMeaning": "AVUIO",
            "toneKeysByTone": "IVUAO",
            "toneDigitsByShapeMeaning": "42310",
            "usedRows": [7, 9, 7],
            "wordAuxiliaryPolicy": {"word2": "21", "word3": "231", "word4": "14"},
        },
        "totalEvaluated": ledger.new_evals,
        "elapsedSeconds": round(time.monotonic() - t0, 1),
        "baselineLiandao": baseline,
        "policyAudit144x4096": pol_audit,
        "finalists": entries,
    }
    OUT_56.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf8")
    print(f"\n=== Saved {OUT_56} ({len(entries)} unique finalists, {ledger.new_evals} evals, {(time.monotonic()-t0)/60:.1f}m) ===", flush=True)
    for e in entries:
        m, eg, f, v = e["memory"], e["ergonomics"], e["frozen"], e["latestUpstreamV5"]
        cl = "C" if e["closed"] else "."
        print(
            f"  [{cl}] {','.join(e['tracks']):24s} ({e['hash'][:8]}) D{m['D']}/r{m['rules']} M={m['lower']}/{m['guard']} B={e['occupiedBuckets']} | "
            f"1x={f['score1x']:.6f} 5x={f['scenarios']['5']:.4f} v5d={v['deltaVsLiandao']:+.4f} | "
            f"LP4={100*eg['lpPeak4']:5.2f}% RP4={100*eg['rpPeak4']:4.2f}% LI4={100*eg['liPeak4']:5.2f}% RI4={100*eg['riPeak4']:5.2f}% H5={100*eg['homeQ5']:5.2f}% SFBc={100*eg['sfbChar']:4.2f}% | {e['onset']}",
            flush=True,
        )
        print(e["diagram"])
        print()


if __name__ == "__main__":
    main()
