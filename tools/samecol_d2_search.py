"""Strict D<=2, M<=21/24 same-column-same-rhyme 21x21 toned CKT v5.2 exploration engine.

Hard user contract (exact apples-to-apples with production 冰雪莲道 CR-REF-7e650f7a4c):
  - D <= 2 (ordinary single-letter initials displaced from QWERTY baseline <= 2)
  - M_lower <= 21 and M_guard <= 24 (exact M-T1 ledger, no invented column discount)
  - Same tone rows (Upper=4, Home=2/3, Lower=1/5) and aux semantics/policy (AVUIO/IVUAO, 21/231/14)
  - >= 4 same-column same-rhyme groups (wsx4, wsz4, center4, or 5-col vsplit5)

Search pipeline per family:
  Phase 1 (Exhaustive D<=2 Onset + G=11/D=0 Screen + GPU QAP):
    - Tests ALL C(18,2)=153 ordinary initial pair swaps (D=2), top single moves (D=1),
      retroflex (zh/ch/sh) right-hand placements (D=0), AEO placements (D=0), AND
      G=11 D=0 split seeds (splitting multi-root groups of 7e with rules<=4 -> M=21/24, D=0!),
      each paired with RTX 3070 GPU exhaustive same-column relabeling!
  Phase 2 (12-Chain Coarse-to-Fine Alternating SA + Exact D<=2 Descent + GPU QAP):
    - Dedicated G=10 (D<=2, wy=0), G=11 (D=0, wy=0), G=9 (D<=2), wy-allowed, and ergo-guided chains
    - Coarse bursts allow soft M<=23, D<=3 to cross energy barriers, then repair & cool strictly
      into D<=2, M<=21/24, followed by exhaustive D<=2 coordinate descent + GPU exhaustive relabeling!
  Phase 3 (Deep Exact 2-Move / Paired-Retroflex / Ergonomic-Strict Polish + ILS):
    - Exhaustive paired (zh/ch/sh/AEO) search, exhaustive D<=2 ordinary pair-swap replacement,
      coupled root+key moves, and dedicated ergonomic-strict breakout!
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
    mutate_once,
    reorder_columns_first,
    valid_samecol_state,
)


def is_admissible_d2(mem: dict | None, allow_wy: bool = False) -> bool:
    if mem is None:
        return False
    if mem["d"] > 2 or mem["m"] > 21 or mem["guard"] > 24 or mem["carriers"] != 1:
        return False
    if not allow_wy and mem["wy"] > 0:
        return False
    return True


def is_ergo_strict(met: dict, limits: dict) -> bool:
    return (
        met["pinky"] <= limits["pinky"] + 1e-12
        and met["rightPinky"] <= limits["rightPinky"] + 1e-12
        and met["maxFinger"] <= limits["maxFinger"] + 1e-12
        and met["sameFingerOther"] <= limits["sameFingerOther"] + 1e-12
    )


def make_g11_d0_seeds(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    base_state: dict,
    family: str,
    limits: dict,
) -> list[dict]:
    """Construct legal G=11, D=0, rules<=4, M=21/24 seeds by resetting ordinary initials to baseline
    (D=0!) and splitting one multi-root group (leaving <=4 multi-root groups)."""
    st0 = copy.deepcopy(base_state)
    # Reset all ordinary initials and W/Y to baseline -> D=0, wy=0
    for i in space.ordinary_indices:
        st0["firstKeys"][i] = space.atoms[i]["baselineKey"]
    st0["firstKeys"][space.atom_idx["zero-W"]] = "W"
    st0["firstKeys"][space.atom_idx["zero-Y"]] = "Y"
    # Try smart zh/ch/sh right-hand bias (zh->K, sh->E, ch->S or 7e default)
    onset_variants = [
        {"zh": "E", "ch": "S", "sh": "K", "aeo": "R"},
        {"zh": "K", "ch": "S", "sh": "E", "aeo": "R"},
        {"zh": "H", "ch": "S", "sh": "K", "aeo": "N"},
        {"zh": "J", "ch": "L", "sh": "K", "aeo": "R"},
    ]

    # In 7e, partition has 5 multi-root groups:
    # g1={en,ou}, g3={ao,eng,er,v}, g4={e,ei}, g5={n,ong,u}, g8={ai,ang}
    # If we split a size-2 group into two singletons, rules drops from 5 -> 4 AND G goes 10 -> 11!
    # That gives: merges=12, common=3+1+0+0+1+12=17, rules=4 -> M_lower=21, M_guard=17+7=24, D=0!
    p0 = st0["partition"]
    size2_groups = [g for g in range(10) if p0.count(g) == 2]
    cands = []
    seen = set()
    for ov in onset_variants:
        for g_split in size2_groups:
            members = [i for i in range(18) if p0[i] == g_split]
            st = copy.deepcopy(st0)
            st["firstKeys"][space.atom_idx["zh"]] = ov["zh"]
            st["firstKeys"][space.atom_idx["ch"]] = ov["ch"]
            st["firstKeys"][space.atom_idx["sh"]] = ov["sh"]
            for n in ("A", "E", "O"):
                st["firstKeys"][space.atom_idx["zero-" + n]] = ov["aeo"]
            # Move 2nd member to new group 10
            st["partition"][members[1]] = 10
            # Pick a non-duplicate 3-key triple for group 10
            used_t = {(st["groupKeys"][0][g], st["groupKeys"][1][g], st["groupKeys"][2][g]) for g in range(10)}
            # Try several triple choices using least-used keys per row
            for r0 in ("Q", "W", "T", "Y"):
                for r1 in ("D", "F", "H", "J", "K", "L"):
                    for r2 in ("X", "C", "N", "B"):
                        if (r0, r1, r2) in used_t:
                            continue
                        st2 = copy.deepcopy(st)
                        st2["groupKeys"][0].append(r0)
                        st2["groupKeys"][1].append(r1)
                        st2["groupKeys"][2].append(r2)
                        m = space.memory(st2)
                        if m and is_admissible_d2(m, allow_wy=False):
                            k = space.state_key(st2)
                            if k not in seen:
                                seen.add(k)
                                cands.append(st2)
                        break
                    break
                break
    if not cands:
        return []
    mets = cpu.eval_states(space, cands, shared_first_keys=False)
    ranked = sorted(zip(mets, cands), key=lambda x: x[0]["cktV52"])
    out = []
    for _m, st in ranked[:6]:
        res = solve_state_gpu_then_exact(gpu, cpu, space, st, (family,), limits, topk_ckt=96, topk_strict=32)
        hit = res[family].get("bestCkt")
        if hit:
            reord = reorder_columns_first(hit["state"], family)
            if reord is not None and is_admissible_d2(valid_samecol_state(space, reord, family), allow_wy=False):
                out.append((hit["metrics"]["cktV52"], reord))
    out.sort(key=lambda x: x[0])
    return [x[1] for x in out[:3]]


def screen_d2_onset_basins(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    template_states: list[dict],
    family: str,
    limits: dict,
) -> list[tuple[float, str, dict]]:
    """Exhaustive D<=2 onset screen:
    Tests ALL 153 ordinary pair swaps (D=2) + key single moves + zh/ch/sh/AEO placements
    on the best template rhyme partitions, then GPU-relabels the top onset basins into `family`!"""
    base_fk = list(space.baseline_first)
    # Build diverse high-potential D<=2 firstKeys candidates
    onset_cands: list[tuple[str, list[str]]] = []
    seen_fk = set()

    def add_fk(label: str, fk: list[str]):
        t = tuple(fk)
        if t not in seen_fk:
            seen_fk.add(t)
            onset_cands.append((label, fk))

    # 1. Retroflex + AEO sweep with baseline ordinary (D=0) and 7e ordinary (k->P, s->C)
    ord_presets = [
        ("7e_ord", [("k", "P"), ("s", "C")]),
        ("d0_ord", []),
        ("bh_swap", [("b", "H"), ("h", "B")]),
        ("dj_swap", [("d", "J"), ("j", "D")]),
        ("dh_swap", [("d", "H"), ("h", "D")]),
        ("dk_swap", [("d", "K"), ("k", "D")]),
        ("gh_swap", [("g", "H"), ("h", "G")]),
        ("hx_swap", [("h", "X"), ("x", "H")]),
        ("sh_c", [("s", "H"), ("k", "P")]),
        ("dc_kp", [("d", "K"), ("s", "C")]),
    ]
    retro_presets = [
        ("r_ESK_R", "E", "S", "K", "R"),
        ("r_KSE_R", "K", "S", "E", "R"),
        ("r_HKE_R", "H", "K", "E", "R"),
        ("r_JSE_R", "J", "S", "E", "R"),
        ("r_KJE_N", "K", "J", "E", "N"),
        ("r_HLK_R", "H", "L", "K", "R"),
        ("r_KHE_N", "K", "H", "E", "N"),
        ("r_SJE_R", "S", "J", "E", "R"),
        ("r_EKH_R", "E", "K", "H", "R"),
        ("r_LKE_H", "L", "K", "E", "H"),
        ("r_NKE_H", "N", "K", "E", "H"),
        ("r_MKE_H", "M", "K", "E", "H"),
        ("r_YKE_R", "Y", "K", "E", "R"),
        ("r_PKE_R", "P", "K", "E", "R"),
    ]
    for oname, moves in ord_presets:
        for rname, zhk, chk, shk, aeo in retro_presets:
            fk = list(base_fk)
            for nm, k_ch in moves:
                fk[space.atom_idx[nm]] = k_ch
            fk[space.atom_idx["zh"]] = zhk
            fk[space.atom_idx["ch"]] = chk
            fk[space.atom_idx["sh"]] = shk
            for n in ("A", "E", "O"):
                fk[space.atom_idx["zero-" + n]] = aeo
            add_fk(f"{oname}:{rname}", fk)

    # 2. ALL C(18, 2) = 153 ordinary pair swaps (D=2) under top 2 retroflex presets
    for rname, zhk, chk, shk, aeo in [("ESK_R", "E", "S", "K", "R"), ("KSE_R", "K", "S", "E", "R")]:
        for a, b in itertools.combinations(space.ordinary_indices, 2):
            fk = list(base_fk)
            fk[a], fk[b] = fk[b], fk[a]
            fk[space.atom_idx["zh"]] = zhk
            fk[space.atom_idx["ch"]] = chk
            fk[space.atom_idx["sh"]] = shk
            for n in ("A", "E", "O"):
                fk[space.atom_idx["zero-" + n]] = aeo
            add_fk(f"swap_{space.atoms[a]['name']}_{space.atoms[b]['name']}:{rname}", fk)

    # Evaluate all onset candidates on template_states[0] quickly on CPU (~3s for 450 states!)
    eval_states = []
    eval_labels = []
    for tmpl_i, tmpl in enumerate(template_states[:2]):
        for lbl, fk in onset_cands:
            st = copy.deepcopy(tmpl)
            st["firstKeys"] = fk
            m = valid_samecol_state(space, st, family)
            if m and is_admissible_d2(m, allow_wy=False):
                eval_states.append(st)
                eval_labels.append(f"t{tmpl_i}:{lbl}")

    mets = cpu.eval_states(space, eval_states, shared_first_keys=False)
    ranked = sorted(zip(mets, eval_labels, eval_states), key=lambda x: x[0]["cktV52"])

    # GPU-relabel top 24 distinct onset configurations!
    results = []
    seen_fk_top = set()
    for met, lbl, st in ranked:
        fk_t = tuple(st["firstKeys"])
        if fk_t in seen_fk_top:
            continue
        seen_fk_top.add(fk_t)
        res = solve_state_gpu_then_exact(gpu, cpu, space, st, (family,), limits, topk_ckt=128, topk_strict=48)
        hit = res[family].get("bestCkt")
        if hit:
            reord = reorder_columns_first(hit["state"], family)
            if reord is not None and is_admissible_d2(valid_samecol_state(space, reord, family), allow_wy=False):
                results.append((hit["metrics"]["cktV52"], lbl, reord))
        if len(seen_fk_top) >= 24:
            break
    results.sort(key=lambda x: x[0])
    return results


def exact_descent_d2(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start_state: dict,
    family: str,
    limits: dict,
    allow_wy: bool = False,
    ergo_weight: float = 0.0,
    max_rounds: int = 10,
    include_retro_pairs: bool = False,
    include_ord_pair_replace: bool = True,
) -> tuple[dict, dict, dict, int]:
    """Exhaustive D<=2, M<=21/24 coordinate descent + GPU QAP same-column relabeling."""
    cols = COLUMN_FAMILIES[family]
    k_cols = len(cols)
    cur = copy.deepcopy(start_state)
    cur_mem = space.memory(cur)
    cur_met = cpu.eval_states(space, [cur], shared_first_keys=False)[0]
    total_evals = 1

    def obj(met: dict) -> float:
        if ergo_weight <= 0.0:
            return met["cktV52"]
        pen = 0.0
        if met["pinky"] > limits["pinky"]:
            pen += 4.0 * (met["pinky"] - limits["pinky"])
        if met["rightPinky"] > limits["rightPinky"]:
            pen += 4.0 * (met["rightPinky"] - limits["rightPinky"])
        if met["maxFinger"] > limits["maxFinger"]:
            pen += 2.0 * (met["maxFinger"] - limits["maxFinger"])
        if met["sameFingerOther"] > limits["sameFingerOther"]:
            pen += 3.0 * (met["sameFingerOther"] - limits["sameFingerOther"])
        return met["cktV52"] + ergo_weight * pen

    cur_obj = obj(cur_met)

    for _rd in range(max_rounds):
        improved = False
        g_count = len(cur["groupKeys"][0])
        p = cur["partition"]
        gk = cur["groupKeys"]
        seen = {space.state_key(cur)}

        def add_cand(st: dict, bucket: list):
            m = valid_samecol_state(space, st, family)
            if not is_admissible_d2(m, allow_wy=allow_wy):
                return
            k = space.state_key(st)
            if k not in seen:
                seen.add(k)
                bucket.append((st, m))

        # A. Exhaustive RHYME neighborhood (shared_first_keys=True)
        rhyme_cands = []
        counts = [p.count(g) for g in range(g_count)]
        for r_i in range(18):
            if counts[p[r_i]] <= 1:
                continue
            for tgt in range(g_count):
                if tgt != p[r_i]:
                    st = copy.deepcopy(cur)
                    st["partition"][r_i] = tgt
                    add_cand(st, rhyme_cands)
        for a, b in itertools.combinations(range(18), 2):
            if p[a] != p[b]:
                st = copy.deepcopy(cur)
                st["partition"][a], st["partition"][b] = st["partition"][b], st["partition"][a]
                add_cand(st, rhyme_cands)
        for g1, g2 in itertools.combinations(range(g_count), 2):
            st = copy.deepcopy(cur)
            st["partition"] = [g2 if x == g1 else (g1 if x == g2 else x) for x in p]
            add_cand(st, rhyme_cands)
        for g in range(k_cols, g_count):
            for r in range(3):
                for k_ch in TONE_REGIONS[r]:
                    if k_ch != gk[r][g]:
                        st = copy.deepcopy(cur)
                        st["groupKeys"][r][g] = k_ch
                        add_cand(st, rhyme_cands)
        for g1, g2 in itertools.combinations(range(k_cols, g_count), 2):
            for r in range(3):
                if gk[r][g1] != gk[r][g2]:
                    st = copy.deepcopy(cur)
                    st["groupKeys"][r][g1], st["groupKeys"][r][g2] = gk[r][g2], gk[r][g1]
                    add_cand(st, rhyme_cands)

        if rhyme_cands:
            mets = cpu.eval_states(space, [c[0] for c in rhyme_cands], shared_first_keys=True)
            total_evals += len(rhyme_cands)
            bi = min(range(len(mets)), key=lambda i: obj(mets[i]))
            if obj(mets[bi]) < cur_obj - 1e-9:
                cur, cur_mem, cur_met = rhyme_cands[bi][0], rhyme_cands[bi][1], mets[bi]
                cur_obj = obj(cur_met)
                improved = True

        # B. Exhaustive D<=2 ONSET neighborhood
        onset_cands = []
        fk = cur["firstKeys"]
        # 1. zh/ch/sh single moves (D unchanged!)
        for name in ("zh", "ch", "sh"):
            idx = space.atom_idx[name]
            for k_ch in SOUND_KEYS:
                if k_ch != fk[idx]:
                    st = copy.deepcopy(cur)
                    st["firstKeys"][idx] = k_ch
                    add_cand(st, onset_cands)
        # 2. AEO single moves (D unchanged!)
        for k_ch in SOUND_KEYS:
            if k_ch != fk[space.atom_idx["zero-A"]]:
                st = copy.deepcopy(cur)
                for n in ("A", "E", "O"):
                    st["firstKeys"][space.atom_idx["zero-" + n]] = k_ch
                add_cand(st, onset_cands)
        # 3. Optional W/Y moves
        if allow_wy:
            for name in ("W", "Y"):
                idx = space.atom_idx["zero-" + name]
                for k_ch in SOUND_KEYS:
                    if k_ch != fk[idx]:
                        st = copy.deepcopy(cur)
                        st["firstKeys"][idx] = k_ch
                        add_cand(st, onset_cands)
        # 4. Single ordinary moves (D <= 2)
        for idx in space.ordinary_indices:
            for k_ch in SOUND_KEYS:
                if k_ch != fk[idx]:
                    st = copy.deepcopy(cur)
                    st["firstKeys"][idx] = k_ch
                    add_cand(st, onset_cands)
        # 5. Compensated ordinary swaps (restore 1 moved + move 1 unmoved, keeps D<=2!)
        moved = [i for i in space.ordinary_indices if fk[i] != space.atoms[i]["baselineKey"]]
        unmoved = [i for i in space.ordinary_indices if fk[i] == space.atoms[i]["baselineKey"]]
        for i_rest in moved:
            for i_new in unmoved:
                bk = space.atoms[i_new]["baselineKey"]
                for k_ch in SOUND_KEYS:
                    if k_ch != bk:
                        st = copy.deepcopy(cur)
                        st["firstKeys"][i_rest] = space.atoms[i_rest]["baselineKey"]
                        st["firstKeys"][i_new] = k_ch
                        add_cand(st, onset_cands)
        # 6. Pair swaps among retroflex + ordinary (keeping D<=2)
        all_idx = space.ordinary_indices + [space.atom_idx[n] for n in ("zh", "ch", "sh")]
        for a, b in itertools.combinations(all_idx, 2):
            if fk[a] != fk[b]:
                st = copy.deepcopy(cur)
                st["firstKeys"][a], st["firstKeys"][b] = fk[b], fk[a]
                add_cand(st, onset_cands)
        # 7. Full ordinary pair-swap replacement (reset moved ordinary -> try all C(18,2)=153 pair swaps!)
        if include_ord_pair_replace:
            base_reset = copy.deepcopy(cur)
            for i in space.ordinary_indices:
                base_reset["firstKeys"][i] = space.atoms[i]["baselineKey"]
            for a, b in itertools.combinations(space.ordinary_indices, 2):
                st = copy.deepcopy(base_reset)
                st["firstKeys"][a], st["firstKeys"][b] = st["firstKeys"][b], st["firstKeys"][a]
                add_cand(st, onset_cands)

        if onset_cands:
            best_o = cur_obj
            best_hit = None
            for start in range(0, len(onset_cands), 2048):
                chunk = onset_cands[start : start + 2048]
                mets = cpu.eval_states(space, [c[0] for c in chunk], shared_first_keys=False)
                total_evals += len(chunk)
                bi = min(range(len(mets)), key=lambda i: obj(mets[i]))
                if obj(mets[bi]) < best_o - 1e-9:
                    best_o = obj(mets[bi])
                    best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
            if best_hit is not None:
                cur, cur_mem, cur_met = best_hit
                cur_obj = best_o
                improved = True

        # C. RTX 3070 GPU Exhaustive Same-Column Relabeling!
        res = solve_state_gpu_then_exact(
            gpu, cpu, space, cur, (family,), limits, topk_ckt=160, topk_strict=64
        )
        for tag in ("bestCkt", "bestStrictCkt", "bestDoubled"):
            hit = res[family].get(tag)
            if hit is None:
                continue
            if obj(hit["metrics"]) < cur_obj - 1e-9:
                reord = reorder_columns_first(hit["state"], family)
                if reord is not None:
                    mm = valid_samecol_state(space, reord, family)
                    if is_admissible_d2(mm, allow_wy=allow_wy):
                        cur, cur_mem, cur_met = reord, mm, hit["metrics"]
                        cur_obj = obj(cur_met)
                        improved = True

        # D. Exhaustive paired (zh/ch/sh/AEO) move when 1-step converges
        if not improved and include_retro_pairs:
            pair_cands = []
            specials = [space.atom_idx["zh"], space.atom_idx["ch"], space.atom_idx["sh"], -1]
            for s1, s2 in itertools.combinations(specials, 2):
                for k1 in SOUND_KEYS:
                    for k2 in SOUND_KEYS:
                        st = copy.deepcopy(cur)
                        if s1 == -1:
                            for n in ("A", "E", "O"):
                                st["firstKeys"][space.atom_idx["zero-" + n]] = k1
                        else:
                            st["firstKeys"][s1] = k1
                        if s2 == -1:
                            for n in ("A", "E", "O"):
                                st["firstKeys"][space.atom_idx["zero-" + n]] = k2
                        else:
                            st["firstKeys"][s2] = k2
                        add_cand(st, pair_cands)
            if pair_cands:
                mets = cpu.eval_states(space, [c[0] for c in pair_cands], shared_first_keys=False)
                total_evals += len(pair_cands)
                bi = min(range(len(mets)), key=lambda i: obj(mets[i]))
                if obj(mets[bi]) < cur_obj - 1e-9:
                    cur, cur_mem, cur_met = pair_cands[bi][0], pair_cands[bi][1], mets[bi]
                    cur_obj = obj(cur_met)
                    improved = True

        if not improved:
            break

    return cur, cur_mem, cur_met, total_evals


def propose_d2(
    space: Toned2121Space,
    state: dict,
    cur_mem: dict,
    family: str,
    rng: random.Random,
    phase: str,
    allow_g_change: bool,
    allow_wy: bool,
) -> tuple[dict, dict]:
    """Propose neighbor keeping D <= 2 (or D <= 3 during coarse bursts, repaired back to D <= 2)."""
    if phase == "coarse":
        max_d, max_m, max_g = 3, 23, 26
    elif phase == "repair":
        max_d = max(2, cur_mem["d"])
        max_m = max(21, cur_mem["m"])
        max_g = max(24, cur_mem["guard"])
    else:
        max_d = 2 if cur_mem["d"] <= 2 else cur_mem["d"]
        max_m = 21 if cur_mem["m"] <= 21 else cur_mem["m"]
        max_g = 24 if cur_mem["guard"] <= 24 else cur_mem["guard"]

    for _ in range(120):
        cand = state
        steps = (
            rng.randint(2, 4)
            if (phase == "coarse" and rng.random() < 0.6)
            else (2 if rng.random() < 0.25 else 1)
        )
        for _s in range(steps):
            cand = mutate_once(space, cand, family, rng, allow_g_change, phase)
        m = valid_samecol_state(space, cand, family)
        if m is None:
            continue
        if not allow_wy and m["wy"] > 0:
            continue
        if m["d"] <= max_d and m["m"] <= max_m and m["guard"] <= max_g and cand != state:
            return cand, m
    return state, cur_mem


def obj_sa_d2(met: dict, mem: dict, mode: str, pen_m: float, pen_d: float, limits: dict) -> float:
    val = met["cktV52"]
    if mem["m"] > 21:
        val += pen_m * (mem["m"] - 21)
    if mem["guard"] > 24:
        val += 0.7 * pen_m * (mem["guard"] - 24)
    if mem["d"] > 2:
        val += pen_d * (mem["d"] - 2)
    if mode == "ergo_guided":
        if met["pinky"] > limits["pinky"]:
            val += 3.5 * (met["pinky"] - limits["pinky"])
        if met["rightPinky"] > limits["rightPinky"]:
            val += 3.5 * (met["rightPinky"] - limits["rightPinky"])
        if met["maxFinger"] > limits["maxFinger"]:
            val += 2.0 * (met["maxFinger"] - limits["maxFinger"])
        if met["sameFingerOther"] > limits["sameFingerOther"]:
            val += 3.0 * (met["sameFingerOther"] - limits["sameFingerOther"])
    return val


def run_d2_family(family: str, cycles: int, steps: int, seed: int, threads: int):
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
            f"=== STRICT D<=2, M<=21/24 Search [{family}] {COLUMN_FAMILIES[family]} | "
            f"baseline 7e cktV52={base_m['cktV52']:.6f} (M=21/24, D=2) ===",
            flush=True,
        )
        t_start = time.perf_counter()
        total_evals = 0

        # Gather starting templates: GPU-relabel 7e baseline + Stage 1/2 D<=2 winners into `family`
        templates = []
        src_pool = [base_state]
        for s_rel in [
            "research/notes/2026-11-30-samecol-2121-stage1-gpu-exhaustive.json",
            "research/notes/2026-11-30-samecol-2121-stage2-wsx4.json",
            "research/notes/2026-11-30-samecol-2121-stage2-wsz4.json",
        ]:
            p = ROOT / s_rel
            if not p.exists():
                continue
            d = json.loads(p.read_text(encoding="utf8"))
            if "bestM21ByFamily" in d:
                for entry in d["bestM21ByFamily"].values():
                    if entry and "state" in entry:
                        src_pool.append(entry["state"])
            if "champions" in d:
                for cname in ("best_G10_2124",):
                    entry = d["champions"].get(cname)
                    if entry and "state" in entry:
                        src_pool.append(entry["state"])

        best_tmpl = []
        seen_t = set()
        for st in src_pool:
            m = space.memory(st)
            if not is_admissible_d2(m, allow_wy=False):
                continue
            res = solve_state_gpu_then_exact(gpu, cpu, space, st, (family,), limits, topk_ckt=128, topk_strict=48)
            hit = res[family].get("bestCkt")
            if hit:
                reord = reorder_columns_first(hit["state"], family)
                if reord is not None and is_admissible_d2(valid_samecol_state(space, reord, family), allow_wy=False):
                    k = space.state_key(reord)
                    if k not in seen_t:
                        seen_t.add(k)
                        best_tmpl.append((hit["metrics"]["cktV52"], reord))
        best_tmpl.sort(key=lambda x: x[0])
        templates = [x[1] for x in best_tmpl[:3]]
        print(f"Phase 0: Found {len(best_tmpl)} GPU-relabeled D<=2 templates, best={best_tmpl[0][0]:.6f}", flush=True)

        # Phase 1A: Exhaustive D<=2 Onset Screen + GPU QAP!
        print("Phase 1A: Exhaustive D<=2 onset screen (all 153 pair swaps + retro/AEO grid + GPU QAP)...", flush=True)
        onset_hits = screen_d2_onset_basins(space, gpu, cpu, templates, family, limits)
        for rank_i, (sc_v, lbl, _st) in enumerate(onset_hits[:5]):
            print(f"  onset_screen #{rank_i+1}: cktV52={sc_v:.6f} ({lbl})", flush=True)

        # Phase 1B: Construct G=11, D=0 seeds!
        print("Phase 1B: Constructing G=11, D=0, M=21/24 seeds...", flush=True)
        g11_seeds = make_g11_d0_seeds(space, gpu, cpu, base_state, family, limits)
        print(f"  Built {len(g11_seeds)} G=11 D=0 seeds.", flush=True)

        # Immediate Exact D<=2 Descent on top 4 diverse onset basins + best G=11 D=0 seed!
        champions = {
            "d2_wy0_bestCkt": None,
            "d2_wy0_bestDbl": None,
            "d2_wy0_ergoStrict": None,
            "d2_anywy_bestCkt": None,
            "g11_d0_bestCkt": None,
        }

        def consider(st: dict, mem: dict, met: dict, tag: str):
            if not is_admissible_d2(mem, allow_wy=True):
                return
            entry = {"key": space.state_key(st), "tag": tag, "mem": mem, "metrics": met, "state": copy.deepcopy(st)}
            if champions["d2_anywy_bestCkt"] is None or met["cktV52"] < champions["d2_anywy_bestCkt"]["metrics"]["cktV52"]:
                champions["d2_anywy_bestCkt"] = entry
            if mem["wy"] == 0:
                if champions["d2_wy0_bestCkt"] is None or met["cktV52"] < champions["d2_wy0_bestCkt"]["metrics"]["cktV52"]:
                    champions["d2_wy0_bestCkt"] = entry
                if champions["d2_wy0_bestDbl"] is None or met["doubledV52"] < champions["d2_wy0_bestDbl"]["metrics"]["doubledV52"]:
                    champions["d2_wy0_bestDbl"] = entry
                if mem["g"] == 11 and mem["d"] == 0:
                    if champions["g11_d0_bestCkt"] is None or met["cktV52"] < champions["g11_d0_bestCkt"]["metrics"]["cktV52"]:
                        champions["g11_d0_bestCkt"] = entry
                if is_ergo_strict(met, limits):
                    if champions["d2_wy0_ergoStrict"] is None or met["cktV52"] < champions["d2_wy0_ergoStrict"]["metrics"]["cktV52"]:
                        champions["d2_wy0_ergoStrict"] = entry

        polished_starts = []
        for idx, (_sc, lbl, st) in enumerate(onset_hits[:4]):
            p_st, p_mem, p_met, n_ev = exact_descent_d2(
                space, gpu, cpu, st, family, limits, allow_wy=False, ergo_weight=0.0, max_rounds=8, include_retro_pairs=True
            )
            total_evals += n_ev
            consider(p_st, p_mem, p_met, f"p1_onset_{idx}:{lbl}")
            polished_starts.append(p_st)
            print(
                f"  [P1 onset #{idx+1}] ckt={p_met['cktV52']:.6f} ({p_met['cktV52']-base_m['cktV52']:+.6f}) "
                f"dbl={p_met['doubledV52']:.6f} G={p_mem['g']} M={p_mem['m']}/{p_mem['guard']} D={p_mem['d']} "
                f"lp={p_met['pinky']*100:.2f}% rp={p_met['rightPinky']*100:.2f}% mf={p_met['maxFinger']*100:.2f}% "
                f"sfb={p_met['sameFingerOther']*100:.2f}% ({n_ev} evals)",
                flush=True,
            )

        g11_polished = []
        for idx, st in enumerate(g11_seeds[:2]):
            p_st, p_mem, p_met, n_ev = exact_descent_d2(
                space, gpu, cpu, st, family, limits, allow_wy=False, ergo_weight=0.0, max_rounds=8, include_retro_pairs=True
            )
            total_evals += n_ev
            consider(p_st, p_mem, p_met, f"p1_g11_{idx}")
            g11_polished.append(p_st)
            print(
                f"  [P1 G11_D0 #{idx+1}] ckt={p_met['cktV52']:.6f} ({p_met['cktV52']-base_m['cktV52']:+.6f}) "
                f"dbl={p_met['doubledV52']:.6f} G={p_mem['g']} M={p_mem['m']}/{p_mem['guard']} D={p_mem['d']} "
                f"lp={p_met['pinky']*100:.2f}% rp={p_met['rightPinky']*100:.2f}% mf={p_met['maxFinger']*100:.2f}% "
                f"sfb={p_met['sameFingerOther']*100:.2f}% ({n_ev} evals)",
                flush=True,
            )

        # Phase 2: 12-chain Coarse-to-Fine Alternating SA strictly anchored to D<=2, M<=21/24!
        s_top = polished_starts + [templates[0]] * 4
        g11_top = g11_polished[0] if g11_polished else s_top[0]
        chain_specs = [
            ("g10_deep_0", "deep", "pure", False, False, copy.deepcopy(s_top[0])),
            ("g10_deep_1", "deep", "pure", False, False, copy.deepcopy(s_top[1])),
            ("g10_deep_2", "deep", "pure", False, False, copy.deepcopy(s_top[2])),
            ("g10_exp_0", "explore", "pure", False, False, copy.deepcopy(s_top[0])),
            ("g10_exp_1", "explore", "pure", False, False, copy.deepcopy(s_top[3])),
            ("g10_ergo_0", "deep", "ergo_guided", False, False, copy.deepcopy(s_top[0])),
            ("g10_ergo_1", "deep", "ergo_guided", False, False, copy.deepcopy(s_top[1])),
            ("g11_deep_0", "deep", "pure", False, False, copy.deepcopy(g11_top)),
            ("g11_exp_0", "explore", "pure", False, False, copy.deepcopy(g11_top)),
            ("dynG_exp_0", "explore", "pure", True, False, copy.deepcopy(s_top[0])),
            ("dynG_exp_1", "explore", "pure", True, False, copy.deepcopy(g11_top)),
            ("wy_allow_0", "deep", "pure", True, True, copy.deepcopy(s_top[0])),
        ]
        init_mets = cpu.eval_states(space, [c[5] for c in chain_specs], shared_first_keys=False)
        chains = []
        for (cid, role, mode, allow_g, allow_wy, st), met in zip(chain_specs, init_mets):
            chains.append(
                {
                    "id": cid,
                    "role": role,
                    "mode": mode,
                    "allow_g": allow_g,
                    "allow_wy": allow_wy,
                    "state": st,
                    "mem": space.memory(st),
                    "metrics": met,
                }
            )

        coarse_end = int(steps * 0.30)
        repair_end = int(steps * 0.52)
        cycle_log = []

        for cyc in range(cycles):
            t_cyc = time.perf_counter()
            for step in range(steps):
                if step < coarse_end:
                    phase = "coarse"
                    frac = step / max(1, coarse_end - 1)
                    t_deep = 0.012 * ((0.004 / 0.012) ** frac)
                    t_exp = 0.022 * ((0.006 / 0.022) ** frac)
                    pen_m, pen_d = 0.02, 0.02
                elif step < repair_end:
                    phase = "repair"
                    frac = (step - coarse_end) / max(1, repair_end - coarse_end - 1)
                    t_deep = 0.004 * ((0.0012 / 0.004) ** frac)
                    t_exp = 0.006 * ((0.0020 / 0.006) ** frac)
                    pen_m = 0.05 + 0.25 * frac
                    pen_d = 0.05 + 0.25 * frac
                else:
                    phase = "fine"
                    frac = (step - repair_end) / max(1, steps - repair_end - 1)
                    t_deep = 0.0012 * ((0.00004 / 0.0012) ** frac)
                    t_exp = 0.0020 * ((0.00008 / 0.0020) ** frac)
                    pen_m, pen_d = 0.60, 0.60

                props = [
                    propose_d2(space, ch["state"], ch["mem"], family, rng, phase, ch["allow_g"], ch["allow_wy"])
                    for ch in chains
                ]
                mets = cpu.eval_states(space, [p[0] for p in props], shared_first_keys=False)
                total_evals += len(props)

                for ch, (cand, cm), met in zip(chains, props, mets):
                    temp = t_deep if ch["role"] == "deep" else t_exp
                    e_new = obj_sa_d2(met, cm, ch["mode"], pen_m, pen_d, limits)
                    e_old = obj_sa_d2(ch["metrics"], ch["mem"], ch["mode"], pen_m, pen_d, limits)
                    delta = e_new - e_old
                    if delta <= 0.0 or rng.random() < math.exp(-delta / temp):
                        ch["state"], ch["mem"], ch["metrics"] = cand, cm, met
                    consider(cand, cm, met, f"c{cyc}s{step}:{ch['id']}")

                if (step + 1) % 250 == 0:
                    el = time.perf_counter() - t_start
                    fmt = lambda k: (
                        f"{champions[k]['metrics']['cktV52']:.6f}(G={champions[k]['mem']['g']},D={champions[k]['mem']['d']})"
                        if champions[k]
                        else "NONE"
                    )
                    print(
                        f"  [{family} D<=2] c{cyc+1}/{cycles} s{step+1}/{steps} ({phase:6s}) "
                        f"{total_evals:,d} ({total_evals/el:.0f}/s) | best={fmt('d2_wy0_bestCkt')} | "
                        f"G11D0={fmt('g11_d0_bestCkt')} | anyWY={fmt('d2_anywy_bestCkt')} | ergo={fmt('d2_wy0_ergoStrict')}",
                        flush=True,
                    )

            # End-of-cycle Exact D<=2 Descent + GPU QAP Polish on champions!
            gpu_wait_friendly()
            for ck, awy, ew in [
                ("d2_wy0_bestCkt", False, 0.0),
                ("g11_d0_bestCkt", False, 0.0),
                ("d2_anywy_bestCkt", True, 0.0),
            ]:
                ch_item = champions.get(ck)
                if ch_item is None:
                    continue
                p_st, p_mem, p_met, n_ev = exact_descent_d2(
                    space, gpu, cpu, ch_item["state"], family, limits, allow_wy=awy, ergo_weight=ew, max_rounds=5, include_retro_pairs=(cyc == cycles - 1)
                )
                total_evals += n_ev
                consider(p_st, p_mem, p_met, f"desc_c{cyc}:{ck}")

            # Ergonomic-strict polish directly from best pure champion!
            if champions["d2_wy0_bestCkt"] is not None:
                p_st, p_mem, p_met, n_ev = exact_descent_d2(
                    space, gpu, cpu, champions["d2_wy0_bestCkt"]["state"], family, limits, allow_wy=False, ergo_weight=4.5, max_rounds=6, include_retro_pairs=(cyc == cycles - 1)
                )
                total_evals += n_ev
                consider(p_st, p_mem, p_met, f"ergo_c{cyc}")

            rec = {
                "cycle": cyc + 1,
                "elapsed": time.perf_counter() - t_cyc,
                "totalEvals": total_evals,
                "bestWy0": champions["d2_wy0_bestCkt"]["metrics"]["cktV52"] if champions["d2_wy0_bestCkt"] else None,
                "bestG11D0": champions["g11_d0_bestCkt"]["metrics"]["cktV52"] if champions["g11_d0_bestCkt"] else None,
                "bestAnyWy": champions["d2_anywy_bestCkt"]["metrics"]["cktV52"] if champions["d2_anywy_bestCkt"] else None,
                "bestErgo": champions["d2_wy0_ergoStrict"]["metrics"]["cktV52"] if champions["d2_wy0_ergoStrict"] else None,
            }
            cycle_log.append(rec)
            print(f"  [CYCLE {cyc+1} DONE] {json.dumps(rec)}", flush=True)

        # Independent Numba verification of all champions
        print(f"\n=== STRICT D<=2, M<=21/24 Final Verified Champions [{family}] ===", flush=True)
        verified = {}
        for cname, entry in champions.items():
            if entry is None:
                verified[cname] = None
                continue
            nm = ev.evaluate(space, entry["state"])
            assert abs(nm["cktV52"] - entry["metrics"]["cktV52"]) < 1e-11
            assert nm["d"] <= 2 and nm["m"] <= 21 and nm["guard"] <= 24
            assert space.satisfies_family(entry["state"], family)
            verified[cname] = {
                "key": entry["key"],
                "tag": entry["tag"],
                "mem": entry["mem"],
                "state": entry["state"],
                "metrics": {k: v for k, v in nm.items() if k != "tracks"},
                "tracks": nm["tracks"],
            }
            print(
                f"  [{cname:18s}] ckt={nm['cktV52']:.6f} ({nm['cktV52']-base_m['cktV52']:+.6f}) "
                f"dbl={nm['doubledV52']:.6f} ({nm['doubledV52']-base_m['doubledV52']:+.6f}) "
                f"G={nm['g']} M={nm['m']}/{nm['guard']} D={nm['d']} wy={nm['wy']} "
                f"lp={nm['pinky']*100:.2f}% rp={nm['rightPinky']*100:.2f}% mf={nm['maxFinger']*100:.2f}% "
                f"sfb={nm['sameFingerOther']*100:.2f}% homeS2={nm['homeS2']*100:.2f}%",
                flush=True,
            )
            if cname in ("d2_wy0_bestCkt", "d2_wy0_ergoStrict", "g11_d0_bestCkt"):
                print(format_layout_table(space, entry["state"]), flush=True)

        out_path = ROOT / f"research/notes/2026-11-30-samecol-2121-d2-{family}.json"
        out_path.write_text(
            json.dumps(
                {
                    "version": "samecol-2121-d2-v1",
                    "family": family,
                    "columns": COLUMN_FAMILIES[family],
                    "constraints": {"maxD": 2, "maxM": 21, "maxGuard": 24},
                    "seed": seed,
                    "cycles": cycles,
                    "steps": steps,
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
                    "champions": verified,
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
    parser.add_argument("--cycles", type=int, default=4)
    parser.add_argument("--steps", type=int, default=500)
    parser.add_argument("--seed", type=int, default=20261130)
    parser.add_argument("--threads", type=int, default=6)
    args = parser.parse_args()
    run_d2_family(args.family, args.cycles, args.steps, args.seed, args.threads)


if __name__ == "__main__":
    main()
