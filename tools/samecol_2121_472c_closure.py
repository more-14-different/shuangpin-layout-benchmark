"""Exhaustive Deep Push & 2-Hop Closure (`[C]`) for `472c3258`
(21x21, 6/8 same-col WSX4 + R-F + Q-Z, M=15/20, D=2, B=429/441,
1x=9.082379 / 21/231/41=9.080070, 5x=8.4886, LP4=9.31%, RP4=4.02%, SFBc=7.19%).

Tracks (all strictly 21x21, G=8, usedRows=[7,8,6], merges=3, D<=2, M<=15/20, WSX4 + R-F + Q-Z):
  1. c472_lp935_rp45 : LP4<=9.35%, RP4<=4.50%, objective = 1x
  2. c472_lp950_rp50 : LP4<=9.50%, RP4<=5.00%, objective = 1x
  3. c472_lp935_5x   : LP4<=9.35%, RP4<=4.50%, objective = 5x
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

from samecol_2121_7582_push import (
    compose_ext,
    enrich,
    gen_dm_ext21,
    gen_rhyme_ext21,
    gen_se_ext21,
    mem21_ext,
    perturb_ext,
    sat_col_only,
)
from samecol_2121_ba4a_push import (
    SOUND_KEYS_21,
    enumerate_top_21_onsets,
    gen_onset_21,
    map_partition_to_slots,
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

SRC_7582 = ROOT / "research/config/toned-2121-7582-samecol-frontier.json"
OUT_472C = ROOT / "research/config/toned-2121-472c-closure-frontier.json"

SPECS_472: list[dict[str, Any]] = [
    {"name": "c472_lp935_rp45", "req_qz": True, "req_rf": True, "req_jm": False, "min_pairs": 2, "lp_cap": 0.0935, "rp_cap": 0.0450, "obj": "1x", "priority": 5},
    {"name": "c472_lp950_rp50", "req_qz": True, "req_rf": True, "req_jm": False, "min_pairs": 2, "lp_cap": 0.0950, "rp_cap": 0.0500, "obj": "1x", "priority": 4},
    {"name": "c472_lp935_5x",   "req_qz": True, "req_rf": True, "req_jm": False, "min_pairs": 2, "lp_cap": 0.0935, "rp_cap": 0.0450, "obj": "5x", "priority": 4},
]
SPEC_MAP = {s["name"]: s for s in SPECS_472}


def obj_v(rec: dict, sp: dict) -> float:
    return rec["scenarios"]["5"] if sp["obj"] == "5x" else rec["score1x"]


def sat_472(rec: dict, sp: dict) -> bool:
    if not sat_col_only(rec["m21"], sp):
        return False
    e = rec["ergonomics"]
    return e["lpPeak4"] <= sp["lp_cap"] and e["rpPeak4"] <= sp["rp_cap"]


def pen_472(rec: dict, sp: dict) -> float:
    m = rec["m21"]
    e = rec["ergonomics"]
    v = obj_v(rec, sp)
    if m["lower"] > 15:
        v += 0.05 * (m["lower"] - 15) + 0.02
    if e["lpPeak4"] > sp["lp_cap"]:
        v += 35.0 * (e["lpPeak4"] - sp["lp_cap"]) + 0.02
    if e["rpPeak4"] > sp["rp_cap"]:
        v += 35.0 * (e["rpPeak4"] - sp["rp_cap"]) + 0.02
    return v


def build_seeds_472(stats: dict, rstats: dict, smoke: bool = False) -> list[tuple[dict, str]]:
    seeds: list[tuple[dict, str]] = []
    rf = rstats["rootFreq"]
    d75 = json.loads(SRC_7582.read_text(encoding="utf8"))
    by_h = {e["hash"][:8]: e["state"] for e in d75["finalists"]}
    s472 = by_h["472c3258"]
    s2d6 = by_h["2d6f97c8"]
    s2d0 = by_h["2d0c7948"]
    seeds.append((s472, "anc_472c3258"))
    seeds.append((s2d0, "anc_2d0c7948"))

    # Instant Q<->P on 2d6f97c8 (adds v->WSX onto 472c3258!)
    c_2d6_qp = copy.deepcopy(s2d6)
    h2g = {c_2d6_qp["groupKeys"][1][i]: i for i in range(8)}
    gK, gL = h2g["K"], h2g["L"]
    c_2d6_qp["groupKeys"][0][gK], c_2d6_qp["groupKeys"][0][gL] = c_2d6_qp["groupKeys"][0][gL], c_2d6_qp["groupKeys"][0][gK]
    seeds.append((canonicalize_state(c_2d6_qp), "2d6f_qp"))

    # Sweep top 21-key onsets onto 472c3258 & 2d6f_qp!
    top_onsets = enumerate_top_21_onsets(stats, top_k=6 if smoke else 30)
    for fk, otag in top_onsets:
        for bname, base in (("472", s472), ("2d6qp", c_2d6_qp)):
            s2 = canonicalize_state({"firstKeys": list(fk), "groupKeys": base["groupKeys"], "partition": base["partition"]})
            if sat_col_only(mem21_ext(s2), SPEC_MAP["c472_lp935_rp45"]):
                seeds.append((s2, f"o_{bname}_{otag}"))

    # Diverse upper/lower merge templates keeping WSX4 + R-F + Q-Z (6/8 same-col!)
    glob_r5 = [pt for _, _, pt in discover_globally_optimal_lowrule_partitions(rstats, 8, 5, n_trials=4000 if smoke else 22000, top_k=4 if smoke else 24, seed=2026122401)]
    tmpls = [
        ("t_w_bn", [["W", "E", "T", "Y", "R", "Q", "W", "P"], ["S", "D", "G", "H", "F", "L", "J", "K"], ["X", "C", "B", "N", "N", "Z", "B", "M"]], [2, 3, 1, 0, 4, 7, 6, 5]),
        ("t_e_bn", [["W", "E", "T", "Y", "R", "Q", "E", "P"], ["S", "D", "G", "H", "F", "L", "J", "K"], ["X", "C", "B", "N", "N", "Z", "B", "M"]], [2, 3, 1, 0, 4, 7, 6, 5]),
        ("t_t_bn", [["W", "E", "T", "Y", "R", "Q", "T", "P"], ["S", "D", "G", "H", "F", "L", "J", "K"], ["X", "C", "B", "N", "N", "Z", "B", "M"]], [2, 3, 1, 0, 4, 7, 6, 5]),
        ("t_y_cn", [["W", "E", "T", "Y", "R", "Q", "Y", "P"], ["S", "D", "G", "H", "F", "L", "J", "K"], ["X", "C", "B", "N", "C", "Z", "N", "M"]], [2, 3, 1, 0, 4, 7, 6, 5]),
        ("t_w_bm", [["W", "E", "T", "Y", "R", "Q", "W", "P"], ["S", "D", "G", "H", "F", "L", "J", "K"], ["X", "C", "B", "N", "B", "Z", "M", "M"]], [2, 3, 1, 0, 4, 7, 6, 5]),
    ]
    key_fks = [(s472["firstKeys"], "fk472")] + top_onsets[: (1 if smoke else 3)]
    for p_idx, pt in enumerate(glob_r5):
        for tname, gk, slot_ord in tmpls:
            pt_al = map_partition_to_slots(pt, rf, slot_ord)
            use_fks = key_fks[: (2 if p_idx < 6 else 1)]
            for fk, ft in use_fks:
                s = canonicalize_state({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": pt_al})
                if sat_col_only(mem21_ext(s), SPEC_MAP["c472_lp935_rp45"]):
                    seeds.append((s, f"g_{tname}_{ft}_{p_idx}"))

    dedup = {}
    for s, tag in seeds:
        h = state_hash(s)
        if h not in dedup:
            dedup[h] = (s, tag)
    return list(dedup.values())


def sd_472(ledger: EvalLedger, start_rec: dict, sp: dict, stats: dict, deadline: float, max_rounds: int = 25, max_alt_onset: int = 90) -> tuple[dict, bool]:
    triples = stats["sylTriples"]
    cur = start_rec
    enrich([cur], triples)
    for _ in range(max_rounds):
        if time.monotonic() >= deadline:
            return cur, False
        nbs = gen_rhyme_ext21(cur["state"], sp)
        nbs.extend([st for st in gen_onset_21(cur["state"], 2, stats, max_alt=max_alt_onset) if sat_col_only(mem21_ext(st), sp)])
        recs = ledger.eval_batch([(st, f"sd472a:{sp['name']}") for st in nbs])
        enrich(recs, triples)
        cur_sat = sat_472(cur, sp)
        if cur_sat:
            better = [r for r in recs if sat_472(r, sp) and obj_v(r, sp) < obj_v(cur, sp) - 1e-7]
            if better:
                cur = min(better, key=lambda r: obj_v(r, sp))
                continue
        else:
            sat_now = [r for r in recs if sat_472(r, sp)]
            if sat_now:
                cur = min(sat_now, key=lambda r: obj_v(r, sp))
                continue
            cp = pen_472(cur, sp)
            bp = [r for r in recs if pen_472(r, sp) < cp - 1e-7]
            if bp:
                cur = min(bp, key=lambda r: pen_472(r, sp))
                continue

        if time.monotonic() >= deadline:
            return cur, False
        nbs_b = gen_se_ext21(cur["state"], sp) + gen_dm_ext21(cur["state"], sp)
        recs_b = ledger.eval_batch([(st, f"sd472b:{sp['name']}") for st in nbs_b])
        enrich(recs_b, triples)
        if cur_sat:
            better_b = [r for r in recs_b if sat_472(r, sp) and obj_v(r, sp) < obj_v(cur, sp) - 1e-7]
            if better_b:
                cur = min(better_b, key=lambda r: obj_v(r, sp))
                continue
        else:
            sat_now = [r for r in recs_b if sat_472(r, sp)]
            if sat_now:
                cur = min(sat_now, key=lambda r: obj_v(r, sp))
                continue
            cp = pen_472(cur, sp)
            bp = [r for r in recs_b if pen_472(r, sp) < cp - 1e-7]
            if bp:
                cur = min(bp, key=lambda r: pen_472(r, sp))
                continue
        return cur, True
    return cur, False


def two_hop_472(ledger: EvalLedger, cur: dict, sp: dict, stats: dict, deadline: float, top_k_near: int = 44, max_pairs: int = 1200) -> tuple[dict, bool, int, dict]:
    triples = stats["sylTriples"]
    imp = 0
    cert: dict[str, Any] = {"hop1Evaluated": 0, "hop2Evaluated": 0, "hop1RunnerUpDelta": None, "hop2RunnerUpDelta": None}
    while time.monotonic() < deadline:
        cur2, cl1 = sd_472(ledger, cur, sp, stats, deadline, max_rounds=25, max_alt_onset=100)
        if cur2["hash"] != cur["hash"]:
            cur = cur2
            imp += 1
        if not cl1 or time.monotonic() >= deadline:
            return cur, False, imp, cert

        nbs = gen_rhyme_ext21(cur["state"], sp)
        nbs_on = [st for st in gen_onset_21(cur["state"], 2, stats, max_alt=100) if sat_col_only(mem21_ext(st), sp)]
        nbs.extend(nbs_on)
        nbs.extend(gen_se_ext21(cur["state"], sp))
        nbs.extend(gen_dm_ext21(cur["state"], sp))
        recs1 = ledger.eval_batch([(st, f"472_2h1:{sp['name']}") for st in nbs])
        enrich(recs1, triples)
        valid1 = [r for r in recs1 if r["hash"] != cur["hash"] and sat_col_only(r["m21"], sp)]
        feas1 = [r for r in valid1 if sat_472(r, sp)]
        cert["hop1Evaluated"] = len(valid1)
        if feas1:
            b1 = min(feas1, key=lambda r: obj_v(r, sp))
            cert["hop1RunnerUpDelta"] = round(obj_v(b1, sp) - obj_v(cur, sp), 6)
            if obj_v(b1, sp) < obj_v(cur, sp) - 1e-7:
                cur = b1
                imp += 1
                continue

        by_raw = sorted(valid1, key=lambda r: obj_v(r, sp))[: top_k_near // 2]
        by_pen = sorted(valid1, key=lambda r: pen_472(r, sp))[: top_k_near // 2]
        on_h = {state_hash(canonicalize_state(st)) for st in nbs_on}
        by_on = sorted([r for r in valid1 if r["hash"] in on_h], key=lambda r: pen_472(r, sp))[:10]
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
        print(f"    [2-hop verify] {sp['name']} ({cur['hash'][:8]} {obj_v(cur, sp):.6f}): testing {len(cand2_list)} pairs...", flush=True)
        r2s = ledger.eval_batch([(st, f"472_2h2:{sp['name']}") for st in cand2_list])
        enrich(r2s, triples)
        feas2 = [r for r in r2s if r["hash"] != cur["hash"] and sat_472(r, sp)]
        cert["hop2Evaluated"] = len(r2s)
        if feas2:
            b2 = min(feas2, key=lambda r: obj_v(r, sp))
            cert["hop2RunnerUpDelta"] = round(obj_v(b2, sp) - obj_v(cur, sp), 6)
            if obj_v(b2, sp) < obj_v(cur, sp) - 1e-7:
                print(
                    f"    [2-HOP BREAKTHROUGH!] {sp['name']}: {obj_v(cur, sp):.6f} -> {obj_v(b2, sp):.6f} "
                    f"(1x={b2['score1x']:.6f}, 5x={b2['scenarios']['5']:.4f}, B={b2['buckets']}, LP4={100*b2['ergonomics']['lpPeak4']:.2f}%, RP4={100*b2['ergonomics']['rpPeak4']:.2f}%)",
                    flush=True,
                )
                cur = b2
                imp += 1
                continue
        return cur, True, imp, cert
    return cur, False, imp, cert


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=20.0)
    parser.add_argument("--workers", type=int, default=14)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()

    t0 = time.monotonic()
    total_s = args.budget_minutes * 60.0
    dl_s2 = t0 + total_s * 0.30
    dl_s3 = t0 + total_s * 0.50
    dl_s4 = t0 + total_s * 0.94

    rng = random.Random(2026122401)
    stats = load_syllable_stats()
    triples = stats["sylTriples"]
    rstats = load_rhyme_collision_stats()

    seeds = build_seeds_472(stats, rstats, smoke=args.smoke)
    print(f"=== Exhaustive 472c3258 Deep Push & 2-Hop Closure (6/8 same-col WSX4+RF+QZ) | budget={args.budget_minutes:.1f}m | seeds={len(seeds)} ===", flush=True)

    pool = WorkerPool(n_workers=args.workers)
    ledger = EvalLedger(pool)
    bests: dict[str, dict] = {}
    closed: dict[str, bool] = {}
    certs: dict[str, dict] = {}

    def absorb(recs: list[dict]):
        enrich(recs, triples)
        for r in recs:
            for sp in SPECS_472:
                if sat_472(r, sp):
                    nm = sp["name"]
                    if nm not in bests or obj_v(r, sp) < obj_v(bests[nm], sp) - 1e-7:
                        bests[nm] = r
                        closed[nm] = False

    def print_board(title: str):
        print(f"\n--- {title} (evals={ledger.new_evals}, t={time.monotonic()-t0:.1f}s) ---", flush=True)
        for sp in SPECS_472:
            nm = sp["name"]
            if nm in bests:
                r = bests[nm]
                m, e = r["m21"], r["ergonomics"]
                cf = "[C]" if closed.get(nm) else "   "
                print(
                    f"  {nm:16s} {r['hash'][:8]} {m['sameColTotal']}/8 D{m['D']}/r{m['rules']} M={m['lower']}/{m['guard']} B={r['buckets']} | "
                    f"1x={r['score1x']:.6f} 5x={r['scenarios']['5']:.4f} | LP4={100*e['lpPeak4']:5.2f}% RP4={100*e['rpPeak4']:4.2f}% H5={100*e['homeQ5']:5.2f}% SFBc={100*e['sfbChar']:4.2f}% {cf} | {onset_summary(r['state']['firstKeys'])}",
                    flush=True,
                )

    try:
        recs = ledger.eval_batch(seeds)
        absorb(recs)
        print_board("After Stage 1 (Seed + Onset Sweep)")

        print(f"\n[Stage 2] Multi-start sd_472 across all 3 tracks...", flush=True)
        rem_p = sum(s["priority"] for s in SPECS_472)
        for sp in SPECS_472:
            nm = sp["name"]
            rem = dl_s2 - time.monotonic()
            if rem <= 4.0:
                break
            alloc = rem * (sp["priority"] / max(1, rem_p))
            rem_p -= sp["priority"]
            cands = [r for r in ledger.records.values() if sat_col_only(r["m21"], sp)]
            cands.sort(key=lambda r: obj_v(r, sp) if sat_472(r, sp) else pen_472(r, sp))
            picked = []
            seen_sig = set()
            if nm in bests:
                picked.append(bests[nm])
                seen_sig.add((onset_summary(bests[nm]["state"]["firstKeys"]), tuple(bests[nm]["state"]["partition"])))
            ks = 1 if args.smoke else 5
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
                res, cl = sd_472(ledger, sr, sp, stats, min(dl_s2, time.monotonic() + per), max_rounds=24, max_alt_onset=90)
                absorb([res])
                print(f"  [S2] {nm:16s} #{idx+1}: {obj_v(sr, sp):.6f} -> {obj_v(res, sp):.6f} (1x={res['score1x']:.6f}, 5x={res['scenarios']['5']:.4f}, LP4={100*res['ergonomics']['lpPeak4']:.2f}%, RP4={100*res['ergonomics']['rpPeak4']:.2f}%, cl1={cl})", flush=True)
        absorb(list(ledger.records.values()))
        print_board("After Stage 2 (Multi-Start Steepest Descent)")

        print(f"\n[Stage 3] Multi-kick ILS...", flush=True)
        rem_p = sum(s["priority"] for s in SPECS_472 if s["name"] in bests)
        for sp in SPECS_472:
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
            while time.monotonic() < tr_dl - 2.0 and kicks < (1 if args.smoke else 5):
                kicks += 1
                kicked = perturb_ext(bests[nm]["state"], sp, rng, kicks=2 + (kicks % 3))
                kr = ledger.eval_batch([(kicked, f"472_ils:{nm}")])[0]
                ri, _ = sd_472(ledger, kr, sp, stats, tr_dl, max_rounds=18, max_alt_onset=80)
                absorb([ri])
        absorb(list(ledger.records.values()))
        print_board("After Stage 3 (ILS)")

        print(f"\n[Stage 4] EXHAUSTIVE 2-hop closure (`[C]`) on all 3 tracks...", flush=True)
        rem_p = sum(s["priority"] for s in SPECS_472 if s["name"] in bests)
        for sp in SPECS_472:
            nm = sp["name"]
            if nm not in bests:
                continue
            rem = dl_s4 - time.monotonic()
            if rem <= 4.0:
                break
            alloc = rem * (sp["priority"] / max(1, rem_p))
            rem_p -= sp["priority"]
            before = obj_v(bests[nm], sp)
            cur, is_cl, n_imp, cinfo = two_hop_472(
                ledger, bests[nm], sp, stats, min(dl_s4, time.monotonic() + alloc),
                top_k_near=12 if args.smoke else 44,
                max_pairs=100 if args.smoke else 1200,
            )
            absorb([cur])
            certs[nm] = cinfo
            if cur["hash"] == bests[nm]["hash"] and is_cl:
                closed[nm] = True
            print(f"  [S4] {nm:16s}: {before:.6f} -> {obj_v(bests[nm], sp):.6f} (imp={n_imp}, closed={closed.get(nm, False)}, cert={cinfo})", flush=True)
        absorb(list(ledger.records.values()))
        print_board("FINAL 472c3258 CLOSURE FRONTIER")
    finally:
        pool.close()

    if args.smoke:
        print(f"\n[SMOKE TEST PASSED] totalEvaluated={ledger.new_evals}, elapsed={time.monotonic()-t0:.1f}s", flush=True)
        return

    finalist_map: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in SPECS_472:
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
        "version": "toned-2121-472c-closure-frontier-ckt61-v7-v1",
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
    OUT_472C.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf8")
    print(f"\n=== Saved {OUT_472C} ({len(entries)} unique finalists, {ledger.new_evals} evals, {(time.monotonic()-t0)/60:.1f}m) ===", flush=True)
    for e in entries:
        m, eg, f, v = e["m21"], e["ergonomics"], e["frozen"], e["latestUpstreamV5"]
        cl = "C" if e["closed"] else "."
        print(
            f"  [{cl}] {','.join(e['tracks']):32s} ({e['hash'][:8]}) {m['sameColTotal']}/8 D{m['D']}/r{m['rules']} M={m['lower']}/{m['guard']} B={e['occupiedBuckets']}/441 | "
            f"1x={f['score1x']:.6f} 5x={f['scenarios']['5']:.4f} v5={v['score1x']:.6f} | "
            f"LP4={100*eg['lpPeak4']:5.2f}% RP4={100*eg['rpPeak4']:4.2f}% LI4={100*eg['liPeak4']:5.2f}% RI4={100*eg['riPeak4']:5.2f}% H5={100*eg['homeQ5']:5.2f}% SFBc={100*eg['sfbChar']:4.2f}% | {e['onset']}",
            flush=True,
        )
        print(f"      cert={e['closureCertificate']}")
        print(e["diagram"])
        print()


if __name__ == "__main__":
    main()
