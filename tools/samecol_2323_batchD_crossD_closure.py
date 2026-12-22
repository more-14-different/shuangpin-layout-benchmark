"""Batch D (12h Adaptive Campaign): Cross-D Pollination + Soft-Ergo/Soft-Rule Tunneling
+ Exhaustive two_hop_lowrule Closure across ALL D=0 / D=1 / D=2 G=9 (usedRows=[7,9,7]) Flagships
+ Scientific r=3 -> r=4 -> r=5 Saturation Probe!

Goals:
  1. Cross-pollinate best r=3 & r=4 (groupKeys, partition) layouts across D=0, D=1, D=2 onsets.
  2. Push still-improving champions (d0_m13_unr 8.8325, d0_m13_b500 8.8371, d0_m12_lp905 8.8995,
     d1_m14_all4_rp55 8.9499, d2_m15_dual_pinky 8.9754, d2_m15_b500_rp55 8.9331, d2_m15_rp45 8.9982,
     d2_m15_all4_rp45 9.0117 -> try to break < 9.00 via soft-RP tunneling!)
  3. Certify EVERY unified D=0 / D=1 / D=2 flagship track with exhaustive 2-hop + singleton_exchange
     + dual_merge_rewire closure [C]!
  4. Probe r=5 (M=15/19 at D=1 rp55; M=16/20 at D=2 all4_rp45) to quantify exact r=3->4->5 ROI.
"""
from __future__ import annotations

import argparse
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
)
from samecol_2323_lowrule_lib import (
    generate_singleton_exchange_neighbors,
    pen_lowrule_spec,
    perturb_lowrule,
    sat_ext_family,
    sat_lowrule_spec,
    sd_lowrule,
    two_hop_lowrule,
    _gen_rhyme_ext,
)

BATCH_A_JSON = ROOT / "research/config/toned-2323-g9-lowrule-d0-frontier.json"
BATCH_B_JSON = ROOT / "research/config/toned-2323-g9-lowrule-d1-frontier.json"
BATCH_C_JSON = ROOT / "research/config/toned-2323-g9-lowrule-d2-frontier.json"
OUT_BATCH_D = ROOT / "research/config/toned-2323-g9-lowrule-d0-d1-d2-unified-frontier.json"
CKPT_D = CACHE / "batchD_unified_ckpt.json"

SPECS_D: list[dict[str, Any]] = [
    # --- D=0 G=9 Flagships (6 tracks) ---
    {"name": "d0_m12_unr",        "d": 0, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 1.0,    "max_lower": 12, "min_buckets": 0,   "priority": 2},
    {"name": "d0_m12_b505",       "d": 0, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 1.0,    "max_lower": 12, "min_buckets": 505, "priority": 1},
    {"name": "d0_m12_b509",       "d": 0, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 1.0,    "max_lower": 12, "min_buckets": 509, "priority": 2},
    {"name": "d0_m12_lp905",      "d": 0, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 1.0,    "lp_cap": 0.0905, "max_lower": 12, "min_buckets": 0, "priority": 2},
    {"name": "d0_m13_unr",        "d": 0, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 1.0,    "max_lower": 13, "min_buckets": 0,   "priority": 3},
    {"name": "d0_m13_b500",       "d": 0, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 1.0,    "max_lower": 13, "min_buckets": 500, "priority": 3},
    {"name": "d0_m13_lp905",      "d": 0, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 1.0,    "lp_cap": 0.0905, "max_lower": 13, "min_buckets": 0, "priority": 2},
    # --- D=1 G=9 Ergonomic Flagships (5 tracks) ---
    {"name": "d1_m13_rp75",       "d": 1, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 13, "min_buckets": 0,   "priority": 2},
    {"name": "d1_m13_dual_rp75",  "d": 1, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0750, "lp_cap": 0.0905, "max_lower": 13, "min_buckets": 0, "priority": 2},
    {"name": "d1_m14_rp75",       "d": 1, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 14, "min_buckets": 0,   "priority": 2},
    {"name": "d1_m14_5col_rp55",  "d": 1, "family": "wsx4_pcol", "g": 9, "max_merges": 4, "rp_cap": 0.0550, "max_lower": 14, "min_buckets": 0,   "priority": 2},
    {"name": "d1_m14_all4_rp55",  "d": 1, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0550, "lp_cap": 0.0905, "li_cap": 0.2295, "ri_cap": 0.2625, "max_lower": 14, "min_buckets": 0, "priority": 3},
    # --- D=2 G=9 Ergonomic Flagships (7 tracks) ---
    {"name": "d2_m14_rp75",       "d": 2, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 14, "min_buckets": 0,   "priority": 2},
    {"name": "d2_m14_rp55",       "d": 2, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0550, "max_lower": 14, "min_buckets": 0,   "priority": 2},
    {"name": "d2_m15_rp75",       "d": 2, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 15, "min_buckets": 0,   "priority": 2},
    {"name": "d2_m15_rp55",       "d": 2, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0550, "max_lower": 15, "min_buckets": 0,   "priority": 2},
    {"name": "d2_m15_b500_rp55",  "d": 2, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0550, "max_lower": 15, "min_buckets": 500, "priority": 3},
    {"name": "d2_m15_dual_pinky", "d": 2, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0500, "lp_cap": 0.0820, "max_lower": 15, "min_buckets": 0, "priority": 3},
    {"name": "d2_m15_rp45",       "d": 2, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0450, "max_lower": 15, "min_buckets": 0,   "priority": 3},
    {"name": "d2_m15_all4_rp45",  "d": 2, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0450, "lp_cap": 0.0905, "li_cap": 0.2295, "ri_cap": 0.2625, "max_lower": 15, "min_buckets": 0, "priority": 3},
    # --- r=5 Saturation Probes (2 scientific benchmark tracks) ---
    {"name": "probe_d1_r5_rp55",  "d": 1, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0550, "max_lower": 15, "min_buckets": 0,   "priority": 1},
    {"name": "probe_d2_r5_all4",  "d": 2, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0450, "lp_cap": 0.0905, "li_cap": 0.2295, "ri_cap": 0.2625, "max_lower": 16, "min_buckets": 0, "priority": 1},
]
SPEC_MAP = {s["name"]: s for s in SPECS_D}


