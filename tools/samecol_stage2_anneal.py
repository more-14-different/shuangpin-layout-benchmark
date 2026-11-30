"""Stage 2 (v2): Smooth-ramp multi-G-track coarse-to-fine alternating SA + RTX 3070 GPU
exhaustive same-column basin polish (CKT v5.2, M <= 21).

Key mechanisms:
  - Dedicated tracks for G=10 (D<=2), G=9 (D<=4), G=8 (D<=6), dynamic G in {7..11},
    and M_lower<=21 open-guard (D<=4 at G=10 with rules<=4), NEVER cross-overwriting tracks.
  - 3-phase smooth-ramp cycles (COARSE -> REPAIR -> FINE) with zero destructive teleport resets.
  - Within-group / cross-group rhyme repartitioning, column swaps/permutations, non-column key edits,
    retroflex/AEO zero-M rotations, ordinary initial swaps/3-cycles/big onset shuffles.
  - End-of-cycle RTX 3070 GPU exhaustive same-column relabeling polish on top basins of EACH track.
"""
from __future__ import annotations

import argparse
import copy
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

from samecol_2121_common import (
    COLUMN_FAMILIES,
    ExactV52Evaluator,
    SOUND_KEYS,
    TONE_REGIONS,
    Toned2121Space,
    format_layout_table,
    load_7e_baseline,
)
from samecol_gpu_relabel import (
    FastCpuV52Scorer,
    GpuQapRelabeler,
    gpu_wait_friendly,
    set_below_normal_priority,
    solve_state_gpu_then_exact,
)

RIGHT_HAND_KEYS = list("YPHJKLNM")
LEFT_HAND_KEYS = list("QWERTGDFSCZXB")
HIGH_FREQ_LEFT_ORD = ["d", "g", "z", "s", "b", "t", "c", "f", "x", "q", "r"]


def reorder_columns_first(state: dict, family: str) -> dict | None:
    cols = COLUMN_FAMILIES[family]
    gk = state["groupKeys"]
    g_count = len(gk[0])
    triples = [(gk[0][g], gk[1][g], gk[2][g]) for g in range(g_count)]
    col_g = []
    for c in cols:
        if c not in triples:
            return None
        col_g.append(triples.index(c))
    rest_g = [g for g in range(g_count) if g not in col_g]
    order = col_g + rest_g
    old_to_new = {old: new for new, old in enumerate(order)}
    return {
        "firstKeys": list(state["firstKeys"]),
        "groupKeys": [[gk[r][old] for old in order] for r in range(3)],
        "partition": [old_to_new[g] for g in state["partition"]],
    }


def make_seed_from_s1_merged(
    space: Toned2121Space,
    family: str,
    rng: random.Random,
    s1_state: dict,
    target_g: int,
    right_biased_onsets: bool = True,
) -> dict:
    """Start from Stage 1's strong G=10 same-column partition, merge down to target_g, and shake onsets."""
    cols = COLUMN_FAMILIES[family]
    k_cols = len(cols)
    st = copy.deepcopy(s1_state)
    p = st["partition"]
    gk = st["groupKeys"]
    while len(gk[0]) > target_g:
        g_now = len(gk[0])
        drop_g = rng.randrange(k_cols, g_now)
        tgt_g = rng.randrange(g_now - 1)
        if tgt_g >= drop_g:
            tgt_g += 1
        new_tgt = tgt_g - 1 if tgt_g > drop_g else tgt_g
        for i in range(18):
            if p[i] == drop_g:
                p[i] = new_tgt
            elif p[i] > drop_g:
                p[i] -= 1
        for r in range(3):
            del gk[r][drop_g]

    if right_biased_onsets:
        fk = list(space.baseline_first)
        rh = list(RIGHT_HAND_KEYS)
        rng.shuffle(rh)
        fk[space.atom_idx["zh"]] = rh[0]
        fk[space.atom_idx["ch"]] = rh[1]
        fk[space.atom_idx["sh"]] = rh[2]
        aeo_k = rh[3]
        for n in ("A", "E", "O"):
            fk[space.atom_idx["zero-" + n]] = aeo_k
        max_d = 2 if target_g >= 10 else (4 if target_g == 9 else 6)
        n_move = rng.randint(max(1, max_d - 1), max_d)
        cand_ord = [space.atom_idx[n] for n in HIGH_FREQ_LEFT_ORD]
        for idx in rng.sample(cand_ord, min(n_move, len(cand_ord))):
            fk[idx] = rng.choice(RIGHT_HAND_KEYS)
        st["firstKeys"] = fk
    return st


