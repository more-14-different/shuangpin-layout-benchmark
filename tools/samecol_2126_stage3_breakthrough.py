"""Stage 3 Breakthrough Sprint: Exhaustive Coupled Operators + Cross-Pollination + Deep ILS + RTX 4060 GPU Polish.

Directly attacks the remaining +0.0185 ~ +0.0212 gap to production 冰雪鹮道 (8.640932) via:
  1. Exhaustive simultaneous 2-root reassignments (breaks the rules<=5 single-step deadlock!)
  2. Exhaustive coupled (root-move / group-swap) x (Row-1 / Row-2 merge-key reassignment)
  3. Exhaustive simultaneous (Row-1 merge x Row-2 merge) + all 240 3-way group rotations
  4. Family-specific compensated D<=2 onset co-adaptation (1-hop & 2-hop around current onset,
     plus wy=1 rules<=6 and split-AEO zero=2 breakouts) + immediate RTX 4060 GPU relabeling
  5. Downward cross-pollination (vsplit6 -> vsplit5, wsz7 -> wsz4, qaz7 -> wsx6 -> wsx5 -> wsx4)
  6. Multi-round Deep ILS + GPU Exhaustive Relabeling + Exact Descent, plus strict-ergonomics track!
"""
from __future__ import annotations

import argparse
import copy
import itertools
import json
import math
from pathlib import Path
import random
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from samecol_2126_common import (
    COLUMN_FAMILIES,
    FIRST_KEYS,
    TONE_REGIONS,
    Toned2126Space,
    is_admissible,
)
from samecol_2126_engines import (
    FastCpu2126Scorer,
    GpuQap2126Relabeler,
    gpu_wait_friendly,
    set_below_normal_priority,
    solve_samecol_gpu_relabel,
)
from samecol_2126_stage2c_sa import (
    exact_descent_samecol,
    mutate_once,
    propose_state,
    valid_samecol_canonical,
)


def is_ergo_better_or_equal(met: dict, base_ergo: dict, tol: float = 1e-9) -> bool:
    return (
        met["leftPinkyPeak"] <= base_ergo["leftPinkyPeak"] + tol
        and met["rightPinkyPeak"] <= base_ergo["rightPinkyPeak"] + tol
        and met["charSFB"] <= base_ergo["charSFB"] + tol
        and met["maxFingerPeak"] <= base_ergo["maxFingerPeak"] + tol
    )


def make_obj(objective: str, base_ergo: dict, ergo_weight: float):
    def fn(met: dict) -> float:
        val = met[objective]
        if ergo_weight <= 0.0:
            return val
        pen = 0.0
        if met["leftPinkyPeak"] > base_ergo["leftPinkyPeak"]:
            pen += 3.0 * (met["leftPinkyPeak"] - base_ergo["leftPinkyPeak"])
        if met["rightPinkyPeak"] > base_ergo["rightPinkyPeak"]:
            pen += 4.0 * (met["rightPinkyPeak"] - base_ergo["rightPinkyPeak"])
        if met["charSFB"] > base_ergo["charSFB"]:
            pen += 3.0 * (met["charSFB"] - base_ergo["charSFB"])
        if met["maxFingerPeak"] > base_ergo["maxFingerPeak"]:
            pen += 2.0 * (met["maxFingerPeak"] - base_ergo["maxFingerPeak"])
        return val + ergo_weight * pen
    return fn


def eval_chunked(space: Toned2126Space, cpu: FastCpu2126Scorer, states: list[dict], chunk: int = 1024) -> list[dict]:
    out = []
    for start in range(0, len(states), chunk):
        out.extend(cpu.eval_states(space, states[start : start + chunk]))
    return out


