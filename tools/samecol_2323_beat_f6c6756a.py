"""Dedicated Deep Hunt to Beat `f6c6756a` (D=1, G=9 [7,9,7], merges=4, r=4, M=14/19, wsx4,
1x=8.871408, 5x=8.1626, B=493/529, RP4=6.56%, LP4=9.38%, HomeQ5=41.35%, unclosed!).

Targets:
  1. STRICT head-to-head vs f6c6756a (`d1_m14_rp66`: D=1, M<=14/19, wsx4, RP4<=6.60%)
     -> Can we strictly beat 8.871408 (and certify [C])?
  2. `d1_m14_rp66_lp905`: D=1, M<=14/19, wsx4, RP4<=6.60% AND LP4<=9.05% (all 3 non-RP fingers <= Liandao!)
  3. `d1_m14_rp66_b498`:  D=1, M<=14/19, wsx4, RP4<=6.60% AND B>=498
  4. `d1_m14_rp60`:       D=1, M<=14/19, wsx4, RP4<=6.00% (bridges 6.56% -> 5.45%!)
  5. `d1_m14_rp66_5col`:  D=1, M<=14/19, wsx4_pcol (5 full cols!), RP4<=6.60%
  6. `d1_m14_rp66_free`:  D=1, M<=14/19, family="none" (column-lock relaxation check!), RP4<=6.60%
  7. `d1_m13_rp66`:       D=1, M<=13/19 (r=3, 3 rules!), wsx4, RP4<=6.60%
  8. `d2_m15_rp66`:       D=2, M<=15/20 (r=4, Liandao M=15), wsx4, RP4<=6.60% (both zh & ch SOLO!)
  9. `d2_m15_rp60`:       D=2, M<=15/20 (r=4), wsx4, RP4<=6.00%
"""
from __future__ import annotations

import argparse
import concurrent.futures
import itertools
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
    SOUND_KEYS_23,
    WorkerPool,
    canonicalize_state,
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

PROOF_JSON = ROOT / "research/config/toned-2323-d1-m14-rp75-proof-or-falsify.json"
UNIFIED_JSON = ROOT / "research/config/toned-2323-g9-lowrule-d0-d1-d2-unified-frontier.json"
OUT_F6C6 = ROOT / "research/config/toned-2323-rp66-f6c6756a-push-frontier.json"