def make_random_samecol_seed(
    space: Toned2121Space,
    family: str,
    rng: random.Random,
    base_state: dict,
    g_count: int = 10,
    right_biased_onsets: bool = True,
) -> dict:
    cols = COLUMN_FAMILIES[family]
    k_cols = len(cols)
    st = copy.deepcopy(base_state)
    roots_order = list(range(18))
    rng.shuffle(roots_order)
    p = [0] * 18
    for g in range(g_count):
        p[roots_order[g]] = g
    for idx in roots_order[g_count:]:
        p[idx] = rng.randrange(g_count)

    gk = [[cols[g][r] for g in range(k_cols)] for r in range(3)]
    used_triples = set(cols)
    for g in range(k_cols, g_count):
        for _ in range(200):
            triple = []
            for r in range(3):
                unused = [k for k in TONE_REGIONS[r] if k not in gk[r]]
                triple.append(rng.choice(unused) if unused else rng.choice(TONE_REGIONS[r]))
            t = tuple(triple)
            if t not in used_triples:
                used_triples.add(t)
                for r in range(3):
                    gk[r].append(t[r])
                break
    st["partition"] = p
    st["groupKeys"] = gk

    if right_biased_onsets:
        fk = list(space.baseline_first)
        rh = list(RIGHT_HAND_KEYS)
        rng.shuffle(rh)
        fk[space.atom_idx["zh"]] = rh[0]
        fk[space.atom_idx["ch"]] = rh[1]
        fk[space.atom_idx["sh"]] = rh[2]
        aeo_k = rh[3]
        for n in ("A", "E", "O"):
            fk[space.atom_idx["zero-" + n]] = aeo_k
        max_d = 2 if g_count >= 10 else (4 if g_count == 9 else 6)
        n_move = rng.randint(max(1, max_d - 1), max_d)
        cand_ord = [space.atom_idx[n] for n in HIGH_FREQ_LEFT_ORD]
        for idx in rng.sample(cand_ord, min(n_move, len(cand_ord))):
            fk[idx] = rng.choice(RIGHT_HAND_KEYS)
        st["firstKeys"] = fk
    return st


def valid_samecol_state(space: Toned2121Space, state: dict, family: str) -> dict | None:
    cols = COLUMN_FAMILIES[family]
    k_cols = len(cols)
    gk = state["groupKeys"]
    g_count = len(gk[0])
    if g_count < k_cols:
        return None
    for g in range(k_cols):
        if (gk[0][g], gk[1][g], gk[2][g]) != cols[g]:
            return None
    m = space.memory(state)
    if m is None or m["carriers"] != 1:
        return None
    return m


