"""Phase 3 (Batch 3): Adaptive Strategy Shift — Cross-D Pollination,
Deep ILS Basin Escape, Low-M Sub-Frontiers, and Full Joint 1-Hop Closure
across D=1, D=2, and D=0 back-pollination!

Directly targets every Inspection #2 finding:
  1. D=1: Close ALL 20 tracks (finishing 15 unclosed Phase 1 tracks + injecting D=2 light-LP & 5/6-col rhymes
     into ergo_dual_pinky & ergo_all4_rp45 + adding low-M M<=15/19 tracks!)
  2. D=2: Smash ergo_all4_rp45 (from 9.0411 -> <8.99 via k>;,z>S + 0-P rhymes & p-offload),
     smash unr_vsplit5_pcol 6-col (expanding D=1 k>/ 8.8089 with all 2nd moves -> <8.78),
     mine low-M M<=16/20 G9 tracks, close remaining 4 unclosed D=2 tracks, and run multi-kick ILS!
  3. D=0: Back-pollinate D=1/D=2 rhyme discoveries + whole-group triple swaps + light-LP rhymes
     so D=0 -> D=1 -> D=2 marginal gain comparisons are 100% fair and apples-to-apples!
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
    SOUND_KEYS_23,
    TONE_REGIONS_23,
    WorkerPool,
    canonicalize_state,
    memory_2323,
    state_hash,
)
from samecol_2323_d12_lib import (
    ORDINARY_NAMES,
    TRACK_SPECS,
    EvalLedger,
    audit_finalists_frozen_and_v5,
    build_first_keys,
    load_syllable_stats,
    onset_moves,
    onset_summary,
    penalized_objective,
    perturb_state,
    satisfies_family,
    satisfies_track,
    steepest_descent_joint,
)

P_D0 = ROOT / "research/config/toned-2323-d0-samecol-ckt61-v7-frontier.json"
P_D1 = ROOT / "research/config/toned-2323-d1-samecol-ckt61-v7-frontier.json"
P_D2 = ROOT / "research/config/toned-2323-d2-samecol-ckt61-v7-frontier.json"
CKPT_P3 = CACHE / "phase3_cross_d_ckpt.json"

# Extended specs per D (including explicit low-M G=9 tracks!)
def specs_for_d(d_val: int) -> list[dict[str, Any]]:
    specs = [dict(t) for t in TRACK_SPECS]
    if d_val == 1:
        specs.append({"name": "rp45_m15_wsx4", "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.045, "max_lower": 15})
        specs.append({"name": "rp55_m15_wsx4", "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.055, "max_lower": 15})
    elif d_val == 2:
        specs.append({"name": "rp45_m16_wsx4", "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.045, "max_lower": 16})
        specs.append({"name": "rp55_m16_wsx4", "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.055, "max_lower": 16})
    return specs


def load_frontier_states(path: Path) -> list[dict]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf8"))
    return [f["state"] for f in data.get("finalists", [])]


def unique_rhymes(states: list[dict]) -> list[tuple[list[list[str]], list[int]]]:
    seen = set()
    out = []
    for st in states:
        gk, pt = st["groupKeys"], st["partition"]
        sig = json.dumps({"gk": gk, "pt": pt}, separators=(",", ":"))
        if sig not in seen:
            seen.add(sig)
            out.append((gk, pt))
    return out


def unique_onsets(states: list[dict]) -> list[list[str]]:
    seen = set()
    out = []
    for st in states:
        fk = st["firstKeys"]
        t = tuple(fk)
        if t not in seen:
            seen.add(t)
            out.append(fk)
    return out


def build_targeted_d1_seeds(d0_states: list[dict], d1_states: list[dict], d2_states: list[dict]) -> list[tuple[dict, str]]:
    """Cross-pollinate D=2 rhymes (incl. light-LP, 5-col, 6-col, low-M) into D=1 onsets + new LP-relief D=1 onsets!"""
    seeds: list[tuple[dict, str]] = []
    # Existing D=1 states first
    for st in d1_states:
        seeds.append((st, "d1_existing"))

    all_rhymes = unique_rhymes(d1_states + d2_states + d0_states)
    d1_onsets = unique_onsets(d1_states)

    # Extra high-value D=1 onsets specifically for ergo_dual_pinky (z/q moved!) & ergo_all4_rp45 & 6-col
    extra_d1_onsets = [
        build_first_keys({"z": "S"}, "K", "Z", "E", "C"),
        build_first_keys({"z": "S"}, "K", "Z", "E", "R"),
        build_first_keys({"z": "S"}, "K", ";", "E", "C"),
        build_first_keys({"z": "S"}, "K", ";", "E", "R"),
        build_first_keys({"z": "C"}, "K", "Z", "E", "R"),
        build_first_keys({"z": "C"}, "K", ";", "E", "R"),
        build_first_keys({"q": "F"}, "K", "S", "E", "C"),
        build_first_keys({"q": "R"}, "K", ";", "E", "C"),
        build_first_keys({"k": ";"}, "K", "S", "E", "C"),
        build_first_keys({"k": ";"}, "K", "S", "E", "R"),
        build_first_keys({"k": ";"}, "K", "S", "E", "/"),
        build_first_keys({"k": "/"}, "K", ";", "E", "C"),
        build_first_keys({"k": "S"}, "K", ";", "E", "C"),
        build_first_keys({"k": "S"}, "K", ";", "E", "/"),
        build_first_keys({"k": "C"}, "K", "S", "E", ";"),
        build_first_keys({"p": "C"}, "K", ";", "E", "R"),
        build_first_keys({"p": "S"}, "K", ";", "E", "C"),
        build_first_keys({"p": "C"}, "K", "S", "E", ";"),
    ]
    all_d1_onsets = []
    seen_fk = set()
    for fk in d1_onsets + extra_d1_onsets:
        t = tuple(fk)
        if t not in seen_fk:
            seen_fk.add(t)
            all_d1_onsets.append(fk)

    for fk in all_d1_onsets:
        for gk, pt in all_rhymes:
            seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, "d1_xpoll"))
    return seeds


def build_targeted_d2_seeds(d0_states: list[dict], d1_states: list[dict], d2_states: list[dict]) -> list[tuple[dict, str]]:
    """Specifically attack Inspection #2 gaps in D=2:
    1. ergo_all4_rp45 (currently 9.0411 vs ergo_all4_strict 8.9678!) -> pair k>;,z>S & p-offload with 0-P rhymes!
    2. unr_vsplit5_pcol 6-col (currently 8.8161 < D=1 8.8089!) -> expand D=1 k>/ 6-col with ALL 2nd moves!
    3. Low-M (M <= 16/20) G9 rhymes crossed with top D=2 onsets!
    4. Cross all D=2 onsets with all D=1 & D=2 rhymes!
    """
    seeds: list[tuple[dict, str]] = []
    for st in d2_states:
        seeds.append((st, "d2_existing"))

    # 1. Expand D=1's best 6-col (unr_vsplit5_pcol: k>/ | zh=K ch=; sh=E AEO=C) with EVERY strong 2nd move!
    d1_json = json.loads(P_D1.read_text(encoding="utf8"))
    d1_6col_st = None
    for fin in d1_json["finalists"]:
        if "unr_vsplit5_pcol" in fin["tracks"]:
            d1_6col_st = fin["state"]
            break
    if d1_6col_st is not None:
        gk6, pt6 = d1_6col_st["groupKeys"], d1_6col_st["partition"]
        # Try keeping k>/ and moving a 2nd ordinary initial, OR swapping b<->k / d<->k / p>S / z>S / s>C / r>S
        extra_6col_onsets = []
        for a2 in ["b", "d", "p", "z", "s", "c", "f", "r", "q", "l", "m", "n", "j", "x"]:
            for dst2 in ["S", "C", "R", "F", "B", "P", "Q", "M", "N", "K", ";", "/"]:
                if dst2 == a2.upper():
                    continue
                extra_6col_onsets.append(build_first_keys({"k": "/", a2: dst2}, "K", ";", "E", "C"))
                extra_6col_onsets.append(build_first_keys({"k": "/", a2: dst2}, "K", ";", "E", a2.upper()))
                extra_6col_onsets.append(build_first_keys({"k": ";", a2: dst2}, "K", "/", "E", "C"))
                if a2 != "p":
                    extra_6col_onsets.append(build_first_keys({"p": "S", a2: dst2}, ";", "P", "E", "/"))
        # Deduplicate and pair with 6-col rhyme
        seen6 = set()
        for fk in extra_6col_onsets:
            t = tuple(fk)
            if t not in seen6:
                seen6.add(t)
                seeds.append(({"firstKeys": fk, "groupKeys": gk6, "partition": pt6}, "d2_6col_exp"))

    # 2. Targeted ergo_all4_rp45 breakthrough seeds:
    #    Take top D=2 all4/rp45/dual_pinky onsets + p-offload + z>S variants, pair with ALL light-P / 0-P rhymes!
    extra_all4_onsets = [
        build_first_keys({"k": ";", "z": "S"}, "K", "Z", "E", "C"),
        build_first_keys({"k": ";", "z": "S"}, "K", "Z", "E", "R"),
        build_first_keys({"k": "/", "z": "S"}, "K", "Z", "E", "C"),
        build_first_keys({"k": ";", "z": "C"}, "K", "Z", "E", "R"),
        build_first_keys({"k": "S", "z": "C"}, "K", ";", "E", "Z"),
        build_first_keys({"k": "S", "z": "C"}, "K", "Z", "E", ";"),
        build_first_keys({"k": ";", "p": "C"}, "K", "S", "E", "P"),
        build_first_keys({"k": ";", "p": "C"}, "K", "P", "E", "S"),
        build_first_keys({"k": ";", "p": "S"}, "K", "P", "E", "C"),
        build_first_keys({"k": "S", "p": "C"}, "K", ";", "E", "P"),
        build_first_keys({"k": "S", "p": "C"}, "K", "P", "E", ";"),
        build_first_keys({"k": "S", "p": "C"}, "K", "P", "E", "R"),
        build_first_keys({"k": "R", "p": "C"}, "K", ";", "E", "P"),
        build_first_keys({"k": "C", "p": "S"}, "K", ";", "E", "P"),
        build_first_keys({"k": "Z", "z": "S"}, "K", ";", "E", "C"),
        build_first_keys({"k": "Z", "z": "S"}, "K", ";", "E", "R"),
        build_first_keys({"k": "Z", "z": "C"}, "K", ";", "E", "R"),
        build_first_keys({"k": ";", "q": "F"}, "K", "S", "E", "C"),
        build_first_keys({"k": ";", "r": "S"}, "K", "R", "E", "C"),
        build_first_keys({"k": ";", "s": "/"}, "K", "S", "E", "C"),
        build_first_keys({"k": ";", "c": "/"}, "K", "S", "E", "C"),
    ]

    all_d2_onsets = unique_onsets(d2_states) + extra_all4_onsets
    all_rhymes = unique_rhymes(d2_states + d1_states + d0_states)

    # Also synthesize zero-P-final variants of top rhymes by moving any upper 'P' to 'Q' or 'R' or 'W'
    zero_p_rhymes = []
    for gk, pt in all_rhymes:
        if "P" in gk[0]:
            for rep in ("Q", "R", "W"):
                gk2 = [list(r) for r in gk]
                gk2[0] = [rep if k == "P" else k for k in gk2[0]]
                zero_p_rhymes.append((gk2, list(pt)))

    seen_fk2 = set()
    uniq_d2_onsets = []
    for fk in all_d2_onsets:
        t = tuple(fk)
        if t not in seen_fk2:
            seen_fk2.add(t)
            uniq_d2_onsets.append(fk)

    for fk in uniq_d2_onsets:
        for gk, pt in all_rhymes:
            seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, "d2_xpoll"))
    for fk in extra_all4_onsets[:14]:
        for gk, pt in zero_p_rhymes[:18]:
            seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, "d2_zeroP"))
    return seeds


def build_targeted_d0_seeds(d0_states: list[dict], d1_states: list[dict], d2_states: list[dict]) -> list[tuple[dict, str]]:
    """Back-pollinate ALL D=1/D=2 rhyme discoveries (incl. light-LP, 5-col, 6-col) into D=0 onsets!"""
    seeds: list[tuple[dict, str]] = []
    for st in d0_states:
        seeds.append((st, "d0_existing"))
    d0_onsets = unique_onsets(d0_states)
    all_rhymes = unique_rhymes(d0_states + d1_states + d2_states)
    for fk in d0_onsets:
        for gk, pt in all_rhymes:
            seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt}, "d0_xpoll"))
    return seeds


def run_d_refinement_block(
    d_val: int,
    ledger: EvalLedger,
    seeds: list[tuple[dict, str]],
    specs: list[dict[str, Any]],
    stats: dict[str, Any],
    rng: random.Random,
    budget_s: float,
    ils_share: float = 0.45,
) -> tuple[dict[str, dict], dict[str, bool]]:
    """Evaluate seeds, run multi-kick ILS + crossover, then exhaustive joint 1-hop closure for target D."""
    t0 = time.monotonic()
    deadline_ils = t0 + budget_s * ils_share
    deadline_close = t0 + budget_s
    spec_map = {s["name"]: s for s in specs}
    bests: dict[str, dict] = {}
    closed_flags: dict[str, bool] = {}

    def update(recs: list[dict]):
        for r in recs:
            if r["memory"]["D"] != d_val:
                continue
            for sp in specs:
                if satisfies_track(r, sp, target_d=d_val):
                    nm = sp["name"]
                    if nm not in bests or r["score1x"] < bests[nm]["score1x"] - 1e-7:
                        bests[nm] = r
                        closed_flags[nm] = False

    print(f"\n=== [Phase 3 | D={d_val}] Evaluating {len(seeds)} cross-pollinated & targeted seeds (budget={budget_s/60:.1f}m) ===", flush=True)
    for i in range(0, len(seeds), 280):
        if time.monotonic() >= deadline_ils * 0.99 and i >= 280:
            break
        recs = ledger.eval_batch(seeds[i : i + 280])
        update(recs)

    # Also absorb any already-cached records in ledger matching d_val
    update(list(ledger.records.values()))

    print(f"  [D={d_val}] Seed scan done ({len(bests)}/{len(specs)} feasible, evals={ledger.new_evals}, t={time.monotonic()-t0:.0f}s)", flush=True)

    # Prioritized ILS escape across all tracks (heavier focus on core tracks + any non-closed tracks)
    core_priority = [
        "rp45_wsx4", "rp45_wsx4_pcol", "ergo_all4_rp45", "ergo_all4_strict", "ergo_dual_pinky",
        "rp55_wsx4", "rp55_wsx4_pcol", "rp45_m15_wsx4", "rp55_m15_wsx4", "rp45_m16_wsx4", "rp55_m16_wsx4",
        "rp45_g8_lowM", "rp55_g8_lowM",
        "rp75_wsx4", "rp75_wsx4_pcol", "unr_wsx4", "unr_vsplit5_pcol", "unr_g8_lowM",
        "rp45_vsplit5", "rp55_vsplit5", "rp55_vsplit5_pcol", "rp75_vsplit5", "rp75_vsplit5_pcol", "rp75_g8_lowM",
    ]
    order = [nm for nm in core_priority if nm in spec_map]

    ils_round = 0
    while time.monotonic() < deadline_ils:
        ils_round += 1
        for tname in order:
            if time.monotonic() >= deadline_ils:
                break
            sp = spec_map[tname]
            start_rec = None
            if tname not in bests:
                # Try penalized descent from best infeasible candidate!
                cands = [
                    r for r in ledger.records.values()
                    if r["memory"]["D"] == d_val
                    and r["memory"]["g"] == sp["g"]
                    and r["memory"]["merges"] <= sp["max_merges"]
                    and satisfies_family(r["state"], sp["family"])
                ]
                if cands:
                    start_rec = min(cands, key=lambda r: penalized_objective(r, sp))
            elif ils_round == 1:
                # Round 1: quick polish of current seed champion
                start_rec = bests[tname]
            else:
                # ILS kick or cross-track crossover!
                kicks = 2 if ils_round % 2 == 0 else 3
                if ils_round % 3 == 0 and len(bests) >= 3:
                    donor = rng.choice(list(bests.values()))
                    cand_st = {
                        "firstKeys": list(donor["state"]["firstKeys"]),
                        "groupKeys": [list(rr) for rr in bests[tname]["state"]["groupKeys"]],
                        "partition": list(bests[tname]["state"]["partition"]),
                    }
                    cand_st = perturb_state(cand_st, sp["family"], sp["max_merges"], d_val, rng, kicks=1, stats=stats)
                else:
                    cand_st = perturb_state(bests[tname]["state"], sp["family"], sp["max_merges"], d_val, rng, kicks=kicks, stats=stats)
                ev = ledger.eval_batch([(cand_st, f"p3_ils_d{d_val}:{tname}:r{ils_round}")])
                if ev:
                    start_rec = ev[0]
            if start_rec is None:
                continue
            sub_dl = min(deadline_ils, time.monotonic() + 75.0)
            end_rec, _ = steepest_descent_joint(
                ledger,
                start_rec,
                sp,
                target_d=d_val,
                stats=stats,
                max_rounds=6,
                deadline=sub_dl,
                include_onset_every=2,
                max_alt_onset_moves=35,
                include_root_swaps=(ils_round == 1),
            )
            update([end_rec])

    # Exhaustive joint 1-hop closure across ALL tracks in priority order!
    print(f"  [D={d_val}] Starting EXHAUSTIVE joint 1-hop closure ({len(bests)}/{len(specs)} feasible, t={time.monotonic()-t0:.0f}s)...", flush=True)
    for tname in order:
        if tname not in bests:
            continue
        if time.monotonic() >= deadline_close:
            print(f"  [D={d_val}] Closure deadline reached before {tname}.", flush=True)
            break
        sp = spec_map[tname]
        before = bests[tname]["score1x"]
        rem = max(30.0, deadline_close - time.monotonic())
        tr_dl = min(deadline_close, time.monotonic() + min(220.0, rem))
        end_rec, is_cl = steepest_descent_joint(
            ledger,
            bests[tname],
            sp,
            target_d=d_val,
            stats=stats,
            max_rounds=20,
            deadline=tr_dl,
            include_onset_every=1,
            max_alt_onset_moves=75 if d_val >= 1 else 0,
            include_root_swaps=True,
        )
        update([end_rec])
        if end_rec["hash"] == bests[tname]["hash"]:
            closed_flags[tname] = is_cl
        print(
            f"  [D={d_val}] Closed {tname:18s}: {before:.6f} -> {bests[tname]['score1x']:.6f} (closed={closed_flags.get(tname, False)}, evals={ledger.new_evals})",
            flush=True,
        )

    # Cross-track dominance propagation
    for r in list(bests.values()):
        for sp in specs:
            nm = sp["name"]
            if satisfies_track(r, sp, target_d=d_val):
                if nm not in bests or r["score1x"] < bests[nm]["score1x"] - 1e-7:
                    bests[nm] = r
                    closed_flags[nm] = False

    return bests, closed_flags


def save_frontier_json(
    out_path: Path,
    d_val: int,
    bests: dict[str, dict],
    closed_flags: dict[str, bool],
    specs: list[dict[str, Any]],
    syl_triples: list[list[int]],
    total_evals: int,
    n_workers: int,
) -> list[dict]:
    finalist_map: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in specs:
        nm = sp["name"]
        rec = bests.get(nm)
        if rec is None:
            continue
        h = rec["hash"]
        if h not in finalist_map:
            finalist_map[h] = ([nm], rec, closed_flags.get(nm, False))
        else:
            lbls, r0, cl0 = finalist_map[h]
            lbls.append(nm)
            finalist_map[h] = (lbls, r0, cl0 or closed_flags.get(nm, False))

    baseline, entries = audit_finalists_frozen_and_v5(finalist_map, syl_triples, n_workers=min(10, n_workers))
    payload = {
        "version": f"toned-2323-d{d_val}-samecol-ckt61-v7-v2",
        "contract": {
            "capacity": [23, 23],
            "soundKeys": "BCDEFGHJKLMNPQRSTWXYZ;/",
            "auxiliaryKeySet": "AVUIO",
            "shapeKeysByMeaning": "AVUIO",
            "toneKeysByTone": "IVUAO",
            "toneDigitsByShapeMeaning": "42310",
            "toneRegions": {"tone4_upper": "QWERTYP", "tone23_home": "SDFGHJKL;", "tone15_lower": "ZXCBNM/"},
            "wordAuxiliaryPolicy": {"word2": "21", "word3": "231", "word4": "14"},
            "D": d_val,
            "wy": 0,
            "carriers": 1,
            "ckt61Version": "ckt61-progressive-annealing-v7-pair-merge",
            "profile": "21x21-toned",
        },
        "baselineLiandao": baseline,
        "totalEvaluatedPhase3": total_evals,
        "finalists": entries,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf8")
    return entries


def print_summary(d_val: int, entries: list[dict]):
    print(f"\n=== PHASE 3 FINAL D={d_val} FRONTIER ({len(entries)} unique layouts) ===", flush=True)
    for e in entries:
        m = e["memory"]
        eg = e["ergonomics"]
        frz = e["frozen"]
        v5 = e["latestUpstreamV5"]
        cl = "C" if e["closed"] else "."
        print(
            f"  [{cl}] {','.join(e['tracks']):32s} | frz={frz['score1x']:.6f}({frz['deltaVsLiandao']:+.4f}) "
            f"5x={frz['scenarios']['5']:.5f} | v5Δ={v5['deltaVsLiandao']:+.4f} | G{m['g']} M={m['lower']:2d}/{m['guard']:2d} B={e['occupiedBuckets']} | "
            f"{e['onset']:32s} | LP4={100*eg['lpPeak4']:4.2f}% RP4={100*eg['rpPeak4']:4.2f}% LI4={100*eg['liPeak4']:5.2f}% RI4={100*eg['riPeak4']:5.2f}% H5={100*eg['homeQ5']:5.2f}% SFBc={100*eg['sfbChar']:4.2f}%",
            flush=True,
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=145.0)
    parser.add_argument("--workers", type=int, default=14)
    parser.add_argument("--seed", type=int, default=20261223)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    t_start = time.monotonic()
    total_s = args.budget_minutes * 60.0
    stats = load_syllable_stats()

    d0_states = load_frontier_states(P_D0)
    d1_states = load_frontier_states(P_D1)
    d2_states = load_frontier_states(P_D2)

    print(f"=== Phase 3 (Cross-D Pollination + Deep ILS + Closure) | budget={args.budget_minutes:.1f}m | workers={args.workers} ===", flush=True)
    pool = WorkerPool(n_workers=args.workers)
    ledger = EvalLedger(pool)

    try:
        # Part 3A (38% budget ~55 min): D=1 full closure + cross-D rhymes + light-LP + low-M!
        d1_specs = specs_for_d(1)
        d1_seeds = build_targeted_d1_seeds(d0_states, d1_states, d2_states)
        bests_d1, cl_d1 = run_d_refinement_block(
            1, ledger, d1_seeds, d1_specs, stats, rng, budget_s=total_s * 0.38, ils_share=0.35
        )
        # Update d1_states with improved winners before feeding into D=2 & D=0!
        d1_states_new = [r["state"] for r in bests_d1.values()]

        # Part 3B (46% budget ~67 min): D=2 targeted gaps + deep ILS + low-M + full closure!
        d2_specs = specs_for_d(2)
        d2_seeds = build_targeted_d2_seeds(d0_states, d1_states_new + d1_states, d2_states)
        bests_d2, cl_d2 = run_d_refinement_block(
            2, ledger, d2_seeds, d2_specs, stats, rng, budget_s=total_s * 0.46, ils_share=0.45
        )
        d2_states_new = [r["state"] for r in bests_d2.values()]

        # Part 3C (13% budget ~19 min): D=0 back-pollination + whole-group triple swaps + light-LP!
        d0_specs = specs_for_d(0)
        d0_seeds = build_targeted_d0_seeds(d0_states, d1_states_new, d2_states_new)
        bests_d0, cl_d0 = run_d_refinement_block(
            0, ledger, d0_seeds, d0_specs, stats, rng, budget_s=total_s * 0.13, ils_share=0.30
        )
    finally:
        pool.close()

    # Final dual-table (frozen + latest v5) verification and atomic write of all 3 frontiers!
    print("\n[Phase 3 Final Audit] Re-verifying updated D=0, D=1, D=2 frontiers under frozen + latest v5 tables...", flush=True)
    e0 = save_frontier_json(P_D0, 0, bests_d0, cl_d0, d0_specs, stats["sylTriples"], ledger.new_evals, args.workers)
    e1 = save_frontier_json(P_D1, 1, bests_d1, cl_d1, d1_specs, stats["sylTriples"], ledger.new_evals, args.workers)
    e2 = save_frontier_json(P_D2, 2, bests_d2, cl_d2, d2_specs, stats["sylTriples"], ledger.new_evals, args.workers)

    print_summary(0, e0)
    print_summary(1, e1)
    print_summary(2, e2)
    print(f"\nPhase 3 completed! total_new_evals={ledger.new_evals}, elapsed={(time.monotonic()-t_start)/60:.1f} min", flush=True)


if __name__ == "__main__":
    main()