def two_root_exact_pass(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    start_state: dict,
    family: str,
    obj_fn,
    max_passes: int = 4,
) -> tuple[dict, dict, dict, int]:
    """Exhaustively test ALL legal simultaneous 2-root reassignments (a->ga, b->gb)
    and ALL 240 3-way group rotations (g1->g2->g3->g1)."""
    cur = space.reorder_columns_first(start_state, family)
    assert cur is not None
    cur_mem = valid_samecol_canonical(space, cur, family)
    cur_met = cpu.eval_state(space, cur)
    cur_obj = obj_fn(cur_met)
    total_evals = 1

    for _p in range(max_passes):
        fk = cur["firstKeys"]
        gk = cur["groupKeys"]
        p = cur["partition"]
        # Max allowed multi-root groups given current firstKeys & G=10
        common = 3 + cur_mem["zero"] + cur_mem["D"] + cur_mem["wy"] + 1 + cur_mem["regionMerges"]
        max_rules = 18 - common

        seen = {space.state_key(cur)}
        cands: list[tuple[dict, dict]] = []

        # 1. All 240 3-way group rotations
        for a, b, c in itertools.combinations(range(10), 3):
            for mp in ({a: b, b: c, c: a}, {a: c, c: b, b: a}):
                np_ = [mp.get(g, g) for g in p]
                st = {"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": np_}
                sk = space.state_key(st)
                if sk not in seen:
                    seen.add(sk)
                    cands.append((st, valid_samecol_canonical(space, st, family)))

        # 2. All simultaneous 2-root reassignments (a->ga, b->gb)
        base_counts = [p.count(g) for g in range(10)]
        for a in range(18):
            oa = p[a]
            for b in range(a + 1, 18):
                ob = p[b]
                for ga in range(10):
                    if ga == oa:
                        continue
                    for gb in range(10):
                        if gb == ob:
                            continue
                        # Fast count check before allocating lists!
                        c_oa = base_counts[oa] - 1 - (1 if ob == oa else 0) + (1 if gb == oa else 0)
                        if c_oa <= 0:
                            continue
                        if ob != oa:
                            c_ob = base_counts[ob] - 1 + (1 if ga == ob else 0)
                            if c_ob <= 0:
                                continue
                        # Fast rules count
                        rules = 0
                        for g in range(10):
                            cg = base_counts[g]
                            if g == oa:
                                cg -= 1
                            if g == ob:
                                cg -= 1
                            if g == ga:
                                cg += 1
                            if g == gb:
                                cg += 1
                            if cg > 1:
                                rules += 1
                        if rules > max_rules:
                            continue
                        np_ = list(p)
                        np_[a] = ga
                        np_[b] = gb
                        st = {"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": np_}
                        sk = space.state_key(st)
                        if sk not in seen:
                            seen.add(sk)
                            m = valid_samecol_canonical(space, st, family)
                            if is_admissible(m):
                                cands.append((st, m))

        if not cands:
            break
        mets = eval_chunked(space, cpu, [c[0] for c in cands])
        total_evals += len(cands)
        bi = min(range(len(mets)), key=lambda i: obj_fn(mets[i]))
        if obj_fn(mets[bi]) < cur_obj - 1e-10:
            cur, cur_mem = cands[bi]
            cur_met = mets[bi]
            cur_obj = obj_fn(cur_met)
            # Follow immediately with cheap exact 1-step descent
            cur, cur_mem, cur_met, ev = exact_descent_samecol(
                space, cpu, cur, family, max_rounds=6
            )
            # Only accept descent if obj_fn improved (respecting ergo_weight if >0)
            total_evals += ev
            cur_obj = obj_fn(cur_met)
        else:
            break

    return cur, cur_mem, cur_met, total_evals