def mutate_once(
    space: Toned2121Space,
    state: dict,
    family: str,
    rng: random.Random,
    allow_g_change: bool,
    phase: str,
) -> dict:
    cols = COLUMN_FAMILIES[family]
    k_cols = len(cols)
    st = copy.deepcopy(state)
    p = st["partition"]
    gk = st["groupKeys"]
    fk = st["firstKeys"]
    g_count = len(gk[0])

    if phase == "coarse":
        ops = (
            ["root_move"] * 12
            + ["root_swap"] * 12
            + ["group_roots_swap"] * 14
            + ["col_perm"] * 8
            + ["noncol_key_edit"] * 14
            + ["noncol_key_swap"] * 8
            + ["retroflex_move"] * 10
            + ["retroflex_rotate"] * 6
            + ["aeo_move"] * 8
            + ["ord_move_or_restore"] * 12
            + ["ord_comp_swap"] * 12
            + ["ord_pair_swap"] * 8
            + ["ord_3cycle"] * 6
            + ["wy_move"] * 3
            + ["large_onset_shake"] * 5
            + ["coupled"] * 8
            + (["split_merge_g"] * 8 if allow_g_change else [])
        )
    elif phase == "repair":
        ops = (
            ["root_move"] * 18
            + ["root_swap"] * 14
            + ["group_roots_swap"] * 10
            + ["noncol_key_edit"] * 18
            + ["noncol_key_swap"] * 10
            + ["retroflex_move"] * 10
            + ["aeo_move"] * 8
            + ["ord_move_or_restore"] * 20
            + ["ord_comp_swap"] * 14
            + ["wy_move"] * 4
            + ["coupled"] * 8
            + (["split_merge_g"] * 6 if allow_g_change else [])
        )
    else:  # fine
        ops = (
            ["root_move"] * 18
            + ["root_swap"] * 18
            + ["group_roots_swap"] * 14
            + ["col_perm"] * 6
            + ["noncol_key_edit"] * 22
            + ["noncol_key_swap"] * 12
            + ["retroflex_move"] * 14
            + ["aeo_move"] * 8
            + ["ord_move_or_restore"] * 10
            + ["ord_comp_swap"] * 16
            + ["ord_pair_swap"] * 4
            + ["wy_move"] * 3
            + ["coupled"] * 10
            + (["split_merge_g"] * 3 if allow_g_change else [])
        )

    op = rng.choice(ops)

    if op == "root_move":
        counts = [p.count(g) for g in range(g_count)]
        donors = [i for i in range(18) if counts[p[i]] > 1]
        if donors:
            r_i = rng.choice(donors)
            old_g = p[r_i]
            tgt = rng.randrange(g_count - 1)
            if tgt >= old_g:
                tgt += 1
            p[r_i] = tgt

    elif op == "root_swap":
        a, b = rng.sample(range(18), 2)
        if p[a] != p[b]:
            p[a], p[b] = p[b], p[a]

    elif op == "group_roots_swap":
        g1, g2 = rng.sample(range(g_count), 2)
        for i in range(18):
            if p[i] == g1:
                p[i] = g2
            elif p[i] == g2:
                p[i] = g1

    elif op == "col_perm":
        perm = list(range(k_cols))
        rng.shuffle(perm)
        for i in range(18):
            if p[i] < k_cols:
                p[i] = perm[p[i]]

    elif op == "noncol_key_edit":
        if g_count > k_cols:
            g = rng.randrange(k_cols, g_count)
            r = rng.randrange(3)
            old_k = gk[r][g]
            cands = [k for k in TONE_REGIONS[r] if k != old_k]
            gk[r][g] = rng.choice(cands)

    elif op == "noncol_key_swap":
        if g_count - k_cols >= 2:
            g1, g2 = rng.sample(range(k_cols, g_count), 2)
            r = rng.randrange(3)
            gk[r][g1], gk[r][g2] = gk[r][g2], gk[r][g1]

    elif op == "retroflex_move":
        idx = space.atom_idx[rng.choice(["zh", "ch", "sh"])]
        old_k = fk[idx]
        fk[idx] = rng.choice([k for k in SOUND_KEYS if k != old_k])

    elif op == "retroflex_rotate":
        idxs = [space.atom_idx[n] for n in ("zh", "ch", "sh")]
        if rng.random() < 0.5:
            ks = [fk[i] for i in idxs]
            rng.shuffle(ks)
            for i, k in zip(idxs, ks):
                fk[i] = k
        else:
            pool = RIGHT_HAND_KEYS if rng.random() < 0.55 else SOUND_KEYS
            for i in idxs:
                fk[i] = rng.choice(pool)

    elif op == "aeo_move":
        old_k = fk[space.atom_idx["zero-A"]]
        new_k = rng.choice([k for k in SOUND_KEYS if k != old_k])
        for n in ("A", "E", "O"):
            fk[space.atom_idx["zero-" + n]] = new_k

    elif op == "ord_move_or_restore":
        moved = [i for i in space.ordinary_indices if fk[i] != space.atoms[i]["baselineKey"]]
        unmoved = [i for i in space.ordinary_indices if fk[i] == space.atoms[i]["baselineKey"]]
        p_rest = 0.75 if phase == "repair" else 0.50
        if moved and (rng.random() < p_rest or not unmoved):
            i = rng.choice(moved)
            if rng.random() < (0.85 if phase == "repair" else 0.65):
                fk[i] = space.atoms[i]["baselineKey"]
            else:
                fk[i] = rng.choice([k for k in SOUND_KEYS if k != fk[i]])
        else:
            i = rng.choice(space.ordinary_indices)
            pool = RIGHT_HAND_KEYS if rng.random() < 0.5 else SOUND_KEYS
            fk[i] = rng.choice([k for k in pool if k != fk[i]])

    elif op == "ord_comp_swap":
        moved = [i for i in space.ordinary_indices if fk[i] != space.atoms[i]["baselineKey"]]
        unmoved = [i for i in space.ordinary_indices if fk[i] == space.atoms[i]["baselineKey"]]
        if moved and unmoved:
            i_rest = rng.choice(moved)
            i_new = rng.choice(unmoved)
            fk[i_rest] = space.atoms[i_rest]["baselineKey"]
            pool = RIGHT_HAND_KEYS if rng.random() < 0.5 else SOUND_KEYS
            fk[i_new] = rng.choice([k for k in pool if k != space.atoms[i_new]["baselineKey"]])

    elif op == "ord_pair_swap":
        a, b = rng.sample(space.ordinary_indices, 2)
        fk[a], fk[b] = fk[b], fk[a]

    elif op == "ord_3cycle":
        pool = space.ordinary_indices + [space.atom_idx[n] for n in ("zh", "ch", "sh")]
        a, b, c = rng.sample(pool, 3)
        fk[a], fk[b], fk[c] = fk[b], fk[c], fk[a]

    elif op == "wy_move":
        name = rng.choice(["W", "Y"])
        idx = space.atom_idx["zero-" + name]
        if fk[idx] != name and rng.random() < 0.65:
            fk[idx] = name
        else:
            fk[idx] = rng.choice([k for k in SOUND_KEYS if k != fk[idx]])

    elif op == "large_onset_shake":
        for i in space.ordinary_indices:
            fk[i] = space.atoms[i]["baselineKey"]
        fk[space.atom_idx["zero-W"]] = "W"
        fk[space.atom_idx["zero-Y"]] = "Y"
        right_bias = rng.random() < 0.65
        pool = RIGHT_HAND_KEYS if right_bias else SOUND_KEYS
        for n in ("zh", "ch", "sh"):
            fk[space.atom_idx[n]] = rng.choice(pool)
        aeo = rng.choice(pool)
        for n in ("A", "E", "O"):
            fk[space.atom_idx["zero-" + n]] = aeo
        max_d = 2 if g_count >= 10 else (4 if g_count == 9 else 6)
        n_d = rng.randint(1, max_d + 1)
        src_pool = (
            [space.atom_idx[n] for n in HIGH_FREQ_LEFT_ORD]
            if right_bias
            else space.ordinary_indices
        )
        for i in rng.sample(src_pool, min(n_d, len(src_pool))):
            fk[i] = rng.choice([k for k in pool if k != space.atoms[i]["baselineKey"]])

    elif op == "coupled":
        st = mutate_once(space, st, family, rng, allow_g_change=False, phase="fine")
        sub_op = rng.choice(["retroflex_move", "aeo_move", "ord_comp_swap", "ord_move_or_restore"])
        if sub_op == "retroflex_move":
            idx = space.atom_idx[rng.choice(["zh", "ch", "sh"])]
            st["firstKeys"][idx] = rng.choice(SOUND_KEYS)
        elif sub_op == "aeo_move":
            k = rng.choice(SOUND_KEYS)
            for n in ("A", "E", "O"):
                st["firstKeys"][space.atom_idx["zero-" + n]] = k
        elif sub_op == "ord_comp_swap":
            moved = [i for i in space.ordinary_indices if st["firstKeys"][i] != space.atoms[i]["baselineKey"]]
            unmoved = [i for i in space.ordinary_indices if st["firstKeys"][i] == space.atoms[i]["baselineKey"]]
            if moved and unmoved:
                ir = rng.choice(moved)
                inw = rng.choice(unmoved)
                st["firstKeys"][ir] = space.atoms[ir]["baselineKey"]
                st["firstKeys"][inw] = rng.choice(SOUND_KEYS)
        else:
            i = rng.choice(space.ordinary_indices)
            st["firstKeys"][i] = rng.choice(SOUND_KEYS)
        return st

    elif op == "split_merge_g":
        if g_count < 11 and (g_count <= 7 or rng.random() < 0.5):
            counts = [p.count(g) for g in range(g_count)]
            multi = [g for g in range(g_count) if counts[g] >= 2]
            if multi:
                used_triples = {(gk[0][g], gk[1][g], gk[2][g]) for g in range(g_count)}
                found_t = None
                for _ in range(100):
                    t = tuple(rng.choice(TONE_REGIONS[r]) for r in range(3))
                    if t not in used_triples:
                        found_t = t
                        break
                if found_t is not None:
                    src_g = rng.choice(multi)
                    members = [i for i in range(18) if p[i] == src_g]
                    move_n = rng.randint(1, len(members) - 1)
                    for i in rng.sample(members, move_n):
                        p[i] = g_count
                    for r in range(3):
                        gk[r].append(found_t[r])
        elif g_count > max(k_cols + 2, 7):
            drop_g = rng.randrange(k_cols, g_count)
            tgt_g = rng.randrange(g_count - 1)
            if tgt_g >= drop_g:
                tgt_g += 1
            new_tgt = tgt_g - 1 if tgt_g > drop_g else tgt_g
            for i in range(18):
                if p[i] == drop_g:
                    p[i] = new_tgt
                elif p[i] > drop_g:
                    p[i] -= 1
            for r in range(3):
                del gk[r][drop_g]

    return st


