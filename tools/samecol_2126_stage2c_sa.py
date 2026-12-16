"""Stage 2C/2D: Batched Multi-Chain Coarse-to-Fine Alternating SA + Joint Onset/Rhyme/Column/Merge
Optimization + RTX 4060 GPU Exhaustive Same-Column Relabeling + Exact 1-Step Local Descent.

Strictly enforces 冰雪鹮道 contract:
  - 21x26 capacity, tone rows (10/9/7, tones 2/3 upper, 4 home, 1/5 lower)
  - Fixed 冰雪鹮道 auxiliary semantics (AEUIO <-> IEUAO, 42310) & word policy (21/12/23)
  - Strict M_lower <= 18, M_guard <= 21, D <= 2 on all accepted final/fine states
  - Full same-column-same-rhyme satisfaction for the target 4..7-column family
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


def valid_samecol_canonical(space: Toned2126Space, state: dict, family: str) -> dict:
    """Check both M-T1 validity (full 10/9/7 coverage) and same-column membership."""
    mem = space.memory(state, require_full_rows=True)
    if not mem["valid"]:
        return mem
    if not space.has_family(state, family):
        mem["valid"] = False
        mem["reason"] = f"missing same-column family {family}"
    return mem


def mutate_once(
    space: Toned2126Space,
    state: dict,
    family: str,
    rng: random.Random,
    elite_onsets: list[list[str]],
    coarse: bool,
) -> dict | None:
    """Apply one structured move preserving canonical column ordering (groups 0..k-1 = cols).

    Move palette:
      - Root transfer (组间单根迁移)
      - Root swap (组间双根互换)
      - Whole-group rhyme swap (列间换韵 / 列与非列整组换韵 / 三轮换)
      - Non-column Row 0/1/2 key swap or merge-topology reassignment (组内/同排合并拓扑变化)
      - Onset moves: AEO carrier move, retroflex rotation/reassign, compensated ord/WY swap/move,
        or macro onset jump from Stage 2A+2B elite pool (声母轮换与大幅打乱).
    """
    cols = COLUMN_FAMILIES[family]
    k = len(cols)
    fk = list(state["firstKeys"])
    gk = [list(r) for r in state["groupKeys"]]
    p = list(state["partition"])
    g_count = len(gk[0])  # 10

    roll = rng.random()
    if roll < 0.24:
        # 1. Single root transfer (keep all groups non-empty)
        counts = [p.count(g) for g in range(g_count)]
        movables = [i for i in range(18) if counts[p[i]] > 1]
        if not movables:
            return None
        ri = rng.choice(movables)
        old_g = p[ri]
        new_g = rng.randrange(g_count - 1)
        if new_g >= old_g:
            new_g += 1
        p[ri] = new_g
    elif roll < 0.44:
        # 2. Root swap between two different groups
        a = rng.randrange(18)
        others = [b for b in range(18) if p[b] != p[a]]
        if not others:
            return None
        b = rng.choice(others)
        p[a], p[b] = p[b], p[a]
    elif roll < 0.62:
        # 3. Whole-group rhyme swap (column <-> column, or column <-> non-column, or 3-cycle)
        if coarse and rng.random() < 0.35:
            a, b, c = rng.sample(range(g_count), 3)
            mp = {a: b, b: c, c: a}
            p = [mp.get(g, g) for g in p]
        else:
            a, b = rng.sample(range(g_count), 2)
            p = [b if g == a else (a if g == b else g) for g in p]
    elif roll < 0.82:
        # 4. Non-column key swap or Row-1/Row-2 merge-topology reassignment
        rest = list(range(k, g_count))
        if not rest:
            return None
        row = rng.choice((0, 1, 2, 2, 1))
        if row == 0:
            if len(rest) < 2:
                return None
            a, b = rng.sample(rest, 2)
            gk[0][a], gk[0][b] = gk[0][b], gk[0][a]
        else:
            if rng.random() < 0.5 and len(rest) >= 2:
                a, b = rng.sample(rest, 2)
                if gk[row][a] == gk[row][b]:
                    return None
                gk[row][a], gk[row][b] = gk[row][b], gk[row][a]
            else:
                # Reassign one non-column group's Row-1 or Row-2 key to ANY key in that row
                # (changes which pair shares a key in Row 1 or Row 2 while keeping full coverage!)
                g = rng.choice(rest)
                new_k = rng.choice(TONE_REGIONS[row])
                if new_k == gk[row][g]:
                    return None
                gk[row][g] = new_k
                if len(set(gk[row])) != len(TONE_REGIONS[row]):
                    return None
    else:
        # 5. Onset moves (AEO / retroflex / compensated ord-WY / elite onset jump)
        sub = rng.random()
        if sub < 0.25:
            # Unified zero-AEO move
            nk = rng.choice(FIRST_KEYS)
            for ai in space.aeo_indices:
                fk[ai] = nk
        elif sub < 0.48:
            # Retroflex swap or reassign
            if rng.random() < 0.65:
                a, b = rng.sample(space.retro_indices, 2)
                fk[a], fk[b] = fk[b], fk[a]
            else:
                a = rng.choice(space.retro_indices)
                fk[a] = rng.choice(FIRST_KEYS)
        elif sub < 0.72 and elite_onsets:
            # Jump to a diverse winning onset from Stage 2A + 2B pool!
            fk = list(rng.choice(elite_onsets))
        else:
            # Compensated onset move (swap two atoms or restore one moved atom + move another)
            if rng.random() < 0.5:
                a, b = rng.sample(range(26), 2)
                if a in space.aeo_indices or b in space.aeo_indices:
                    return None
                fk[a], fk[b] = fk[b], fk[a]
            else:
                moved = [i for i in space.ordinary_indices + space.wy_indices if fk[i] != space.home_key[i]]
                if moved:
                    r_i = rng.choice(moved)
                    fk[r_i] = space.home_key[r_i]
                m_i = rng.choice(space.ordinary_indices + space.wy_indices + space.retro_indices)
                fk[m_i] = rng.choice(FIRST_KEYS)

    return {"firstKeys": fk, "groupKeys": gk, "partition": p}


def propose_state(
    space: Toned2126Space,
    cur: dict,
    family: str,
    rng: random.Random,
    elite_onsets: list[list[str]],
    coarse: bool,
    allow_soft_m: bool,
) -> tuple[dict, dict] | None:
    """Propose a structurally valid same-column state with D<=2 (and M<=18/21 or soft M<=20/22)."""
    n_steps = rng.randint(2, 4) if coarse else (rng.randint(1, 2) if rng.random() < 0.25 else 1)
    max_l = 20 if allow_soft_m else 18
    max_g = 22 if allow_soft_m else 21
    for _ in range(48):
        cand = cur
        ok = True
        for _s in range(n_steps):
            nxt = mutate_once(space, cand, family, rng, elite_onsets, coarse)
            if nxt is None:
                ok = False
                break
            cand = nxt
        if not ok:
            continue
        mem = valid_samecol_canonical(space, cand, family)
        if mem["valid"] and mem["D"] <= 2 and mem["lower"] <= max_l and mem["guard"] <= max_g:
            return cand, mem
    return None


def exact_descent_samecol(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    start_state: dict,
    family: str,
    objective: str = "cktV52",
    ergo_limits: dict | None = None,
    ergo_weight: float = 0.0,
    max_rounds: int = 8,
) -> tuple[dict, dict, dict, int]:
    """Exhaustive 1-step greedy descent over ALL legal same-column neighbors:
    - All single root transfers & all 2-root swaps
    - All whole-group rhyme swaps (45 pairs)
    - All non-column Row 0/1/2 key swaps & Row 1/2 merge reassignments
    - All unified AEO moves (21) & retroflex moves/swaps & compensated onset swaps
    """
    cur = space.reorder_columns_first(start_state, family)
    assert cur is not None
    cur_mem = valid_samecol_canonical(space, cur, family)
    assert is_admissible(cur_mem)
    cur_met = cpu.eval_state(space, cur)
    total_evals = 1

    def obj_fn(met: dict) -> float:
        val = met[objective]
        if ergo_weight <= 0.0 or ergo_limits is None:
            return val
        pen = 0.0
        if met["leftPinkyPeak"] > ergo_limits["leftPinkyPeak"]:
            pen += 3.0 * (met["leftPinkyPeak"] - ergo_limits["leftPinkyPeak"])
        if met["rightPinkyPeak"] > ergo_limits["rightPinkyPeak"]:
            pen += 4.0 * (met["rightPinkyPeak"] - ergo_limits["rightPinkyPeak"])
        if met["charSFB"] > ergo_limits["charSFB"]:
            pen += 3.0 * (met["charSFB"] - ergo_limits["charSFB"])
        if met["maxFingerPeak"] > ergo_limits["maxFingerPeak"]:
            pen += 2.0 * (met["maxFingerPeak"] - ergo_limits["maxFingerPeak"])
        return val + ergo_weight * pen

    cur_obj = obj_fn(cur_met)
    cols = COLUMN_FAMILIES[family]
    k = len(cols)
    rest = list(range(k, 10))

    for _rd in range(max_rounds):
        fk = cur["firstKeys"]
        gk = cur["groupKeys"]
        p = cur["partition"]
        seen = {space.state_key(cur)}
        neighbors: list[tuple[dict, dict]] = []

        def try_add(st: dict):
            m = valid_samecol_canonical(space, st, family)
            if not is_admissible(m):
                return
            sk = space.state_key(st)
            if sk not in seen:
                seen.add(sk)
                neighbors.append((st, m))

        # 1. All single root transfers
        counts = [p.count(g) for g in range(10)]
        for ri in range(18):
            if counts[p[ri]] <= 1:
                continue
            for ng in range(10):
                if ng == p[ri]:
                    continue
                np_ = list(p)
                np_[ri] = ng
                try_add({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": np_})

        # 2. All 2-root swaps
        for a in range(18):
            for b in range(a + 1, 18):
                if p[a] == p[b]:
                    continue
                np_ = list(p)
                np_[a], np_[b] = np_[b], np_[a]
                try_add({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": np_})

        # 3. All 45 whole-group rhyme swaps
        for a in range(10):
            for b in range(a + 1, 10):
                np_ = [b if g == a else (a if g == b else g) for g in p]
                try_add({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": np_})

        # 4. Non-column Row 0/1/2 key swaps & Row 1/2 merge reassignments
        for row in range(3):
            for idx_a in range(len(rest)):
                ga = rest[idx_a]
                for idx_b in range(idx_a + 1, len(rest)):
                    gb = rest[idx_b]
                    if gk[row][ga] == gk[row][gb]:
                        continue
                    ngk = [list(r) for r in gk]
                    ngk[row][ga], ngk[row][gb] = ngk[row][gb], ngk[row][ga]
                    try_add({"firstKeys": list(fk), "groupKeys": ngk, "partition": list(p)})
                if row >= 1:
                    for nk in TONE_REGIONS[row]:
                        if nk == gk[row][ga]:
                            continue
                        ngk = [list(r) for r in gk]
                        ngk[row][ga] = nk
                        if len(set(ngk[row])) == len(TONE_REGIONS[row]):
                            try_add({"firstKeys": list(fk), "groupKeys": ngk, "partition": list(p)})

        # 5. Onset moves: all 21 unified AEO, retroflex moves/swaps, single/restored onset moves
        for nk in FIRST_KEYS:
            nfk = list(fk)
            for ai in space.aeo_indices:
                nfk[ai] = nk
            try_add({"firstKeys": nfk, "groupKeys": [list(r) for r in gk], "partition": list(p)})
        for ri in space.retro_indices:
            for nk in FIRST_KEYS:
                if nk == fk[ri]:
                    continue
                nfk = list(fk)
                nfk[ri] = nk
                try_add({"firstKeys": nfk, "groupKeys": [list(r) for r in gk], "partition": list(p)})
        for a, b in itertools.combinations(space.retro_indices, 2):
            nfk = list(fk)
            nfk[a], nfk[b] = nfk[b], nfk[a]
            try_add({"firstKeys": nfk, "groupKeys": [list(r) for r in gk], "partition": list(p)})
        # Compensated ord/WY restore + move
        moved = [i for i in space.ordinary_indices + space.wy_indices if fk[i] != space.home_key[i]]
        for mi in moved:
            for ti in space.ordinary_indices + space.wy_indices:
                if ti == mi:
                    continue
                for nk in FIRST_KEYS:
                    if nk == fk[ti]:
                        continue
                    nfk = list(fk)
                    nfk[mi] = space.home_key[mi]
                    nfk[ti] = nk
                    if len(set(nfk)) == 21:
                        try_add({"firstKeys": nfk, "groupKeys": [list(r) for r in gk], "partition": list(p)})

        if not neighbors:
            break
        mets = []
        for start in range(0, len(neighbors), 1024):
            mets.extend(cpu.eval_states(space, [n[0] for n in neighbors[start : start + 1024]]))
        total_evals += len(neighbors)
        best_i = min(range(len(mets)), key=lambda i: obj_fn(mets[i]))
        if obj_fn(mets[best_i]) < cur_obj - 1e-10:
            cur, cur_mem = neighbors[best_i]
            cur_met = mets[best_i]
            cur_obj = obj_fn(cur_met)
        else:
            break

    return cur, cur_mem, cur_met, total_evals


def run_family_sa(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    gpu: GpuQap2126Relabeler,
    family: str,
    s1_seed: dict,
    elite_onsets: list[list[str]],
    base_ergo: dict,
    base_v52: float,
    n_chains: int = 24,
    n_cycles: int = 3,
    steps_per_cycle: int = 240,
    seed_rng: int = 20261201,
) -> dict:
    rng = random.Random(seed_rng + sum(ord(c) for c in family) * 97)
    t_fam = time.monotonic()
    k_cols = len(COLUMN_FAMILIES[family])
    s1_canon = space.reorder_columns_first(s1_seed, family)
    assert s1_canon is not None

    # Initialize diverse 24 chains:
    #   0..13: pure CKT v5.2 (diverse onsets + some rhyme-shuffled starts)
    #  14..19: CKT v5.2 + ergonomics preference
    #  20..23: doubleScoreV52
    chain_specs = []
    for c in range(n_chains):
        if c < 14:
            mode = ("cktV52", 0.0)
        elif c < 20:
            mode = ("cktV52", 1.5 if c < 17 else 3.5)
        else:
            mode = ("doubleScoreV52", 0.0)
        st = copy.deepcopy(s1_canon)
        if c > 0 and c < len(elite_onsets):
            # Try elite onset if compatible with M<=18/21 (if rules>5 & wy=2, merge 1 extra root if needed)
            cand_st = copy.deepcopy(st)
            cand_st["firstKeys"] = list(elite_onsets[c % len(elite_onsets)])
            m_chk = valid_samecol_canonical(space, cand_st, family)
            if is_admissible(m_chk):
                st = cand_st
        # On half of chains, apply 2-4 random rhyme shakes to escape 冰雪鹮道's initial partition
        if c >= 4 and (c % 2 == 0):
            for _ in range(rng.randint(2, 5)):
                res = propose_state(space, st, family, rng, elite_onsets, coarse=True, allow_soft_m=False)
                if res is not None:
                    st = res[0]
        chain_specs.append({"mode": mode, "state": st, "mem": valid_samecol_canonical(space, st, family)})

    init_mets = cpu.eval_states(space, [cs["state"] for cs in chain_specs])
    total_evals = len(chain_specs)
    total_gpu_perms = 0

    def chain_energy(met: dict, mem: dict, mode: tuple[str, float]) -> float:
        obj_name, ew = mode
        val = met[obj_name]
        # Soft M penalty during COARSE phase
        if mem["lower"] > 18:
            val += 0.06 * (mem["lower"] - 18)
        if mem["guard"] > 21:
            val += 0.06 * (mem["guard"] - 21)
        if ew > 0.0:
            pen = 0.0
            if met["leftPinkyPeak"] > base_ergo["leftPinkyPeak"]:
                pen += 3.0 * (met["leftPinkyPeak"] - base_ergo["leftPinkyPeak"])
            if met["rightPinkyPeak"] > base_ergo["rightPinkyPeak"]:
                pen += 4.0 * (met["rightPinkyPeak"] - base_ergo["rightPinkyPeak"])
            if met["charSFB"] > base_ergo["charSFB"]:
                pen += 3.0 * (met["charSFB"] - base_ergo["charSFB"])
            if met["maxFingerPeak"] > base_ergo["maxFingerPeak"]:
                pen += 2.0 * (met["maxFingerPeak"] - base_ergo["maxFingerPeak"])
            val += ew * pen
        return val

    for cs, met in zip(chain_specs, init_mets):
        cs["met"] = met
        cs["energy"] = chain_energy(met, cs["mem"], cs["mode"])

    # Track global champions for this family (strictly admissible M<=18/21, D<=2!)
    best_v52 = None
    best_dbl = None
    best_ergo_strict = None
    best_low_pinky = None
    best_lower_m = None  # M_lower <= 17 or M_guard <= 20!

    def record(st: dict, mem: dict, met: dict):
        nonlocal best_v52, best_dbl, best_ergo_strict, best_low_pinky, best_lower_m
        if not is_admissible(mem):
            return
        entry = {"state": copy.deepcopy(st), "memory": dict(mem), "metrics": dict(met)}
        if best_v52 is None or met["cktV52"] < best_v52["metrics"]["cktV52"]:
            best_v52 = entry
        if best_dbl is None or met["doubleScoreV52"] < best_dbl["metrics"]["doubleScoreV52"]:
            best_dbl = entry
        if (
            met["leftPinkyPeak"] <= base_ergo["leftPinkyPeak"] + 1e-9
            and met["rightPinkyPeak"] <= base_ergo["rightPinkyPeak"] + 1e-9
        ):
            if best_low_pinky is None or met["cktV52"] < best_low_pinky["metrics"]["cktV52"]:
                best_low_pinky = entry
        if (
            met["leftPinkyPeak"] <= base_ergo["leftPinkyPeak"] + 1e-9
            and met["rightPinkyPeak"] <= base_ergo["rightPinkyPeak"] + 1e-9
            and met["charSFB"] <= base_ergo["charSFB"] + 1e-9
            and met["maxFingerPeak"] <= base_ergo["maxFingerPeak"] + 1e-9
        ):
            if best_ergo_strict is None or met["cktV52"] < best_ergo_strict["metrics"]["cktV52"]:
                best_ergo_strict = entry
        if mem["lower"] <= 17 and mem["guard"] <= 20:
            if best_lower_m is None or met["cktV52"] < best_lower_m["metrics"]["cktV52"]:
                best_lower_m = entry

    for cs in chain_specs:
        record(cs["state"], cs["mem"], cs["met"])

    for cycle in range(n_cycles):
        c_coarse = int(steps_per_cycle * 0.38)
        c_repair = int(steps_per_cycle * 0.72)

        for step in range(steps_per_cycle):
            if step < c_coarse:
                phase = "COARSE"
                frac = step / max(1, c_coarse - 1)
                temp = 0.055 * (0.008 / 0.055) ** frac
                coarse = True
                soft_m = True
            elif step < c_repair:
                phase = "REPAIR"
                frac = (step - c_coarse) / max(1, c_repair - c_coarse - 1)
                temp = 0.010 * (0.0012 / 0.010) ** frac
                coarse = False
                soft_m = False
            else:
                phase = "FINE"
                frac = (step - c_repair) / max(1, steps_per_cycle - c_repair - 1)
                temp = 0.0015 * (0.00008 / 0.0015) ** frac
                coarse = False
                soft_m = False

            # If transitioning from COARSE -> REPAIR and chain is currently soft-infeasible, snap to best admissible
            if step == c_coarse:
                for cs in chain_specs:
                    if not is_admissible(cs["mem"]):
                        ref = best_v52 if cs["mode"][0] == "cktV52" else (best_dbl or best_v52)
                        cs["state"] = copy.deepcopy(ref["state"])
                        cs["mem"] = dict(ref["memory"])
                        cs["met"] = dict(ref["metrics"])
                        cs["energy"] = chain_energy(cs["met"], cs["mem"], cs["mode"])

            # Propose 1 candidate per chain and evaluate all in ONE OpenMP C++ batch!
            props = []
            prop_indices = []
            for idx, cs in enumerate(chain_specs):
                res = propose_state(space, cs["state"], family, rng, elite_onsets, coarse=coarse, allow_soft_m=soft_m)
                if res is not None:
                    props.append(res)
                    prop_indices.append(idx)

            if not props:
                continue
            mets = cpu.eval_states(space, [pr[0] for pr in props])
            total_evals += len(props)

            for idx, (cand_st, cand_mem), cand_met in zip(prop_indices, props, mets):
                cs = chain_specs[idx]
                record(cand_st, cand_mem, cand_met)
                new_e = chain_energy(cand_met, cand_mem, cs["mode"])
                delta = new_e - cs["energy"]
                if delta <= 0.0 or rng.random() < math.exp(-delta / max(temp, 1e-9)):
                    cs["state"] = cand_st
                    cs["mem"] = cand_mem
                    cs["met"] = cand_met
                    cs["energy"] = new_e

        # End of cycle: RTX 4060 GPU Exhaustive Same-Column Relabeling + Exact 1-Step Local Descent!
        gpu_wait_friendly(80)
        polish_targets = []
        seen_t = set()
        for entry in [best_v52, best_dbl, best_low_pinky, best_lower_m]:
            if entry is None:
                continue
            sk = space.state_key(entry["state"])
            if sk not in seen_t:
                seen_t.add(sk)
                polish_targets.append(entry["state"])
        # Also include top 2 distinct current chain states
        for cs in sorted(chain_specs, key=lambda x: x["met"]["cktV52"])[:4]:
            if not is_admissible(cs["mem"]):
                continue
            sk = space.state_key(cs["state"])
            if sk not in seen_t and len(polish_targets) < 5:
                seen_t.add(sk)
                polish_targets.append(cs["state"])

        cc_lim = None if k_cols >= 5 else 6
        for pt in polish_targets:
            res_gpu = solve_samecol_gpu_relabel(
                space, cpu, gpu, pt, family, top_k=48, objective="cktV52", max_col_choices=cc_lim
            )
            total_gpu_perms += res_gpu["totalGpuPerms"]
            total_evals += res_gpu["exactChecks"]
            if res_gpu["best"] is not None:
                gb = res_gpu["best"]
                g_canon = space.reorder_columns_first(gb["state"], family)
                if g_canon is not None:
                    record(g_canon, gb["memory"], gb["metrics"])

        # Exact 1-step greedy descent on best_v52 (and best_low_pinky if distinct)
        d_st, d_mem, d_met, d_ev = exact_descent_samecol(
            space, cpu, best_v52["state"], family, objective="cktV52", max_rounds=6
        )
        total_evals += d_ev
        record(d_st, d_mem, d_met)

        if best_low_pinky is not None and space.state_key(best_low_pinky["state"]) != space.state_key(best_v52["state"]):
            lp_st, lp_mem, lp_met, lp_ev = exact_descent_samecol(
                space, cpu, best_low_pinky["state"], family, objective="cktV52",
                ergo_limits=base_ergo, ergo_weight=2.0, max_rounds=4
            )
            total_evals += lp_ev
            record(lp_st, lp_mem, lp_met)

        # Refresh bottom half of chains from polished champions for next cycle (preserving diversity!)
        ranked_c = sorted(range(n_chains), key=lambda i: chain_specs[i]["energy"])
        for i_rank, c_idx in enumerate(ranked_c[n_chains // 2 :]):
            cs = chain_specs[c_idx]
            src = best_dbl if cs["mode"][0] == "doubleScoreV52" else (best_low_pinky if (cs["mode"][1] > 0 and best_low_pinky) else best_v52)
            cs["state"] = copy.deepcopy(src["state"])
            cs["mem"] = dict(src["memory"])
            cs["met"] = dict(src["metrics"])
            cs["energy"] = chain_energy(cs["met"], cs["mem"], cs["mode"])

        bm = best_v52["metrics"]
        bmem = best_v52["memory"]
        lp_str = f"{best_low_pinky['metrics']['cktV52']:.6f}" if best_low_pinky else "none"
        es_str = f"{best_ergo_strict['metrics']['cktV52']:.6f}" if best_ergo_strict else "none"
        lm_str = f"{best_lower_m['metrics']['cktV52']:.6f}" if best_lower_m else "none"
        print(
            f"  [{family:7s}] cyc {cycle+1}/{n_cycles} ({time.monotonic()-t_fam:5.1f}s, {total_evals:,} evals) | "
            f"best={bm['cktV52']:.6f} ({bm['cktV52']-base_v52:+.5f}) dbl={bm['doubleScoreV52']:.6f} "
            f"M={bmem['lower']}/{bmem['guard']} D={bmem['D']} wy={bmem['wy']} "
            f"lp={bm['leftPinkyPeak']*100:.2f}% rp={bm['rightPinkyPeak']*100:.2f}% sfb={bm['charSFB']*100:.2f}% | "
            f"lowP={lp_str} strictE={es_str} lowM={lm_str}",
            flush=True,
        )

    # Final GPU polish + final exact descent on best_v52
    gpu_wait_friendly(80)
    res_gpu = solve_samecol_gpu_relabel(
        space, cpu, gpu, best_v52["state"], family, top_k=64, objective="cktV52",
        max_col_choices=(None if k_cols >= 5 else 10),
    )
    total_gpu_perms += res_gpu["totalGpuPerms"]
    total_evals += res_gpu["exactChecks"]
    if res_gpu["best"] is not None:
        g_canon = space.reorder_columns_first(res_gpu["best"]["state"], family)
        if g_canon is not None:
            record(g_canon, res_gpu["best"]["memory"], res_gpu["best"]["metrics"])
    d_st, d_mem, d_met, d_ev = exact_descent_samecol(
        space, cpu, best_v52["state"], family, objective="cktV52", max_rounds=10
    )
    total_evals += d_ev
    record(d_st, d_mem, d_met)

    return {
        "family": family,
        "columns": ["".join(c) for c in COLUMN_FAMILIES[family]],
        "elapsedSeconds": time.monotonic() - t_fam,
        "totalExactEvals": total_evals,
        "totalGpuPerms": total_gpu_perms,
        "bestV52": best_v52,
        "bestDouble": best_dbl,
        "bestLowPinky": best_low_pinky,
        "bestErgoStrict": best_ergo_strict,
        "bestLowerM": best_lower_m,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--families", nargs="+", default=["wsx4", "wsz4", "vsplit5", "vsplit6"])
    parser.add_argument("--chains", type=int, default=24)
    parser.add_argument("--cycles", type=int, default=3)
    parser.add_argument("--steps", type=int, default=240)
    parser.add_argument("--out", type=str, default="research/notes/2026-12-01-samecol-2126-stage2c-sa-core.json")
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

    s1 = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage1-gpu-relabel.json").read_text(encoding="utf8")
    )
    s2a = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage2a-onsets.json").read_text(encoding="utf8")
    )
    s2b = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage2b-chain-onsets.json").read_text(encoding="utf8")
    )

    # Assemble deduplicated elite onset pool (冰雪鹮道 + top Stage 2B Y-chains + top Stage 2A)
    elite_onsets: list[list[str]] = []
    seen_fk = set()
    def add_fk(fk):
        t = tuple(fk)
        if t not in seen_fk:
            seen_fk.add(t)
            elite_onsets.append(list(fk))

    add_fk(space.load_huandao_state()["firstKeys"])
    for item in s2b["topDiverseOnsets"][:28]:
        add_fk(item["firstKeys"])
    for item in s2a["topOnsets"][:12]:
        add_fk(item["firstKeys"])
    print(f"Loaded {len(elite_onsets)} elite diverse onsets for SA injection", flush=True)

    results = {}
    for fam in args.families:
        print(f"\n=== Family {fam} ({len(COLUMN_FAMILIES[fam])} cols: {[''.join(c) for c in COLUMN_FAMILIES[fam]]}) ===", flush=True)
        res = run_family_sa(
            space, cpu, gpu, fam, s1["familyBest"][fam]["state"],
            elite_onsets, base_ergo, base_v52,
            n_chains=args.chains, n_cycles=args.cycles, steps_per_cycle=args.steps,
        )
        results[fam] = res
        bm = res["bestV52"]["metrics"]
        bmem = res["bestV52"]["memory"]
        print(
            f"==> FINAL [{fam}] cktV52={bm['cktV52']:.6f} ({bm['cktV52']-base_v52:+.6f}) "
            f"dbl={bm['doubleScoreV52']:.6f} v51={bm['cktV51']:.6f} M={bmem['lower']}/{bmem['guard']} "
            f"D={bmem['D']} wy={bmem['wy']} | {space.format_layout_summary(res['bestV52']['state'])}",
            flush=True,
        )

    out = {
        "version": "samecol-2126-stage2c-sa-v1",
        "elapsedSeconds": time.monotonic() - t0,
        "baseline": calib["baseline"],
        "config": {"families": args.families, "chains": args.chains, "cycles": args.cycles, "steps": args.steps},
        "results": results,
    }
    out_path = ROOT / args.out
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(f"\nDONE in {out['elapsedSeconds']:.1f}s -> {out_path.name}", flush=True)


if __name__ == "__main__":
    main()