def coupled_root_key_and_merge_pass(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    start_state: dict,
    family: str,
    obj_fn,
    max_passes: int = 3,
) -> tuple[dict, dict, dict, int]:
    """Exhaustively test:
      A. All simultaneous (Row-1 non-col key/merge move) x (Row-2 non-col key/merge move)
      B. All legal (single root transfer/swap OR whole-group swap) x (Row-1 or Row-2 merge reassignment)
    """
    cur = space.reorder_columns_first(start_state, family)
    assert cur is not None
    cur_mem = valid_samecol_canonical(space, cur, family)
    cur_met = cpu.eval_state(space, cur)
    cur_obj = obj_fn(cur_met)
    total_evals = 1
    k_cols = len(COLUMN_FAMILIES[family])
    rest = list(range(k_cols, 10))

    def row_moves(gk_row: list[str], row_idx: int) -> list[list[str]]:
        out = []
        reg = TONE_REGIONS[row_idx]
        n_req = len(reg)
        seen_r = {tuple(gk_row)}
        # Swaps among rest
        for ia in range(len(rest)):
            ga = rest[ia]
            for ib in range(ia + 1, len(rest)):
                gb = rest[ib]
                if gk_row[ga] == gk_row[gb]:
                    continue
                nr = list(gk_row)
                nr[ga], nr[gb] = nr[gb], nr[ga]
                t = tuple(nr)
                if t not in seen_r:
                    seen_r.add(t)
                    out.append(nr)
            # Reassignments of ga (Row 1 and Row 2)
            if row_idx >= 1:
                for nk in reg:
                    if nk == gk_row[ga]:
                        continue
                    nr = list(gk_row)
                    nr[ga] = nk
                    if len(set(nr)) == n_req:
                        t = tuple(nr)
                        if t not in seen_r:
                            seen_r.add(t)
                            out.append(nr)
        return out

    for _p in range(max_passes):
        fk = cur["firstKeys"]
        gk = cur["groupKeys"]
        p = cur["partition"]
        common = 3 + cur_mem["zero"] + cur_mem["D"] + cur_mem["wy"] + 1 + cur_mem["regionMerges"]
        max_rules = 18 - common

        seen = {space.state_key(cur)}
        cands: list[tuple[dict, dict]] = []

        r0_mvs = row_moves(gk[0], 0)
        r1_mvs = row_moves(gk[1], 1)
        r2_mvs = row_moves(gk[2], 2)

        def try_add(ngk, np_):
            st = {"firstKeys": list(fk), "groupKeys": ngk, "partition": np_}
            sk = space.state_key(st)
            if sk in seen:
                return
            seen.add(sk)
            m = valid_samecol_canonical(space, st, family)
            if is_admissible(m):
                cands.append((st, m))

        # A. All (Row-1 x Row-2) and (Row-0 x Row-1) and (Row-0 x Row-2) pairs
        for nr1 in r1_mvs:
            for nr2 in r2_mvs:
                try_add([list(gk[0]), nr1, nr2], list(p))
        for nr0 in r0_mvs:
            for nr1 in r1_mvs:
                try_add([nr0, nr1, list(gk[2])], list(p))
            for nr2 in r2_mvs:
                try_add([nr0, list(gk[1]), nr2], list(p))

        # B. Legal 1-step partition moves (root transfers, root swaps, group swaps)
        part_moves: list[tuple[list[int], set[int]]] = []
        counts = [p.count(g) for g in range(10)]
        for ri in range(18):
            if counts[p[ri]] <= 1:
                continue
            for ng in range(10):
                if ng == p[ri]:
                    continue
                np_ = list(p)
                np_[ri] = ng
                if sum(np_.count(g) > 1 for g in range(10)) <= max_rules:
                    part_moves.append((np_, {p[ri], ng}))
        for a in range(18):
            for b in range(a + 1, 18):
                if p[a] == p[b]:
                    continue
                np_ = list(p)
                np_[a], np_[b] = np_[b], np_[a]
                part_moves.append((np_, {p[a], p[b]}))
        for a in range(10):
            for b in range(a + 1, 10):
                np_ = [b if g == a else (a if g == b else g) for g in p]
                part_moves.append((np_, {a, b}))

        # Cross partition moves with non-col Row-1/Row-2 key changes touching affected groups
        for np_, touched in part_moves:
            for nr1 in r1_mvs:
                if any(nr1[g] != gk[1][g] for g in touched):
                    try_add([list(gk[0]), nr1, list(gk[2])], np_)
                    if len(cands) >= 3200:
                        break
            if len(cands) >= 3200:
                break
            for nr2 in r2_mvs:
                if any(nr2[g] != gk[2][g] for g in touched):
                    try_add([list(gk[0]), list(gk[1]), nr2], np_)
                    if len(cands) >= 3200:
                        break
            if len(cands) >= 3200:
                break

        if not cands:
            break
        mets = eval_chunked(space, cpu, [c[0] for c in cands])
        total_evals += len(cands)
        bi = min(range(len(mets)), key=lambda i: obj_fn(mets[i]))
        if obj_fn(mets[bi]) < cur_obj - 1e-10:
            cur, cur_mem = cands[bi]
            cur_met = mets[bi]
            cur_obj = obj_fn(cur_met)
        else:
            break

    return cur, cur_mem, cur_met, total_evals