def propose_state(
    space: Toned2121Space,
    state: dict,
    cur_mem: dict,
    family: str,
    rng: random.Random,
    phase: str,
    allow_g_change: bool,
    open_guard: bool,
) -> tuple[dict, dict]:
    if phase == "coarse":
        max_m, max_g = 24, (28 if open_guard else 27)
    elif phase == "repair":
        max_m = max(21, cur_mem["m"])
        max_g = max(27 if open_guard else 24, cur_mem["guard"])
    else:  # fine
        max_m = 21 if cur_mem["m"] <= 21 else cur_mem["m"]
        g_cap = 27 if open_guard else 24
        max_g = g_cap if cur_mem["guard"] <= g_cap else cur_mem["guard"]

    for _ in range(120):
        cand = state
        if phase == "coarse":
            steps = rng.randint(2, 4) if rng.random() < 0.65 else 1
        elif phase == "repair":
            steps = 2 if rng.random() < 0.35 else 1
        else:
            steps = 2 if rng.random() < 0.20 else 1
        for _s in range(steps):
            cand = mutate_once(space, cand, family, rng, allow_g_change, phase)
        m = valid_samecol_state(space, cand, family)
        if m is not None and m["m"] <= max_m and m["guard"] <= max_g and cand != state:
            return cand, m
    return state, cur_mem


