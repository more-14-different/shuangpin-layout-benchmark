"""Batch A (12h Adaptive Campaign): Deep D=0 G=9 full-saturation (usedRows=[7,9,7])
M=12/18 (r=3) & M=13/18 (r=4) global phonological basin sweep + atomic singleton_exchange
+ dual_merge_rewire + soft-rule tunneling (r -> r+1 -> r) + exhaustive 2-hop closure.

Targets to beat (or scientifically certify as saturated at D=0):
  - D=0 G=9 M=12/18 (r=3): 1892e84a (8.906440, B=503/529, not yet closed!)
    & B>=505: 31cd1035 (8.930187, B=505) & B=509: de98c941 (8.933677, B=509)
  - D=0 G=9 M=13/18 (r=4): bef89299 (8.847943, B=499/529, 2-hop closed without singleton_exchange)
    & B>=500/LP4<=9.05%: a786a3be (8.872894, B=503, LP4=8.99%)
"""
from __future__ import annotations

import argparse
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
    load_syllable_stats,
    occupied_buckets,
    onset_summary,
)
from samecol_2323_lowrule_lib import (
    EXT_FAMILIES,
    discover_globally_optimal_lowrule_partitions,
    generate_dual_merge_rewire_neighbors,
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

PUSH_JSON = ROOT / "research/config/toned-2323-g9-m12-m13-push-ckt61-v7-frontier.json"
SAT_JSON = ROOT / "research/config/toned-2323-g9-saturated-lowm-ckt61-v7-frontier.json"
OUT_BATCH_A = ROOT / "research/config/toned-2323-g9-lowrule-d0-frontier.json"
CKPT_A = CACHE / "batchA_d0_lowrule_ckpt.json"

SPECS_A: list[dict[str, Any]] = [
    # --- Line 1: D=0 G=9 r=3 (M=12/18) ---
    {"name": "d0_m12_unr",   "d": 0, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 1.0,    "max_lower": 12, "min_buckets": 0,   "priority": 3},
    {"name": "d0_m12_b505",  "d": 0, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 1.0,    "max_lower": 12, "min_buckets": 505, "priority": 2},
    {"name": "d0_m12_b509",  "d": 0, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 1.0,    "max_lower": 12, "min_buckets": 509, "priority": 1},
    {"name": "d0_m12_lp905", "d": 0, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 1.0,    "max_lower": 12, "min_buckets": 0,   "lp_cap": 0.0905, "priority": 2},
    {"name": "d0_m12_rp75",  "d": 0, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 12, "min_buckets": 0,   "priority": 2},
    {"name": "d0_m12_wsz4",  "d": 0, "family": "wsz4",         "g": 9, "max_merges": 4, "rp_cap": 1.0,    "max_lower": 12, "min_buckets": 0,   "priority": 1},
    {"name": "d0_m12_5col",  "d": 0, "family": "wsx4_pcol",    "g": 9, "max_merges": 4, "rp_cap": 1.0,    "max_lower": 12, "min_buckets": 0,   "priority": 1},
    # --- Line 2: D=0 G=9 r=4 (M=13/18) ---
    {"name": "d0_m13_unr",   "d": 0, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 1.0,    "max_lower": 13, "min_buckets": 0,   "priority": 3},
    {"name": "d0_m13_b500",  "d": 0, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 1.0,    "max_lower": 13, "min_buckets": 500, "priority": 2},
    {"name": "d0_m13_lp905", "d": 0, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 1.0,    "max_lower": 13, "min_buckets": 0,   "lp_cap": 0.0905, "priority": 2},
    {"name": "d0_m13_rp75",  "d": 0, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 13, "min_buckets": 0,   "priority": 2},
    {"name": "d0_m13_wsz4",  "d": 0, "family": "wsz4",         "g": 9, "max_merges": 4, "rp_cap": 1.0,    "max_lower": 13, "min_buckets": 0,   "priority": 1},
    {"name": "d0_m13_6col",  "d": 0, "family": "vsplit5_pcol", "g": 9, "max_merges": 4, "rp_cap": 1.0,    "max_lower": 13, "min_buckets": 0,   "priority": 2},
]
SPEC_MAP = {s["name"]: s for s in SPECS_A}

# Pre-verified G=9 usedRows=[7,9,7] merges=4 templates across column families,
# WITH their ergonomic slot priority order (best index/middle slots first, pinky slots last!)
# Upper(7): Q W E R T Y P | Home(9): S D F G H J K L ; | Lower(7): Z X C B N M /
GK_TEMPLATES: list[tuple[str, list[list[str]], list[int]]] = [
    # 1. wsx4 flagship (from 1892e84a / bef89299 style):
    #    0:WSX, 1:EDC, 2:TGB, 3:YHN, 4:QLZ, 5:RK/, 6:RJM, 7:RFB, 8:P;N  (merges: R(x3->2), B, N -> wait: R used 3x = 2 merges! Check!)
    # Let's define exact merges=4 templates:
    # A. wsx4_a: Upper [W,E,T,Y,Q,R,P,R,P] (2 merges: R,P), Home [S,D,G,H,L,F,K,J,;], Lower [X,C,B,N,Z,M,/,B,N] (2 merges: B,N)
    (
        "wsx4_a",
        [
            ["W", "E", "T", "Y", "Q", "R", "P", "R", "P"],
            ["S", "D", "G", "H", "L", "F", "K", "J", ";"],
            ["X", "C", "B", "N", "Z", "M", "/", "B", "N"],
        ],
        # Best-to-worst ergonomic slots: 7(RJB), 5(RFM), 2(TGB), 3(YHN), 1(EDC), 0(WSX), 8(P;N), 6(PK/), 4(QLZ)
        [7, 5, 2, 3, 1, 0, 8, 6, 4],
    ),
    # B. wsx4_b (low-LP/RP variant: W merges instead of P, B & M merge on lower):
    #    Upper [W,E,T,Y,Q,R,W,R,P] (W,R), Home [S,D,G,H,L,F,J,K,;], Lower [X,C,B,N,Z,B,M,M,/] (B,M)
    (
        "wsx4_b",
        [
            ["W", "E", "T", "Y", "Q", "R", "W", "R", "P"],
            ["S", "D", "G", "H", "L", "F", "J", "K", ";"],
            ["X", "C", "B", "N", "Z", "B", "M", "M", "/"],
        ],
        [5, 7, 2, 3, 1, 6, 0, 8, 4],
    ),
    # C. wsx4_pcol (5 full cols: WSX, EDC, TGB, YHN, P;/):
    #    Upper [W,E,T,Y,P,Q,R,R,W] (R,W), Home [S,D,G,H,;,L,F,J,K], Lower [X,C,B,N,/,Z,M,B,N] (B,N)
    (
        "wsx4_pcol",
        [
            ["W", "E", "T", "Y", "P", "Q", "R", "R", "W"],
            ["S", "D", "G", "H", ";", "L", "F", "J", "K"],
            ["X", "C", "B", "N", "/", "Z", "M", "B", "N"],
        ],
        [7, 6, 2, 3, 1, 8, 0, 4, 5],
    ),
    # D. wsz4 (4 full cols: WSZ, EDX, TGB, YHN):
    #    Upper [W,E,T,Y,Q,R,R,P,P] (R,P), Home [S,D,G,H,L,F,J,K,;], Lower [Z,X,B,N,C,M,B,N,/] (B,N)
    (
        "wsz4",
        [
            ["W", "E", "T", "Y", "Q", "R", "R", "P", "P"],
            ["S", "D", "G", "H", "L", "F", "J", "K", ";"],
            ["Z", "X", "B", "N", "C", "M", "B", "N", "/"],
        ],
        [6, 5, 2, 3, 1, 0, 7, 8, 4],
    ),
    # E. vsplit5_pcol (6 full cols: WSZ, EDX, RFC, TGB, YHN, P;/):
    #    Upper [W,E,R,T,Y,P,Q,W,P] (W,P), Home [S,D,F,G,H,;,L,J,K], Lower [Z,X,C,B,N,/,M,B,N] (B,N)
    (
        "vsplit5_pcol",
        [
            ["W", "E", "R", "T", "Y", "P", "Q", "W", "P"],
            ["S", "D", "F", "G", "H", ";", "L", "J", "K"],
            ["Z", "X", "C", "B", "N", "/", "M", "B", "N"],
        ],
        [2, 3, 4, 7, 1, 8, 0, 5, 6],
    ),
]


def singleton_sig(st: dict) -> tuple[int, ...]:
    pt = st["partition"]
    return tuple(sorted(i for i in range(18) if pt.count(pt[i]) == 1))


def map_partition_to_template(
    pt: list[int],
    rf: list[float],
    slot_order: list[int],
    rng: random.Random | None = None,
    jitter: float = 0.0,
) -> list[int]:
    """Frequency-align a 9-group partition to a template's ergonomic slot order
    (highest-frequency groups -> best middle/index columns, lowest -> pinky columns!).
    """
    g_freq = [0.0] * 9
    for r, g in enumerate(pt):
        g_freq[g] += rf[r]
    if rng is not None and jitter > 0.0:
        g_freq = [f * (1.0 + rng.uniform(-jitter, jitter)) for f in g_freq]
    ranked_groups = sorted(range(9), key=lambda g: g_freq[g], reverse=True)
    g_to_slot = {g: slot_order[rank] for rank, g in enumerate(ranked_groups)}
    return [g_to_slot[g] for g in pt]


def build_batchA_seeds(rstats: dict[str, Any], rng: random.Random, smoke: bool = False) -> list[tuple[dict, str]]:
    seeds: list[tuple[dict, str]] = []
    rf = rstats["rootFreq"]

    # 1. Load ALL prior G=9 finalists (push + saturated)
    for fn, tag in ((PUSH_JSON, "prior_push"), (SAT_JSON, "prior_sat")):
        if fn.exists():
            data = json.loads(fn.read_text(encoding="utf8"))
            for fin in data.get("finalists", []):
                if fin["memory"]["D"] == 0 and fin["memory"]["g"] == 9:
                    seeds.append((fin["state"], f"{tag}:{fin['hash']}"))

    # 2. Discover globally optimal low-collision phonological basins via exact 18x18 matrix!
    n_trials = 3000 if smoke else 24000
    top_k = 10 if smoke else 75
    r3_parts = discover_globally_optimal_lowrule_partitions(rstats, g_val=9, target_rules=3, n_trials=n_trials, top_k=top_k, seed=2026122201)
    r4_parts = discover_globally_optimal_lowrule_partitions(rstats, g_val=9, target_rules=4, n_trials=n_trials, top_k=top_k, seed=2026122202)

    # High-value D=0 onsets:
    # Unrestricted speed champions + low-RP4 onsets (moving zh/ch off ; or /!)
    onsets_unr = [
        build_d0_first_keys(";", "/", "E", "C"),
        build_d0_first_keys(";", "/", "E", "R"),
        build_d0_first_keys(";", "/", "E", "P"),
        build_d0_first_keys("/", ";", "E", "C"),
    ]
    onsets_rp75 = [
        build_d0_first_keys("K", "/", "E", ";"),
        build_d0_first_keys("K", ";", "E", "/"),
        build_d0_first_keys("S", "/", "E", ";"),
        build_d0_first_keys("J", "/", "E", ";"),
    ]

    # Map top r=3 and r=4 globally discovered partitions onto all 5 templates!
    for label, parts in (("r3", r3_parts), ("r4", r4_parts)):
        for idx, (_coll, _sig, pt) in enumerate(parts):
            # All 5 templates for top-28 basins, top-2 wsx4 templates for rank 28..75
            tmpls = GK_TEMPLATES if idx < (5 if smoke else 28) else GK_TEMPLATES[:2]
            for tname, gk, slot_ord in tmpls:
                pt_aligned = map_partition_to_template(pt, rf, slot_ord)
                # Unrestricted onsets (2 for top-20, 1 for rest)
                use_onsets = onsets_unr[: (2 if idx < (3 if smoke else 20) else 1)]
                for fk in use_onsets:
                    st = canonicalize_state({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": pt_aligned})
                    if memory_2323(st)["usedRows"] == [7, 9, 7]:
                        seeds.append((st, f"glob_{label}_{tname}_{idx}"))
                # Slight jittered column permutation for top-20 wsx4 basins (escapes slot misalignment!)
                if tname == "wsx4_a" and idx < (3 if smoke else 20):
                    pt_jit = map_partition_to_template(pt, rf, slot_ord, rng=rng, jitter=0.35)
                    st = canonicalize_state({"firstKeys": list(onsets_unr[0]), "groupKeys": [list(r) for r in gk], "partition": pt_jit})
                    if memory_2323(st)["usedRows"] == [7, 9, 7]:
                        seeds.append((st, f"glob_{label}_jit_{idx}"))
                # Low-RP4 seeds for top-18 basins on wsx4_b (low-P merge!)
                if tname in ("wsx4_b", "wsx4_a") and idx < (3 if smoke else 18):
                    for fk in onsets_rp75[: (2 if idx < 8 else 1)]:
                        st = canonicalize_state({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": pt_aligned})
                        if memory_2323(st)["usedRows"] == [7, 9, 7]:
                            seeds.append((st, f"glob_{label}_rp75_{idx}"))

    # Deduplicate before returning
    dedup: dict[str, tuple[dict, str]] = {}
    for st, tag in seeds:
        st_c = canonicalize_state(st)
        h = state_hash(st_c)
        if h not in dedup:
            dedup[h] = (st_c, tag)
    return list(dedup.values())


def soft_rule_tunnel_lowrule(
    ledger: EvalLedger,
    start_rec: dict,
    sp: dict,
    stats: dict,
    deadline: float,
    beam_width: int = 8,
) -> dict:
    """True multi-hop barrier-crossing tunnel:
    Temporarily relax `max_lower` by +1 (r=3 -> r=4, or r=4 -> r=5), evaluate ALL 1-hop
    r+1 neighbors (splitting a multi-group or moving a root out), pick the top `beam_width`
    distinct r+1 stepping-stones, and from each stepping-stone generate ALL 1-step snap-back
    neighbors reducing `lower <= sp['max_lower']` (plus 1-hop rhyme rearrangements at r+1
    before snapping back!), then run `sd_lowrule` on the top 2 snap-back basins!
    """
    triples = stats["sylTriples"]
    target_lower = sp["max_lower"]
    d_val = sp["d"]
    best = start_rec

    # Step 1: Collect r+1 neighbors of start_rec
    nbs1 = _gen_rhyme_ext(start_rec["state"], sp["family"], sp["max_merges"])
    r_plus1_cands = []
    for st in nbs1:
        m = memory_2323(st)
        if m["valid"] and m["D"] == d_val and m["usedRows"] == [7, 9, 7] and m["lower"] == target_lower + 1:
            r_plus1_cands.append(st)
    if not r_plus1_cands or time.monotonic() >= deadline:
        return best

    r1_recs = ledger.eval_batch([(st, f"tunnel_up:{sp['name']}") for st in r_plus1_cands])
    # Rank stepping stones by relaxed objective (ignoring the +1 rule penalty!)
    sp_relax = {**sp, "max_lower": target_lower + 1}
    r1_sorted = sorted(r1_recs, key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp_relax, triples) else pen_lowrule_spec(r, sp_relax, triples))
    stones = r1_sorted[:beam_width]

    # Step 2: From each r+1 stepping stone, snap back to <= target_lower (excluding start_rec!)
    snap_cands: dict[str, dict] = {}
    for stone in stones:
        if time.monotonic() >= deadline:
            break
        nbs2 = _gen_rhyme_ext(stone["state"], sp["family"], sp["max_merges"])
        nbs2.extend(generate_singleton_exchange_neighbors(stone["state"], sp["family"], sp["max_merges"], target_lower, d_val))
        for st in nbs2:
            m = memory_2323(st)
            if m["valid"] and m["D"] == d_val and m["usedRows"] == [7, 9, 7] and m["lower"] <= target_lower:
                h = state_hash(st)
                if h != start_rec["hash"] and h not in snap_cands:
                    snap_cands[h] = st

    if not snap_cands or time.monotonic() >= deadline:
        return best

    snap_recs = ledger.eval_batch([(st, f"tunnel_down:{sp['name']}") for st in list(snap_cands.values())[:500]])
    # Pick top 2 distinct singleton-sig snap-back states (or best overall) and descend!
    snap_sorted = sorted(snap_recs, key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp, triples) else pen_lowrule_spec(r, sp, triples))
    chosen: list[dict] = []
    seen_sig = {singleton_sig(start_rec["state"])}
    for r in snap_sorted:
        sig = singleton_sig(r["state"])
        if sig not in seen_sig or len(chosen) == 0:
            chosen.append(r)
            seen_sig.add(sig)
        if len(chosen) >= 2:
            break

    for ch in chosen:
        if time.monotonic() >= deadline:
            break
        res, _ = sd_lowrule(ledger, ch, sp, stats, deadline, max_rounds=16)
        if sat_lowrule_spec(res, sp, triples) and res["score1x"] < best["score1x"] - 1e-7:
            print(
                f"    [SOFT-RULE TUNNEL WIN!] {sp['name']}: {best['score1x']:.6f} -> {res['score1x']:.6f} (B={occupied_buckets(res['state'], triples)}, M={res['memory']['lower']}/{res['memory']['guard']})",
                flush=True,
            )
            best = res
    return best


def cross_basin_crossover(a: dict, b: dict, sp: dict, rf: list[float]) -> list[dict]:
    """Generate clean crossover children combining A's onset/groupKeys with B's partition
    (aligned by frequency!) and vice-versa.
    """
    out = []
    for p1, p2 in ((a, b), (b, a)):
        gk = [list(r) for r in p1["groupKeys"]]
        fk = list(p1["firstKeys"])
        # Direct graft
        st1 = canonicalize_state({"firstKeys": fk, "groupKeys": gk, "partition": list(p2["partition"])})
        m1 = memory_2323(st1)
        if m1["valid"] and m1["usedRows"] == [7, 9, 7] and m1["lower"] <= sp["max_lower"] and sat_ext_family(st1, sp["family"]):
            out.append(st1)
        # Frequency-matched graft (match p2's group freq ranks to p1's group freq ranks!)
        f1 = [0.0] * 9
        f2 = [0.0] * 9
        for r in range(18):
            f1[p1["partition"][r]] += rf[r]
            f2[p2["partition"][r]] += rf[r]
        ord1 = sorted(range(9), key=lambda g: f1[g], reverse=True)
        ord2 = sorted(range(9), key=lambda g: f2[g], reverse=True)
        gmap = {ord2[i]: ord1[i] for i in range(9)}
        pt_m = [gmap[g] for g in p2["partition"]]
        st2 = canonicalize_state({"firstKeys": fk, "groupKeys": gk, "partition": pt_m})
        m2 = memory_2323(st2)
        if m2["valid"] and m2["usedRows"] == [7, 9, 7] and m2["lower"] <= sp["max_lower"] and sat_ext_family(st2, sp["family"]):
            out.append(st2)
    return out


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
    CKPT_A.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=128.0)
    parser.add_argument("--workers", type=int, default=14)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()

    t0 = time.monotonic()
    total_s = args.budget_minutes * 60.0
    dl_mstart = t0 + total_s * 0.52
    dl_tunnel = t0 + total_s * 0.77
    dl_2hop = t0 + total_s * 0.94

    rng = random.Random(2026122210)
    stats = load_syllable_stats()
    triples = stats["sylTriples"]
    rstats = load_rhyme_collision_stats()
    rf = rstats["rootFreq"]

    seeds = build_batchA_seeds(rstats, rng, smoke=args.smoke)
    print(
        f"=== Batch A: Deep D=0 G=9 M=12/18 & M=13/18 Global Push | budget={args.budget_minutes:.1f}m | workers={args.workers} | seeds={len(seeds)} ===",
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
            for sp in SPECS_A:
                if sat_lowrule_spec(r, sp, triples):
                    nm = sp["name"]
                    if nm not in bests or r["score1x"] < bests[nm]["score1x"] - 1e-7:
                        bests[nm] = r
                        closed[nm] = False

    def print_board(title: str):
        print(f"\n--- {title} (evals={ledger.new_evals}, t={time.monotonic()-t0:.1f}s) ---", flush=True)
        for sp in SPECS_A:
            nm = sp["name"]
            if nm in bests:
                r = bests[nm]
                m, e = r["memory"], r["ergonomics"]
                cflag = "[C]" if closed.get(nm) else "   "
                print(
                    f"  {nm:14s} {r['hash']} M={m['lower']:2d}/{m['guard']:2d} B={r['buckets']:3d}/529 1x={r['score1x']:.6f} LP4={100*e['lpPeak4']:4.2f}% RP4={100*e['rpPeak4']:5.2f}% {cflag}",
                    flush=True,
                )
            else:
                print(f"  {nm:14s} (none yet)", flush=True)

    try:
        # ===== Stage A1: Global phonological basin screening =====
        recs = ledger.eval_batch(seeds)
        absorb(recs)
        print_board("After Stage A1 (Global Basin Scan)")
        save_ckpt(bests, closed, ledger, "A1", time.monotonic() - t0)

        # ===== Stage A2: Multi-start sd_lowrule (with atomic singleton_exchange + dual_merge_rewire!) =====
        print(f"\n[Stage A2] Multi-start sd_lowrule across diverse singleton basins...", flush=True)
        mstart_counts = {
            "d0_m12_unr": 1 if args.smoke else 7,
            "d0_m13_unr": 1 if args.smoke else 7,
            "d0_m12_b505": 1 if args.smoke else 3,
            "d0_m13_b500": 1 if args.smoke else 3,
            "d0_m12_lp905": 1 if args.smoke else 3,
            "d0_m13_lp905": 1 if args.smoke else 3,
            "d0_m12_rp75": 1 if args.smoke else 3,
            "d0_m13_rp75": 1 if args.smoke else 3,
            "d0_m13_6col": 1 if args.smoke else 3,
            "d0_m12_b509": 1 if args.smoke else 2,
            "d0_m12_wsz4": 1 if args.smoke else 2,
            "d0_m13_wsz4": 1 if args.smoke else 2,
            "d0_m12_5col": 1 if args.smoke else 2,
        }
        total_weight = sum(mstart_counts.values())
        rem_weight = total_weight

        for nm, k_starts in mstart_counts.items():
            sp = SPEC_MAP[nm]
            rem_s = dl_mstart - time.monotonic()
            if rem_s <= 5.0:
                break
            alloc_s = rem_s * (k_starts / max(1, rem_weight))
            rem_weight -= k_starts

            # Pick top-k distinct singleton-sig starting basins from ledger!
            cands = [
                r for r in ledger.records.values()
                if r["memory"]["D"] == 0 and r["memory"]["g"] == 9 and r["memory"]["usedRows"] == [7, 9, 7]
                and sat_ext_family(r["state"], sp["family"])
            ]
            cands.sort(key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp, triples) else pen_lowrule_spec(r, sp, triples))
            picked: list[dict] = []
            seen_sigs: set[tuple[int, ...]] = set()
            for r in cands:
                sig = singleton_sig(r["state"])
                if sig not in seen_sigs:
                    picked.append(r)
                    seen_sigs.add(sig)
                if len(picked) >= k_starts:
                    break
            # Always ensure current best is included first
            if nm in bests and all(p["hash"] != bests[nm]["hash"] for p in picked):
                picked.insert(0, bests[nm])
                picked = picked[:k_starts]

            per_start = alloc_s / max(1, len(picked))
            for idx, st_rec in enumerate(picked):
                if time.monotonic() >= dl_mstart:
                    break
                res, cl = sd_lowrule(ledger, st_rec, sp, stats, min(dl_mstart, time.monotonic() + per_start), max_rounds=22)
                absorb([res])
                if res["hash"] == bests.get(nm, {}).get("hash") and cl:
                    closed[nm] = False  # 1-hop+SE closed, still needs 2-hop
                print(
                    f"  [A2] {nm:14s} basin#{idx+1}: {st_rec['score1x']:.6f} -> {res['score1x']:.6f} (B={res.get('buckets')}, M={res['memory']['lower']}/{res['memory']['guard']}, LP4={100*res['ergonomics']['lpPeak4']:.2f}%, RP4={100*res['ergonomics']['rpPeak4']:.2f}%, cl1={cl})",
                    flush=True,
                )
        absorb(list(ledger.records.values()))
        print_board("After Stage A2 (Multi-Start sd_lowrule)")
        save_ckpt(bests, closed, ledger, "A2", time.monotonic() - t0)

        # ===== Stage A3: Soft-Rule Tunneling (r -> r+1 -> r) + Genetic Crossover + ILS =====
        print(f"\n[Stage A3] Soft-rule tunneling + crossover + multi-kick ILS...", flush=True)
        # Order by priority descending
        ordered_specs = sorted(SPECS_A, key=lambda s: s["priority"], reverse=True)
        rem_p = sum(s["priority"] for s in ordered_specs)
        for sp in ordered_specs:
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

            # 1. Soft-rule tunneling (r -> r+1 -> r) from current champion
            res_t = soft_rule_tunnel_lowrule(ledger, bests[nm], sp, stats, min(tr_dl, time.monotonic() + alloc_s * 0.50), beam_width=3 if args.smoke else 9)
            absorb([res_t])

            # 2. Genetic crossover with best distinct-singleton runner-up in same track
            pool_same = [
                r for r in ledger.records.values()
                if sat_lowrule_spec(r, sp, triples) and singleton_sig(r["state"]) != singleton_sig(bests[nm]["state"])
            ]
            if pool_same and time.monotonic() < tr_dl - 3.0:
                pool_same.sort(key=lambda r: r["score1x"])
                x_cands = []
                for mate in pool_same[:4]:
                    x_cands.extend(cross_basin_crossover(bests[nm]["state"], mate["state"], sp, rf))
                if x_cands:
                    x_recs = ledger.eval_batch([(st, f"xover:{nm}") for st in x_cands[:30]])
                    absorb(x_recs)
                    x_best = min(x_recs, key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp, triples) else pen_lowrule_spec(r, sp, triples))
                    if time.monotonic() < tr_dl - 2.0:
                        rx, _ = sd_lowrule(ledger, x_best, sp, stats, min(tr_dl, time.monotonic() + alloc_s * 0.25), max_rounds=14)
                        absorb([rx])

            # 3. Multi-kick ILS until tr_dl
            kicks_done = 0
            while time.monotonic() < tr_dl - 2.0 and kicks_done < (1 if args.smoke else 4):
                kicks_done += 1
                kicked = perturb_lowrule(bests[nm]["state"], sp["family"], sp["max_merges"], sp["max_lower"], 0, rng, kicks=2 + (kicks_done % 2))
                kr = ledger.eval_batch([(kicked, f"ils_k:{nm}")])[0]
                res_i, _ = sd_lowrule(ledger, kr, sp, stats, tr_dl, max_rounds=14)
                absorb([res_i])

            r = bests[nm]
            print(f"  [A3] {nm:14s}: best={r['score1x']:.6f} B={r['buckets']} M={r['memory']['lower']}/{r['memory']['guard']} ({kicks_done} kicks)", flush=True)

        absorb(list(ledger.records.values()))
        print_board("After Stage A3 (Tunneling + Crossover + ILS)")
        save_ckpt(bests, closed, ledger, "A3", time.monotonic() - t0)

        # ===== Stage A4: Exhaustive 2-hop + singleton_exchange + dual_rewire closure =====
        print(f"\n[Stage A4] Exhaustive two_hop_lowrule closure on all tracks...", flush=True)
        rem_p = sum(s["priority"] for s in ordered_specs if s["name"] in bests)
        for sp in ordered_specs:
            nm = sp["name"]
            if nm not in bests:
                continue
            rem_s = dl_2hop - time.monotonic()
            if rem_s <= 4.0:
                break
            alloc_s = rem_s * (sp["priority"] / max(1, rem_p))
            rem_p -= sp["priority"]
            before = bests[nm]["score1x"]
            cur, is_cl, n_imp = two_hop_lowrule(ledger, bests[nm], sp, stats, min(dl_2hop, time.monotonic() + alloc_s), top_k_near=14 if args.smoke else 28)
            absorb([cur])
            if cur["hash"] == bests[nm]["hash"] and is_cl:
                closed[nm] = True
            print(
                f"  [A4] {nm:14s}: {before:.6f} -> {bests[nm]['score1x']:.6f} (imp={n_imp}, closed2Hop={closed.get(nm, False)}, B={bests[nm]['buckets']})",
                flush=True,
            )

        absorb(list(ledger.records.values()))
        print_board("FINAL Batch A Board (before frozen+v5 audit)")

    finally:
        pool.close()

    # ===== Full Frozen + Latest Upstream v5 Verification =====
    if args.smoke:
        print(f"\n[SMOKE TEST PASSED] totalEvaluated={ledger.new_evals}, elapsed={time.monotonic()-t0:.1f}s", flush=True)
        return

    print("\n[Audit] Verifying ALL Batch A finalists on frozen (e37cbcfe) + latest local upstream v5...", flush=True)
    finalist_map: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in SPECS_A:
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
        "version": "toned-2323-g9-lowrule-d0-batchA-ckt61-v7-v1",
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
    OUT_BATCH_A.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf8")
    print(f"\nSaved {OUT_BATCH_A} ({len(out['finalists'])} unique finalists, {ledger.new_evals} evals, {(time.monotonic()-t0)/60:.1f}m)!", flush=True)


if __name__ == "__main__":
    main()