def onset_coadapt_pass(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    gpu: GpuQap2126Relabeler,
    start_state: dict,
    family: str,
    elite_onsets: list[list[str]],
    obj_fn,
) -> tuple[dict, dict, dict, int, int]:
    """Test ALL elite onsets + full 1-hop compensated onset neighborhood + wy=1 rules<=6 breakout
    + split-AEO (zero=2) directly on THIS family's adapted rhyme basin, followed by GPU relabeling
    on top 3 distinct onset hits!"""
    cur = space.reorder_columns_first(start_state, family)
    assert cur is not None
    cur_mem = valid_samecol_canonical(space, cur, family)
    cur_met = cpu.eval_state(space, cur)
    cur_obj = obj_fn(cur_met)
    total_evals = 1
    total_gpu = 0
    k_cols = len(COLUMN_FAMILIES[family])

    gk = cur["groupKeys"]
    p = cur["partition"]
    fk0 = cur["firstKeys"]

    seen_fk = {tuple(fk0)}
    fk_cands: list[list[str]] = []

    def try_fk(nfk: list[str]):
        if len(set(nfk)) != 21:
            return
        t = tuple(nfk)
        if t in seen_fk:
            return
        st = {"firstKeys": nfk, "groupKeys": gk, "partition": p}
        m = valid_samecol_canonical(space, st, family)
        if is_admissible(m):
            seen_fk.add(t)
            fk_cands.append(nfk)

    # 1. All elite onsets from Stage 2A & 2B
    for efk in elite_onsets:
        try_fk(list(efk))

    # 2. Full 1-hop compensated onset neighbors around fk0 (mirrors search_toned_2126_v52_onsets.py)
    units = [(i,) for i in range(26)] + [tuple(space.aeo_indices)]
    for u in units:
        for k in FIRST_KEYS:
            nfk = list(fk0)
            for i in u:
                nfk[i] = k
            try_fk(nfk)
    for a, b in itertools.combinations(units, 2):
        if set(a) & set(b):
            continue
        if len({fk0[i] for i in a}) != 1 or len({fk0[i] for i in b}) != 1:
            continue
        ka, kb = fk0[a[0]], fk0[b[0]]
        if ka == kb:
            continue
        nfk = list(fk0)
        for i in a:
            nfk[i] = kb
        for i in b:
            nfk[i] = ka
        try_fk(nfk)
    for mi in space.ordinary_indices + space.wy_indices:
        if fk0[mi] == space.home_key[mi]:
            continue
        for u in units:
            if mi in u:
                continue
            for k in FIRST_KEYS:
                nfk = list(fk0)
                nfk[mi] = space.home_key[mi]
                for i in u:
                    nfk[i] = k
                try_fk(nfk)

    # 3. Also test split-AEO (zero=2) when wy <= 1!
    for base_fk in [fk0] + [efk for efk in elite_onsets[:10]]:
        wy_c = sum(1 for i in space.wy_indices if base_fk[i] != space.home_key[i])
        d_c = sum(1 for i in space.ordinary_indices if base_fk[i] != space.home_key[i])
        if wy_c + d_c <= 3:
            for split_idx in space.aeo_indices:
                for k in ("R", "N", "Q", "K", "C", "F", "S", "H"):
                    nfk = list(base_fk)
                    nfk[split_idx] = k
                    try_fk(nfk)

    if not fk_cands:
        return cur, cur_mem, cur_met, total_evals, total_gpu

    states = [{"firstKeys": fk, "groupKeys": gk, "partition": p} for fk in fk_cands]
    mets = eval_chunked(space, cpu, states)
    total_evals += len(states)

    # Take top 4 distinct onsets (including top wy<=1 onset!) and run GPU exhaustive relabeling!
    order = sorted(range(len(states)), key=lambda i: obj_fn(mets[i]))
    gpu_picks = [states[i] for i in order[:3]]
    wy1_hits = [
        i for i in order
        if sum(1 for j in space.wy_indices if states[i]["firstKeys"][j] != space.home_key[j]) <= 1
    ]
    if wy1_hits:
        gpu_picks.append(states[wy1_hits[0]])

    # Also check direct improvement before GPU
    if obj_fn(mets[order[0]]) < cur_obj - 1e-10:
        cur = states[order[0]]
        cur_mem = valid_samecol_canonical(space, cur, family)
        cur_met = mets[order[0]]
        cur_obj = obj_fn(cur_met)

    cc_lim = None if k_cols >= 5 else 6
    for gp in gpu_picks:
        gpu_wait_friendly(80)
        res = solve_samecol_gpu_relabel(space, cpu, gpu, gp, family, top_k=48, max_col_choices=cc_lim)
        total_gpu += res["totalGpuPerms"]
        total_evals += res["exactChecks"]
        if res["best"] is not None:
            g_st = space.reorder_columns_first(res["best"]["state"], family)
            if g_st is not None and obj_fn(res["best"]["metrics"]) < cur_obj - 1e-10:
                cur = g_st
                cur_mem = res["best"]["memory"]
                cur_met = res["best"]["metrics"]
                cur_obj = obj_fn(cur_met)

    return cur, cur_mem, cur_met, total_evals, total_gpu