def singleton_sig(st: dict) -> tuple[int, ...]:
    pt = st["partition"]
    return tuple(sorted(i for i in range(18) if pt.count(pt[i]) == 1))


def build_crossD_seeds(smoke: bool = False) -> list[tuple[dict, str]]:
    seeds: list[tuple[dict, str]] = []
    onsets_by_d: dict[int, list[list[str]]] = {0: [], 1: [], 2: []}
    rhymes_r3: list[tuple[list[list[str]], list[int], str]] = []
    rhymes_r4: list[tuple[list[list[str]], list[int], str]] = []
    seen_rh: set[str] = set()

    for fn, tag in ((BATCH_A_JSON, "A"), (BATCH_B_JSON, "B"), (BATCH_C_JSON, "C")):
        if not fn.exists():
            continue
        data = json.loads(fn.read_text(encoding="utf8"))
        for fin in data.get("finalists", []):
            st = fin["state"]
            m = fin["memory"]
            d = m["D"]
            seeds.append((st, f"orig_{tag}:{fin['hash'][:6]}"))
            if st["firstKeys"] not in onsets_by_d[d]:
                onsets_by_d[d].append(st["firstKeys"])
            rh_sig = json.dumps({"gk": st["groupKeys"], "pt": st["partition"]})
            if rh_sig not in seen_rh:
                seen_rh.add(rh_sig)
                if m["rules"] <= 3:
                    rhymes_r3.append((st["groupKeys"], st["partition"], f"{tag}_{fin['hash'][:6]}"))
                elif m["rules"] == 4:
                    rhymes_r4.append((st["groupKeys"], st["partition"], f"{tag}_{fin['hash'][:6]}"))

    # Cross-pollinate every unique onset of D=0/1/2 with every distinct r=3 & r=4 rhyme!
    max_o = 2 if smoke else 10
    max_r = 3 if smoke else 16
    for d_val in (0, 1, 2):
        for o_idx, fk in enumerate(onsets_by_d[d_val][:max_o]):
            for gk, pt, rtag in (rhymes_r3[:max_r] + rhymes_r4[:max_r]):
                st = canonicalize_state({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": list(pt)})
                mm = memory_2323(st)
                if mm["valid"] and mm["D"] == d_val and mm["g"] == 9 and mm["usedRows"] == [7, 9, 7]:
                    seeds.append((st, f"xpol_d{d_val}_o{o_idx}_{rtag}"))

    dedup: dict[str, tuple[dict, str]] = {}
    for st, tag in seeds:
        st_c = canonicalize_state(st)
        h = state_hash(st_c)
        if h not in dedup:
            dedup[h] = (st_c, tag)
    return list(dedup.values())


def soft_ergo_and_rule_tunnel(
    ledger: EvalLedger,
    start_rec: dict,
    sp: dict,
    stats: dict,
    deadline: float,
    beam_width: int = 6,
) -> dict:
    """Dual barrier-crossing tunnel:
    - Relaxes BOTH `max_lower` by +1 AND `rp_cap` by +0.008 (if rp_cap < 1.0) for 1 step,
      then snaps back into exact feasibility (`lower <= max_lower` & `rpPeak4 <= rp_cap` & all caps)
      and runs `sd_lowrule`!
    """
    triples = stats["sylTriples"]
    d_val = sp["d"]
    target_lower = sp["max_lower"]
    best = start_rec

    nbs1 = _gen_rhyme_ext(start_rec["state"], sp["family"], sp["max_merges"])
    r_up = [
        st for st in nbs1
        if (m := memory_2323(st))["valid"] and m["D"] == d_val and m["usedRows"] == [7, 9, 7] and m["lower"] <= target_lower + 1
    ]
    if not r_up or time.monotonic() >= deadline:
        return best

    r1_recs = ledger.eval_batch([(st, f"d_tun_up:{sp['name']}") for st in r_up])
    sp_relax = {**sp, "max_lower": target_lower + 1}
    if sp["rp_cap"] < 0.99:
        sp_relax["rp_cap"] = sp["rp_cap"] + 0.008
    if "lp_cap" in sp:
        sp_relax["lp_cap"] = sp["lp_cap"] + 0.005

    # Pick diverse stepping stones (preferring ones that escaped the starting singleton_sig or lowered score!)
    r1_recs.sort(key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp_relax, triples) else pen_lowrule_spec(r, sp_relax, triples))
    stones: list[dict] = []
    for r in r1_recs:
        if r["hash"] != start_rec["hash"]:
            stones.append(r)
        if len(stones) >= beam_width:
            break

    snap_cands: dict[str, dict] = {}
    for stone in stones:
        if time.monotonic() >= deadline:
            break
        nbs2 = _gen_rhyme_ext(stone["state"], sp["family"], sp["max_merges"], max_lower=target_lower, require_797=True)
        nbs2.extend(generate_singleton_exchange_neighbors(stone["state"], sp["family"], sp["max_merges"], target_lower, d_val))
        for st in nbs2:
            h = state_hash(st)
            if h != start_rec["hash"] and h not in snap_cands:
                snap_cands[h] = st

    if not snap_cands or time.monotonic() >= deadline:
        return best

    snap_recs = ledger.eval_batch([(st, f"d_tun_dn:{sp['name']}") for st in list(snap_cands.values())[:420]])
    snap_recs.sort(key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp, triples) else pen_lowrule_spec(r, sp, triples))
    chosen: list[dict] = []
    seen_sig = {singleton_sig(start_rec["state"])}
    for r in snap_recs:
        sig = singleton_sig(r["state"])
        if sig not in seen_sig or len(chosen) == 0:
            chosen.append(r)
            seen_sig.add(sig)
        if len(chosen) >= 2:
            break

    for ch in chosen:
        if time.monotonic() >= deadline:
            break
        res, _ = sd_lowrule(ledger, ch, sp, stats, deadline, max_rounds=16, max_alt_onset=45 if d_val >= 1 else 0)
        if sat_lowrule_spec(res, sp, triples) and res["score1x"] < best["score1x"] - 1e-7:
            print(
                f"    [DUAL-TUNNEL WIN!] {sp['name']}: {best['score1x']:.6f} -> {res['score1x']:.6f} (B={occupied_buckets(res['state'], triples)}, LP4={100*res['ergonomics']['lpPeak4']:.2f}%, RP4={100*res['ergonomics']['rpPeak4']:.2f}%)",
                flush=True,
            )
            best = res
    return best


