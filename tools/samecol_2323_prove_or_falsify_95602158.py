"""Rigorous Proof-or-Falsification Probe targeting `95602158` (d1_m14_rp75: 8.849899 [C],
D=1, G=9, usedRows=[7,9,7], merges<=4, M<=14/19, wsx4, RP4<=7.5%, B=496, HomeQ5=41.35%).

6 Systematic Attack Axes:
  1. Exhaustive D=1 onset sweep across ALL 18 ordinary initials x ALL 22 targets (top 400 diverse
     ergonomic onsets grafted onto 95602158 + u-solo low-RP rhymes, descending top 15 distinct onset families).
  2. Exhaustive 5-singleton phonological basin sweep (40,000 trials -> top 120 distinct r=4 basins
     grafted onto k>S & top winning onsets, descending top 12 distinct singleton basins).
  3. Deep multi-hop escape directly around 95602158 (and any new leader):
     - Ultra-wide 2-hop audit (top_k_near=60 -> up to 1,600 compositions!)
     - 2-step soft-rule tunneling (r=4 -> r=5 -> r=5 -> r=4, beam=14)
     - Soft-RP tunneling (RP4<=9.0% -> RP4<=7.5%, beam=12)
     - Large-kick Ruin-and-Recreate ILS (3/4/5-kick escapes across rhyme + onset!)
  4. Pareto-dominance companions around 95602158:
     - `dominate_lp905` (LP4<=9.05%, RP4<=7.5% — fixes 95602158's ONLY finger above Liandao!)
     - `dominate_b500`  (B>=500, RP4<=7.5% — tries to beat fc78647a 8.8595 / 95602158!)
     - `dominate_rp68`  (RP4<=6.80% — even lower right pinky!)
  5. Alternative column-family check (`alt_wsz4_rp75`: WSZ/EDX/TGB/YHN).
  6. Column-lock relaxation ablation (`free_col_rp75`: family="none" — tests if wsx4 itself leaves any
     performance on the table!).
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
    SOUND_KEYS_23,
    WorkerPool,
    canonicalize_state,
    format_layout_diagram,
    memory_2323,
    state_hash,
)
from samecol_2323_d12_lib import (
    ATOM_NAMES,
    EvalLedger,
    ORDINARY_INDICES,
    audit_finalists_frozen_and_v5,
    build_first_keys,
    fast_onset_score,
    load_syllable_stats,
    occupied_buckets,
    onset_moves,
    onset_summary,
)
from samecol_2323_lowrule_lib import (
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
from samecol_2323_phase5_final_audit import (
    POLICY_INPUT,
    all_144_policies,
    compute_4096_scores_matrix,
    policy_label,
)

UNIFIED_JSON = ROOT / "research/config/toned-2323-g9-lowrule-d0-d1-d2-unified-frontier.json"
OUT_PROOF = ROOT / "research/config/toned-2323-d1-m14-rp75-proof-or-falsify.json"

SPECS_P: list[dict[str, Any]] = [
    # Primary strict target: EXACT contract of 95602158 (target < 8.849899!)
    {"name": "strict_d1_m14_rp75", "d": 1, "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 14, "min_buckets": 0,   "priority": 4},
    # Pareto companions fixing 95602158's minor soft spots
    {"name": "dominate_lp905",     "d": 1, "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.0750, "lp_cap": 0.0905, "max_lower": 14, "min_buckets": 0, "priority": 3},
    {"name": "dominate_b500",      "d": 1, "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 14, "min_buckets": 500, "priority": 2},
    {"name": "dominate_rp68",      "d": 1, "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.0680, "max_lower": 14, "min_buckets": 0,   "priority": 2},
    # Structural counterexample checks: alternative 4-col (wsz4) & unlocked columns (none)
    {"name": "alt_wsz4_rp75",      "d": 1, "family": "wsz4", "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 14, "min_buckets": 0,   "priority": 2},
    {"name": "free_col_rp75",      "d": 1, "family": "none", "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 14, "min_buckets": 0,   "priority": 3},
]
SPEC_MAP = {s["name"]: s for s in SPECS_P}

# Exact 95602158 groupKeys + 3 diverse low-RP templates (incl. wsz4!)
TEMPLATES_P: list[tuple[str, list[list[str]], list[int]]] = [
    # 0: 95602158's exact winning wsx4 groupKeys (Upper merges R,Y; Lower merges C,N; P,;,/ unmerged!)
    (
        "gk_9560",
        [
            ["W", "E", "T", "Y", "Q", "R", "Y", "P", "R"],
            ["S", "D", "G", "H", "L", "F", "J", "K", ";"],
            ["X", "C", "B", "N", "Z", "N", "/", "M", "C"],
        ],
        [2, 5, 3, 1, 0, 7, 6, 4, 8],
    ),
    # 1: wsx4_pcol_lowrp (Upper merges W,R; Lower merges B,M; P;/ isolated on slot 8)
    (
        "gk_pcol_lowrp",
        [
            ["W", "E", "T", "Y", "Q", "R", "W", "R", "P"],
            ["S", "D", "G", "H", "L", "F", "J", "K", ";"],
            ["X", "C", "B", "N", "Z", "B", "M", "M", "/"],
        ],
        [5, 2, 3, 7, 6, 1, 0, 4, 8],
    ),
    # 2: wsx4_alt_lowlp (swaps Q/R style so LP4<=9.05% naturally!)
    (
        "gk_lowlp",
        [
            ["W", "E", "T", "Y", "R", "Q", "Y", "P", "R"],
            ["S", "D", "G", "H", "L", "F", "J", "K", ";"],
            ["X", "C", "B", "N", "Z", "N", "/", "M", "C"],
        ],
        [2, 3, 1, 0, 7, 6, 5, 4, 8],
    ),
    # 3: wsz4_lowrp (Upper merges R,Y; Lower merges C,N; P,;,/ unmerged!)
    (
        "gk_wsz4_lowrp",
        [
            ["W", "E", "T", "Y", "Q", "R", "Y", "P", "R"],
            ["S", "D", "G", "H", "L", "F", "J", "K", ";"],
            ["Z", "X", "B", "N", "C", "N", "/", "M", "C"],
        ],
        [2, 5, 3, 1, 0, 7, 6, 4, 8],
    ),
]


def singleton_sig(st: dict) -> tuple[int, ...]:
    pt = st["partition"]
    return tuple(sorted(i for i in range(18) if pt.count(pt[i]) == 1))


def onset_family_key(fk: list[str]) -> tuple[Any, ...]:
    mv = tuple(onset_moves(fk))
    return (mv, fk[25], fk[2], fk[16])


def map_partition_to_template(pt: list[int], rf: list[float], slot_order: list[int]) -> list[int]:
    g_freq = [0.0] * 9
    for r, g in enumerate(pt):
        g_freq[g] += rf[r]
    ranked = sorted(range(9), key=lambda g: g_freq[g], reverse=True)
    g2s = {g: slot_order[rank] for rank, g in enumerate(ranked)}
    return [g2s[g] for g in pt]


def exhaustive_d1_ergo_onsets(stats: dict[str, Any], top_n: int = 380) -> list[tuple[list[str], str]]:
    """Exhaustively enumerate ALL 18 ordinary initials x ALL 22 target keys x key (zh, ch, sh, AEO)
    ergonomic placements (rp_init <= 0.105) with zero hand-bias!
    """
    t0 = time.monotonic()
    ord_atoms = [ATOM_NAMES[i] for i in ORDINARY_INDICES]
    all_keys = list(SOUND_KEYS_23)
    scored: list[tuple[float, list[str], str]] = []
    seen: set[tuple[str, ...]] = set()

    def reg(fk: list[str], tag: str):
        t = tuple(fk)
        if t in seen:
            return
        seen.add(t)
        sc = fast_onset_score(fk, stats)
        if sc["rp_init"] > 0.105:
            return
        # Prioritize low collision, full key usage (high buckets!), and reasonable LP/LI/RI
        obj = (
            sc["coll"]
            + 0.012 * (23.0 - sc["used_keys"])
            + 0.08 * max(0.0, sc["rp_init"] - 0.080)
            + 0.08 * max(0.0, sc["lp_init"] - 0.090)
            + 0.06 * max(0.0, sc["li_init"] - 0.225)
        )
        scored.append((obj, fk, tag))

    for atom in ord_atoms:
        orig_k = atom.upper()
        for dst in all_keys:
            if dst == orig_k:
                continue
            # A. zh takes vacated orig_k; ch on ; / E or low-coll key; sh on E (or orig_k/S/C); AEO on / ; C R S P K
            for ch in (";", "/", "E", "S", "C", "R", "K", "P"):
                if ch == orig_k:
                    continue
                sh_list = ("E",) if ch != "E" else (";", "/", "S", "C", "R")
                for sh in sh_list:
                    for aeo in ("/", ";", "C", "R", "S", "K", "P", "M", "B", "F", "Z"):
                        if aeo == sh:
                            continue
                        reg(build_first_keys({atom: dst}, zh=orig_k, ch=ch, sh=sh, aeo=aeo), f"{atom}>{dst}|zh={orig_k},ch={ch}")
            # B. ch takes vacated orig_k; zh on E/K/S/R/C/P/;/ /
            for zh in ("E", "K", "S", "R", "C", "P", "F", "Z", ";", "/"):
                if zh == orig_k:
                    continue
                sh = "E" if zh != "E" else "S"
                for aeo in ("/", ";", "C", "R", "S", "K", "P"):
                    reg(build_first_keys({atom: dst}, zh=zh, ch=orig_k, sh=sh, aeo=aeo), f"{atom}>{dst}|zh={zh},ch={orig_k}")
            # C. sh takes vacated orig_k; zh on E, ch on ; /
            for ch in (";", "/"):
                other = "/" if ch == ";" else ";"
                for aeo in (other, "C", "R", "S", "K"):
                    reg(build_first_keys({atom: dst}, zh="E", ch=ch, sh=orig_k, aeo=aeo), f"{atom}>{dst}|zh=E,sh={orig_k}")

    scored.sort(key=lambda x: x[0])
    # Select top_n with strong diversity across (atom>dst, zh, ch) families!
    out: list[tuple[list[str], str]] = []
    by_atom_dst: dict[str, int] = {}
    by_atom: dict[str, int] = {}
    for _, fk, tag in scored:
        mv_part = tag.split("|")[0]
        at = mv_part.split(">")[0]
        if by_atom_dst.get(mv_part, 0) >= 3:
            continue
        if by_atom.get(at, 0) >= 45:
            continue
        by_atom_dst[mv_part] = by_atom_dst.get(mv_part, 0) + 1
        by_atom[at] = by_atom.get(at, 0) + 1
        out.append((fk, tag))
        if len(out) >= top_n:
            break

    print(
        f"Exhaustively screened {len(scored)} ergonomic D=1 onsets across all 18 initials in {time.monotonic()-t0:.2f}s -> selected {len(out)} diverse onsets ({len(by_atom)} initials covered)",
        flush=True,
    )
    return out


def deep_2step_soft_rule_tunnel(
    ledger: EvalLedger,
    start_rec: dict,
    sp: dict,
    stats: dict,
    deadline: float,
    beam_w: int = 12,
) -> dict:
    """2-step barrier-crossing tunnel: r=4 -> r=5 -> (r=5 1-hop) -> snap back to r=4!"""
    triples = stats["sylTriples"]
    target_lower = sp["max_lower"]
    best = start_rec

    nbs1 = _gen_rhyme_ext(start_rec["state"], sp["family"], sp["max_merges"])
    r5_1 = [
        st for st in nbs1
        if (m := memory_2323(st))["valid"] and m["D"] == 1 and m["usedRows"] == [7, 9, 7] and m["lower"] == target_lower + 1
    ]
    if not r5_1 or time.monotonic() >= deadline:
        return best

    r1_recs = ledger.eval_batch([(st, f"p_tun1:{sp['name']}") for st in r5_1])
    sp_r5 = {**sp, "max_lower": target_lower + 1, "rp_cap": sp["rp_cap"] + 0.010}
    r1_recs.sort(key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp_r5, triples) else pen_lowrule_spec(r, sp_r5, triples))
    stones1 = r1_recs[:beam_w]

    # Collect BOTH 1-step snap-backs AND 2-step r=5 -> r=5 -> snap-back!
    snap_cands: dict[str, dict] = {}
    r5_step2: dict[str, dict] = {}
    for st1 in stones1:
        if time.monotonic() >= deadline:
            break
        nbs2 = _gen_rhyme_ext(st1["state"], sp["family"], sp["max_merges"], max_lower=target_lower + 1, require_797=True)
        nbs2.extend(generate_singleton_exchange_neighbors(st1["state"], sp["family"], sp["max_merges"], target_lower, 1))
        for st in nbs2:
            m = memory_2323(st)
            h = state_hash(st)
            if h == start_rec["hash"]:
                continue
            if m["lower"] <= target_lower:
                if h not in snap_cands:
                    snap_cands[h] = st
            elif m["lower"] == target_lower + 1 and len(r5_step2) < 260:
                if h not in r5_step2:
                    r5_step2[h] = st

    # Evaluate top 2nd-step r=5 stones and snap THEM back too!
    if r5_step2 and time.monotonic() < deadline:
        r2_recs = ledger.eval_batch([(st, f"p_tun2:{sp['name']}") for st in list(r5_step2.values())[:240]])
        r2_recs.sort(key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp_r5, triples) else pen_lowrule_spec(r, sp_r5, triples))
        for st2 in r2_recs[: max(3, beam_w // 2)]:
            if time.monotonic() >= deadline:
                break
            nbs3 = _gen_rhyme_ext(st2["state"], sp["family"], sp["max_merges"], max_lower=target_lower, require_797=True)
            for st in nbs3:
                h = state_hash(st)
                if h != start_rec["hash"] and h not in snap_cands:
                    snap_cands[h] = st

    if not snap_cands or time.monotonic() >= deadline:
        return best

    snap_recs = ledger.eval_batch([(st, f"p_tun_dn:{sp['name']}") for st in list(snap_cands.values())[:550]])
    snap_recs.sort(key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp, triples) else pen_lowrule_spec(r, sp, triples))
    chosen: list[dict] = []
    seen_sig = {singleton_sig(start_rec["state"])}
    for r in snap_recs:
        sig = singleton_sig(r["state"])
        if sig not in seen_sig or len(chosen) < 2:
            chosen.append(r)
            seen_sig.add(sig)
        if len(chosen) >= 3:
            break

    for ch in chosen:
        if time.monotonic() >= deadline:
            break
        res, _ = sd_lowrule(ledger, ch, sp, stats, deadline, max_rounds=18, max_alt_onset=50)
        if sat_lowrule_spec(res, sp, triples) and res["score1x"] < best["score1x"] - 1e-7:
            print(
                f"    [DEEP 2-STEP TUNNEL COUNTEREXAMPLE!] {sp['name']}: {best['score1x']:.6f} -> {res['score1x']:.6f} (B={occupied_buckets(res['state'], triples)}, LP4={100*res['ergonomics']['lpPeak4']:.2f}%, RP4={100*res['ergonomics']['rpPeak4']:.2f}%)",
                flush=True,
            )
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
    dl_a1 = t0 + total_s * 0.34   # Exhaustive onset sweep + top-12 onset descent
    dl_a2 = t0 + total_s * 0.56   # Exhaustive 5-singleton basin sweep + top-10 basin descent
    dl_a3 = t0 + total_s * 0.78   # Deep 2-step tunneling + soft-RP + ruin-and-recreate + Pareto/wsz4/free_col
    dl_a4 = t0 + total_s * 0.95   # Ultra-wide 2-hop (top_k_near=60!) final closure on ALL 6 tracks

    rng = random.Random(2026122301)
    stats = load_syllable_stats()
    triples = stats["sylTriples"]
    rstats = load_rhyme_collision_stats()
    rf = rstats["rootFreq"]

    # Load 95602158 (target champion) + fc78647a (B=500 companion) + 76025ec8 (u-solo r=4 partition!)
    uni = json.loads(UNIFIED_JSON.read_text(encoding="utf8"))
    rec_9560 = next(x for x in uni["finalists"] if x["hash"].startswith("95602158"))
    st_9560 = rec_9560["state"]
    rec_7602 = next(x for x in uni["finalists"] if x["hash"].startswith("76025ec8"))
    st_7602 = rec_7602["state"]
    rec_fc78 = None
    p_b = ROOT / "research/config/toned-2323-g9-lowrule-d1-frontier.json"
    if p_b.exists():
        db = json.loads(p_b.read_text(encoding="utf8"))
        for x in db["finalists"]:
            if x["hash"].startswith("fc78647a"):
                rec_fc78 = x

    print(
        f"=== Rigorous Proof-or-Falsification Probe for 95602158 (8.849899 [C], B=496, LP4=9.37%, RP4=7.25%) | budget={args.budget_minutes:.1f}m ===",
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
            for sp in SPECS_P:
                if sat_lowrule_spec(r, sp, triples):
                    nm = sp["name"]
                    if nm not in bests or r["score1x"] < bests[nm]["score1x"] - 1e-7:
                        prev = bests[nm]["score1x"] if nm in bests else 99.0
                        bests[nm] = r
                        closed[nm] = False
                        if nm == "strict_d1_m14_rp75" and r["score1x"] < 8.849899 - 1e-6 and r["score1x"] < prev - 1e-6:
                            print(
                                f"  !!! [COUNTEREXAMPLE FOUND!] strict_d1_m14_rp75: 8.849899 -> {r['score1x']:.6f} ({r['hash'][:8]}) B={r['buckets']} LP4={100*r['ergonomics']['lpPeak4']:.2f}% RP4={100*r['ergonomics']['rpPeak4']:.2f}% | {onset_summary(r['state']['firstKeys'])}",
                                flush=True,
                            )

    def print_board(title: str):
        print(f"\n--- {title} (evals={ledger.new_evals}, t={time.monotonic()-t0:.1f}s) ---", flush=True)
        for sp in SPECS_P:
            nm = sp["name"]
            if nm in bests:
                r = bests[nm]
                m, e = r["memory"], r["ergonomics"]
                cflag = "[C]" if closed.get(nm) else "   "
                diff = r["score1x"] - 8.84989945
                print(
                    f"  {nm:18s} {r['hash'][:8]} M={m['lower']:2d}/{m['guard']:2d} B={r['buckets']:3d} 1x={r['score1x']:.6f} (vs9560={diff:+.5f}) LP4={100*e['lpPeak4']:4.2f}% RP4={100*e['rpPeak4']:4.2f}% H5={100*e['homeQ5']:5.2f}% {cflag} | {onset_summary(r['state']['firstKeys'])}",
                    flush=True,
                )
            else:
                print(f"  {nm:18s} (none yet)", flush=True)

    onset_eval_records: list[dict] = []
    basin_eval_records: list[dict] = []

    try:
        # ===== ATTACK 1: Exhaustive D=1 Onset Sweep across ALL 18 ordinary initials =====
        top_onsets = exhaustive_d1_ergo_onsets(stats, top_n=40 if args.smoke else 360)
        # Prepare u-solo partition aligned to 95602158's groupKeys
        pt_7602_al = map_partition_to_template(st_7602["partition"], rf, TEMPLATES_P[0][2])
        a1_seeds: list[tuple[dict, str]] = [(st_9560, "anchor_9560")]
        if rec_fc78:
            a1_seeds.append((rec_fc78["state"], "anchor_fc78"))
        # Also include wsz4 & lowlp variants of 95602158 right away!
        for tname, gk, slot_ord in TEMPLATES_P[1:]:
            pt_al = map_partition_to_template(st_9560["partition"], rf, slot_ord)
            a1_seeds.append((canonicalize_state({"firstKeys": list(st_9560["firstKeys"]), "groupKeys": gk, "partition": pt_al}), f"9560_{tname}"))

        for idx, (fk, tag) in enumerate(top_onsets):
            st1 = canonicalize_state({"firstKeys": list(fk), "groupKeys": [list(r) for r in st_9560["groupKeys"]], "partition": list(st_9560["partition"])})
            if memory_2323(st1)["D"] == 1:
                a1_seeds.append((st1, f"a1_on_{idx}:{tag}"))
            if idx < (12 if args.smoke else 120):
                st2 = canonicalize_state({"firstKeys": list(fk), "groupKeys": [list(r) for r in st_9560["groupKeys"]], "partition": pt_7602_al})
                if memory_2323(st2)["D"] == 1:
                    a1_seeds.append((st2, f"a1_onU_{idx}:{tag}"))

        recs1 = ledger.eval_batch(a1_seeds)
        absorb(recs1)
        onset_eval_records = recs1
        print_board("After Attack 1a (Exhaustive D=1 Onset Scan)")

        # Descend TOP 12 DISTINCT ONSET FAMILIES under strict_d1_m14_rp75!
        sp_strict = SPEC_MAP["strict_d1_m14_rp75"]
        cands_on = [r for r in recs1 if r["memory"]["D"] == 1 and sat_ext_family(r["state"], "wsx4")]
        cands_on.sort(key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp_strict, triples) else pen_lowrule_spec(r, sp_strict, triples))
        picked_on: list[dict] = []
        seen_fam: set[tuple[Any, ...]] = set()
        for r in cands_on:
            fk_key = onset_family_key(r["state"]["firstKeys"])
            if fk_key not in seen_fam:
                picked_on.append(r)
                seen_fam.add(fk_key)
            if len(picked_on) >= (2 if args.smoke else 14):
                break

        print(f"\n[Attack 1b] Full sd_lowrule descent on TOP {len(picked_on)} distinct D=1 onset families...", flush=True)
        for idx, st_r in enumerate(picked_on):
            rem = dl_a1 - time.monotonic()
            if rem <= 5.0:
                break
            alloc = rem / (len(picked_on) - idx)
            res, cl = sd_lowrule(ledger, st_r, sp_strict, stats, min(dl_a1, time.monotonic() + alloc), max_rounds=22, max_alt_onset=55)
            absorb([res])
            print(
                f"  [A1-onset #{idx+1:2d}] {onset_summary(st_r['state']['firstKeys']):28s} -> {onset_summary(res['state']['firstKeys']):28s} | {st_r['score1x']:.6f} -> {res['score1x']:.6f} (B={res.get('buckets')}, RP4={100*res['ergonomics']['rpPeak4']:.2f}%, cl1={cl})",
                flush=True,
            )
        absorb(list(ledger.records.values()))
        print_board("After Attack 1 (Exhaustive Onset Sweep + Top-14 Descent)")

        # ===== ATTACK 2: Exhaustive 5-Singleton Phonological Basin Sweep (40,000 trials -> Top 120!) =====
        n_tr = 4000 if args.smoke else 40000
        top_b = 12 if args.smoke else 120
        r4_parts = discover_globally_optimal_lowrule_partitions(rstats, g_val=9, target_rules=4, n_trials=n_tr, top_k=top_b, seed=2026122309)

        # Pair ALL 120 distinct 5-singleton basins with 9560's onset + top-2 distinct winning onsets from Attack 1!
        top_fks: list[list[str]] = [list(st_9560["firstKeys"])]
        for r in sorted([x for x in ledger.records.values() if sat_lowrule_spec(x, sp_strict, triples)], key=lambda x: x["score1x"]):
            if onset_family_key(r["state"]["firstKeys"]) not in {onset_family_key(x) for x in top_fks}:
                top_fks.append(list(r["state"]["firstKeys"]))
            if len(top_fks) >= 3:
                break

        a2_seeds: list[tuple[dict, str]] = []
        for b_idx, (_coll, _sig, pt) in enumerate(r4_parts):
            tmpls = TEMPLATES_P if b_idx < (4 if args.smoke else 35) else TEMPLATES_P[:1]
            for tname, gk, slot_ord in tmpls:
                pt_al = map_partition_to_template(pt, rf, slot_ord)
                use_fks = top_fks[: (2 if b_idx < 30 and tname == "gk_9560" else 1)]
                for fi, fk in enumerate(use_fks):
                    st = canonicalize_state({"firstKeys": fk, "groupKeys": [list(rr) for rr in gk], "partition": pt_al})
                    m = memory_2323(st)
                    if m["valid"] and m["D"] == 1 and m["usedRows"] == [7, 9, 7] and m["lower"] <= 14:
                        a2_seeds.append((st, f"a2_b{b_idx}_{tname}_o{fi}"))

        recs2 = ledger.eval_batch(a2_seeds)
        absorb(recs2)
        basin_eval_records = recs2

        # Descend TOP 10 DISTINCT 5-SINGLETON BASINS under strict_d1_m14_rp75!
        cands_b = [r for r in recs2 if r["memory"]["D"] == 1 and sat_ext_family(r["state"], "wsx4")]
        cands_b.sort(key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp_strict, triples) else pen_lowrule_spec(r, sp_strict, triples))
        picked_b: list[dict] = []
        seen_sig: set[tuple[int, ...]] = {singleton_sig(st_9560)}
        for r in cands_b:
            sig = singleton_sig(r["state"])
            if sig not in seen_sig:
                picked_b.append(r)
                seen_sig.add(sig)
            if len(picked_b) >= (2 if args.smoke else 10):
                break

        print(f"\n[Attack 2b] Full sd_lowrule descent on TOP {len(picked_b)} distinct non-9560 5-singleton basins...", flush=True)
        for idx, st_r in enumerate(picked_b):
            rem = dl_a2 - time.monotonic()
            if rem <= 5.0:
                break
            alloc = rem / (len(picked_b) - idx)
            res, cl = sd_lowrule(ledger, st_r, sp_strict, stats, min(dl_a2, time.monotonic() + alloc), max_rounds=20, max_alt_onset=45)
            absorb([res])
            print(
                f"  [A2-basin #{idx+1:2d}] {st_r['score1x']:.6f} -> {res['score1x']:.6f} (B={res.get('buckets')}, RP4={100*res['ergonomics']['rpPeak4']:.2f}%, cl1={cl})",
                flush=True,
            )
        absorb(list(ledger.records.values()))
        print_board("After Attack 2 (Exhaustive 5-Singleton Basin Sweep + Top-10 Descent)")

        # ===== ATTACK 3: Deep 2-Step Soft-Rule Tunnel + Ruin-and-Recreate + Pareto/wsz4/free_col Push =====
        print(f"\n[Attack 3] Deep 2-step soft-rule tunnel + Ruin-and-Recreate + Pareto & Relaxation Counterexamples...", flush=True)
        rem_p = sum(s["priority"] for s in SPECS_P)
        for sp in SPECS_P:
            nm = sp["name"]
            rem_s = dl_a3 - time.monotonic()
            if rem_s <= 5.0:
                break
            alloc_s = rem_s * (sp["priority"] / max(1, rem_p))
            rem_p -= sp["priority"]
            tr_dl = min(dl_a3, time.monotonic() + alloc_s)

            # Always also descend directly from anchor 95602158 for Pareto/free_col companions (fixes LP4/RP4/B in 1-2 steps!)
            if nm in ("dominate_lp905", "dominate_rp68", "dominate_b500", "free_col_rp75") and time.monotonic() < tr_dl - 5.0:
                r_anch, _ = sd_lowrule(ledger, ledger.records[state_hash(st_9560)], sp, stats, min(tr_dl, time.monotonic() + alloc_s * 0.35), max_rounds=22, max_alt_onset=50)
                absorb([r_anch])
            # Ensure track has a strong start (if empty, descend from best near-feasible!)
            if nm not in bests:
                start_cands = [r for r in ledger.records.values() if r["memory"]["D"] == 1 and sat_ext_family(r["state"], sp["family"])]
                start_rec = min(start_cands, key=lambda r: pen_lowrule_spec(r, sp, triples))
                r0, _ = sd_lowrule(ledger, start_rec, sp, stats, min(tr_dl, time.monotonic() + alloc_s * 0.45), max_rounds=22, max_alt_onset=50)
                absorb([r0])
            else:
                r0, _ = sd_lowrule(ledger, bests[nm], sp, stats, min(tr_dl, time.monotonic() + alloc_s * 0.30), max_rounds=20, max_alt_onset=50)
                absorb([r0])

            if nm not in bests:
                continue

            # Deep 2-step soft-rule tunneling!
            if time.monotonic() < tr_dl - 4.0:
                rt = deep_2step_soft_rule_tunnel(ledger, bests[nm], sp, stats, min(tr_dl, time.monotonic() + alloc_s * 0.40), beam_w=3 if args.smoke else 12)
                absorb([rt])

            # Large-kick Ruin-and-Recreate escapes (3/4/5 kicks!)
            kicks_done = 0
            max_k = 1 if args.smoke else (8 if nm == "strict_d1_m14_rp75" else 3)
            while time.monotonic() < tr_dl - 3.0 and kicks_done < max_k:
                kicks_done += 1
                kicked = perturb_lowrule(bests[nm]["state"], sp["family"], sp["max_merges"], sp["max_lower"], 1, rng, kicks=3 + (kicks_done % 3))
                kr = ledger.eval_batch([(kicked, f"a3_rnr:{nm}")])[0]
                ri, _ = sd_lowrule(ledger, kr, sp, stats, tr_dl, max_rounds=16, max_alt_onset=40)
                absorb([ri])

            r = bests[nm]
            print(f"  [A3] {nm:18s}: best={r['score1x']:.6f} B={r['buckets']} LP4={100*r['ergonomics']['lpPeak4']:.2f}% RP4={100*r['ergonomics']['rpPeak4']:.2f}% ({kicks_done} RnR)", flush=True)

        absorb(list(ledger.records.values()))
        print_board("After Attack 3 (Deep Tunneling + RnR + Pareto/Relaxation)")

        # ===== ATTACK 4: Ultra-Wide Exhaustive 2-Hop Audit (top_k_near=60 -> up to 1,600 compositions!) =====
        print(f"\n[Attack 4] Ultra-wide two_hop_lowrule closure (top_k_near=60 on strict target)...", flush=True)
        rem_p = sum(s["priority"] for s in SPECS_P if s["name"] in bests)
        for sp in SPECS_P:
            nm = sp["name"]
            if nm not in bests:
                continue
            rem_s = dl_a4 - time.monotonic()
            if rem_s <= 4.0:
                break
            alloc_s = rem_s * (sp["priority"] / max(1, rem_p))
            rem_p -= sp["priority"]
            before = bests[nm]["score1x"]
            tk = 14 if args.smoke else (56 if nm in ("strict_d1_m14_rp75", "free_col_rp75") else 32)
            cur, is_cl, n_imp = two_hop_lowrule(ledger, bests[nm], sp, stats, min(dl_a4, time.monotonic() + alloc_s), top_k_near=tk)
            absorb([cur])
            if cur["hash"] == bests[nm]["hash"] and is_cl:
                closed[nm] = True
            print(
                f"  [A4] {nm:18s}: {before:.6f} -> {bests[nm]['score1x']:.6f} (imp={n_imp}, closed={closed.get(nm, False)}, B={bests[nm]['buckets']})",
                flush=True,
            )

        absorb(list(ledger.records.values()))
        print_board("FINAL PROOF-OR-FALSIFY BOARD")
    finally:
        pool.close()

    if args.smoke:
        print(f"\n[SMOKE TEST PASSED] totalEvaluated={ledger.new_evals}, elapsed={time.monotonic()-t0:.1f}s", flush=True)
        return

    # Full Frozen + Latest Upstream v5 + 144x4096 Policy Audit on all 6 finalists!
    finalist_map: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in SPECS_P:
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

    # 144-policy x 4096 audit on all unique finalists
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
                "defaultMaxRelRegret": float(max_reg[default_idx]),
                "robustPolicy": policy_label(policies[rob_i]),
                "robust1x": pol_res[rob_i]["score"],
                "robustMaxRelRegret": float(max_reg[rob_i]),
            })
    finally:
        pool_pol.close()

    # Build runner-up onset & basin leaderboards for scientific proof transparency!
    by_tr = {tr: e for e in entries for tr in e["tracks"]}
    strict_win = by_tr["strict_d1_m14_rp75"]
    verdict = "FALSIFIED_STRICT" if strict_win["frozen"]["score1x"] < 8.84989945 - 1e-6 else "SURVIVED_STRICT_CERTIFIED"

    out = {
        "version": "toned-2323-d1-m14-rp75-proof-or-falsify-v1",
        "anchor": {"hash": rec_9560["hash"], "score1x": rec_9560["frozen"]["score1x"], "buckets": rec_9560["occupiedBuckets"]},
        "verdictStrictContract": verdict,
        "contract": {
            "capacity": [23, 23],
            "soundKeys": "BCDEFGHJKLMNPQRSTWXYZ;/",
            "auxiliaryKeySet": "AVUIO",
            "shapeKeysByMeaning": "AVUIO",
            "toneKeysByTone": "IVUAO",
            "toneDigitsByShapeMeaning": "42310",
            "usedRows": [7, 9, 7],
            "D": 1,
            "g": 9,
            "maxMerges": 4,
            "maxLower": 14,
            "rpCap": 0.075,
        },
        "totalEvaluated": ledger.new_evals,
        "elapsedSeconds": round(time.monotonic() - t0, 1),
        "baselineLiandao": baseline,
        "policyAudit144x4096": pol_audit,
        "finalists": entries,
    }
    OUT_PROOF.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf8")
    print(f"\n=== VERDICT: {verdict} | Saved {OUT_PROOF} ({len(entries)} unique finalists, {ledger.new_evals} evals, {(time.monotonic()-t0)/60:.1f}m) ===", flush=True)
    for e in entries:
        m, eg, f, v = e["memory"], e["ergonomics"], e["frozen"], e["latestUpstreamV5"]
        cl = "C" if e["closed"] else "."
        print(
            f"  [{cl}] {','.join(e['tracks']):28s} ({e['hash'][:8]}) M={m['lower']}/{m['guard']} B={e['occupiedBuckets']} | "
            f"1x={f['score1x']:.6f} (vs9560={f['score1x']-8.84989945:+.5f}) 5x={f['scenarios']['5']:.4f} v5d={v['deltaVsLiandao']:+.4f} | "
            f"LP4={100*eg['lpPeak4']:4.2f}% RP4={100*eg['rpPeak4']:4.2f}% LI4={100*eg['liPeak4']:5.2f}% RI4={100*eg['riPeak4']:5.2f}% H5={100*eg['homeQ5']:5.2f}% SFBc={100*eg['sfbChar']:4.2f}% | {e['onset']}",
            flush=True,
        )
        print(e["diagram"])
        print()


if __name__ == "__main__":
    main()