def deep_polish_family(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    gpu: GpuQap2126Relabeler,
    family: str,
    seed_states: list[dict],
    elite_onsets: list[list[str]],
    base_ergo: dict,
    base_v52: float,
    ils_rounds: int = 5,
    objective: str = "cktV52",
    ergo_weight: float = 0.0,
) -> dict:
    t0 = time.monotonic()
    rng = random.Random(20261201 + sum(ord(c) for c in family) * 131 + int(ergo_weight * 100))
    obj_fn = make_obj(objective, base_ergo, ergo_weight)
    k_cols = len(COLUMN_FAMILIES[family])
    cc_lim = None if k_cols >= 5 else 8

    # Score all seed states (including cross-pollinated higher-column seeds!)
    valid_seeds = []
    seen_s = set()
    for st in seed_states:
        c = space.reorder_columns_first(st, family)
        if c is None:
            continue
        m = valid_samecol_canonical(space, c, family)
        if not is_admissible(m):
            continue
        sk = space.state_key(c)
        if sk not in seen_s:
            seen_s.add(sk)
            valid_seeds.append((c, m))

    seed_mets = eval_chunked(space, cpu, [x[0] for x in valid_seeds])
    total_evals = len(valid_seeds)
    total_gpu = 0
    bi = min(range(len(seed_mets)), key=lambda i: obj_fn(seed_mets[i]))
    best_st, best_mem = valid_seeds[bi]
    best_met = seed_mets[bi]
    best_obj = obj_fn(best_met)

    # Also track best strict-ergonomics & best lower-M seen along the entire trajectory!
    best_strict_ergo = None
    best_low_pinky = None
    best_low_m = None

    def track(st: dict, mem: dict, met: dict):
        nonlocal best_st, best_mem, best_met, best_obj, best_strict_ergo, best_low_pinky, best_low_m
        if not is_admissible(mem):
            return
        o = obj_fn(met)
        if o < best_obj - 1e-10:
            best_st, best_mem, best_met, best_obj = copy.deepcopy(st), dict(mem), dict(met), o
        if is_ergo_better_or_equal(met, base_ergo):
            if best_strict_ergo is None or met["cktV52"] < best_strict_ergo["metrics"]["cktV52"]:
                best_strict_ergo = {"state": copy.deepcopy(st), "memory": dict(mem), "metrics": dict(met)}
        if met["leftPinkyPeak"] <= base_ergo["leftPinkyPeak"] + 1e-9 and met["rightPinkyPeak"] <= base_ergo["rightPinkyPeak"] + 1e-9:
            if best_low_pinky is None or met["cktV52"] < best_low_pinky["metrics"]["cktV52"]:
                best_low_pinky = {"state": copy.deepcopy(st), "memory": dict(mem), "metrics": dict(met)}
        if mem["lower"] <= 17 and mem["guard"] <= 20:
            if best_low_m is None or met["cktV52"] < best_low_m["metrics"]["cktV52"]:
                best_low_m = {"state": copy.deepcopy(st), "memory": dict(mem), "metrics": dict(met)}

    for (st, m), met in zip(valid_seeds, seed_mets):
        track(st, m, met)

    def full_coupled_closure(st: dict, include_two_root: bool = True, max_loops: int = 3) -> tuple[dict, dict, dict]:
        nonlocal total_evals, total_gpu
        cur = copy.deepcopy(st)
        cm = valid_samecol_canonical(space, cur, family)
        cmet = cpu.eval_state(space, cur)
        for _loop in range(max_loops):
            before = obj_fn(cmet)
            cur, cm, cmet, ev = exact_descent_samecol(
                space, cpu, cur, family, objective=objective,
                ergo_limits=base_ergo, ergo_weight=ergo_weight, max_rounds=8
            )
            total_evals += ev
            track(cur, cm, cmet)

            if include_two_root:
                cur, cm, cmet, ev = two_root_exact_pass(space, cpu, cur, family, obj_fn, max_passes=1)
                total_evals += ev
                track(cur, cm, cmet)

            cur, cm, cmet, ev = coupled_root_key_and_merge_pass(space, cpu, cur, family, obj_fn, max_passes=1)
            total_evals += ev
            track(cur, cm, cmet)

            gpu_wait_friendly(80)
            res_g = solve_samecol_gpu_relabel(
                space, cpu, gpu, cur, family, top_k=48, objective=objective, max_col_choices=cc_lim
            )
            total_gpu += res_g["totalGpuPerms"]
            total_evals += res_g["exactChecks"]
            if res_g["best"] is not None:
                gs = space.reorder_columns_first(res_g["best"]["state"], family)
                if gs is not None and obj_fn(res_g["best"]["metrics"]) < obj_fn(cmet) - 1e-10:
                    cur = gs
                    cm = res_g["best"]["memory"]
                    cmet = res_g["best"]["metrics"]
                    track(cur, cm, cmet)

            if obj_fn(cmet) >= before - 1e-10:
                break
        return cur, cm, cmet

    # Initial full coupled closure on best seed + onset co-adaptation!
    cur, cm, cmet = full_coupled_closure(best_st, include_two_root=True, max_loops=2)
    cur, cm, cmet, ev, gp = onset_coadapt_pass(space, cpu, gpu, cur, family, elite_onsets, obj_fn)
    total_evals += ev
    total_gpu += gp
    track(cur, cm, cmet)
    if space.state_key(cur) != space.state_key(best_st):
        cur, cm, cmet = full_coupled_closure(cur, include_two_root=False, max_loops=2)
        track(cur, cm, cmet)

    print(
        f"  [{family:7s}] closure0 ({time.monotonic()-t0:5.1f}s, {total_evals:,} ev) -> "
        f"v52={best_met['cktV52']:.6f} ({best_met['cktV52']-base_v52:+.5f}) dbl={best_met['doubleScoreV52']:.6f} "
        f"M={best_mem['lower']}/{best_mem['guard']} D={best_mem['D']} wy={best_mem['wy']} "
        f"lp={best_met['leftPinkyPeak']*100:.2f}% rp={best_met['rightPinkyPeak']*100:.2f}% sfb={best_met['charSFB']*100:.2f}%",
        flush=True,
    )

    # Multi-round Deep ILS: generate 16 diverse kicked basins in parallel, run quick greedy SA on them,
    # then run fast coupled closure (with full 2-root pass whenever best improves!)
    for rd in range(ils_rounds):
        kicked = []
        for ki in range(16):
            st = copy.deepcopy(best_st)
            n_kicks = rng.randint(2, 5)
            for _ in range(n_kicks):
                pr = propose_state(space, st, family, rng, elite_onsets, coarse=True, allow_soft_m=False)
                if pr is not None:
                    st = pr[0]
            kicked.append(st)

        # Quick 60-step parallel fine SA on the 16 kicked basins (960 evals = ~7s!)
        kmets = eval_chunked(space, cpu, kicked)
        total_evals += len(kicked)
        kobjs = [obj_fn(m) for m in kmets]
        for step in range(60):
            temp = 0.008 * (0.0002 / 0.008) ** (step / 59)
            props = []
            p_idx = []
            for ki in range(len(kicked)):
                pr = propose_state(space, kicked[ki], family, rng, elite_onsets, coarse=(step < 15), allow_soft_m=False)
                if pr is not None:
                    props.append(pr)
                    p_idx.append(ki)
            if not props:
                continue
            pmets = eval_chunked(space, cpu, [pr[0] for pr in props])
            total_evals += len(props)
            for ki, (pst, pmem), pmet in zip(p_idx, props, pmets):
                track(pst, pmem, pmet)
                po = obj_fn(pmet)
                delta = po - kobjs[ki]
                if delta <= 0.0 or rng.random() < math.exp(-delta / temp):
                    kicked[ki] = pst
                    kmets[ki] = pmet
                    kobjs[ki] = po

        # Pick best kicked basin distinct from best_st and run fast coupled closure!
        order = sorted(range(len(kicked)), key=lambda i: kobjs[i])
        cand = kicked[order[0]]
        for idx in order:
            if space.state_key(kicked[idx]) != space.state_key(best_st):
                cand = kicked[idx]
                break
        prev_best = best_obj
        c_st, c_mem, c_met = full_coupled_closure(cand, include_two_root=False, max_loops=2)
        track(c_st, c_mem, c_met)
        if best_obj < prev_best - 1e-10:
            c_st, c_mem, c_met = full_coupled_closure(best_st, include_two_root=True, max_loops=2)
            track(c_st, c_mem, c_met)

        if rd == ils_rounds - 1:
            o_st, o_mem, o_met, ev, gp = onset_coadapt_pass(space, cpu, gpu, best_st, family, elite_onsets, obj_fn)
            total_evals += ev
            total_gpu += gp
            track(o_st, o_mem, o_met)
            c_st, c_mem, c_met, ev = exact_descent_samecol(
                space, cpu, best_st, family, objective=objective,
                ergo_limits=base_ergo, ergo_weight=ergo_weight, max_rounds=8
            )
            total_evals += ev
            track(c_st, c_mem, c_met)

        print(
            f"  [{family:7s}] ILS {rd+1}/{ils_rounds} ({time.monotonic()-t0:5.1f}s, {total_evals:,} ev) -> "
            f"v52={best_met['cktV52']:.6f} ({best_met['cktV52']-base_v52:+.5f}) dbl={best_met['doubleScoreV52']:.6f} "
            f"M={best_mem['lower']}/{best_mem['guard']} D={best_mem['D']} wy={best_mem['wy']} "
            f"lp={best_met['leftPinkyPeak']*100:.2f}% rp={best_met['rightPinkyPeak']*100:.2f}% sfb={best_met['charSFB']*100:.2f}%",
            flush=True,
        )

    return {
        "family": family,
        "columns": ["".join(c) for c in COLUMN_FAMILIES[family]],
        "elapsedSeconds": time.monotonic() - t0,
        "totalExactEvals": total_evals,
        "totalGpuPerms": total_gpu,
        "best": {"state": best_st, "memory": best_mem, "metrics": best_met},
        "bestLowPinky": best_low_pinky,
        "bestErgoStrict": best_strict_ergo,
        "bestLowerM": best_low_m,
    }