SPECS_F: list[dict[str, Any]] = [
    {"name": "d1_m14_rp66",       "d": 1, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 14, "min_buckets": 0,   "priority": 4},
    {"name": "d1_m14_rp66_lp905", "d": 1, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0660, "lp_cap": 0.0905, "max_lower": 14, "min_buckets": 0, "priority": 3},
    {"name": "d1_m14_rp66_b498",  "d": 1, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 14, "min_buckets": 498, "priority": 2},
    {"name": "d1_m14_rp60",       "d": 1, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0600, "max_lower": 14, "min_buckets": 0,   "priority": 3},
    {"name": "d1_m14_rp66_5col",  "d": 1, "family": "wsx4_pcol", "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 14, "min_buckets": 0,   "priority": 2},
    {"name": "d1_m14_rp66_free",  "d": 1, "family": "none",      "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 14, "min_buckets": 0,   "priority": 2},
    {"name": "d1_m13_rp66",       "d": 1, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 13, "min_buckets": 0,   "priority": 2},
    {"name": "d2_m15_rp66",       "d": 2, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0660, "max_lower": 15, "min_buckets": 0,   "priority": 3},
    {"name": "d2_m15_rp60",       "d": 2, "family": "wsx4",      "g": 9, "max_merges": 4, "rp_cap": 0.0600, "max_lower": 15, "min_buckets": 0,   "priority": 2},
]
SPEC_MAP = {s["name"]: s for s in SPECS_F}

# Low-RP G=9 templates (P, ;, / never double-merged!)
GK_TEMPLATES: list[tuple[str, list[list[str]], list[int]]] = [
    # 0: f6c6756a / 95602158 exact wsx4 topology (Upper merges R,Y; Lower merges C,N; P,;,/ unmerged!)
    (
        "gk_f6c6",
        [
            ["W", "E", "T", "Y", "Q", "R", "Y", "P", "R"],
            ["S", "D", "G", "H", "L", "F", "J", "K", ";"],
            ["X", "C", "B", "N", "Z", "N", "/", "M", "C"],
        ],
        [2, 5, 3, 1, 0, 7, 6, 4, 8],
    ),
    # 1: wsx4_pcol_lowrp (5 full cols incl P;/ on lowest-freq group!)
    (
        "gk_5col_lowrp",
        [
            ["W", "E", "T", "Y", "Q", "R", "W", "R", "P"],
            ["S", "D", "G", "H", "L", "F", "J", "K", ";"],
            ["X", "C", "B", "N", "Z", "B", "M", "M", "/"],
        ],
        [5, 2, 3, 7, 6, 1, 0, 4, 8],
    ),
    # 2: wsx4_lowrp_idx (Upper merges R,T; Lower merges B,N; P;/ isolated on slot 8)
    (
        "gk_idx_lowrp",
        [
            ["W", "E", "T", "Y", "Q", "R", "R", "T", "P"],
            ["S", "D", "G", "H", "L", "F", "J", "K", ";"],
            ["X", "C", "B", "N", "Z", "B", "M", "N", "/"],
        ],
        [5, 6, 2, 3, 7, 1, 0, 4, 8],
    ),
]


def singleton_sig(st: dict) -> tuple[int, ...]:
    pt = st["partition"]
    return tuple(sorted(i for i in range(18) if pt.count(pt[i]) == 1))


def map_partition_to_template(pt: list[int], rf: list[float], slot_order: list[int]) -> list[int]:
    g_freq = [0.0] * 9
    for r, g in enumerate(pt):
        g_freq[g] += rf[r]
    ranked = sorted(range(9), key=lambda g: g_freq[g], reverse=True)
    g2s = {g: slot_order[rank] for rank, g in enumerate(ranked)}
    return [g2s[g] for g in pt]


def screen_rp66_onsets(stats: dict[str, Any]) -> tuple[list[tuple[list[str], str]], list[tuple[list[str], str]]]:
    """Exhaustively screen D=1 AND D=2 ergonomic onsets specifically targeting RP4 <= 6.60%
    (meaning rp_init <= 0.078, BOTH zh and ch off right pinky OR very low-freq initial on ; /!).
    """
    t0 = time.monotonic()
    ord_atoms = [ATOM_NAMES[i] for i in ORDINARY_INDICES]

    # --- D=1 exhaustive screen ---
    d1_scored: list[tuple[float, list[str], str]] = []
    seen1: set[tuple[str, ...]] = set()
    for atom in ord_atoms:
        ok = atom.upper()
        for dst in SOUND_KEYS_23:
            if dst == ok:
                continue
            # zh takes ok; ch off ; / (or on / if low rp)
            for ch in ("S", "C", "R", "K", "P", "F", "Z", "W", "Q", "E", "/", ";"):
                if ch == ok:
                    continue
                sh_list = ("E",) if ch != "E" else ("S", "C", "R", "K", "/", ";")
                for sh in sh_list:
                    for aeo in ("/", ";", "C", "R", "S", "K", "P", "M", "B", "F"):
                        if aeo == sh:
                            continue
                        fk = build_first_keys({atom: dst}, zh=ok, ch=ch, sh=sh, aeo=aeo)
                        t = tuple(fk)
                        if t in seen1:
                            continue
                        seen1.add(t)
                        sc = fast_onset_score(fk, stats)
                        if sc["rp_init"] > 0.080:
                            continue
                        obj = sc["coll"] + 0.012 * (23.0 - sc["used_keys"]) + 0.12 * max(0.0, sc["rp_init"] - 0.062) + 0.10 * max(0.0, sc["lp_init"] - 0.088)
                        d1_scored.append((obj, fk, f"{atom}>{dst}|zh={ok},ch={ch}"))
            # ch takes ok; zh on E/S/C/R/K/P
            for zh in ("E", "S", "C", "R", "K", "P", "F", "Z"):
                if zh == ok:
                    continue
                sh = "E" if zh != "E" else "S"
                for aeo in ("/", ";", "C", "R", "S", "K"):
                    fk = build_first_keys({atom: dst}, zh=zh, ch=ok, sh=sh, aeo=aeo)
                    t = tuple(fk)
                    if t in seen1:
                        continue
                    seen1.add(t)
                    sc = fast_onset_score(fk, stats)
                    if sc["rp_init"] > 0.080:
                        continue
                    obj = sc["coll"] + 0.012 * (23.0 - sc["used_keys"]) + 0.12 * max(0.0, sc["rp_init"] - 0.062) + 0.10 * max(0.0, sc["lp_init"] - 0.088)
                    d1_scored.append((obj, fk, f"{atom}>{dst}|zh={zh},ch={ok}"))

    d1_scored.sort(key=lambda x: x[0])
    d1_out: list[tuple[list[str], str]] = []
    by_mv1: dict[str, int] = {}
    for _, fk, tag in d1_scored:
        mv = tag.split("|")[0]
        if by_mv1.get(mv, 0) >= 3:
            continue
        by_mv1[mv] = by_mv1.get(mv, 0) + 1
        d1_out.append((fk, tag))
        if len(d1_out) >= 180:
            break

    # --- D=2 dual-evacuation screen (a1 -> ; AND a2 -> / or comp, BOTH zh & ch 100% SOLO off right pinky!) ---
    low_atoms = ["k", "p", "r", "s", "c", "z", "f", "b", "q", "m", "g", "d", "n"]
    d2_scored: list[tuple[float, list[str], str]] = []
    seen2: set[tuple[str, ...]] = set()
    for a1, a2 in itertools.permutations(low_atoms[:11], 2):
        k1, k2 = a1.upper(), a2.upper()
        for zh, ch in ((k1, k2), (k2, k1)):
            for aeo in ("C", "R", "S", "K", "P", "F", "Z", "M", "B", "/", ";"):
                fk = build_first_keys({a1: ";", a2: "/"}, zh=zh, ch=ch, sh="E", aeo=aeo)
                t = tuple(fk)
                if t in seen2:
                    continue
                seen2.add(t)
                sc = fast_onset_score(fk, stats)
                if sc["rp_init"] > 0.075:
                    continue
                obj = sc["coll"] + 0.012 * (23.0 - sc["used_keys"]) + 0.12 * max(0.0, sc["rp_init"] - 0.055) + 0.10 * max(0.0, sc["lp_init"] - 0.088)
                d2_scored.append((obj, fk, f"{a1}>;,{a2}>/|zh={zh},ch={ch}"))
        # Also a1 -> ; and a2 -> S/R/C/P (with AEO on /)
        for dst2 in ("S", "R", "C", "P", "K"):
            if dst2 in (k1, k2):
                continue
            for zh, ch in ((k1, k2), (k2, k1)):
                for aeo in ("/", "C", "R"):
                    fk = build_first_keys({a1: ";", a2: dst2}, zh=zh, ch=ch, sh="E", aeo=aeo)
                    t = tuple(fk)
                    if t in seen2:
                        continue
                    seen2.add(t)
                    sc = fast_onset_score(fk, stats)
                    if sc["rp_init"] > 0.075:
                        continue
                    obj = sc["coll"] + 0.012 * (23.0 - sc["used_keys"]) + 0.12 * max(0.0, sc["rp_init"] - 0.055)
                    d2_scored.append((obj, fk, f"{a1}>;,{a2}>{dst2}|zh={zh},ch={ch}"))

    d2_scored.sort(key=lambda x: x[0])
    d2_out: list[tuple[list[str], str]] = []
    by_mv2: dict[str, int] = {}
    for _, fk, tag in d2_scored:
        mv = tag.split("|")[0]
        if by_mv2.get(mv, 0) >= 2:
            continue
        by_mv2[mv] = by_mv2.get(mv, 0) + 1
        d2_out.append((fk, tag))
        if len(d2_out) >= 120:
            break

    print(f"Screened {len(d1_scored)} D=1 & {len(d2_scored)} D=2 RP4<=6.6% onsets in {time.monotonic()-t0:.2f}s -> D1:{len(d1_out)}, D2:{len(d2_out)}", flush=True)
    return d1_out, d2_out


def deep_2step_tunnel(ledger: EvalLedger, start_rec: dict, sp: dict, stats: dict, deadline: float, beam_w: int = 10) -> dict:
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

    r1_recs = ledger.eval_batch([(st, f"f_tun1:{sp['name']}") for st in r_up])
    sp_rel = {**sp, "max_lower": target_lower + 1, "rp_cap": sp["rp_cap"] + 0.009}
    r1_recs.sort(key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp_rel, triples) else pen_lowrule_spec(r, sp_rel, triples))
    stones = [r for r in r1_recs if r["hash"] != start_rec["hash"]][:beam_w]

    snap_cands: dict[str, dict] = {}
    for st1 in stones:
        if time.monotonic() >= deadline:
            break
        nbs2 = _gen_rhyme_ext(st1["state"], sp["family"], sp["max_merges"], max_lower=target_lower, require_797=True)
        nbs2.extend(generate_singleton_exchange_neighbors(st1["state"], sp["family"], sp["max_merges"], target_lower, d_val))
        for st in nbs2:
            h = state_hash(st)
            if h != start_rec["hash"] and h not in snap_cands:
                snap_cands[h] = st

    if not snap_cands or time.monotonic() >= deadline:
        return best

    snap_recs = ledger.eval_batch([(st, f"f_tun_dn:{sp['name']}") for st in list(snap_cands.values())[:460]])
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
                f"    [TUNNEL WIN!] {sp['name']}: {best['score1x']:.6f} -> {res['score1x']:.6f} (B={occupied_buckets(res['state'], triples)}, LP4={100*res['ergonomics']['lpPeak4']:.2f}%, RP4={100*res['ergonomics']['rpPeak4']:.2f}%)",
                flush=True,
            )
            best = res
    return best


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=42.0)
    parser.add_argument("--workers", type=int, default=14)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()

    t0 = time.monotonic()
    total_s = args.budget_minutes * 60.0
    dl_s2 = t0 + total_s * 0.45
    dl_s3 = t0 + total_s * 0.72
    dl_s4 = t0 + total_s * 0.94

    rng = random.Random(2026122320)
    stats = load_syllable_stats()
    triples = stats["sylTriples"]
    rstats = load_rhyme_collision_stats()
    rf = rstats["rootFreq"]

    # Load f6c6756a (anchor!), 7fce9006 (LP4<=9.05%), 95602158, 71c7372f (5-col rp55), 41072aae, f008dcb9, 95126db4
    pf = json.loads(PROOF_JSON.read_text(encoding="utf8"))
    uni = json.loads(UNIFIED_JSON.read_text(encoding="utf8"))
    st_f6c6 = next(x["state"] for x in pf["finalists"] if x["hash"].startswith("f6c6756a"))
    st_7fce = next(x["state"] for x in pf["finalists"] if x["hash"].startswith("7fce9006"))
    st_71c7 = next(x["state"] for x in uni["finalists"] if x["hash"].startswith("71c7372f"))
    st_f008 = next(x["state"] for x in uni["finalists"] if x["hash"].startswith("f008dcb9"))
    st_4107 = next(x["state"] for x in uni["finalists"] if x["hash"].startswith("41072aae"))
    st_0dc4 = next(x["state"] for x in uni["finalists"] if x["hash"].startswith("0dc43f12"))
    st_eb1b = next(x["state"] for x in uni["finalists"] if x["hash"].startswith("eb1b9f0c"))

    d1_onsets, d2_onsets = screen_rp66_onsets(stats)
    r4_parts = discover_globally_optimal_lowrule_partitions(rstats, 9, 4, n_trials=4000 if args.smoke else 20000, top_k=8 if args.smoke else 45, seed=2026122321)
    r3_parts = discover_globally_optimal_lowrule_partitions(rstats, 9, 3, n_trials=4000 if args.smoke else 15000, top_k=6 if args.smoke else 25, seed=2026122322)

    # Build rich Stage 1 seed batch!
    seeds: list[tuple[dict, str]] = [
        (st_f6c6, "anchor_f6c6"),
        (st_71c7, "prior_71c7"),
        (st_f008, "prior_f008"),
        (st_4107, "prior_4107"),
        # Immediate surgical combo: f6c6756a onset + 7fce9006 low-LP rhyme (LP4<=9.05% AND RP4<=6.56%!)
        (canonicalize_state({"firstKeys": list(st_f6c6["firstKeys"]), "groupKeys": st_7fce["groupKeys"], "partition": st_7fce["partition"]}), "combo_f6c6_7fce"),
        # f6c6756a onset + r=3 rhymes (0dc43f12 & eb1b9f0c)
        (canonicalize_state({"firstKeys": list(st_f6c6["firstKeys"]), "groupKeys": st_0dc4["groupKeys"], "partition": st_0dc4["partition"]}), "combo_f6c6_r3a"),
        (canonicalize_state({"firstKeys": list(st_f6c6["firstKeys"]), "groupKeys": st_eb1b["groupKeys"], "partition": st_eb1b["partition"]}), "combo_f6c6_r3b"),
    ]

    # Graft top D=1 RP4<=6.6% onsets onto f6c6756a, 71c7372f (5-col low-RP!), and 7fce9006!
    n1 = 20 if args.smoke else 160
    for idx, (fk, tag) in enumerate(d1_onsets[:n1]):
        seeds.append((canonicalize_state({"firstKeys": list(fk), "groupKeys": st_f6c6["groupKeys"], "partition": st_f6c6["partition"]}), f"d1_f6_{idx}"))
        if idx < (8 if args.smoke else 60):
            seeds.append((canonicalize_state({"firstKeys": list(fk), "groupKeys": st_71c7["groupKeys"], "partition": st_71c7["partition"]}), f"d1_71_{idx}"))
        if idx < (6 if args.smoke else 40):
            seeds.append((canonicalize_state({"firstKeys": list(fk), "groupKeys": st_0dc4["groupKeys"], "partition": st_0dc4["partition"]}), f"d1_r3_{idx}"))

    # Graft top D=2 RP4<=6.6% onsets (BOTH zh & ch SOLO!) onto f6c6756a, 71c7372f, f008dcb9!
    n2 = 15 if args.smoke else 100
    for idx, (fk, tag) in enumerate(d2_onsets[:n2]):
        seeds.append((canonicalize_state({"firstKeys": list(fk), "groupKeys": st_f6c6["groupKeys"], "partition": st_f6c6["partition"]}), f"d2_f6_{idx}"))
        if idx < (6 if args.smoke else 40):
            seeds.append((canonicalize_state({"firstKeys": list(fk), "groupKeys": st_f008["groupKeys"], "partition": st_f008["partition"]}), f"d2_f0_{idx}"))

    # Graft diverse global r=4 & r=3 basins onto f6c6756a onset + low-RP templates!
    for b_idx, (_, _, pt) in enumerate(r4_parts):
        for tname, gk, slot_ord in (GK_TEMPLATES if b_idx < 15 else GK_TEMPLATES[:1]):
            pt_al = map_partition_to_template(pt, rf, slot_ord)
            seeds.append((canonicalize_state({"firstKeys": list(st_f6c6["firstKeys"]), "groupKeys": gk, "partition": pt_al}), f"b4_{b_idx}_{tname}"))
    for b_idx, (_, _, pt) in enumerate(r3_parts):
        pt_al = map_partition_to_template(pt, rf, GK_TEMPLATES[0][2])
        seeds.append((canonicalize_state({"firstKeys": list(st_f6c6["firstKeys"]), "groupKeys": GK_TEMPLATES[0][1], "partition": pt_al}), f"b3_{b_idx}"))

    # Deduplicate
    dedup: dict[str, tuple[dict, str]] = {}
    for st, tag in seeds:
        m = memory_2323(st)
        if m["valid"] and m["g"] == 9 and m["usedRows"] == [7, 9, 7] and m["merges"] <= 4:
            h = state_hash(st)
            if h not in dedup:
                dedup[h] = (st, tag)
    seed_list = list(dedup.values())

    print(f"=== Deep Hunt to Beat f6c6756a (8.871408, RP4=6.56%, B=493, H5=41.35%) | budget={args.budget_minutes:.1f}m | seeds={len(seed_list)} ===", flush=True)
    pool = WorkerPool(n_workers=args.workers)
    ledger = EvalLedger(pool)
    bests: dict[str, dict] = {}
    closed: dict[str, bool] = {}

    def absorb(recs: list[dict]):
        for r in recs:
            if "buckets" not in r:
                r["buckets"] = occupied_buckets(r["state"], triples)
            for sp in SPECS_F:
                if sat_lowrule_spec(r, sp, triples):
                    nm = sp["name"]
                    if nm not in bests or r["score1x"] < bests[nm]["score1x"] - 1e-7:
                        prev = bests[nm]["score1x"] if nm in bests else 99.0
                        bests[nm] = r
                        closed[nm] = False
                        if nm == "d1_m14_rp66" and r["score1x"] < 8.871408 - 1e-6 and r["score1x"] < prev - 1e-6:
                            print(
                                f"  !!! [BEAT f6c6756a (D=1)!] {r['hash'][:8]}: 8.871408 -> {r['score1x']:.6f} B={r['buckets']} LP4={100*r['ergonomics']['lpPeak4']:.2f}% RP4={100*r['ergonomics']['rpPeak4']:.2f}% H5={100*r['ergonomics']['homeQ5']:.2f}% | {onset_summary(r['state']['firstKeys'])}",
                                flush=True,
                            )

    def print_board(title: str):
        print(f"\n--- {title} (evals={ledger.new_evals}, t={time.monotonic()-t0:.1f}s) ---", flush=True)
        for sp in SPECS_F:
            nm = sp["name"]
            if nm in bests:
                r = bests[nm]
                m, e = r["memory"], r["ergonomics"]
                cf = "[C]" if closed.get(nm) else "   "
                diff = r["score1x"] - 8.871408
                print(
                    f"  {nm:18s} {r['hash'][:8]} D{m['D']} M={m['lower']:2d}/{m['guard']:2d} B={r['buckets']:3d} 1x={r['score1x']:.6f} (vsF6={diff:+.5f}) LP4={100*e['lpPeak4']:4.2f}% RP4={100*e['rpPeak4']:4.2f}% H5={100*e['homeQ5']:5.2f}% {cf} | {onset_summary(r['state']['firstKeys'])}",
                    flush=True,
                )
            else:
                print(f"  {nm:18s} (none yet)", flush=True)

    try:
        # Stage 1: Evaluate all curated RP4<=6.6% D=1 & D=2 seeds
        recs = ledger.eval_batch(seed_list)
        absorb(recs)
        print_board("After Stage 1 (RP4<=6.6% Seed Scan)")

        # Stage 2: Multi-start sd_lowrule across diverse onset + rhyme basins!
        print(f"\n[Stage 2] Multi-start sd_lowrule across all 9 tracks...", flush=True)
        mstarts = {
            "d1_m14_rp66":       1 if args.smoke else 5,
            "d2_m15_rp66":       1 if args.smoke else 4,
            "d1_m14_rp66_lp905": 1 if args.smoke else 3,
            "d1_m14_rp60":       1 if args.smoke else 3,
            "d2_m15_rp60":       1 if args.smoke else 3,
            "d1_m14_rp66_b498":  1 if args.smoke else 2,
            "d1_m14_rp66_5col":  1 if args.smoke else 2,
            "d1_m14_rp66_free":  1 if args.smoke else 2,
            "d1_m13_rp66":       1 if args.smoke else 2,
        }
        rem_w = sum(mstarts.values())
        for nm, ks in mstarts.items():
            sp = SPEC_MAP[nm]
            rem = dl_s2 - time.monotonic()
            if rem <= 5.0:
                break
            alloc = rem * (ks / max(1, rem_w))
            rem_w -= ks

            cands = [
                r for r in ledger.records.values()
                if r["memory"]["D"] == sp["d"] and r["memory"]["g"] == 9 and r["memory"]["usedRows"] == [7, 9, 7]
                and sat_ext_family(r["state"], sp["family"])
            ]
            cands.sort(key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp, triples) else pen_lowrule_spec(r, sp, triples))
            picked: list[dict] = []
            seen_k: set[tuple[Any, ...]] = set()
            for r in cands:
                fk = r["state"]["firstKeys"]
                key = (tuple(onset_moves(fk)), fk[25], fk[2], singleton_sig(r["state"])[:2])
                if key not in seen_k:
                    picked.append(r)
                    seen_k.add(key)
                if len(picked) >= ks:
                    break
            if nm in bests and all(p["hash"] != bests[nm]["hash"] for p in picked):
                picked.insert(0, bests[nm])
                picked = picked[:ks]

            per = alloc / max(1, len(picked))
            for idx, st_r in enumerate(picked):
                if time.monotonic() >= dl_s2:
                    break
                res, cl = sd_lowrule(ledger, st_r, sp, stats, min(dl_s2, time.monotonic() + per), max_rounds=22, max_alt_onset=50)
                absorb([res])
                print(
                    f"  [S2] {nm:18s} #{idx+1}: {st_r['score1x']:.6f} -> {res['score1x']:.6f} (B={res.get('buckets')}, LP4={100*res['ergonomics']['lpPeak4']:.2f}%, RP4={100*res['ergonomics']['rpPeak4']:.2f}%, cl1={cl})",
                    flush=True,
                )

        absorb(list(ledger.records.values()))
        print_board("After Stage 2 (Multi-Start sd_lowrule)")

        # Stage 3: Soft-rule + Soft-RP Tunneling & Large-Kick ILS
        print(f"\n[Stage 3] Soft-rule + soft-RP tunneling + ILS...", flush=True)
        ordered = sorted(SPECS_F, key=lambda s: s["priority"], reverse=True)
        rem_p = sum(s["priority"] for s in ordered)
        for sp in ordered:
            nm = sp["name"]
            if nm not in bests:
                rem_p -= sp["priority"]
                continue
            rem = dl_s3 - time.monotonic()
            if rem <= 5.0:
                break
            alloc = rem * (sp["priority"] / max(1, rem_p))
            rem_p -= sp["priority"]
            tr_dl = min(dl_s3, time.monotonic() + alloc)

            rt = deep_2step_tunnel(ledger, bests[nm], sp, stats, min(tr_dl, time.monotonic() + alloc * 0.55), beam_w=2 if args.smoke else 9)
            absorb([rt])

            kicks = 0
            while time.monotonic() < tr_dl - 2.0 and kicks < (1 if args.smoke else 4):
                kicks += 1
                kicked = perturb_lowrule(bests[nm]["state"], sp["family"], sp["max_merges"], sp["max_lower"], sp["d"], rng, kicks=2 + (kicks % 3))
                kr = ledger.eval_batch([(kicked, f"f_ils:{nm}")])[0]
                ri, _ = sd_lowrule(ledger, kr, sp, stats, tr_dl, max_rounds=14, max_alt_onset=40)
                absorb([ri])

        absorb(list(ledger.records.values()))
        print_board("After Stage 3 (Tunneling + ILS)")

        # Stage 4: Exhaustive 2-Hop Closure on ALL 9 tracks!
        print(f"\n[Stage 4] Exhaustive two_hop_lowrule closure on ALL 9 tracks...", flush=True)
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
            tk = 12 if args.smoke else (42 if nm in ("d1_m14_rp66", "d2_m15_rp66") else 28)
            cur, is_cl, n_imp = two_hop_lowrule(ledger, bests[nm], sp, stats, min(dl_s4, time.monotonic() + alloc), top_k_near=tk)
            absorb([cur])
            if cur["hash"] == bests[nm]["hash"] and is_cl:
                closed[nm] = True
            print(f"  [S4] {nm:18s}: {before:.6f} -> {bests[nm]['score1x']:.6f} (imp={n_imp}, closed={closed.get(nm, False)}, B={bests[nm]['buckets']})", flush=True)

        absorb(list(ledger.records.values()))
        print_board("FINAL f6c6756a HUNT BOARD")
    finally:
        pool.close()

    if args.smoke:
        print(f"\n[SMOKE TEST PASSED] totalEvaluated={ledger.new_evals}, elapsed={time.monotonic()-t0:.1f}s", flush=True)
        return

    # Frozen + Latest Upstream v5 + 144x4096 Policy Audit!
    finalist_map: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in SPECS_F:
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
                "defaultMaxRelRegret": float(max_reg[default_idx]),
                "robustPolicy": policy_label(policies[rob_i]),
                "robust1x": pol_res[rob_i]["score"],
                "robustMaxRelRegret": float(max_reg[rob_i]),
            })
    finally:
        pool_pol.close()

    out = {
        "version": "toned-2323-rp66-f6c6756a-push-ckt61-v7-v1",
        "anchor": {"hash": "f6c6756a", "score1x": 8.871408, "rpPeak4": 0.0656, "buckets": 493},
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
    OUT_F6C6.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf8")
    print(f"\n=== Saved {OUT_F6C6} ({len(entries)} unique finalists, {ledger.new_evals} evals, {(time.monotonic()-t0)/60:.1f}m) ===", flush=True)
    for e in entries:
        m, eg, f, v = e["memory"], e["ergonomics"], e["frozen"], e["latestUpstreamV5"]
        cl = "C" if e["closed"] else "."
        print(
            f"  [{cl}] {','.join(e['tracks']):28s} ({e['hash'][:8]}) D{m['D']}/r{m['rules']} M={m['lower']}/{m['guard']} B={e['occupiedBuckets']} | "
            f"1x={f['score1x']:.6f}({f['score1x']-8.871408:+.5f}) 5x={f['scenarios']['5']:.4f} v5d={v['deltaVsLiandao']:+.4f} | "
            f"LP4={100*eg['lpPeak4']:4.2f}% RP4={100*eg['rpPeak4']:4.2f}% LI4={100*eg['liPeak4']:5.2f}% RI4={100*eg['riPeak4']:5.2f}% H5={100*eg['homeQ5']:5.2f}% SFBc={100*eg['sfbChar']:4.2f}% | {e['onset']}",
            flush=True,
        )
        print(e["diagram"])
        print()


if __name__ == "__main__":
    main()