def objective_value(
    metrics: dict, mem: dict, mode: str, pen_m: float, pen_g: float, limits: dict
) -> float:
    ckt = metrics["cktV52"]
    pen = 0.0
    if mem["m"] > 21:
        pen += pen_m * (mem["m"] - 21)
    if mode != "m21_open_guard" and mem["guard"] > 24:
        pen += pen_g * (mem["guard"] - 24)
    if mode == "ergo_guided":
        if metrics["pinky"] > limits["pinky"]:
            pen += 2.5 * (metrics["pinky"] - limits["pinky"])
        if metrics["rightPinky"] > limits["rightPinky"]:
            pen += 2.5 * (metrics["rightPinky"] - limits["rightPinky"])
        if metrics["maxFinger"] > limits["maxFinger"]:
            pen += 1.5 * (metrics["maxFinger"] - limits["maxFinger"])
        if metrics["sameFingerOther"] > limits["sameFingerOther"]:
            pen += 2.0 * (metrics["sameFingerOther"] - limits["sameFingerOther"])
    return ckt + pen


def run_family_anneal(family: str, cycles: int, steps_per_cycle: int, seed: int, threads: int):
    set_below_normal_priority()
    space = Toned2121Space()
    ev = ExactV52Evaluator()
    gpu = GpuQapRelabeler(ev)
    cpu = FastCpuV52Scorer(ev, max_threads=threads)
    rng = random.Random(seed)
    try:
        base_state = load_7e_baseline()
        base_m = ev.evaluate(space, base_state)
        limits = {k: base_m[k] for k in ("pinky", "rightPinky", "maxFinger", "sameFingerOther")}
        print(
            f"=== Stage 2 v2 Smooth-Ramp SA [{family}] | cycles={cycles} x {steps_per_cycle} x 12 chains "
            f"| baseline 7e cktV52={base_m['cktV52']:.6f} (M=21/24, D=2) ===",
            flush=True,
        )

        s1_path = ROOT / "research/notes/2026-11-30-samecol-2121-stage1-gpu-exhaustive.json"
        s1_seed = None
        if s1_path.exists():
            s1 = json.loads(s1_path.read_text(encoding="utf8"))
            b1 = s1.get("bestM21ByFamily", {}).get(family)
            if b1 and "state" in b1:
                s1_seed = reorder_columns_first(b1["state"], family)

        # 12 dedicated multi-G chains!
        # (id, track, mode, allow_g, init_g, seed_kind)
        chain_configs = [
            ("g10_pure_s1", "G10", "pure", False, 10, "s1"),
            ("g10_pure_rh", "G10", "pure", False, 10, "s1_shake"),
            ("g10_ergo_s1", "G10", "ergo_guided", False, 10, "s1"),
            ("g9_pure_m1", "G9", "pure", False, 9, "s1_merge"),
            ("g9_pure_m2", "G9", "pure", False, 9, "s1_merge"),
            ("g9_pure_rnd", "G9", "pure", False, 9, "rand"),
            ("g9_ergo_m1", "G9", "ergo_guided", False, 9, "s1_merge"),
            ("g8_pure_m1", "G8", "pure", False, 8, "s1_merge"),
            ("g8_pure_rnd", "G8", "pure", False, 8, "rand"),
            ("g8_ergo_m1", "G8", "ergo_guided", False, 8, "s1_merge"),
            ("dynG_pure", "DYN", "pure", True, 9, "s1_merge"),
            ("openG_g10", "OPEN", "m21_open_guard", True, 10, "s1_shake"),
        ]

        init_states = []
        for cid, track, mode, allow_g, init_g, skind in chain_configs:
            if skind == "s1" and s1_seed is not None:
                st = copy.deepcopy(s1_seed)
            elif skind == "s1_shake" and s1_seed is not None:
                st = make_seed_from_s1_merged(space, family, rng, s1_seed, init_g, True)
            elif skind == "s1_merge" and s1_seed is not None:
                st = make_seed_from_s1_merged(space, family, rng, s1_seed, init_g, True)
            else:
                st = make_random_samecol_seed(space, family, rng, base_state, init_g, True)
            init_states.append(st)

        init_metrics = cpu.eval_states(space, init_states, shared_first_keys=False)
        chains = []
        for (cid, track, mode, allow_g, init_g, _sk), st, met in zip(chain_configs, init_states, init_metrics):
            chains.append(
                {
                    "id": cid,
                    "track": track,
                    "mode": mode,
                    "allow_g": allow_g,
                    "init_g": init_g,
                    "state": st,
                    "mem": space.memory(st),
                    "metrics": met,
                    "accepted": 0,
                    "steps": 0,
                }
            )

        champions: dict[str, dict | None] = {
            "strict_2124_bestCkt": None,
            "strict_2124_bestDbl": None,
            "strict_2124_ergoAll": None,
            "m21_anyguard_bestCkt": None,
            "best_G10_2124": None,
            "best_G9_2124": None,
            "best_G8_2124": None,
            "best_G7_2124": None,
        }
        # Separate elite basin archives by G so GPU polish optimizes EVERY track!
        basins_by_g: dict[int, dict[str, dict]] = {g: {} for g in (7, 8, 9, 10, 11)}
        basins_open: dict[str, dict] = {}

        def consider(st: dict, mem: dict, met: dict, tag: str):
            if mem is None or mem["m"] > 21:
                return
            k = space.state_key(st)
            entry = {"key": k, "tag": tag, "mem": mem, "metrics": met, "state": copy.deepcopy(st)}
            if (
                champions["m21_anyguard_bestCkt"] is None
                or met["cktV52"] < champions["m21_anyguard_bestCkt"]["metrics"]["cktV52"]
            ):
                champions["m21_anyguard_bestCkt"] = entry
            sig = str((tuple(st["firstKeys"]), tuple(st["partition"]), mem["g"]))
            if sig not in basins_open or met["cktV52"] < basins_open[sig]["metrics"]["cktV52"]:
                basins_open[sig] = entry

            if mem["guard"] <= 24:
                if (
                    champions["strict_2124_bestCkt"] is None
                    or met["cktV52"] < champions["strict_2124_bestCkt"]["metrics"]["cktV52"]
                ):
                    champions["strict_2124_bestCkt"] = entry
                if (
                    champions["strict_2124_bestDbl"] is None
                    or met["doubledV52"] < champions["strict_2124_bestDbl"]["metrics"]["doubledV52"]
                ):
                    champions["strict_2124_bestDbl"] = entry
                g_key = f"best_G{mem['g']}_2124"
                if g_key in champions:
                    if champions[g_key] is None or met["cktV52"] < champions[g_key]["metrics"]["cktV52"]:
                        champions[g_key] = entry
                if (
                    met["pinky"] <= limits["pinky"] + 1e-12
                    and met["rightPinky"] <= limits["rightPinky"] + 1e-12
                    and met["maxFinger"] <= limits["maxFinger"] + 1e-12
                    and met["sameFingerOther"] <= limits["sameFingerOther"] + 1e-12
                ):
                    if (
                        champions["strict_2124_ergoAll"] is None
                        or met["cktV52"] < champions["strict_2124_ergoAll"]["metrics"]["cktV52"]
                    ):
                        champions["strict_2124_ergoAll"] = entry
                if mem["g"] in basins_by_g:
                    arc = basins_by_g[mem["g"]]
                    if sig not in arc or met["cktV52"] < arc[sig]["metrics"]["cktV52"]:
                        arc[sig] = entry

        for ch in chains:
            consider(ch["state"], ch["mem"], ch["metrics"], f"init:{ch['id']}")

        total_evals = len(chains)
        t_start = time.perf_counter()
        coarse_end = int(steps_per_cycle * 0.34)
        repair_end = int(steps_per_cycle * 0.56)
        cycle_log = []

        for cyc in range(cycles):
            t_cyc = time.perf_counter()
            for step in range(steps_per_cycle):
                if step < coarse_end:
                    phase = "coarse"
                    frac = step / max(1, coarse_end - 1)
                    temp = 0.055 * ((0.014 / 0.055) ** frac)
                    pen_m, pen_g = 0.015, 0.010
                elif step < repair_end:
                    phase = "repair"
                    frac = (step - coarse_end) / max(1, repair_end - coarse_end - 1)
                    temp = 0.014 * ((0.003 / 0.014) ** frac)
                    pen_m = 0.03 + 0.22 * frac
                    pen_g = 0.02 + 0.16 * frac
                else:
                    phase = "fine"
                    frac = (step - repair_end) / max(1, steps_per_cycle - repair_end - 1)
                    temp = 0.003 * ((0.00012 / 0.003) ** frac)
                    pen_m, pen_g = 0.50, 0.40

                props = []
                for ch in chains:
                    cand, cm = propose_state(
                        space,
                        ch["state"],
                        ch["mem"],
                        family,
                        rng,
                        phase,
                        ch["allow_g"],
                        ch["mode"] == "m21_open_guard",
                    )
                    props.append((cand, cm))

                batch_metrics = cpu.eval_states(space, [p[0] for p in props], shared_first_keys=False)
                total_evals += len(props)

                for ch, (cand, cm), met in zip(chains, props, batch_metrics):
                    e_new = objective_value(met, cm, ch["mode"], pen_m, pen_g, limits)
                    e_old = objective_value(ch["metrics"], ch["mem"], ch["mode"], pen_m, pen_g, limits)
                    delta = e_new - e_old
                    if delta <= 0.0 or rng.random() < math.exp(-delta / temp):
                        ch["state"] = cand
                        ch["mem"] = cm
                        ch["metrics"] = met
                        ch["accepted"] += 1
                    ch["steps"] += 1
                    consider(cand, cm, met, f"c{cyc}s{step}:{ch['id']}")

                if (step + 1) % 200 == 0:
                    elapsed = time.perf_counter() - t_start
                    rate = total_evals / max(elapsed, 1e-6)
                    fmt = lambda k: (
                        f"{champions[k]['metrics']['cktV52']:.6f}(D={champions[k]['mem']['d']})"
                        if champions[k]
                        else "NONE"
                    )
                    print(
                        f"  [{family}] c{cyc+1}/{cycles} s{step+1}/{steps_per_cycle} ({phase:6s}) "
                        f"{total_evals:,d} ({rate:.0f}/s) | G10={fmt('best_G10_2124')} | "
                        f"G9={fmt('best_G9_2124')} | G8={fmt('best_G8_2124')} | "
                        f"open={fmt('m21_anyguard_bestCkt')} | ergo={fmt('strict_2124_ergoAll')}",
                        flush=True,
                    )

            # End-of-cycle RTX 3070 GPU Exhaustive Polish on top basins of EACH G track!
            gpu_wait_friendly()
            polish_queue = []
            seen_p = set()
            for g_val in (10, 9, 8, 7):
                top_g = sorted(basins_by_g[g_val].values(), key=lambda x: x["metrics"]["cktV52"])[:2]
                for item in top_g:
                    if item["key"] not in seen_p:
                        seen_p.add(item["key"])
                        polish_queue.append(item)
            top_open = sorted(basins_open.values(), key=lambda x: x["metrics"]["cktV52"])[:2]
            for item in top_open:
                if item["key"] not in seen_p:
                    seen_p.add(item["key"])
                    polish_queue.append(item)

            gpu_imp = 0
            for b_item in polish_queue:
                res = solve_state_gpu_then_exact(
                    gpu, cpu, space, b_item["state"], (family,), limits, topk_ckt=128, topk_strict=48
                )
                info = res[family]
                for key_tag in ("bestCkt", "bestStrictCkt"):
                    hit = info.get(key_tag)
                    if hit is None:
                        continue
                    reord = reorder_columns_first(hit["state"], family)
                    if reord is None:
                        continue
                    mm = space.memory(reord)
                    if mm is None:
                        continue
                    if hit["metrics"]["cktV52"] < b_item["metrics"]["cktV52"] - 1e-7:
                        gpu_imp += 1
                    consider(reord, mm, hit["metrics"], f"gpu_c{cyc}:{key_tag}")

            # Per-track gentle re-seeding (NEVER overwrite G9 with G10 or G8 with G9!)
            if cyc + 1 < cycles:
                for ch in chains:
                    tr = ch["track"]
                    if tr == "G10" and ch["id"] == "g10_pure_s1" and champions["best_G10_2124"]:
                        src = champions["best_G10_2124"]
                        ch["state"], ch["mem"], ch["metrics"] = (
                            copy.deepcopy(src["state"]),
                            copy.deepcopy(src["mem"]),
                            copy.deepcopy(src["metrics"]),
                        )
                    elif tr == "G9" and ch["id"] == "g9_pure_m1" and champions["best_G9_2124"]:
                        src = champions["best_G9_2124"]
                        ch["state"], ch["mem"], ch["metrics"] = (
                            copy.deepcopy(src["state"]),
                            copy.deepcopy(src["mem"]),
                            copy.deepcopy(src["metrics"]),
                        )
                    elif tr == "G8" and ch["id"] == "g8_pure_m1" and champions["best_G8_2124"]:
                        src = champions["best_G8_2124"]
                        ch["state"], ch["mem"], ch["metrics"] = (
                            copy.deepcopy(src["state"]),
                            copy.deepcopy(src["mem"]),
                            copy.deepcopy(src["metrics"]),
                        )
                    elif tr == "OPEN" and champions["m21_anyguard_bestCkt"]:
                        src = champions["m21_anyguard_bestCkt"]
                        ch["state"], ch["mem"], ch["metrics"] = (
                            copy.deepcopy(src["state"]),
                            copy.deepcopy(src["mem"]),
                            copy.deepcopy(src["metrics"]),
                        )
                    elif ch["id"] in ("g9_pure_rnd", "g8_pure_rnd") and cyc % 2 == 1:
                        st_new = make_random_samecol_seed(
                            space, family, rng, base_state, ch["init_g"], True
                        )
                        met_new = cpu.eval_states(space, [st_new], shared_first_keys=False)[0]
                        ch["state"], ch["mem"], ch["metrics"] = st_new, space.memory(st_new), met_new

            cyc_rec = {
                "cycle": cyc + 1,
                "elapsed": time.perf_counter() - t_cyc,
                "totalEvals": total_evals,
                "gpuPolished": len(polish_queue),
                "gpuImprovements": gpu_imp,
                "best2124": champions["strict_2124_bestCkt"]["metrics"]["cktV52"]
                if champions["strict_2124_bestCkt"]
                else None,
                "bestG10": champions["best_G10_2124"]["metrics"]["cktV52"] if champions["best_G10_2124"] else None,
                "bestG9": champions["best_G9_2124"]["metrics"]["cktV52"] if champions["best_G9_2124"] else None,
                "bestG8": champions["best_G8_2124"]["metrics"]["cktV52"] if champions["best_G8_2124"] else None,
                "bestM21Any": champions["m21_anyguard_bestCkt"]["metrics"]["cktV52"]
                if champions["m21_anyguard_bestCkt"]
                else None,
                "bestErgo": champions["strict_2124_ergoAll"]["metrics"]["cktV52"]
                if champions["strict_2124_ergoAll"]
                else None,
            }
            cycle_log.append(cyc_rec)
            print(f"  [CYCLE {cyc+1} DONE] {json.dumps(cyc_rec)}", flush=True)
            ckpt_path = ROOT / f"research/.cache/samecol-2121/stage2-{family}-ckpt.json"
            ckpt_path.write_text(
                json.dumps({"cycle": cyc + 1, "cycleLog": cycle_log, "champions": champions}, indent=2, ensure_ascii=False)
                + "\n",
                encoding="utf8",
            )

        # Independent Numba cross-check of every champion!
        print(f"\n=== Stage 2 Final Verified Champions [{family}] ===", flush=True)
        verified_champions = {}
        for cname, entry in champions.items():
            if entry is None:
                verified_champions[cname] = None
                continue
            numba_m = ev.evaluate(space, entry["state"])
            assert abs(numba_m["cktV52"] - entry["metrics"]["cktV52"]) < 1e-11
            assert space.satisfies_family(entry["state"], family)
            verified_champions[cname] = {
                "key": entry["key"],
                "tag": entry["tag"],
                "mem": entry["mem"],
                "state": entry["state"],
                "metrics": {k: v for k, v in numba_m.items() if k != "tracks"},
                "tracks": numba_m["tracks"],
            }
            print(
                f"  [{cname:22s}] cktV52={numba_m['cktV52']:.6f} (vs 7e: {numba_m['cktV52']-base_m['cktV52']:+.6f}) "
                f"dbl={numba_m['doubledV52']:.6f} G={numba_m['g']} M={numba_m['m']}/{numba_m['guard']} D={numba_m['d']} "
                f"lp={numba_m['pinky']*100:.2f}% rp={numba_m['rightPinky']*100:.2f}% mf={numba_m['maxFinger']*100:.2f}% "
                f"sfb={numba_m['sameFingerOther']*100:.2f}% homeS2={numba_m['homeS2']*100:.2f}%",
                flush=True,
            )
            if cname in ("strict_2124_bestCkt", "strict_2124_ergoAll", "m21_anyguard_bestCkt"):
                print(format_layout_table(space, entry["state"]), flush=True)

        # Save top elite basins from each G track for Stage 3 deep polish
        elite_list = []
        for g_val in (10, 9, 8, 7):
            elite_list.extend(sorted(basins_by_g[g_val].values(), key=lambda x: x["metrics"]["cktV52"])[:6])
        elite_list.extend(sorted(basins_open.values(), key=lambda x: x["metrics"]["cktV52"])[:4])
        # Deduplicate
        dedup = {}
        for x in elite_list:
            dedup[x["key"]] = x
        elite_sorted = sorted(dedup.values(), key=lambda x: x["metrics"]["cktV52"])

        out_path = ROOT / f"research/notes/2026-11-30-samecol-2121-stage2-{family}.json"
        out_path.write_text(
            json.dumps(
                {
                    "version": "samecol-2121-stage2-anneal-v2",
                    "family": family,
                    "columns": COLUMN_FAMILIES[family],
                    "seed": seed,
                    "cycles": cycles,
                    "stepsPerCycle": steps_per_cycle,
                    "totalEvals": total_evals,
                    "elapsedSeconds": time.perf_counter() - t_start,
                    "baseline": {
                        "id": "CR-REF-7e650f7a4c",
                        "cktV52": base_m["cktV52"],
                        "doubledV52": base_m["doubledV52"],
                        "m": base_m["m"],
                        "guard": base_m["guard"],
                        "d": base_m["d"],
                    },
                    "cycleLog": cycle_log,
                    "champions": verified_champions,
                    "eliteBasins": [
                        {"key": x["key"], "tag": x["tag"], "mem": x["mem"], "metrics": x["metrics"], "state": x["state"]}
                        for x in elite_sorted
                    ],
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf8",
        )
        print("Wrote", out_path, flush=True)
    finally:
        gpu.close()
        cpu.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--family", choices=list(COLUMN_FAMILIES.keys()), required=True)
    parser.add_argument("--cycles", type=int, default=8)
    parser.add_argument("--steps", type=int, default=600)
    parser.add_argument("--seed", type=int, default=20261130)
    parser.add_argument("--threads", type=int, default=6)
    args = parser.parse_args()
    run_family_anneal(args.family, args.cycles, args.steps, args.seed, args.threads)


if __name__ == "__main__":
    main()