def save_ckpt(bests: dict[str, dict], closed: dict[str, bool], ledger: EvalLedger, stage: str, elapsed: float):
    payload = {
        "stage": stage,
        "elapsedSeconds": round(elapsed, 1),
        "totalEvaluated": ledger.new_evals,
        "tracks": {
            nm: {
                "hash": r["hash"],
                "score1x": r["score1x"],
                "buckets": r.get("buckets"),
                "memory": r["memory"],
                "ergonomics": r["ergonomics"],
                "closed": closed.get(nm, False),
                "state": r["state"],
            }
            for nm, r in bests.items()
        },
    }
    CKPT_D.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=145.0)
    parser.add_argument("--workers", type=int, default=14)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()

    t0 = time.monotonic()
    total_s = args.budget_minutes * 60.0
    dl_tunnel = t0 + total_s * 0.46
    dl_2hop = t0 + total_s * 0.94

    rng = random.Random(2026122240)
    stats = load_syllable_stats()
    triples = stats["sylTriples"]

    seeds = build_crossD_seeds(smoke=args.smoke)
    print(
        f"=== Batch D: Cross-D Pollination + Soft Tunneling + Exhaustive 2-Hop Closure | budget={args.budget_minutes:.1f}m | workers={args.workers} | seeds={len(seeds)} ===",
        flush=True,
    )

    pool = WorkerPool(n_workers=args.workers)
    ledger = EvalLedger(pool)
    bests: dict[str, dict] = {}
    closed: dict[str, bool] = {}

    def absorb(recs: list[dict]):
        for r in recs:
            if "buckets" not in r:
                r["buckets"] = occupied_buckets(r["state"], triples)
            for sp in SPECS_D:
                if sat_lowrule_spec(r, sp, triples):
                    nm = sp["name"]
                    if nm not in bests or r["score1x"] < bests[nm]["score1x"] - 1e-7:
                        bests[nm] = r
                        closed[nm] = False

    def print_board(title: str):
        print(f"\n--- {title} (evals={ledger.new_evals}, t={time.monotonic()-t0:.1f}s) ---", flush=True)
        for sp in SPECS_D:
            nm = sp["name"]
            if nm in bests:
                r = bests[nm]
                m, e = r["memory"], r["ergonomics"]
                cflag = "[C]" if closed.get(nm) else "   "
                print(
                    f"  {nm:18s} {r['hash'][:8]} D={m['D']} M={m['lower']:2d}/{m['guard']:2d} B={r['buckets']:3d}/529 1x={r['score1x']:.6f} LP4={100*e['lpPeak4']:4.2f}% RP4={100*e['rpPeak4']:5.2f}% LI4={100*e['liPeak4']:4.2f}% RI4={100*e['riPeak4']:4.2f}% {cflag}",
                    flush=True,
                )
            else:
                print(f"  {nm:18s} (none yet)", flush=True)

    try:
        # ===== Stage D1: Cross-D Pollination Evaluation =====
        recs = ledger.eval_batch(seeds)
        absorb(recs)
        print_board("After Stage D1 (Cross-D Pollination)")
        save_ckpt(bests, closed, ledger, "D1", time.monotonic() - t0)

        # ===== Stage D2: Soft-Ergo/Soft-Rule Tunneling + ILS + r=5 Probes =====
        print(f"\n[Stage D2] Dual soft-tunneling + r=5 probes + ILS across unified flagships...", flush=True)
        ordered = sorted(SPECS_D, key=lambda s: s["priority"], reverse=True)
        rem_p = sum(s["priority"] for s in ordered)
        for sp in ordered:
            nm = sp["name"]
            if nm not in bests:
                rem_p -= sp["priority"]
                continue
            rem_s = dl_tunnel - time.monotonic()
            if rem_s <= 5.0:
                break
            alloc_s = rem_s * (sp["priority"] / max(1, rem_p))
            rem_p -= sp["priority"]
            tr_dl = min(dl_tunnel, time.monotonic() + alloc_s)

            # For r=5 probes, first run sd_lowrule directly from best r=4 seed allowing r=5!
            if nm.startswith("probe_"):
                res_p, _ = sd_lowrule(ledger, bests[nm], sp, stats, tr_dl, max_rounds=22, max_alt_onset=45)
                absorb([res_p])
                print(f"  [D2-PROBE] {nm:18s}: best={bests[nm]['score1x']:.6f} M={bests[nm]['memory']['lower']}/{bests[nm]['memory']['guard']} B={bests[nm]['buckets']}", flush=True)
                continue

            # For d2_m15_all4_rp45, ALSO try descending directly from d2_m15_dual_pinky (8.9754, LP4=8.20%, RP4=4.91%)!
            if nm == "d2_m15_all4_rp45" and "d2_m15_dual_pinky" in bests and time.monotonic() < tr_dl - 5.0:
                r_dp, _ = sd_lowrule(ledger, bests["d2_m15_dual_pinky"], sp, stats, min(tr_dl, time.monotonic() + alloc_s * 0.35), max_rounds=16, max_alt_onset=45)
                absorb([r_dp])
                if "d2_m15_rp45" in bests and time.monotonic() < tr_dl - 5.0:
                    r_45, _ = sd_lowrule(ledger, bests["d2_m15_rp45"], sp, stats, min(tr_dl, time.monotonic() + alloc_s * 0.30), max_rounds=16, max_alt_onset=45)
                    absorb([r_45])

            # Dual soft-rule + soft-ergo tunneling!
            res_t = soft_ergo_and_rule_tunnel(ledger, bests[nm], sp, stats, min(tr_dl, time.monotonic() + alloc_s * 0.55), beam_width=2 if args.smoke else 7)
            absorb([res_t])

            # Multi-kick ILS
            kicks = 0
            while time.monotonic() < tr_dl - 2.0 and kicks < (1 if args.smoke else 3):
                kicks += 1
                kicked = perturb_lowrule(bests[nm]["state"], sp["family"], sp["max_merges"], sp["max_lower"], sp["d"], rng, kicks=2 + (kicks % 2))
                kr = ledger.eval_batch([(kicked, f"d_ils:{nm}")])[0]
                ri, _ = sd_lowrule(ledger, kr, sp, stats, tr_dl, max_rounds=14, max_alt_onset=35 if sp["d"] >= 1 else 0)
                absorb([ri])

            r = bests[nm]
            print(f"  [D2] {nm:18s}: best={r['score1x']:.6f} B={r['buckets']} LP4={100*r['ergonomics']['lpPeak4']:.2f}% RP4={100*r['ergonomics']['rpPeak4']:.2f}% ({kicks} kicks)", flush=True)

        absorb(list(ledger.records.values()))
        print_board("After Stage D2 (Cross-D Tunneling + Probes)")
        save_ckpt(bests, closed, ledger, "D2", time.monotonic() - t0)

        # ===== Stage D3: Exhaustive 2-Hop + singleton_exchange + dual_rewire Closure on ALL Flagships =====
        print(f"\n[Stage D3] Exhaustive two_hop_lowrule closure on ALL unified flagships (pass 1 & pass 2)...", flush=True)
        # Run up to 2 passes so any track that improved in pass 1 gets re-closed in pass 2!
        for pass_idx in (1, 2):
            unclosed = [sp for sp in ordered if sp["name"] in bests and not closed.get(sp["name"], False)]
            if not unclosed or time.monotonic() >= dl_2hop - 5.0:
                break
            rem_p = sum(s["priority"] for s in unclosed)
            for sp in unclosed:
                nm = sp["name"]
                rem_s = dl_2hop - time.monotonic()
                if rem_s <= 4.0:
                    break
                alloc_s = rem_s * (sp["priority"] / max(1, rem_p))
                rem_p -= sp["priority"]
                before = bests[nm]["score1x"]
                cur, is_cl, n_imp = two_hop_lowrule(ledger, bests[nm], sp, stats, min(dl_2hop, time.monotonic() + alloc_s), top_k_near=12 if args.smoke else 28)
                absorb([cur])
                if cur["hash"] == bests[nm]["hash"] and is_cl:
                    closed[nm] = True
                print(
                    f"  [D3-p{pass_idx}] {nm:18s}: {before:.6f} -> {bests[nm]['score1x']:.6f} (imp={n_imp}, closed={closed.get(nm, False)}, B={bests[nm]['buckets']})",
                    flush=True,
                )
            save_ckpt(bests, closed, ledger, f"D3_p{pass_idx}", time.monotonic() - t0)

        absorb(list(ledger.records.values()))
        print_board("FINAL Batch D Unified Board (before frozen+v5 audit)")
    finally:
        pool.close()

    if args.smoke:
        print(f"\n[SMOKE TEST PASSED] totalEvaluated={ledger.new_evals}, elapsed={time.monotonic()-t0:.1f}s", flush=True)
        return

    print("\n[Audit] Verifying ALL Batch D unified finalists on frozen (e37cbcfe) + latest local upstream v5...", flush=True)
    finalist_map: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in SPECS_D:
        nm = sp["name"]
        if nm not in bests:
            continue
        r = bests[nm]
        h = r["hash"]
        if h not in finalist_map:
            finalist_map[h] = ([], r, False)
        labels, rec0, cl0 = finalist_map[h]
        labels.append(nm)
        finalist_map[h] = (labels, rec0, cl0 or closed.get(nm, False))

    liandao, audited_entries = audit_finalists_frozen_and_v5(finalist_map, triples, n_workers=min(args.workers, 10))
    out = {
        "version": "toned-2323-g9-lowrule-d0-d1-d2-unified-ckt61-v7-v1",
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
        "baselineLiandao": liandao,
        "totalEvaluated": ledger.new_evals,
        "elapsedSeconds": round(time.monotonic() - t0, 1),
        "finalists": audited_entries,
    }
    OUT_BATCH_D.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf8")
    print(f"\nSaved {OUT_BATCH_D} ({len(out['finalists'])} unique finalists, {ledger.new_evals} evals, {(time.monotonic()-t0)/60:.1f}m)!", flush=True)


if __name__ == "__main__":
    main()
