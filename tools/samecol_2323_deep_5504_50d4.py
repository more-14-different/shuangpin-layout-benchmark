"""Deep Push & Exhaustive 2-Hop Closure for `550487f8` (D1 M=14/19 wsx3 8.8624 LP4=9.02%)
and `50d4a72c` (D1 M=14/19 wsx4 8.8697 B=497, slightly higher 5x=8.1754).

6 Targeted Tracks (all G=9, usedRows=[7,9,7], merges<=4, RP4<=6.60%):
  1. `d1_rp66_wsx4_1x`:    Strict D=1 M=14/19 wsx4 (4 full cols) -> push 1x below 50d4a72c (8.8697) & certify [C]!
  2. `d1_rp66_wsx4_bal5x`: Strict D=1 M=14/19 wsx4 -> jointly optimize 0.5*1x + 0.5*5x (fix 50d4a72c's 5x regression while keeping low 1x & high B!)
  3. `d1_rp66_wsx4_lp905`: Strict D=1 M=14/19 wsx4 + LP4<=9.05% -> push 05dec05a (8.8831) toward 550487f8 & certify [C]!
  4. `d1_rp66_any4`:       D=1 M=14/19 with ANY >=4 full QWERTY vertical columns (from WSX/WSZ/EDC/EDX/RFC/TGB/YHN/P;/) -> can 550487f8 regain a 4th full column?!
  5. `d1_rp66_free`:       D=1 M=14/19 column-free -> push 550487f8 (8.8624) as low as possible & certify [C]!
  6. `d2_rp66_free`:       D=2 M=15/20 column-free -> apply 550487f8's Q<->W breakthrough to 40fabb5e (8.8482) & certify [C]!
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
    generate_onset_neighbors,
    load_syllable_stats,
    occupied_buckets,
    onset_summary,
)
from samecol_2323_lowrule_lib import (
    generate_dual_merge_rewire_neighbors,
    generate_singleton_exchange_neighbors,
    sat_ext_family,
    _gen_rhyme_ext,
    _compose_pair_ext,
)
from samecol_2323_phase5_final_audit import (
    POLICY_INPUT,
    all_144_policies,
    compute_4096_scores_matrix,
    policy_label,
)

F6_JSON = ROOT / "research/config/toned-2323-rp66-f6c6756a-push-frontier.json"
PROOF_JSON = ROOT / "research/config/toned-2323-d1-m14-rp75-proof-or-falsify.json"
OUT_DEEP = ROOT / "research/config/toned-2323-rp66-5504-50d4-deep-frontier.json"

# All natural QWERTY vertical 3-row columns available in 23x23 (excluding aux A,U,I,O,V)
ALL_NATURAL_COLS_23: set[tuple[str, str, str]] = {
    ("W", "S", "X"),
    ("W", "S", "Z"),
    ("E", "D", "C"),
    ("E", "D", "X"),
    ("R", "F", "C"),
    ("R", "F", "B"),
    ("T", "G", "B"),
    ("Y", "H", "N"),
    ("P", ";", "/"),
}


def count_natural_cols(st: dict) -> tuple[int, list[str]]:
    gk = st["groupKeys"]
    cols = []
    for i in range(len(gk[0])):
        t = (gk[0][i], gk[1][i], gk[2][i])
        if t in ALL_NATURAL_COLS_23:
            cols.append("".join(t))
    return len(cols), sorted(cols)


SPECS_DEEP: list[dict[str, Any]] = [
    {"name": "d1_rp66_wsx4_1x",    "d": 1, "family": "wsx4", "min_nat_cols": 4, "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 14, "obj_mode": "1x",    "priority": 4},
    {"name": "d1_rp66_wsx4_bal5x", "d": 1, "family": "wsx4", "min_nat_cols": 4, "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 14, "obj_mode": "bal5x", "priority": 4},
    {"name": "d1_rp66_wsx4_lp905", "d": 1, "family": "wsx4", "min_nat_cols": 4, "g": 9, "max_merges": 4, "rp_cap": 0.0660, "lp_cap": 0.0905, "max_lower": 14, "obj_mode": "1x", "priority": 3},
    {"name": "d1_rp66_any4",       "d": 1, "family": "none", "min_nat_cols": 4, "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 14, "obj_mode": "1x",    "priority": 3},
    {"name": "d1_rp66_free",       "d": 1, "family": "none", "min_nat_cols": 0, "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 14, "obj_mode": "1x",    "priority": 4},
    {"name": "d2_rp66_free",       "d": 2, "family": "none", "min_nat_cols": 0, "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 15, "obj_mode": "1x",    "priority": 3},
]
SPEC_MAP = {s["name"]: s for s in SPECS_DEEP}


def raw_obj(rec: dict, sp: dict) -> float:
    if sp["obj_mode"] == "bal5x":
        # Joint 1x + 5x objective: 0.55 * 1x + 0.45 * 5x (keeps both fast AND fixes 50d4a72c's 5x!)
        return 0.55 * rec["score1x"] + 0.45 * float(rec["scenarios"]["5"])
    return rec["score1x"]


def sat_deep(rec: dict, sp: dict) -> bool:
    m, e = rec["memory"], rec["ergonomics"]
    if not m["valid"] or m["D"] != sp["d"] or m["wy"] != 0 or m["carriers"] != 1:
        return False
    if m["g"] != 9 or m["usedRows"] != [7, 9, 7] or m["merges"] > 4 or m["lower"] > sp["max_lower"]:
        return False
    if sp["family"] != "none" and not sat_ext_family(rec["state"], sp["family"]):
        return False
    if sp["min_nat_cols"] > 0:
        nc, _ = count_natural_cols(rec["state"])
        if nc < sp["min_nat_cols"]:
            return False
    if e["rpPeak4"] > sp["rp_cap"]:
        return False
    if "lp_cap" in sp and e["lpPeak4"] > sp["lp_cap"]:
        return False
    return True


def pen_deep(rec: dict, sp: dict) -> float:
    m, e = rec["memory"], rec["ergonomics"]
    pen = 0.0
    if m["usedRows"] != [7, 9, 7]:
        pen += 0.25 * (23 - sum(m["usedRows"])) + 0.05
    if m["lower"] > sp["max_lower"]:
        pen += 0.05 * (m["lower"] - sp["max_lower"]) + 0.025
    if sp["min_nat_cols"] > 0:
        nc, _ = count_natural_cols(rec["state"])
        if nc < sp["min_nat_cols"]:
            pen += 0.03 * (sp["min_nat_cols"] - nc) + 0.015
    if e["rpPeak4"] > sp["rp_cap"]:
        pen += 35.0 * (e["rpPeak4"] - sp["rp_cap"]) + 0.02
    if "lp_cap" in sp and e["lpPeak4"] > sp["lp_cap"]:
        pen += 35.0 * (e["lpPeak4"] - sp["lp_cap"]) + 0.02
    return raw_obj(rec, sp) + pen


def sd_deep(ledger: EvalLedger, start_rec: dict, sp: dict, stats: dict, deadline: float, max_rounds: int = 25) -> tuple[dict, bool]:
    d_val = sp["d"]
    cur = start_rec
    cur_f = sat_deep(cur, sp)
    cur_o = raw_obj(cur, sp) if cur_f else pen_deep(cur, sp)

    def pick(cands: list[dict], tag: str):
        if not cands:
            return cur, cur_f, cur_o
        recs = ledger.eval_batch([(st, tag) for st in cands])
        best, bf, bo = cur, cur_f, cur_o
        for r in recs:
            if r["memory"]["D"] != d_val:
                continue
            rf = sat_deep(r, sp)
            if rf and not bf:
                best, bf, bo = r, True, raw_obj(r, sp)
            elif rf and bf and raw_obj(r, sp) < bo - 1e-7:
                best, bf, bo = r, True, raw_obj(r, sp)
            elif (not rf) and (not bf):
                ob = pen_deep(r, sp)
                if ob < bo - 1e-7:
                    best, bf, bo = r, False, ob
        return best, bf, bo

    for _ in range(max_rounds):
        if time.monotonic() >= deadline:
            return cur, False
        strict_mem = cur_f or (cur["memory"]["usedRows"] == [7, 9, 7] and cur["memory"]["lower"] <= sp["max_lower"])
        nbs = _gen_rhyme_ext(cur["state"], sp["family"], 4, max_lower=sp["max_lower"] if strict_mem else None, require_797=strict_mem)
        nbs.extend(generate_onset_neighbors(cur["state"], d_val, stats, max_alt_moves=50))
        b1, bf1, bo1 = pick(nbs, f"d_sd1:{sp['name']}")
        if b1["hash"] != cur["hash"]:
            cur, cur_f, cur_o = b1, bf1, bo1
            continue

        if time.monotonic() >= deadline:
            return cur, False
        bar = generate_singleton_exchange_neighbors(cur["state"], sp["family"], 4, sp["max_lower"], d_val)
        bar.extend(generate_dual_merge_rewire_neighbors(cur["state"], sp["family"], 4))
        b2, bf2, bo2 = pick(bar, f"d_sd2:{sp['name']}")
        if b2["hash"] != cur["hash"]:
            cur, cur_f, cur_o = b2, bf2, bo2
            continue
        return cur, True
    return cur, False


def two_hop_deep(ledger: EvalLedger, cur: dict, sp: dict, stats: dict, deadline: float, top_k_near: int = 38) -> tuple[dict, bool, int]:
    d_val = sp["d"]
    imp = 0
    while time.monotonic() < deadline:
        cur2, cl1 = sd_deep(ledger, cur, sp, stats, deadline, max_rounds=18)
        if cur2["hash"] != cur["hash"]:
            cur = cur2
            imp += 1
        if not cl1 or time.monotonic() >= deadline:
            return cur, False, imp

        nbs = _gen_rhyme_ext(cur["state"], sp["family"], 4, max_lower=sp["max_lower"], require_797=True)
        nbs.extend(generate_onset_neighbors(cur["state"], d_val, stats, max_alt_moves=50))
        nbs.extend(generate_singleton_exchange_neighbors(cur["state"], sp["family"], 4, sp["max_lower"], d_val))
        nbs.extend(generate_dual_merge_rewire_neighbors(cur["state"], sp["family"], 4))
        recs = ledger.eval_batch([(st, f"d_2h1:{sp['name']}") for st in nbs])

        valid = [r for r in recs if r["hash"] != cur["hash"] and r["memory"]["D"] == d_val and r["memory"]["usedRows"] == [7, 9, 7]]
        by_raw = sorted(valid, key=lambda r: raw_obj(r, sp))[: top_k_near // 2]
        by_pen = sorted(valid, key=lambda r: pen_deep(r, sp))[: top_k_near // 2]
        near = list({r["hash"]: r for r in by_raw + by_pen}.values())

        cand2: dict[str, dict] = {}
        for i in range(len(near)):
            for j in range(i + 1, len(near)):
                c = _compose_pair_ext(cur["state"], near[i]["state"], near[j]["state"], sp["family"], 4, d_val)
                if c is not None:
                    m = memory_2323(c)
                    if m["usedRows"] == [7, 9, 7] and m["lower"] <= sp["max_lower"]:
                        h = state_hash(c)
                        if h not in cand2:
                            cand2[h] = c
        if not cand2 or time.monotonic() >= deadline:
            return cur, True, imp

        r2s = ledger.eval_batch([(st, f"d_2h2:{sp['name']}") for st in list(cand2.values())[: max(450, top_k_near * 20)]])
        better2 = [r for r in r2s if sat_deep(r, sp) and raw_obj(r, sp) < raw_obj(cur, sp) - 1e-7]
        if not better2:
            return cur, True, imp
        b2 = min(better2, key=lambda r: raw_obj(r, sp))
        print(
            f"    [2-HOP BREAKTHROUGH!] {sp['name']}: 1x={cur['score1x']:.6f}(5x={cur['scenarios']['5']:.4f}) -> 1x={b2['score1x']:.6f}(5x={b2['scenarios']['5']:.4f}) LP4={100*b2['ergonomics']['lpPeak4']:.2f}% RP4={100*b2['ergonomics']['rpPeak4']:.2f}%",
            flush=True,
        )
        cur = b2
        imp += 1
    return cur, False, imp


def soft_tunnel_deep(ledger: EvalLedger, start_rec: dict, sp: dict, stats: dict, deadline: float, beam_w: int = 10) -> dict:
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

    r1_recs = ledger.eval_batch([(st, f"d_tun1:{sp['name']}") for st in r_up])
    sp_rel = {**sp, "max_lower": target_lower + 1, "rp_cap": sp["rp_cap"] + 0.009}
    r1_recs.sort(key=lambda r: raw_obj(r, sp_rel) if sat_deep(r, sp_rel) else pen_deep(r, sp_rel))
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

    snap_recs = ledger.eval_batch([(st, f"d_tun_dn:{sp['name']}") for st in list(snap.values())[:480]])
    snap_recs.sort(key=lambda r: raw_obj(r, sp) if sat_deep(r, sp) else pen_deep(r, sp))
    for ch in snap_recs[:3]:
        if time.monotonic() >= deadline:
            break
        res, _ = sd_deep(ledger, ch, sp, stats, deadline, max_rounds=16)
        if sat_deep(res, sp) and raw_obj(res, sp) < raw_obj(best, sp) - 1e-7:
            print(
                f"    [TUNNEL WIN!] {sp['name']}: 1x={best['score1x']:.6f}(5x={best['scenarios']['5']:.4f}) -> 1x={res['score1x']:.6f}(5x={res['scenarios']['5']:.4f})",
                flush=True,
            )
            best = res
    return best


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=38.0)
    parser.add_argument("--workers", type=int, default=14)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()

    t0 = time.monotonic()
    total_s = args.budget_minutes * 60.0
    dl_sd = t0 + total_s * 0.34
    dl_tun = t0 + total_s * 0.64
    dl_2h = t0 + total_s * 0.94

    rng = random.Random(2026122330)
    stats = load_syllable_stats()
    triples = stats["sylTriples"]

    f6_data = json.loads(F6_JSON.read_text(encoding="utf8"))
    pf_data = json.loads(PROOF_JSON.read_text(encoding="utf8"))
    by_h = {e["hash"][:8]: e["state"] for e in f6_data["finalists"]}
    for e in pf_data["finalists"]:
        by_h[e["hash"][:8]] = e["state"]

    # Build targeted high-value seeds:
    # 1. All RP4<=6.6% finalists (550487f8, 50d4a72c, f6c6756a, 40fabb5e, 9e973088, 05dec05a, 0c95e6a6, 4ed89d9e)
    # 2. Constructive Q<->W graft on 40fabb5e (D=2!), 50d4a72c, and 9e973088!
    # 3. Constructive 4-col (any4) grafts on 550487f8 (e.g., making R-F-B or R-F-C or P-;-/ a 4th natural col!)
    seeds: list[tuple[dict, str]] = []
    for h8 in ("550487f8", "50d4a72c", "f6c6756a", "40fabb5e", "9e973088", "05dec05a", "0c95e6a6"):
        if h8 in by_h:
            seeds.append((by_h[h8], f"base_{h8}"))

    # Graft 550487f8's Q<->W rhyme directly onto 40fabb5e's D=2 onset (k>;, s>C)!
    st_5504 = by_h["550487f8"]
    st_40fa = by_h["40fabb5e"]
    st_f6c6 = by_h["f6c6756a"]
    seeds.append((canonicalize_state({"firstKeys": list(st_40fa["firstKeys"]), "groupKeys": st_5504["groupKeys"], "partition": st_5504["partition"]}), "d2_40fa_x_5504"))

    # Constructive any4 seeds from 550487f8:
    # 550487f8 has 3 natural cols (EDC, TGB, YHN). Make R-F-C or R-F-B or P-;-/ the 4th natural col!
    gk55 = st_5504["groupKeys"]
    pt55 = st_5504["partition"]
    # Find R-F group index
    rf_idx = next(i for i in range(9) if gk55[0][i] == "R" and gk55[1][i] == "F")
    for low_k in ("C", "B"):
        gk_c = [list(r) for r in gk55]
        gk_c[2][rf_idx] = low_k
        st_c = canonicalize_state({"firstKeys": list(st_5504["firstKeys"]), "groupKeys": gk_c, "partition": list(pt55)})
        if memory_2323(st_c)["valid"] and memory_2323(st_c)["usedRows"] == [7, 9, 7] and memory_2323(st_c)["merges"] <= 4:
            seeds.append((st_c, f"5504_any4_RF{low_k}"))
    # Also try swapping ENTIRE (Q,L,Z) <-> (W,S,X) bundle on f6c6756a (restoring wsx4 with e/ei/eng on WSX & a/er/ong/v on QLZ!)
    g_wsx = next(i for i in range(9) if (st_f6c6["groupKeys"][0][i], st_f6c6["groupKeys"][1][i], st_f6c6["groupKeys"][2][i]) == ("W", "S", "X"))
    g_qlz = next(i for i in range(9) if (st_f6c6["groupKeys"][0][i], st_f6c6["groupKeys"][1][i], st_f6c6["groupKeys"][2][i]) == ("Q", "L", "Z"))
    pt_swap = [g_qlz if x == g_wsx else (g_wsx if x == g_qlz else x) for x in st_f6c6["partition"]]
    seeds.append((canonicalize_state({"firstKeys": list(st_f6c6["firstKeys"]), "groupKeys": st_f6c6["groupKeys"], "partition": pt_swap}), "f6c6_swap_wsx_qlz"))
    seeds.append((canonicalize_state({"firstKeys": list(st_40fa["firstKeys"]), "groupKeys": st_f6c6["groupKeys"], "partition": pt_swap}), "40fa_swap_wsx_qlz"))

    print(f"=== Deep Push: 550487f8 (wsx3 8.8624) & 50d4a72c (wsx4 8.8697 B=497) + bal5x + any4 + D2 | budget={args.budget_minutes:.1f}m | seeds={len(seeds)} ===", flush=True)
    pool = WorkerPool(n_workers=args.workers)
    ledger = EvalLedger(pool)
    bests: dict[str, dict] = {}
    closed: dict[str, bool] = {}

    def absorb(recs: list[dict]):
        for r in recs:
            if "buckets" not in r:
                r["buckets"] = occupied_buckets(r["state"], triples)
            for sp in SPECS_DEEP:
                if sat_deep(r, sp):
                    nm = sp["name"]
                    if nm not in bests or raw_obj(r, sp) < raw_obj(bests[nm], sp) - 1e-7:
                        bests[nm] = r
                        closed[nm] = False

    def print_board(title: str):
        print(f"\n--- {title} (evals={ledger.new_evals}, t={time.monotonic()-t0:.1f}s) ---", flush=True)
        for sp in SPECS_DEEP:
            nm = sp["name"]
            if nm in bests:
                r = bests[nm]
                m, e = r["memory"], r["ergonomics"]
                nc, cols = count_natural_cols(r["state"])
                cf = "[C]" if closed.get(nm) else "   "
                print(
                    f"  {nm:18s} {r['hash'][:8]} D{m['D']} M={m['lower']}/{m['guard']} cols={nc}({','.join(cols)}) B={r['buckets']} | "
                    f"1x={r['score1x']:.6f} 5x={r['scenarios']['5']:.4f} | LP4={100*e['lpPeak4']:4.2f}% RP4={100*e['rpPeak4']:4.2f}% H5={100*e['homeQ5']:5.2f}% SFBc={100*e['sfbChar']:4.2f}% {cf}",
                    flush=True,
                )
            else:
                print(f"  {nm:18s} (none yet)", flush=True)

    try:
        recs = ledger.eval_batch(seeds)
        absorb(recs)
        print_board("After Seed Scan")

        # Stage 1: Multi-start sd_deep on ALL 6 tracks (both from track best & from 550487f8/50d4a72c/f6c6756a!)
        print(f"\n[Stage 1] Full sd_deep convergence across all 6 tracks...", flush=True)
        rem_p = sum(s["priority"] for s in SPECS_DEEP)
        for sp in SPECS_DEEP:
            nm = sp["name"]
            rem = dl_sd - time.monotonic()
            if rem <= 5.0:
                break
            alloc = rem * (sp["priority"] / max(1, rem_p))
            rem_p -= sp["priority"]
            starts = []
            if nm in bests:
                starts.append(bests[nm])
            # Extra diverse starts per track
            extra_h = {
                "d1_rp66_wsx4_1x":    ["50d4a72c", "f6c6756a", "9e973088"],
                "d1_rp66_wsx4_bal5x": ["f6c6756a", "50d4a72c", "9e973088"],
                "d1_rp66_wsx4_lp905": ["05dec05a", "f6c6756a", "50d4a72c"],
                "d1_rp66_any4":       ["550487f8", "50d4a72c", "f6c6756a"],
                "d1_rp66_free":       ["550487f8", "50d4a72c"],
                "d2_rp66_free":       ["40fabb5e"],
            }.get(nm, [])
            for h8 in extra_h:
                if h8 in by_h:
                    rec = ledger.records.get(state_hash(by_h[h8]))
                    if rec and all(s["hash"] != rec["hash"] for s in starts):
                        starts.append(rec)
            if args.smoke:
                starts = starts[:1]
            per = alloc / max(1, len(starts))
            for idx, sr in enumerate(starts):
                if time.monotonic() >= dl_sd:
                    break
                res, cl = sd_deep(ledger, sr, sp, stats, min(dl_sd, time.monotonic() + per), max_rounds=24)
                absorb([res])
                print(
                    f"  [S1] {nm:18s} #{idx+1}: 1x={sr['score1x']:.6f}(5x={sr['scenarios']['5']:.4f}) -> 1x={res['score1x']:.6f}(5x={res['scenarios']['5']:.4f}) cl1={cl}",
                    flush=True,
                )
        absorb(list(ledger.records.values()))
        print_board("After Stage 1 (sd_deep)")

        # Stage 2: Deep Soft-Rule + Soft-RP Tunneling & Large-Kick Ruin-and-Recreate on ALL 6 tracks!
        print(f"\n[Stage 2] Soft tunneling + large-kick Ruin-and-Recreate...", flush=True)
        rem_p = sum(s["priority"] for s in SPECS_DEEP if s["name"] in bests)
        for sp in SPECS_DEEP:
            nm = sp["name"]
            if nm not in bests:
                continue
            rem = dl_tun - time.monotonic()
            if rem <= 5.0:
                break
            alloc = rem * (sp["priority"] / max(1, rem_p))
            rem_p -= sp["priority"]
            tr_dl = min(dl_tun, time.monotonic() + alloc)

            rt = soft_tunnel_deep(ledger, bests[nm], sp, stats, min(tr_dl, time.monotonic() + alloc * 0.55), beam_w=2 if args.smoke else 10)
            absorb([rt])

            kicks = 0
            while time.monotonic() < tr_dl - 2.0 and kicks < (1 if args.smoke else 5):
                kicks += 1
                # Random kick (singleton_exchange / dual_merge / rhyme)
                cur_st = bests[nm]["state"]
                for _ in range(2 + (kicks % 3)):
                    cands = generate_singleton_exchange_neighbors(cur_st, sp["family"], 4, sp["max_lower"], sp["d"]) if rng.random() < 0.5 else generate_dual_merge_rewire_neighbors(cur_st, sp["family"], 4)
                    if not cands:
                        cands = _gen_rhyme_ext(cur_st, sp["family"], 4, max_lower=sp["max_lower"], require_797=True)
                    if cands:
                        cur_st = rng.choice(cands)
                kr = ledger.eval_batch([(cur_st, f"d_rnr:{nm}")])[0]
                ri, _ = sd_deep(ledger, kr, sp, stats, tr_dl, max_rounds=16)
                absorb([ri])
            print(f"  [S2] {nm:18s}: 1x={bests[nm]['score1x']:.6f} 5x={bests[nm]['scenarios']['5']:.4f} ({kicks} kicks)", flush=True)

        absorb(list(ledger.records.values()))
        print_board("After Stage 2 (Tunneling + RnR)")

        # Stage 3: Exhaustive 2-Hop + singleton_exchange + dual_merge_rewire Closure on ALL 6 tracks (pass 1 & pass 2!)
        print(f"\n[Stage 3] Exhaustive two_hop_deep closure on ALL 6 tracks...", flush=True)
        for p_idx in (1, 2):
            uncl = [sp for sp in SPECS_DEEP if sp["name"] in bests and not closed.get(sp["name"], False)]
            if not uncl or time.monotonic() >= dl_2h - 5.0:
                break
            rem_p = sum(s["priority"] for s in uncl)
            for sp in uncl:
                nm = sp["name"]
                rem = dl_2h - time.monotonic()
                if rem <= 4.0:
                    break
                alloc = rem * (sp["priority"] / max(1, rem_p))
                rem_p -= sp["priority"]
                b1x, b5x = bests[nm]["score1x"], bests[nm]["scenarios"]["5"]
                cur, is_cl, n_imp = two_hop_deep(ledger, bests[nm], sp, stats, min(dl_2h, time.monotonic() + alloc), top_k_near=12 if args.smoke else 42)
                absorb([cur])
                if cur["hash"] == bests[nm]["hash"] and is_cl:
                    closed[nm] = True
                print(f"  [S3-p{p_idx}] {nm:18s}: {b1x:.6f}({b5x:.4f}) -> {bests[nm]['score1x']:.6f}({bests[nm]['scenarios']['5']:.4f}) imp={n_imp} closed={closed.get(nm, False)}", flush=True)

        absorb(list(ledger.records.values()))
        print_board("FINAL DEEP BOARD (before frozen+v5+144pol audit)")
    finally:
        pool.close()

    if args.smoke:
        print(f"\n[SMOKE TEST PASSED] totalEvaluated={ledger.new_evals}, elapsed={time.monotonic()-t0:.1f}s", flush=True)
        return

    finalist_map: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in SPECS_DEEP:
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
        nc, cols = count_natural_cols(e["state"])
        e["naturalColumnsCount"] = nc
        e["naturalColumns"] = cols

    # 144-policy x 4,096 minimax audit!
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
                "robustMaxRelRegret": float(max_reg[rob_i]),
            })
    finally:
        pool_pol.close()

    out = {
        "version": "toned-2323-rp66-5504-50d4-deep-ckt61-v7-v1",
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
    OUT_DEEP.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf8")
    print(f"\n=== Saved {OUT_DEEP} ({len(entries)} unique finalists, {ledger.new_evals} evals, {(time.monotonic()-t0)/60:.1f}m) ===", flush=True)
    for e in entries:
        m, eg, f, v = e["memory"], e["ergonomics"], e["frozen"], e["latestUpstreamV5"]
        cl = "C" if e["closed"] else "."
        print(
            f"  [{cl}] {','.join(e['tracks']):28s} ({e['hash'][:8]}) D{m['D']}/r{m['rules']} M={m['lower']}/{m['guard']} cols={e['naturalColumnsCount']}({','.join(e['naturalColumns'])}) B={e['occupiedBuckets']} | "
            f"1x={f['score1x']:.6f} 5x={f['scenarios']['5']:.4f} v5d={v['deltaVsLiandao']:+.4f} | "
            f"LP4={100*eg['lpPeak4']:4.2f}% RP4={100*eg['rpPeak4']:4.2f}% LI4={100*eg['liPeak4']:5.2f}% RI4={100*eg['riPeak4']:5.2f}% H5={100*eg['homeQ5']:5.2f}% SFBc={100*eg['sfbChar']:4.2f}% | {e['onset']}",
            flush=True,
        )
        print(e["diagram"])
        print()


if __name__ == "__main__":
    main()
