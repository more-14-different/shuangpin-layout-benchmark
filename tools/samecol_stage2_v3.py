"""Stage 2 v3: Smart multi-G initialization + Proper-Temp Coarse-to-Fine Alternating SA
+ Exact Exhaustive Neighborhood Descent + RTX 3070 GPU Exhaustive Same-Column Relabeling.

Calibrated to CKT v5.2 energy scale (T_coarse=0.012..0.025, T_fine=0.0012..0.00004)
so elite basins cross multi-move onset/rhyme barriers without melting to random noise.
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
from samecol_stage2_anneal import (
    HIGH_FREQ_LEFT_ORD,
    RIGHT_HAND_KEYS,
    make_random_samecol_seed,
    mutate_once,
    objective_value,
    propose_state,
    reorder_columns_first,
    valid_samecol_state,
)


def merge_two_groups(state: dict, g_keep: int, g_drop: int) -> dict:
    st = copy.deepcopy(state)
    p = st["partition"]
    gk = st["groupKeys"]
    new_keep = g_keep - 1 if g_keep > g_drop else g_keep
    for i in range(18):
        if p[i] == g_drop:
            p[i] = new_keep
        elif p[i] > g_drop:
            p[i] -= 1
    for r in range(3):
        del gk[r][g_drop]
    return st


def smart_merge_seeds(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    base_g10: dict,
    family: str,
    target_g: int,
    limits: dict,
) -> list[dict]:
    """Exhaustively test all pairwise group merges from base_g10 down to target_g,
    GPU-relabeling the best candidates to preserve same-column structure and low collisions."""
    cur_pool = [base_g10]
    while len(cur_pool[0]["groupKeys"][0]) > target_g:
        cands = []
        seen = set()
        for src in cur_pool:
            g_now = len(src["groupKeys"][0])
            for g1, g2 in itertools.combinations(range(g_now), 2):
                for keep, drop in ((g1, g2), (g2, g1)):
                    st = space.canonicalize_groups(merge_two_groups(src, keep, drop))
                    m = space.memory(st)
                    if m is None or m["g"] != g_now - 1 or m["m"] > 21 or m["guard"] > 24:
                        continue
                    k = space.state_key(st)
                    if k not in seen:
                        seen.add(k)
                        cands.append(st)
        if not cands:
            break
        mets = cpu.eval_states(space, cands, shared_first_keys=True)
        ranked = sorted(zip(mets, cands), key=lambda x: x[0]["cktV52"])
        # GPU-relabel top 8 distinct merges into `family`
        next_pool = []
        for _m, st in ranked[:8]:
            res = solve_state_gpu_then_exact(
                gpu, cpu, space, st, (family,), limits, topk_ckt=96, topk_strict=32
            )
            hit = res[family].get("bestCkt")
            if hit:
                reord = reorder_columns_first(hit["state"], family)
                if reord is not None and valid_samecol_state(space, reord, family) is not None:
                    next_pool.append((hit["metrics"]["cktV52"], reord))
        next_pool.sort(key=lambda x: x[0])
        cur_pool = [x[1] for x in next_pool[:4]]
        if not cur_pool:
            break
    return cur_pool


def exact_neighborhood_descent(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start_state: dict,
    family: str,
    limits: dict,
    max_guard: int = 24,
    ergo_mode: bool = False,
    max_rounds: int = 8,
    allow_gpu_polish: bool = True,
) -> tuple[dict, dict, dict, int]:
    """Exhaustive 1-step coordinate descent across roots, groups, non-col keys,
    retroflex/AEO, and ordinary initials (single + compensated swaps), interleaved
    with RTX 3070 GPU exhaustive same-column relabeling."""
    cols = COLUMN_FAMILIES[family]
    k_cols = len(cols)
    cur = copy.deepcopy(start_state)
    cur_mem = space.memory(cur)
    cur_met = cpu.eval_states(space, [cur], shared_first_keys=False)[0]
    total_evals = 1

    def score_of(met: dict) -> float:
        if not ergo_mode:
            return met["cktV52"]
        pen = 0.0
        if met["pinky"] > limits["pinky"]:
            pen += 2.5 * (met["pinky"] - limits["pinky"])
        if met["rightPinky"] > limits["rightPinky"]:
            pen += 2.5 * (met["rightPinky"] - limits["rightPinky"])
        if met["maxFinger"] > limits["maxFinger"]:
            pen += 1.5 * (met["maxFinger"] - limits["maxFinger"])
        if met["sameFingerOther"] > limits["sameFingerOther"]:
            pen += 2.0 * (met["sameFingerOther"] - limits["sameFingerOther"])
        return met["cktV52"] + pen

    cur_obj = score_of(cur_met)

    for _rd in range(max_rounds):
        improved = False
        g_count = len(cur["groupKeys"][0])
        p = cur["partition"]
        gk = cur["groupKeys"]
        fk = cur["firstKeys"]

        # Phase A: Exhaustive RHYME-ONLY neighborhood (shared_first_keys=True -> 180 eval/s!)
        rhyme_cands = []
        seen = {space.state_key(cur)}

        def add_cand(st: dict, bucket: list):
            m = valid_samecol_state(space, st, family)
            if m is None or m["m"] > 21 or m["guard"] > max_guard:
                return
            k = space.state_key(st)
            if k not in seen:
                seen.add(k)
                bucket.append((st, m))

        # 1. All single-root moves
        counts = [p.count(g) for g in range(g_count)]
        for r_i in range(18):
            if counts[p[r_i]] <= 1:
                continue
            for tgt in range(g_count):
                if tgt == p[r_i]:
                    continue
                st = copy.deepcopy(cur)
                st["partition"][r_i] = tgt
                add_cand(st, rhyme_cands)

        # 2. All pairwise root swaps
        for a, b in itertools.combinations(range(18), 2):
            if p[a] == p[b]:
                continue
            st = copy.deepcopy(cur)
            st["partition"][a], st["partition"][b] = st["partition"][b], st["partition"][a]
            add_cand(st, rhyme_cands)

        # 3. All whole-group root swaps
        for g1, g2 in itertools.combinations(range(g_count), 2):
            st = copy.deepcopy(cur)
            st["partition"] = [g2 if x == g1 else (g1 if x == g2 else x) for x in p]
            add_cand(st, rhyme_cands)

        # 4. All single non-column key edits & non-column key swaps
        for g in range(k_cols, g_count):
            for r in range(3):
                for k_ch in TONE_REGIONS[r]:
                    if k_ch == gk[r][g]:
                        continue
                    st = copy.deepcopy(cur)
                    st["groupKeys"][r][g] = k_ch
                    add_cand(st, rhyme_cands)
        for g1, g2 in itertools.combinations(range(k_cols, g_count), 2):
            for r in range(3):
                if gk[r][g1] == gk[r][g2]:
                    continue
                st = copy.deepcopy(cur)
                st["groupKeys"][r][g1], st["groupKeys"][r][g2] = gk[r][g2], gk[r][g1]
                add_cand(st, rhyme_cands)

        if rhyme_cands:
            mets = cpu.eval_states(space, [c[0] for c in rhyme_cands], shared_first_keys=True)
            total_evals += len(rhyme_cands)
            best_i = min(range(len(mets)), key=lambda i: score_of(mets[i]))
            if score_of(mets[best_i]) < cur_obj - 1e-9:
                cur, cur_mem, cur_met = rhyme_cands[best_i][0], rhyme_cands[best_i][1], mets[best_i]
                cur_obj = score_of(cur_met)
                improved = True

        # Phase B: Exhaustive ONSET neighborhood (retroflex, AEO, W/Y, ordinary single + compensated swaps!)
        onset_cands = []
        fk = cur["firstKeys"]
        # 1. zh/ch/sh single moves
        for name in ("zh", "ch", "sh"):
            idx = space.atom_idx[name]
            for k_ch in SOUND_KEYS:
                if k_ch == fk[idx]:
                    continue
                st = copy.deepcopy(cur)
                st["firstKeys"][idx] = k_ch
                add_cand(st, onset_cands)
        # 2. AEO single moves
        for k_ch in SOUND_KEYS:
            if k_ch == fk[space.atom_idx["zero-A"]]:
                continue
            st = copy.deepcopy(cur)
            for n in ("A", "E", "O"):
                st["firstKeys"][space.atom_idx["zero-" + n]] = k_ch
            add_cand(st, onset_cands)
        # 3. W/Y moves
        for name in ("W", "Y"):
            idx = space.atom_idx["zero-" + name]
            for k_ch in SOUND_KEYS:
                if k_ch == fk[idx]:
                    continue
                st = copy.deepcopy(cur)
                st["firstKeys"][idx] = k_ch
                add_cand(st, onset_cands)
        # 4. Single ordinary initial moves (or restore)
        for idx in space.ordinary_indices:
            for k_ch in SOUND_KEYS:
                if k_ch == fk[idx]:
                    continue
                st = copy.deepcopy(cur)
                st["firstKeys"][idx] = k_ch
                add_cand(st, onset_cands)
        # 5. Compensated ordinary swaps (restore 1 moved + move 1 unmoved -> keeps D constant!)
        moved = [i for i in space.ordinary_indices if fk[i] != space.atoms[i]["baselineKey"]]
        unmoved = [i for i in space.ordinary_indices if fk[i] == space.atoms[i]["baselineKey"]]
        for i_rest in moved:
            for i_new in unmoved:
                base_k_new = space.atoms[i_new]["baselineKey"]
                for k_ch in SOUND_KEYS:
                    if k_ch == base_k_new:
                        continue
                    st = copy.deepcopy(cur)
                    st["firstKeys"][i_rest] = space.atoms[i_rest]["baselineKey"]
                    st["firstKeys"][i_new] = k_ch
                    add_cand(st, onset_cands)
        # 6. Pair swaps of ordinary initials (when D budget allows +1/+2 or both already moved)
        for a, b in itertools.combinations(space.ordinary_indices, 2):
            if fk[a] == fk[b]:
                continue
            st = copy.deepcopy(cur)
            st["firstKeys"][a], st["firstKeys"][b] = fk[b], fk[a]
            add_cand(st, onset_cands)

        if onset_cands:
            mets = cpu.eval_states(space, [c[0] for c in onset_cands], shared_first_keys=False)
            total_evals += len(onset_cands)
            best_i = min(range(len(mets)), key=lambda i: score_of(mets[i]))
            if score_of(mets[best_i]) < cur_obj - 1e-9:
                cur, cur_mem, cur_met = onset_cands[best_i][0], onset_cands[best_i][1], mets[best_i]
                cur_obj = score_of(cur_met)
                improved = True

        # Phase C: RTX 3070 GPU Exhaustive Same-Column Relabeling!
        if allow_gpu_polish:
            res = solve_state_gpu_then_exact(
                gpu, cpu, space, cur, (family,), limits, topk_ckt=128, topk_strict=48
            )
            hit = res[family].get("bestStrictCkt" if ergo_mode else "bestCkt") or res[family].get("bestCkt")
            if hit and score_of(hit["metrics"]) < cur_obj - 1e-9:
                reord = reorder_columns_first(hit["state"], family)
                if reord is not None:
                    mm = valid_samecol_state(space, reord, family)
                    if mm is not None and mm["m"] <= 21 and mm["guard"] <= max_guard:
                        cur, cur_mem, cur_met = reord, mm, hit["metrics"]
                        cur_obj = score_of(cur_met)
                        improved = True

        if not improved:
            break

    return cur, cur_mem, cur_met, total_evals


def run_stage2_v3(family: str, cycles: int, steps_per_cycle: int, seed: int, threads: int):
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
            f"=== Stage 2 v3 Hybrid [SA + Exact Descent + GPU QAP] [{family}] | "
            f"baseline 7e cktV52={base_m['cktV52']:.6f} (M=21/24, D=2) ===",
            flush=True,
        )

        # Load Stage 1 best G=10 same-column layout
        s1_path = ROOT / "research/notes/2026-11-30-samecol-2121-stage1-gpu-exhaustive.json"
        s1 = json.loads(s1_path.read_text(encoding="utf8"))
        s1_best = reorder_columns_first(s1["bestM21ByFamily"][family]["state"], family)
        assert s1_best is not None

        t_start = time.perf_counter()
        total_evals = 0

        # STEP 0: Smart multi-G merge seeds + immediate Exact Neighborhood Descent!
        print("Step 0: Smart pairwise merges (G=10 -> G=9 -> G=8) + immediate Exact Descent + GPU...", flush=True)
        g9_seeds = smart_merge_seeds(space, gpu, cpu, base_state, family, 9, limits)
        g8_seeds = smart_merge_seeds(space, gpu, cpu, g9_seeds[0] if g9_seeds else base_state, family, 8, limits)
        print(f"  Built smart seeds: G=10 (1), G=9 ({len(g9_seeds)}), G=8 ({len(g8_seeds)})", flush=True)

        # Immediate Exact Descent on top seeds of G=10, G=9, G=8, and G=10 open-guard!
        seed_targets = [
            ("G10_s1", s1_best, 24, False),
            ("G10_open", s1_best, 27, False),
        ]
        for idx, st in enumerate(g9_seeds[:2]):
            seed_targets.append((f"G9_m{idx}", st, 24, False))
        for idx, st in enumerate(g8_seeds[:2]):
            seed_targets.append((f"G8_m{idx}", st, 24, False))
        if g8_seeds:
            seed_targets.append(("G8_ergo", g8_seeds[0], 24, True))

        polished_seeds = {}
        for name, st, mg, em in seed_targets:
            p_st, p_mem, p_met, n_ev = exact_neighborhood_descent(
                space, gpu, cpu, st, family, limits, max_guard=mg, ergo_mode=em, max_rounds=10
            )
            total_evals += n_ev
            polished_seeds[name] = (p_st, p_mem, p_met)
            print(
                f"  [Step0 {name:8s}] cktV52={p_met['cktV52']:.6f} (vs 7e: {p_met['cktV52']-base_m['cktV52']:+.6f}) "
                f"dbl={p_met['doubledV52']:.6f} G={p_mem['g']} M={p_mem['m']}/{p_mem['guard']} D={p_mem['d']} "
                f"lp={p_met['pinky']*100:.2f}% rp={p_met['rightPinky']*100:.2f}% mf={p_met['maxFinger']*100:.2f}% "
                f"sfb={p_met['sameFingerOther']*100:.2f}% ({n_ev} evals)",
                flush=True,
            )

        # Initialize 12 calibrated chains: 8 deepening + 4 explorer
        # (id, track, role, mode, allow_g, init_state)
        g10_0 = polished_seeds["G10_s1"][0]
        g10_open_0 = polished_seeds["G10_open"][0]
        g9_0 = polished_seeds.get("G9_m0", polished_seeds["G10_s1"])[0]
        g9_1 = polished_seeds.get("G9_m1", (g9_0,))[0]
        g8_0 = polished_seeds.get("G8_m0", (g9_0,))[0]
        g8_ergo_0 = polished_seeds.get("G8_ergo", (g8_0,))[0]

        chain_specs = [
            ("g10_deep_1", "G10", "deep", "pure", False, copy.deepcopy(g10_0)),
            ("g10_exp_1", "G10", "explore", "pure", False, copy.deepcopy(g10_0)),
            ("g10_ergo", "G10", "deep", "ergo_guided", False, copy.deepcopy(g10_0)),
            ("g9_deep_1", "G9", "deep", "pure", False, copy.deepcopy(g9_0)),
            ("g9_deep_2", "G9", "deep", "pure", False, copy.deepcopy(g9_1)),
            ("g9_exp_1", "G9", "explore", "pure", False, copy.deepcopy(g9_0)),
            ("g9_ergo", "G9", "deep", "ergo_guided", False, copy.deepcopy(g9_0)),
            ("g8_deep_1", "G8", "deep", "pure", False, copy.deepcopy(g8_0)),
            ("g8_ergo", "G8", "deep", "ergo_guided", False, copy.deepcopy(g8_ergo_0)),
            ("g8_exp_1", "G8", "explore", "pure", False, copy.deepcopy(g8_0)),
            ("dynG_exp", "DYN", "explore", "pure", True, copy.deepcopy(g9_0)),
            ("openG_deep", "OPEN", "deep", "m21_open_guard", True, copy.deepcopy(g10_open_0)),
        ]

        init_mets = cpu.eval_states(space, [c[5] for c in chain_specs], shared_first_keys=False)
        chains = []
        for (cid, track, role, mode, allow_g, st), met in zip(chain_specs, init_mets):
            chains.append(
                {
                    "id": cid,
                    "track": track,
                    "role": role,
                    "mode": mode,
                    "allow_g": allow_g,
                    "state": st,
                    "mem": space.memory(st),
                    "metrics": met,
                    "accepted": 0,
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

        for name, (st, mem, met) in polished_seeds.items():
            consider(st, mem, met, f"step0:{name}")

        coarse_end = int(steps_per_cycle * 0.30)
        repair_end = int(steps_per_cycle * 0.50)
        cycle_log = []

        for cyc in range(cycles):
            t_cyc = time.perf_counter()
            for step in range(steps_per_cycle):
                if step < coarse_end:
                    phase = "coarse"
                    frac = step / max(1, coarse_end - 1)
                    t_deep = 0.012 * ((0.004 / 0.012) ** frac)
                    t_exp = 0.024 * ((0.007 / 0.024) ** frac)
                    pen_m, pen_g = 0.018, 0.012
                elif step < repair_end:
                    phase = "repair"
                    frac = (step - coarse_end) / max(1, repair_end - coarse_end - 1)
                    t_deep = 0.004 * ((0.0012 / 0.004) ** frac)
                    t_exp = 0.007 * ((0.0020 / 0.007) ** frac)
                    pen_m = 0.04 + 0.22 * frac
                    pen_g = 0.03 + 0.16 * frac
                else:
                    phase = "fine"
                    frac = (step - repair_end) / max(1, steps_per_cycle - repair_end - 1)
                    t_deep = 0.0012 * ((0.00004 / 0.0012) ** frac)
                    t_exp = 0.0020 * ((0.00008 / 0.0020) ** frac)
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
                    temp = t_deep if ch["role"] == "deep" else t_exp
                    e_new = objective_value(met, cm, ch["mode"], pen_m, pen_g, limits)
                    e_old = objective_value(ch["metrics"], ch["mem"], ch["mode"], pen_m, pen_g, limits)
                    delta = e_new - e_old
                    if delta <= 0.0 or rng.random() < math.exp(-delta / temp):
                        ch["state"] = cand
                        ch["mem"] = cm
                        ch["metrics"] = met
                        ch["accepted"] += 1
                    consider(cand, cm, met, f"c{cyc}s{step}:{ch['id']}")

                if (step + 1) % 250 == 0:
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

            # End-of-cycle: RTX 3070 GPU Polish + Exact Neighborhood Descent on top basin of EACH track!
            gpu_wait_friendly()
            for g_key, mg, em in [
                ("best_G10_2124", 24, False),
                ("best_G9_2124", 24, False),
                ("best_G8_2124", 24, False),
                ("m21_anyguard_bestCkt", 27, False),
                ("strict_2124_ergoAll", 24, True),
            ]:
                champ = champions.get(g_key)
                if champ is None:
                    continue
                p_st, p_mem, p_met, n_ev = exact_neighborhood_descent(
                    space, gpu, cpu, champ["state"], family, limits, max_guard=mg, ergo_mode=em, max_rounds=4
                )
                total_evals += n_ev
                consider(p_st, p_mem, p_met, f"descent_c{cyc}:{g_key}")

            # Feed improved per-track champions back ONLY to their own deep chains (keep explore chains free!)
            if cyc + 1 < cycles:
                for ch in chains:
                    if ch["role"] != "deep":
                        continue
                    src = None
                    if ch["id"] == "g10_deep_1":
                        src = champions["best_G10_2124"]
                    elif ch["id"] == "g9_deep_1":
                        src = champions["best_G9_2124"]
                    elif ch["id"] == "g8_deep_1":
                        src = champions["best_G8_2124"]
                    elif ch["id"] == "openG_deep":
                        src = champions["m21_anyguard_bestCkt"]
                    elif ch["mode"] == "ergo_guided" and champions["strict_2124_ergoAll"]:
                        if ch["allow_g"] or champions["strict_2124_ergoAll"]["mem"]["g"] == ch["mem"]["g"]:
                            src = champions["strict_2124_ergoAll"]
                    if src is not None:
                        ch["state"] = copy.deepcopy(src["state"])
                        ch["mem"] = copy.deepcopy(src["mem"])
                        ch["metrics"] = copy.deepcopy(src["metrics"])

            cyc_rec = {
                "cycle": cyc + 1,
                "elapsed": time.perf_counter() - t_cyc,
                "totalEvals": total_evals,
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
            ckpt_path = ROOT / f"research/.cache/samecol-2121/stage2-v3-{family}-ckpt.json"
            ckpt_path.write_text(
                json.dumps({"cycle": cyc + 1, "cycleLog": cycle_log, "champions": champions}, indent=2, ensure_ascii=False)
                + "\n",
                encoding="utf8",
            )

        # Independent Numba cross-check of every champion
        print(f"\n=== Stage 2 v3 Final Verified Champions [{family}] ===", flush=True)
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

        elite_list = []
        for g_val in (10, 9, 8, 7):
            elite_list.extend(sorted(basins_by_g[g_val].values(), key=lambda x: x["metrics"]["cktV52"])[:5])
        elite_list.extend(sorted(basins_open.values(), key=lambda x: x["metrics"]["cktV52"])[:4])
        dedup = {x["key"]: x for x in elite_list}
        elite_sorted = sorted(dedup.values(), key=lambda x: x["metrics"]["cktV52"])

        out_path = ROOT / f"research/notes/2026-11-30-samecol-2121-stage2-{family}.json"
        out_path.write_text(
            json.dumps(
                {
                    "version": "samecol-2121-stage2-v3",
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
    parser.add_argument("--cycles", type=int, default=5)
    parser.add_argument("--steps", type=int, default=500)
    parser.add_argument("--seed", type=int, default=20261130)
    parser.add_argument("--threads", type=int, default=6)
    args = parser.parse_args()
    run_stage2_v3(args.family, args.cycles, args.steps, args.seed, args.threads)


if __name__ == "__main__":
    main()