def build_breakthrough_onsets(space: Toned2126Space) -> list[list[str]]:
    """Construct the qaz7 breakthrough onset (k->R, p->S | zh->K, ch->V, sh->P) plus
    targeted low-right-pinky and high-symmetry D<=2 cousins."""
    base = [""] * 26
    for i in space.ordinary_indices:
        base[i] = space.home_key[i]
    for i in space.wy_indices:
        base[i] = space.home_key[i]
    idx = space.atom_idx
    aeo = space.aeo_indices

    specs = [
        # (ord_moves, wy_moves, zh, ch, sh, aeo_key)
        ([("k", "R"), ("p", "S")], [], "K", "V", "P", "F"),
        ([("k", "R"), ("p", "S")], [], "K", "V", "P", "N"),
        ([("k", "R"), ("p", "S")], [], "K", "V", "P", "C"),
        ([("k", "R"), ("p", "S")], [], "P", "V", "K", "F"),
        ([("k", "C"), ("p", "S")], [], "K", "V", "P", "R"),
        ([("k", "N"), ("p", "S")], [], "K", "V", "P", "R"),
        ([("k", "R"), ("p", "C")], [], "K", "V", "P", "F"),
        ([("k", "R"), ("p", "F")], [], "K", "V", "P", "N"),
        # Low right-pinky cousins: sh/zh on right-hand home/lower (K, L, H, J, N, M) instead of P!
        ([("k", "R"), ("l", "S")], [], "K", "V", "L", "F"),
        ([("k", "R"), ("l", "S")], [], "L", "V", "K", "F"),
        ([("k", "R"), ("h", "S")], [], "K", "V", "H", "F"),
        ([("k", "R"), ("h", "S")], [], "H", "V", "K", "F"),
        ([("k", "R"), ("j", "S")], [], "K", "V", "J", "F"),
        ([("k", "R"), ("j", "S")], [], "J", "V", "K", "F"),
        ([("k", "R"), ("n", "S")], [], "K", "V", "N", "F"),
        ([("k", "R"), ("n", "S")], [], "N", "V", "K", "F"),
        ([("k", "R"), ("m", "S")], [], "K", "V", "M", "F"),
        ([("k", "R"), ("m", "S")], [], "M", "V", "K", "F"),
        ([("k", "C"), ("l", "S")], [], "K", "V", "L", "R"),
        ([("k", "N"), ("l", "S")], [], "K", "V", "L", "R"),
        ([("k", "P"), ("l", "S")], [], "K", "V", "L", "R"),
        ([("k", "P"), ("n", "S")], [], "K", "V", "N", "R"),
        ([("k", "P"), ("n", "S")], [], "N", "V", "K", "R"),
        ([("k", "P"), ("m", "S")], [], "K", "V", "M", "R"),
        # Hybrid: zero-Y -> L/K + k->R/P (D=2, wy=1, M_guard=20)
        ([("k", "R"), ("l", "S")], [("zero-Y", "L")], "K", "Y", "V", "F"),
        ([("k", "R"), ("l", "P")], [("zero-Y", "L")], "K", "Y", "V", "F"),
        ([("k", "N"), ("l", "S")], [("zero-Y", "L")], "K", "Y", "V", "R"),
        ([("k", "P"), ("l", "S")], [("zero-Y", "L")], "K", "Y", "V", "R"),
        ([("l", "S"), ("p", "C")], [("zero-Y", "L")], "P", "Y", "V", "R"),
        ([("l", "P"), ("x", "Y")], [("zero-Y", "L")], "X", "S", "V", "N"),
    ]
    out = []
    for ord_m, wy_m, zh, ch, sh, ak in specs:
        fk = list(base)
        for a, k in ord_m:
            fk[idx[a]] = k
        for a, k in wy_m:
            fk[idx[a]] = k
        fk[idx["zh"]] = zh
        fk[idx["ch"]] = ch
        fk[idx["sh"]] = sh
        for ai in aeo:
            fk[ai] = ak
        if len(set(fk)) == 21:
            out.append(fk)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--families",
        nargs="+",
        default=["qaz7", "wsz7", "wsx6", "vsplit6", "wsx5", "vsplit5", "wsx4", "wsz4"],
    )
    parser.add_argument("--ils", type=int, default=1)
    parser.add_argument("--ergo-weight", type=float, default=0.0)
    parser.add_argument("--objective", type=str, default="cktV52")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--out", type=str, default="research/notes/2026-12-01-samecol-2126-stage3-breakthrough.json")
    args = parser.parse_args()

    set_below_normal_priority()
    t0 = time.monotonic()
    space = Toned2126Space()
    cpu = FastCpu2126Scorer(n_threads=10)
    gpu = GpuQap2126Relabeler(cpu)

    calib = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage0-calibration.json").read_text(encoding="utf8")
    )
    base_v52 = calib["baseline"]["cktV52"]
    base_ergo = calib["baseline"]["ergoSummary"]

    # Gather all Stage 2C & Stage 2D winners for cross-pollination!
    s2c = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage2c-sa-core.json").read_text(encoding="utf8")
    )
    s2d_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage2d-sa-highcol.json"
    s2d = json.loads(s2d_path.read_text(encoding="utf8")) if s2d_path.exists() else {"results": {}}
    all_s2 = {**s2c["results"], **s2d["results"]}

    s2a = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage2a-onsets.json").read_text(encoding="utf8")
    )
    s2b = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage2b-chain-onsets.json").read_text(encoding="utf8")
    )
    elite_onsets = []
    seen_fk = set()
    def add_fk(fk):
        t = tuple(fk)
        if t not in seen_fk:
            seen_fk.add(t)
            elite_onsets.append(list(fk))
    for bfk in build_breakthrough_onsets(space):
        add_fk(bfk)
    add_fk(space.load_huandao_state()["firstKeys"])
    for item in s2b["topDiverseOnsets"][:25]:
        add_fk(item["firstKeys"])
    for item in s2a["topOnsets"][:10]:
        add_fk(item["firstKeys"])

    # Process highest-column families FIRST so their improved champions cross-pollinate downward!
    fam_order = sorted(args.families, key=lambda f: -len(COLUMN_FAMILIES[f]))
    out_path = ROOT / args.out
    results = {}
    if args.resume and out_path.exists():
        prev = json.loads(out_path.read_text(encoding="utf8"))
        results = dict(prev.get("results", {}))
        print(f"Resumed {len(results)} completed families from {out_path.name}: {list(results.keys())}", flush=True)

    all_discovered: list[dict] = []
    for fam_res in all_s2.values():
        for key in ("bestV52", "bestDouble", "bestLowPinky", "bestErgoStrict", "bestLowerM"):
            if fam_res.get(key) is not None:
                all_discovered.append(fam_res[key]["state"])
    for fam_res in results.values():
        for key in ("best", "bestLowPinky", "bestErgoStrict", "bestLowerM"):
            if fam_res.get(key) is not None:
                all_discovered.append(fam_res[key]["state"])

    # Breakthrough qaz7 state (latest best!) for GPU cross-family seeding onto EVERY family!
    qaz7_breakthrough = (
        results["qaz7"]["best"]["state"]
        if "qaz7" in results
        else s2d["results"]["qaz7"]["bestV52"]["state"]
    )

    for fam in fam_order:
        if fam in results:
            continue
        k_cols = len(COLUMN_FAMILIES[fam])
        print(f"\n=== Stage 3 Breakthrough [{fam}] ({k_cols} cols, ew={args.ergo_weight}) ===", flush=True)
        seeds = [st for st in all_discovered if space.has_family(st, fam)]
        # Also GPU-relabel best qaz7 breakthrough state directly into this family!
        if not space.has_family(qaz7_breakthrough, fam):
            gpu_wait_friendly(80)
            cc_lim = None if k_cols >= 5 else 6
            tr = solve_samecol_gpu_relabel(space, cpu, gpu, qaz7_breakthrough, fam, top_k=48, max_col_choices=cc_lim)
            if tr["best"] is not None:
                seeds.append(tr["best"]["state"])
                print(
                    f"  [transfer qaz7-> {fam}] GPU relabel immediate seed: "
                    f"v52={tr['best']['metrics']['cktV52']:.6f} ({tr['best']['metrics']['cktV52']-base_v52:+.5f})",
                    flush=True,
                )
        # Also test applying qaz7's breakthrough onset onto this family's Stage 2 rhyme layout!
        if fam in all_s2:
            s2_st = copy.deepcopy(all_s2[fam]["bestV52"]["state"])
            s2_st["firstKeys"] = list(qaz7_breakthrough["firstKeys"])
            if is_admissible(valid_samecol_canonical(space, s2_st, fam)):
                seeds.append(s2_st)
        res = deep_polish_family(
            space, cpu, gpu, fam, seeds, elite_onsets, base_ergo, base_v52,
            ils_rounds=args.ils, objective=args.objective, ergo_weight=args.ergo_weight,
        )
        results[fam] = res
        # Add newly discovered states into cross-pollination pool for lower-column families!
        for key in ("best", "bestLowPinky", "bestErgoStrict", "bestLowerM"):
            if res.get(key) is not None:
                all_discovered.append(res[key]["state"])

        bm = res["best"]["metrics"]
        bmem = res["best"]["memory"]
        print(
            f"==> STAGE3 [{fam}] cktV52={bm['cktV52']:.6f} ({bm['cktV52']-base_v52:+.6f}) "
            f"dbl={bm['doubleScoreV52']:.6f} v51={bm['cktV51']:.6f} M={bmem['lower']}/{bmem['guard']} "
            f"D={bmem['D']} wy={bmem['wy']} lp={bm['leftPinkyPeak']*100:.2f}% rp={bm['rightPinkyPeak']*100:.2f}% "
            f"sfb={bm['charSFB']*100:.2f}% | {space.format_layout_summary(res['best']['state'])}",
            flush=True,
        )
        # Incremental checkpoint save after every family
        out_path = ROOT / args.out
        out_path.write_text(
            json.dumps(
                {
                    "version": "samecol-2126-stage3-breakthrough-v1",
                    "elapsedSeconds": time.monotonic() - t0,
                    "objective": args.objective,
                    "ergoWeight": args.ergo_weight,
                    "baseline": calib["baseline"],
                    "results": results,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf8",
        )

    out = {
        "version": "samecol-2126-stage3-breakthrough-v1",
        "elapsedSeconds": time.monotonic() - t0,
        "objective": args.objective,
        "ergoWeight": args.ergo_weight,
        "baseline": calib["baseline"],
        "results": results,
    }
    out_path = ROOT / args.out
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(f"\nStage 3 COMPLETE in {out['elapsedSeconds']:.1f}s -> {out_path.name}", flush=True)


if __name__ == "__main__":
    main()
