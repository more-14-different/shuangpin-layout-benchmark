"""Deep Hunt for 5-Full-Column (5纵列) Schemes Approaching 550487f8 (8.8624) & 50d4a72c (8.8697)!

Tests BOTH:
  A. Strictly KEY-DISJOINT 5-column families (all 5 columns share ZERO keys):
     - `vsplit5`:     WSZ, EDX, RFC, TGB, YHN (P, ;, / completely free!)
     - `wsx4_pcol`:   WSX, EDC, TGB, YHN, P;/
     - `ed_rf_pcol5`: EDX, RFC, TGB, YHN, P;/ (Q/W/S unlocked!)
  B. Natural 5-column families sharing 1 lower-row key (within merges<=4):
     - `wsx_rfc5`:    WSX, EDC, RFC, TGB, YHN (EDC & RFC share C; P, ;, / free!)
     - `wsx_rfb5`:    WSX, EDC, RFB, TGB, YHN (RFB & TGB share B; P, ;, / free!)

Across D=1 M=14/19 (RP4<=6.60% & RP4<=7.50%) and D=2 M=15/20 (RP4<=6.60%),
with full sd_lowrule + soft-rule tunneling + exhaustive 2-hop closure + frozen/v5/144-policy audit!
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

F6_JSON = ROOT / "research/config/toned-2323-rp66-f6c6756a-push-frontier.json"
PROOF_JSON = ROOT / "research/config/toned-2323-d1-m14-rp75-proof-or-falsify.json"
D1_ORIG_JSON = ROOT / "research/config/toned-2323-d1-samecol-ckt61-v7-frontier.json"
OUT_5COL = ROOT / "research/config/toned-2323-5col-rp66-rp75-frontier.json"

SPECS_5C: list[dict[str, Any]] = [
    # --- Strictly Key-Disjoint 5-Column Families ---
    {"name": "d1_vsplit5_rp66",   "d": 1, "family": "vsplit5",     "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 14, "min_buckets": 0, "priority": 3},
    {"name": "d1_vsplit5_rp75",   "d": 1, "family": "vsplit5",     "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 14, "min_buckets": 0, "priority": 3},
    {"name": "d2_vsplit5_rp66",   "d": 2, "family": "vsplit5",     "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 15, "min_buckets": 0, "priority": 3},
    {"name": "d1_wsx4pcol_rp66",  "d": 1, "family": "wsx4_pcol",   "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 14, "min_buckets": 0, "priority": 2},
    {"name": "d1_edrfpcol5_rp66", "d": 1, "family": "ed_rf_pcol5", "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 14, "min_buckets": 0, "priority": 2},
    # --- Shared-Lower-Key 5-Column Families (WSX + EDC + RFC/RFB + TGB + YHN; P,;,/ free!) ---
    {"name": "d1_wsx_rfc5_rp66",  "d": 1, "family": "wsx_rfc5",    "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 14, "min_buckets": 0, "priority": 4},
    {"name": "d1_wsx_rfc5_rp75",  "d": 1, "family": "wsx_rfc5",    "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 14, "min_buckets": 0, "priority": 4},
    {"name": "d2_wsx_rfc5_rp66",  "d": 2, "family": "wsx_rfc5",    "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 15, "min_buckets": 0, "priority": 4},
    {"name": "d1_wsx_rfb5_rp66",  "d": 1, "family": "wsx_rfb5",    "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 14, "min_buckets": 0, "priority": 2},
]
SPEC_MAP = {s["name"]: s for s in SPECS_5C}


def map_partition_to_slots(pt: list[int], rf: list[float], slot_order: list[int]) -> list[int]:
    g_freq = [0.0] * 9
    for r, g in enumerate(pt):
        g_freq[g] += rf[r]
    ranked = sorted(range(9), key=lambda g: g_freq[g], reverse=True)
    g2s = {g: slot_order[rank] for rank, g in enumerate(ranked)}
    return [g2s[g] for g in pt]


def build_5col_seeds(rstats: dict[str, Any], smoke: bool = False) -> list[tuple[dict, str]]:
    seeds: list[tuple[dict, str]] = []
    rf = rstats["rootFreq"]
    f6_data = json.loads(F6_JSON.read_text(encoding="utf8"))
    pf_data = json.loads(PROOF_JSON.read_text(encoding="utf8"))

    by_h = {e["hash"][:8]: e["state"] for e in f6_data["finalists"]}
    for e in pf_data["finalists"]:
        by_h[e["hash"][:8]] = e["state"]

    # Top battle-tested onsets:
    # D1 rp66: k>;|zh=K ch=S sh=E AEO=/ (f6c6756a)
    # D1 rp75: k>S|zh=K ch=; sh=E AEO=/ (95602158) & k>R|... (fc78647a)
    # D2 rp66: k>;,s>C|zh=K ch=S sh=E AEO=/ (40fabb5e) & k>;,r>S|zh=K ch=R sh=E AEO=/
    fk_d1_rp66 = by_h["f6c6756a"]["firstKeys"]
    fk_d1_rp75 = by_h["95602158"]["firstKeys"]
    fk_d1_rp75b = by_h["fc78647a"]["firstKeys"]
    fk_d2_rp66 = by_h["40fabb5e"]["firstKeys"]
    # Also include 0c95e6a6 (current best wsx4_pcol!) + battle-tested 6-col (vsplit5_pcol) rhymes from Batches A/B/C!
    seeds.append((by_h["0c95e6a6"], "prior_0c95"))
    for src_fn in (
        ROOT / "research/config/toned-2323-g9-lowrule-d0-frontier.json",
        ROOT / "research/config/toned-2323-g9-lowrule-d1-frontier.json",
        ROOT / "research/config/toned-2323-g9-lowrule-d2-frontier.json",
    ):
        if src_fn.exists():
            sd = json.loads(src_fn.read_text(encoding="utf8"))
            for fin in sd.get("finalists", []):
                if any("6col" in t or "5col" in t or "wsz4" in t for t in fin.get("tracks", [])):
                    st6 = fin["state"]
                    for fk, ftag in ((fk_d1_rp66, "d1r66"), (fk_d1_rp75, "d1r75"), (fk_d2_rp66, "d2r66")):
                        s6 = canonicalize_state({"firstKeys": list(fk), "groupKeys": st6["groupKeys"], "partition": st6["partition"]})
                        m6 = memory_2323(s6)
                        if m6["valid"] and m6["usedRows"] == [7, 9, 7] and m6["merges"] <= 4 and m6["rules"] <= 4:
                            seeds.append((s6, f"x6col_{fin['hash'][:6]}_{ftag}"))

    # 1. Direct surgical grafts from 95602158 / f6c6756a / 50d4a72c / 40fabb5e onto wsx_rfc5 & wsx_rfb5!
    for sname in ("f6c6756a", "95602158", "50d4a72c", "40fabb5e", "7fce9006"):
        st = by_h[sname]
        gk, pt = st["groupKeys"], st["partition"]
        i_rf = next(i for i in range(9) if gk[0][i] == "R" and gk[1][i] == "F")
        i_ou = next(i for i in range(9) if gk[1][i] == ";")
        for rf_low, ou_low in (("C", "N"), ("C", "B"), ("C", "X"), ("B", "N"), ("B", "C")):
            gk2 = [list(r) for r in gk]
            gk2[2][i_rf] = rf_low
            gk2[2][i_ou] = ou_low
            for fk, ftag in ((fk_d1_rp66, "d1r66"), (fk_d1_rp75, "d1r75"), (fk_d2_rp66, "d2r66")):
                s = canonicalize_state({"firstKeys": list(fk), "groupKeys": gk2, "partition": list(pt)})
                m = memory_2323(s)
                if m["valid"] and m["usedRows"] == [7, 9, 7] and m["merges"] <= 4 and m["rules"] <= 4:
                    seeds.append((s, f"g_{sname[:4]}_{ftag}_RF{rf_low}_ou{ou_low}"))

    # 2. Constructive templates for vsplit5 (5 STRICTLY DISJOINT cols: WSZ, EDX, RFC, TGB, YHN; P,;,/ free!)
    #    & ed_rf_pcol5 (5 STRICTLY DISJOINT cols: EDX, RFC, TGB, YHN, P;/; Q/W/S unlocked!)
    #    & wsx4_pcol (WSX, EDC, TGB, YHN, P;/)
    vsplit5_tmpls = [
        # a) Upper merges R,Y; Lower merges B,M (P,;,/ unmerged!)
        (
            "vsp5_a",
            [
                ["W", "E", "R", "T", "Y", "Q", "Y", "P", "R"],
                ["S", "D", "F", "G", "H", "L", "J", "K", ";"],
                ["Z", "X", "C", "B", "N", "M", "/", "M", "B"],
            ],
            [3, 2, 4, 1, 0, 7, 6, 5, 8],
        ),
        # b) Upper merges R,Y; Lower merges N,M (B unmerged -> solo i!)
        (
            "vsp5_b",
            [
                ["W", "E", "R", "T", "Y", "Q", "Y", "P", "R"],
                ["S", "D", "F", "G", "H", "L", "J", "K", ";"],
                ["Z", "X", "C", "B", "N", "M", "/", "M", "N"],
            ],
            [3, 2, 4, 1, 0, 7, 6, 5, 8],
        ),
        # c) Upper merges W,R; Lower merges B,N (P,;,/ unmerged!)
        (
            "vsp5_c",
            [
                ["W", "E", "R", "T", "Y", "Q", "W", "P", "R"],
                ["S", "D", "F", "G", "H", "L", "J", "K", ";"],
                ["Z", "X", "C", "B", "N", "M", "B", "M", "N"],  # wait: / missing! Fix: put / on 6 or 8!
            ],
            [3, 2, 4, 1, 0, 7, 6, 5, 8],
        ),
        # d) ed_rf_pcol5 (5 DISJOINT cols: EDX, RFC, TGB, YHN, P;/ — Q/W/S completely unlocked!)
        #    Upper: E,R,T,Y,P, Q,W,R,W (merges R,W); Home: D,F,G,H,;, S,L,J,K; Lower: X,C,B,N,/, Z,M,B,M (merges B,M)!
        (
            "edrfp5_a",
            [
                ["E", "R", "T", "Y", "P", "Q", "W", "R", "W"],
                ["D", "F", "G", "H", ";", "S", "L", "J", "K"],
                ["X", "C", "B", "N", "/", "Z", "M", "B", "M"],
            ],
            [2, 1, 3, 0, 7, 8, 5, 6, 4],
        ),
        # e) wsx4_pcol_lowrp
        (
            "wsx4p_a",
            [
                ["W", "E", "T", "Y", "P", "Q", "R", "W", "R"],
                ["S", "D", "G", "H", ";", "L", "F", "J", "K"],
                ["X", "C", "B", "N", "/", "Z", "B", "M", "M"],
            ],
            [2, 6, 3, 1, 0, 8, 7, 5, 4],
        ),
    ]
    # Fix vsp5_c lower row to include / (merges: W,R up; N,M low -> Z X C B N M / M N)
    vsplit5_tmpls[2][1][2] = ["Z", "X", "C", "B", "N", "M", "/", "M", "N"]

    # Graft top r=4 partitions (both 9560/50d4 partitions AND global 18x18 top-20!) onto all 5-col templates!
    r4_parts = [by_h["95602158"]["partition"], by_h["7fce9006"]["partition"]]
    glob_r4 = [pt for _, _, pt in discover_globally_optimal_lowrule_partitions(rstats, 9, 4, n_trials=4000 if smoke else 16000, top_k=5 if smoke else 22, seed=2026122350)]
    all_pts = (r4_parts + glob_r4)[: (5 if smoke else 20)]

    for p_idx, pt in enumerate(all_pts):
        for tname, gk, slot_ord in vsplit5_tmpls:
            pt_al = map_partition_to_slots(pt, rf, slot_ord)
            fks = [(fk_d1_rp66, "d1r66")]
            if tname.startswith("vsp5") and p_idx < (3 if smoke else 12):
                fks.extend([(fk_d1_rp75, "d1r75"), (fk_d2_rp66, "d2r66")])
            for fk, ftag in fks:
                s = canonicalize_state({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": pt_al})
                m = memory_2323(s)
                if m["valid"] and m["usedRows"] == [7, 9, 7] and m["merges"] <= 4 and m["rules"] <= 4:
                    seeds.append((s, f"t_{tname}_{ftag}_{p_idx}"))

    # Deduplicate
    dedup: dict[str, tuple[dict, str]] = {}
    for s, tag in seeds:
        h = state_hash(s)
        if h not in dedup:
            dedup[h] = (s, tag)
    return list(dedup.values())


def soft_tunnel_5c(ledger: EvalLedger, start_rec: dict, sp: dict, stats: dict, deadline: float, beam_w: int = 8) -> dict:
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

    r1_recs = ledger.eval_batch([(st, f"c5_tun1:{sp['name']}") for st in r_up])
    sp_rel = {**sp, "max_lower": target_lower + 1, "rp_cap": sp["rp_cap"] + 0.008}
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

    snap_recs = ledger.eval_batch([(st, f"c5_tun_dn:{sp['name']}") for st in list(snap.values())[:420]])
    snap_recs.sort(key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp, triples) else pen_lowrule_spec(r, sp, triples))
    for ch in snap_recs[:2]:
        if time.monotonic() >= deadline:
            break
        res, _ = sd_lowrule(ledger, ch, sp, stats, deadline, max_rounds=16, max_alt_onset=45)
        if sat_lowrule_spec(res, sp, triples) and res["score1x"] < best["score1x"] - 1e-7:
            print(f"    [5COL TUNNEL WIN!] {sp['name']}: {best['score1x']:.6f} -> {res['score1x']:.6f}", flush=True)
            best = res
    return best


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=35.0)
    parser.add_argument("--workers", type=int, default=14)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()

    t0 = time.monotonic()
    total_s = args.budget_minutes * 60.0
    dl_s2 = t0 + total_s * 0.44
    dl_s3 = t0 + total_s * 0.68
    dl_s4 = t0 + total_s * 0.94

    rng = random.Random(2026122355)
    stats = load_syllable_stats()
    triples = stats["sylTriples"]
    rstats = load_rhyme_collision_stats()

    seeds = build_5col_seeds(rstats, smoke=args.smoke)
    print(f"=== 5-Column Deep Hunt (vsplit5 / wsx_rfc5 / wsx_rfb5 / wsx4_pcol / ed_rf_pcol5) | budget={args.budget_minutes:.1f}m | seeds={len(seeds)} ===", flush=True)

    pool = WorkerPool(n_workers=args.workers)
    ledger = EvalLedger(pool)
    bests: dict[str, dict] = {}
    closed: dict[str, bool] = {}

    def absorb(recs: list[dict]):
        for r in recs:
            if "buckets" not in r:
                r["buckets"] = occupied_buckets(r["state"], triples)
            for sp in SPECS_5C:
                if sat_lowrule_spec(r, sp, triples):
                    nm = sp["name"]
                    if nm not in bests or r["score1x"] < bests[nm]["score1x"] - 1e-7:
                        bests[nm] = r
                        closed[nm] = False

    def print_board(title: str):
        print(f"\n--- {title} (evals={ledger.new_evals}, t={time.monotonic()-t0:.1f}s) ---", flush=True)
        for sp in SPECS_5C:
            nm = sp["name"]
            if nm in bests:
                r = bests[nm]
                m, e = r["memory"], r["ergonomics"]
                cf = "[C]" if closed.get(nm) else "   "
                print(
                    f"  {nm:18s} {r['hash'][:8]} D{m['D']} M={m['lower']}/{m['guard']} B={r['buckets']} | "
                    f"1x={r['score1x']:.6f} 5x={r['scenarios']['5']:.4f} | LP4={100*e['lpPeak4']:4.2f}% RP4={100*e['rpPeak4']:4.2f}% H5={100*e['homeQ5']:5.2f}% SFBc={100*e['sfbChar']:4.2f}% {cf} | {onset_summary(r['state']['firstKeys'])}",
                    flush=True,
                )
            else:
                print(f"  {nm:18s} (none yet)", flush=True)

    try:
        # Stage 1: Evaluate all 5-col seeds
        recs = ledger.eval_batch(seeds)
        absorb(recs)
        print_board("After Stage 1 (5-Col Seed Scan)")

        # Stage 2: Multi-start sd_lowrule across all 9 5-col tracks
        print(f"\n[Stage 2] Multi-start sd_lowrule across all 9 5-column tracks...", flush=True)
        ordered = sorted(SPECS_5C, key=lambda s: s["priority"], reverse=True)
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
                print(f"  [S2] {nm:18s} #{idx+1}: {sr['score1x']:.6f} -> {res['score1x']:.6f} (5x={res['scenarios']['5']:.4f}, B={res.get('buckets')}, RP4={100*res['ergonomics']['rpPeak4']:.2f}%, cl1={cl})", flush=True)
        absorb(list(ledger.records.values()))
        print_board("After Stage 2 (Multi-Start sd_lowrule)")

        # Stage 3: Soft-rule tunneling + ILS
        print(f"\n[Stage 3] Soft tunneling + ILS on 5-column tracks...", flush=True)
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
            rt = soft_tunnel_5c(ledger, bests[nm], sp, stats, min(tr_dl, time.monotonic() + alloc * 0.60), beam_w=2 if args.smoke else 8)
            absorb([rt])
            kicks = 0
            while time.monotonic() < tr_dl - 2.0 and kicks < (1 if args.smoke else 3):
                kicks += 1
                kicked = perturb_lowrule(bests[nm]["state"], sp["family"], 4, sp["max_lower"], sp["d"], rng, kicks=2 + (kicks % 2))
                kr = ledger.eval_batch([(kicked, f"c5_ils:{nm}")])[0]
                ri, _ = sd_lowrule(ledger, kr, sp, stats, tr_dl, max_rounds=14, max_alt_onset=40)
                absorb([ri])
        absorb(list(ledger.records.values()))
        print_board("After Stage 3 (Tunneling + ILS)")

        # Stage 4: Exhaustive 2-Hop Closure on ALL 9 5-col tracks!
        print(f"\n[Stage 4] Exhaustive two_hop_lowrule closure on ALL 5-column champions...", flush=True)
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
            cur, is_cl, n_imp = two_hop_lowrule(ledger, bests[nm], sp, stats, min(dl_s4, time.monotonic() + alloc), top_k_near=12 if args.smoke else 32)
            absorb([cur])
            if cur["hash"] == bests[nm]["hash"] and is_cl:
                closed[nm] = True
            print(f"  [S4] {nm:18s}: {before:.6f} -> {bests[nm]['score1x']:.6f} (imp={n_imp}, closed={closed.get(nm, False)}, B={bests[nm]['buckets']})", flush=True)
        absorb(list(ledger.records.values()))
        print_board("FINAL 5-COLUMN BOARD")
    finally:
        pool.close()

    if args.smoke:
        print(f"\n[SMOKE TEST PASSED] totalEvaluated={ledger.new_evals}, elapsed={time.monotonic()-t0:.1f}s", flush=True)
        return

    finalist_map: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in SPECS_5C:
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
            rob_i = min(range(len(policies)), key=lambda i: (float(max_reg[i]), float(rel_reg.mean(axis=1)[i])))
            pol_audit.append({
                "label": label,
                "hash": e["hash"],
                "default1x": pol_res[default_idx]["score"],
                "default5x": pol_res[default_idx]["scenarios"]["5"],
                "defaultMaxRelRegret": float(max_reg[default_idx]),
                "robustPolicy": policy_label(policies[rob_i]),
                "robust1x": pol_res[rob_i]["score"],
                "robust5x": pol_res[rob_i]["scenarios"]["5"],
                "robustMaxRelRegret": float(max_reg[rob_i]),
            })
    finally:
        pool_pol.close()

    out = {
        "version": "toned-2323-5col-rp66-rp75-ckt61-v7-v1",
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
    OUT_5COL.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf8")
    print(f"\n=== Saved {OUT_5COL} ({len(entries)} unique finalists, {ledger.new_evals} evals, {(time.monotonic()-t0)/60:.1f}m) ===", flush=True)
    for e in entries:
        m, eg, f, v = e["memory"], e["ergonomics"], e["frozen"], e["latestUpstreamV5"]
        cl = "C" if e["closed"] else "."
        print(
            f"  [{cl}] {','.join(e['tracks']):24s} ({e['hash'][:8]}) D{m['D']}/r{m['rules']} M={m['lower']}/{m['guard']} B={e['occupiedBuckets']} | "
            f"1x={f['score1x']:.6f} 5x={f['scenarios']['5']:.4f} v5d={v['deltaVsLiandao']:+.4f} | "
            f"LP4={100*eg['lpPeak4']:4.2f}% RP4={100*eg['rpPeak4']:4.2f}% H5={100*eg['homeQ5']:5.2f}% SFBc={100*eg['sfbChar']:4.2f}% | {e['onset']}",
            flush=True,
        )
        print(e["diagram"])
        print()


if __name__ == "__main__":
    main()
