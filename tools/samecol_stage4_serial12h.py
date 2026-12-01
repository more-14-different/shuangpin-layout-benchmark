"""Stage 4: Strictly Serial, Resource-Friendly 12-Hour Deep Exploration Engine
for >=4-column (and 5-column) 21x21 Toned Double-Pinyin under STRICT D<=2, M<=21/24, wy=0.

Designed to attack all 4 unexplored high-potential gaps beyond Stage 3 (vsplit5 9.1110 / wsx4 9.1131):
  Phase 1 (1.5h): Decoupled Exhaustive D<=2 Onset x Diverse G=9/10 Partition Screen
                  -> breaks single-onset path dependence; selects Top-24 distinct onset basins/family
                  (12 unrestricted + 12 no-P-retroflex right-hand home basins).
  Phase 2 (2.5h): Dedicated G=9 & G=8 Exploration (serial: vsplit5 -> wsx4 -> wsz4)
                  -> exploits G=9 (merges=6, guard=22, rules<=8, optional unused pinky key!)
                     and G=8 (merges=3, guard=20, M<=18).
  Phase 3 (3.5h): Multi-Basin Deep Coarse-to-Fine Alternating SA + Large-Neighborhood Ruin-and-Recreate
                  with dynamic G=9 <-> G=10 jumps across Top-12 distinct onset basins
                  (serial: vsplit5 -> wsx4 -> wsz4).
  Phase 4 (2.5h): Dedicated Pareto Ergonomics Frontier Sprint (serial: vsplit5 -> wsx4 -> wsz4)
                  -> Track A: lp_strict (lp <= 9.05%, targeting vsplit5 10.72% -> ~9.0%!)
                  -> Track B: balanced (lp <= 9.50%, rp <= 6.50%, mf <= 27.83%, sfb <= 6.50%)
                  -> Track C: ergoStrict (all 4 ergonomics <= 冰雪莲道).
  Phase 5 (2.0h): Grand Finals Cross-Pollination + Ultra-Deep ILS + Exhaustive 2-Root + GPU Top-512 Polish
                  (serial: vsplit5 -> wsx4 -> wsz4 -> center4) + Exact Numba Final Verification.

Resource friendliness:
  - Strictly serial (one family, one phase at a time; never spawns parallel worker processes)
  - BELOW_NORMAL_PRIORITY_CLASS + max_threads=6 (~37% CPU on 5800X)
  - GPU thermal guard via gpu_wait_friendly()
  - Atomic JSON checkpointing after every sub-task with full --resume support.
"""
from __future__ import annotations

import argparse
import copy
import itertools
import json
import math
import os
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
    load_7e_baseline,
)
from samecol_gpu_relabel import (
    FastCpuV52Scorer,
    GpuQapRelabeler,
    apply_perm_to_state,
    enumerate_family_perms,
    gpu_wait_friendly,
    set_below_normal_priority,
)
from samecol_stage2_anneal import reorder_columns_first, valid_samecol_state
from samecol_d2_search import exact_descent_d2, is_admissible_d2, is_ergo_strict
from samecol_d2_exhaustive_onsets import generate_exhaustive_d2_onsets, two_step_rhyme_polish
from samecol_d2_breakthrough import two_root_exact_pass

FAMILIES_MAIN = ("vsplit5", "wsx4", "wsz4")
FAMILIES_ALL = ("vsplit5", "wsx4", "wsz4", "center4")
TRACK_NAMES = (
    "pure_d2_wy0",
    "lpStrict_d2_wy0",
    "balanced_d2_wy0",
    "ergoStrict_d2_wy0",
    "bestDbl_d2_wy0",
)


def now_str() -> str:
    return time.strftime("%H:%M:%S")


def log(msg: str) -> None:
    print(f"[{now_str()}] {msg}", flush=True)


def onset_fingerprint(state: dict) -> str:
    return "".join(state["firstKeys"])


def has_retro_on_p(space: Toned2121Space, state: dict) -> bool:
    fk = state["firstKeys"]
    return any(fk[space.atom_idx[n]] == "P" for n in ("zh", "ch", "sh"))


def is_lp_strict(met: dict, limits: dict) -> bool:
    return met["pinky"] <= max(limits["pinky"] + 0.00025, 0.0905)


def is_balanced(met: dict, limits: dict) -> bool:
    return (
        met["pinky"] <= 0.0950
        and met["rightPinky"] <= 0.0650
        and met["maxFinger"] <= limits["maxFinger"] + 1e-12
        and met["sameFingerOther"] <= 0.0650
    )


def track_objective(met: dict, limits: dict, mode: str, pen_scale: float = 1.0) -> float:
    base = met["cktV52"]
    if mode == "pure":
        return base
    if mode == "lp":
        ex = max(0.0, met["pinky"] - 0.09035)
        return base + pen_scale * (8.0 * ex + 40.0 * ex * ex)
    if mode == "balanced":
        p_lp = max(0.0, met["pinky"] - 0.0950)
        p_rp = max(0.0, met["rightPinky"] - 0.0650)
        p_mf = max(0.0, met["maxFinger"] - limits["maxFinger"])
        p_sf = max(0.0, met["sameFingerOther"] - 0.0650)
        return base + pen_scale * (5.0 * p_lp + 6.0 * p_rp + 2.0 * p_mf + 4.0 * p_sf)
    if mode == "ergo":
        p_lp = max(0.0, met["pinky"] - limits["pinky"])
        p_rp = max(0.0, met["rightPinky"] - limits["rightPinky"])
        p_mf = max(0.0, met["maxFinger"] - limits["maxFinger"])
        p_sf = max(0.0, met["sameFingerOther"] - limits["sameFingerOther"])
        return base + pen_scale * (6.0 * p_lp + 6.0 * p_rp + 3.0 * p_mf + 5.0 * p_sf)
    if mode == "doubled":
        return met["doubledV52"]
    return base


class Leaderboard:
    """Maintains all 5 strict D<=2, M<=21/24, wy=0 leaderboards per family + per-G best."""

    def __init__(self, space: Toned2121Space, limits: dict, init_data: dict | None = None):
        self.space = space
        self.limits = limits
        self.families: dict[str, dict[str, dict | None]] = {}
        self.by_g: dict[str, dict[str, dict | None]] = {}
        for fam in FAMILIES_ALL:
            self.families[fam] = {t: None for t in TRACK_NAMES}
            self.by_g[fam] = {"8": None, "9": None, "10": None}
        if init_data:
            for fam in FAMILIES_ALL:
                src = init_data.get("families", {}).get(fam, {})
                for t in TRACK_NAMES:
                    if src.get(t):
                        self.families[fam][t] = copy.deepcopy(src[t])
                src_g = init_data.get("byG", {}).get(fam, {})
                for gs in ("8", "9", "10"):
                    if src_g.get(gs):
                        self.by_g[fam][gs] = copy.deepcopy(src_g[gs])

    def record(self, fam: str, state: dict, mem: dict | None, met: dict, tag: str) -> list[str]:
        """Record into `fam` (and automatically into any other family whose columns are also satisfied!)."""
        if mem is None or not is_admissible_d2(mem, allow_wy=False):
            return []
        hits = []
        # Check target family + cross-family bonus (e.g. center4 -> vsplit5 or vice versa)
        check_fams = [fam] + [f for f in FAMILIES_ALL if f != fam]
        for f in check_fams:
            if not self.space.satisfies_family(state, f):
                continue
            reord = reorder_columns_first(state, f)
            if reord is None:
                continue
            m_f = valid_samecol_state(self.space, reord, f)
            if not is_admissible_d2(m_f, allow_wy=False):
                continue
            full_met = dict(m_f)
            full_met.update(met)
            ent = {
                "key": self.space.state_key(reord),
                "tag": tag,
                "mem": m_f,
                "metrics": full_met,
                "state": copy.deepcopy(reord),
            }
            bucket = self.families[f]
            if bucket["pure_d2_wy0"] is None or full_met["cktV52"] < bucket["pure_d2_wy0"]["metrics"]["cktV52"] - 1e-12:
                bucket["pure_d2_wy0"] = copy.deepcopy(ent)
                hits.append(f"{f}:pure={full_met['cktV52']:.6f}(G={m_f['g']})")
            if bucket["bestDbl_d2_wy0"] is None or full_met["doubledV52"] < bucket["bestDbl_d2_wy0"]["metrics"]["doubledV52"] - 1e-12:
                bucket["bestDbl_d2_wy0"] = copy.deepcopy(ent)
                if f == fam:
                    hits.append(f"{f}:dbl={full_met['doubledV52']:.6f}")
            if is_lp_strict(full_met, self.limits):
                if bucket["lpStrict_d2_wy0"] is None or full_met["cktV52"] < bucket["lpStrict_d2_wy0"]["metrics"]["cktV52"] - 1e-12:
                    bucket["lpStrict_d2_wy0"] = copy.deepcopy(ent)
                    hits.append(f"{f}:lp={full_met['cktV52']:.6f}(lp={full_met['pinky']*100:.2f}%)")
            if is_balanced(full_met, self.limits):
                if bucket["balanced_d2_wy0"] is None or full_met["cktV52"] < bucket["balanced_d2_wy0"]["metrics"]["cktV52"] - 1e-12:
                    bucket["balanced_d2_wy0"] = copy.deepcopy(ent)
                    hits.append(f"{f}:bal={full_met['cktV52']:.6f}(rp={full_met['rightPinky']*100:.2f}%)")
            if is_ergo_strict(full_met, self.limits):
                if bucket["ergoStrict_d2_wy0"] is None or full_met["cktV52"] < bucket["ergoStrict_d2_wy0"]["metrics"]["cktV52"] - 1e-12:
                    bucket["ergoStrict_d2_wy0"] = copy.deepcopy(ent)
                    hits.append(f"{f}:ergo={full_met['cktV52']:.6f}")
            gs = str(m_f["g"])
            if gs in self.by_g[f]:
                if self.by_g[f][gs] is None or full_met["cktV52"] < self.by_g[f][gs]["metrics"]["cktV52"] - 1e-12:
                    self.by_g[f][gs] = copy.deepcopy(ent)
        return hits

    def summary_line(self, fam: str) -> str:
        b = self.families[fam]
        def fmt(k: str) -> str:
            e = b[k]
            return f"{e['metrics']['cktV52']:.6f}(G{e['mem']['g']})" if e else "None"
        return f"pure={fmt('pure_d2_wy0')} lp={fmt('lpStrict_d2_wy0')} bal={fmt('balanced_d2_wy0')} ergo={fmt('ergoStrict_d2_wy0')}"


def gpu_pareto_relabel(
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    space: Toned2121Space,
    state: dict,
    family: str,
    limits: dict,
    board: Leaderboard,
    tag: str,
    topk_pure: int = 160,
    topk_aux: int = 48,
) -> tuple[dict[str, tuple[dict, dict, dict]], int]:
    """Single RTX 3070 GPU QAP exhaustive relabeling pass selecting Top-K across ALL 5 tracks
    (pure, lpStrict, balanced, ergoStrict, doubled) + exact C++ full-competition re-scoring."""
    perms = enumerate_family_perms(state, family)
    n_total = len(perms)
    if n_total == 0:
        return {}, 0
    gpu_wait_friendly()
    sc = gpu.prepare(space, state)
    qap = gpu.score_perms(perms, sc)

    pick = set()
    def add_top(idx_arr: np.ndarray, scores: np.ndarray, k: int):
        if len(idx_arr) == 0:
            return
        k = min(k, len(idx_arr))
        if k < len(idx_arr):
            part = np.argpartition(scores, k - 1)[:k]
            pick.update(idx_arr[part].tolist())
        else:
            pick.update(idx_arr.tolist())

    all_idx = np.arange(n_total)
    add_top(all_idx, qap[:, 0], topk_pure)
    add_top(all_idx, qap[:, 1], max(32, topk_aux))

    # Left-pinky strict shortlist
    m_lp = qap[:, 2] <= 0.0920
    if np.any(m_lp):
        s_i = np.flatnonzero(m_lp)
        add_top(s_i, qap[s_i, 0], topk_aux)

    # Balanced shortlist
    m_bal = (qap[:, 2] <= 0.0970) & (qap[:, 3] <= 0.0670) & (qap[:, 5] <= 0.0660)
    if np.any(m_bal):
        s_i = np.flatnonzero(m_bal)
        add_top(s_i, qap[s_i, 0], topk_aux)

    # Strict all-ergo shortlist
    m_ergo = (
        (qap[:, 2] <= limits["pinky"] + 0.004)
        & (qap[:, 3] <= limits["rightPinky"] + 0.004)
        & (qap[:, 4] <= limits["maxFinger"] + 0.006)
        & (qap[:, 5] <= limits["sameFingerOther"] + 1e-12)
    )
    if np.any(m_ergo):
        s_i = np.flatnonzero(m_ergo)
        add_top(s_i, qap[s_i, 0], topk_aux)

    picked = sorted(pick)
    cands = [apply_perm_to_state(state, perms[i]) for i in picked]
    mets = cpu.eval_states(space, cands, shared_first_keys=True)

    best_by_mode: dict[str, tuple[dict, dict, dict]] = {}
    for st_c, met in zip(cands, mets):
        reord = reorder_columns_first(st_c, family)
        if reord is None:
            continue
        mm = valid_samecol_state(space, reord, family)
        if not is_admissible_d2(mm, allow_wy=False):
            continue
        board.record(family, reord, mm, met, tag)
        for mode in ("pure", "lp", "balanced", "ergo", "doubled"):
            val = track_objective(met, limits, mode, pen_scale=2.0)
            prev = best_by_mode.get(mode)
            if prev is None or val < track_objective(prev[2], limits, mode, pen_scale=2.0) - 1e-12:
                best_by_mode[mode] = (reord, mm, met)
    return best_by_mode, len(cands)


def make_g_down_state(state: dict, family: str, target_g: int, rng: random.Random) -> dict:
    """Merge non-column groups of `state` down to `target_g`, keeping columns in slots 0..k_cols-1."""
    cols = COLUMN_FAMILIES[family]
    k_cols = len(cols)
    st = reorder_columns_first(state, family)
    if st is None:
        st = copy.deepcopy(state)
    p = st["partition"]
    gk = st["groupKeys"]
    while len(gk[0]) > target_g:
        g_now = len(gk[0])
        drop_g = rng.randrange(k_cols, g_now)
        # Prefer merging into smaller groups to balance bucket load
        sizes = [(p.count(g), rng.random(), g) for g in range(g_now) if g != drop_g]
        sizes.sort()
        tgt_g = sizes[rng.randrange(min(4, len(sizes)))][2]
        new_tgt = tgt_g - 1 if tgt_g > drop_g else tgt_g
        for i in range(18):
            if p[i] == drop_g:
                p[i] = new_tgt
            elif p[i] > drop_g:
                p[i] -= 1
        for r in range(3):
            del gk[r][drop_g]
    return st


def make_g_up_state(state: dict, family: str, target_g: int, rng: random.Random) -> dict | None:
    """Split a multi-root group up to `target_g` by adding a fresh non-duplicate non-col triple."""
    st = copy.deepcopy(state)
    p = st["partition"]
    gk = st["groupKeys"]
    while len(gk[0]) < target_g:
        g_now = len(gk[0])
        multi = [g for g in range(g_now) if p.count(g) >= 2]
        if not multi:
            return None
        src_g = rng.choice(multi)
        members = [i for i in range(18) if p[i] == src_g]
        move_r = rng.choice(members)
        used_triples = {(gk[0][g], gk[1][g], gk[2][g]) for g in range(g_now)}
        triple = None
        for _ in range(80):
            cand = []
            for r in range(3):
                unused = [k for k in TONE_REGIONS[r] if k not in gk[r]]
                cand.append(rng.choice(unused) if unused else rng.choice(TONE_REGIONS[r]))
            t = tuple(cand)
            if t not in used_triples:
                triple = t
                break
        if triple is None:
            return None
        p[move_r] = g_now
        for r in range(3):
            gk[r].append(triple[r])
    return st


def make_fresh_g10_state(
    space: Toned2121Space,
    first_keys: list[str],
    family: str,
    rng: random.Random,
) -> dict | None:
    """Construct a completely fresh random G=10, rules<=5, merges=9 (full 21-key coverage)
    same-column state to escape the Stage 3 rhyme-partition lineage completely!"""
    cols = COLUMN_FAMILIES[family]
    k_cols = len(cols)
    g_count = 10
    for _ in range(120):
        # 1. Build a fresh random partition of 18 roots into 10 non-empty groups with rules <= 5
        #    (i.e. 5 singletons + 5 multi-root groups, or fewer multi-root groups)
        n_multi = rng.choice([4, 5, 5, 5])
        roots_perm = list(range(18))
        rng.shuffle(roots_perm)
        p = [0] * 18
        for g in range(g_count):
            p[roots_perm[g]] = g
        multi_gs = rng.sample(range(g_count), n_multi)
        for r_i in roots_perm[g_count:]:
            p[r_i] = rng.choice(multi_gs)

        # 2. Build fresh non-column triples ensuring every tone row covers ALL keys (merges=9 -> guard=24)
        gk = [[cols[g][r] for g in range(k_cols)] for r in range(3)]
        rem_g = g_count - k_cols
        row_extras = []
        for r in range(3):
            col_used = set(gk[r])
            missing = [k for k in TONE_REGIONS[r] if k not in col_used]
            pool = list(missing)
            while len(pool) < rem_g:
                pool.append(rng.choice(TONE_REGIONS[r]))
            rng.shuffle(pool)
            row_extras.append(pool)
        used_triples = set(cols)
        ok = True
        for i in range(rem_g):
            t = (row_extras[0][i], row_extras[1][i], row_extras[2][i])
            if t in used_triples:
                ok = False
                break
            used_triples.add(t)
            for r in range(3):
                gk[r].append(t[r])
        if not ok:
            continue
        st = {"firstKeys": list(first_keys), "groupKeys": gk, "partition": p}
        m = valid_samecol_state(space, st, family)
        if is_admissible_d2(m, allow_wy=False):
            return st
    return None


def shake_noncol_topology(
    space: Toned2121Space,
    state: dict,
    family: str,
    rng: random.Random,
) -> dict | None:
    """Keep partition & columns (with minor 2-3 root shuffle), completely rebuild the non-column
    tone-key triples at merges=9 (all 21 keys covered) to jump across non-col key topologies."""
    cols = COLUMN_FAMILIES[family]
    k_cols = len(cols)
    g_count = len(state["groupKeys"][0])
    rem_g = g_count - k_cols
    for _ in range(100):
        st = reorder_columns_first(state, family) or copy.deepcopy(state)
        gk = [[cols[g][r] for g in range(k_cols)] for r in range(3)]
        row_extras = []
        for r in range(3):
            col_used = set(gk[r])
            missing = [k for k in TONE_REGIONS[r] if k not in col_used]
            pool = list(missing)
            while len(pool) < rem_g:
                pool.append(rng.choice(TONE_REGIONS[r]))
            rng.shuffle(pool)
            row_extras.append(pool)
        used_triples = set(cols)
        ok = True
        for i in range(rem_g):
            t = (row_extras[0][i], row_extras[1][i], row_extras[2][i])
            if t in used_triples:
                ok = False
                break
            used_triples.add(t)
            for r in range(3):
                gk[r].append(t[r])
        if not ok:
            continue
        st["groupKeys"] = gk
        # Optional 2-3 root swap to co-adapt partition
        for _sw in range(rng.randint(1, 3)):
            a, b = rng.sample(range(18), 2)
            st["partition"][a], st["partition"][b] = st["partition"][b], st["partition"][a]
        m = valid_samecol_state(space, st, family)
        if is_admissible_d2(m, allow_wy=False):
            return st
    return None


def ruin_and_recreate_partition(
    space: Toned2121Space,
    state: dict,
    family: str,
    rng: random.Random,
    n_ruin: int = 5,
    allow_g_jump: bool = False,
    allowed_gs: tuple[int, ...] = (9, 10),
) -> dict | None:
    """Large-Neighborhood Search (LNS): destroy assignments of `n_ruin` roots (and optionally
    jump G between 9 and 10 or edit 1-2 non-col keys), then recreate a legal M<=21/24 state."""
    cols = COLUMN_FAMILIES[family]
    k_cols = len(cols)
    for _attempt in range(60):
        st = copy.deepcopy(state)
        g_now = len(st["groupKeys"][0])
        if allow_g_jump and rng.random() < 0.30 and len(allowed_gs) > 1:
            tgt_g = rng.choice([g for g in allowed_gs if g != g_now])
            if tgt_g < g_now:
                st = make_g_down_state(st, family, tgt_g, rng)
            else:
                st2 = make_g_up_state(st, family, tgt_g, rng)
                if st2 is None:
                    continue
                st = st2
        g_now = len(st["groupKeys"][0])
        p = st["partition"]
        gk = st["groupKeys"]

        # Ruin n_ruin roots while preserving at least 1 root per group
        ruined = rng.sample(range(18), min(n_ruin, 10))
        remaining = [i for i in range(18) if i not in ruined]
        # Ensure every group has at least 1 anchor root
        missing_g = [g for g in range(g_now) if all(p[i] != g for i in remaining)]
        rng.shuffle(ruined)
        idx_cursor = 0
        for g in missing_g:
            if idx_cursor >= len(ruined):
                break
            p[ruined[idx_cursor]] = g
            idx_cursor += 1
        for r_i in ruined[idx_cursor:]:
            p[r_i] = rng.randrange(g_now)

        # Also perturb 1-2 non-column tone keys (optionally skipping pinky keys on G<=9!)
        n_k = rng.randint(0, 2)
        for _ in range(n_k):
            if g_now > k_cols:
                g = rng.randrange(k_cols, g_now)
                r = rng.randrange(3)
                gk[r][g] = rng.choice(TONE_REGIONS[r])

        # Enforce rules <= 5 quickly for G=10
        if g_now == 10:
            while sum(p.count(g) > 1 for g in range(g_now)) > 5:
                size2 = [g for g in range(g_now) if p.count(g) == 2]
                multi = [g for g in range(g_now) if p.count(g) >= 2]
                if not size2 or len(multi) < 2:
                    break
                src = rng.choice(size2)
                dst = rng.choice([g for g in multi if g != src])
                mem_r = [i for i in range(18) if p[i] == src]
                p[rng.choice(mem_r)] = dst

        m = valid_samecol_state(space, st, family)
        if is_admissible_d2(m, allow_wy=False):
            return st
    return None


def mutate_d2_sa(
    space: Toned2121Space,
    state: dict,
    family: str,
    rng: random.Random,
    allow_onset: bool = True,
    allow_g_jump: bool = False,
    allowed_gs: tuple[int, ...] = (9, 10),
    ban_retro_p: bool = False,
    soft_budget: bool = False,
) -> tuple[dict, dict] | None:
    """Calibrated move operator for coarse-to-fine SA under strict D<=2 (or soft D<=3, M<=23)."""
    cols = COLUMN_FAMILIES[family]
    k_cols = len(cols)
    for _ in range(25):
        st = copy.deepcopy(state)
        p = st["partition"]
        gk = st["groupKeys"]
        fk = st["firstKeys"]
        g_now = len(gk[0])
        u = rng.random()

        if allow_g_jump and u < 0.06 and len(allowed_gs) > 1:
            tgt_g = rng.choice([g for g in allowed_gs if g != g_now])
            if tgt_g < g_now:
                st = make_g_down_state(st, family, tgt_g, rng)
            else:
                st2 = make_g_up_state(st, family, tgt_g, rng)
                if st2 is None:
                    continue
                st = st2
        elif u < 0.30:
            # Single root move
            counts = [p.count(g) for g in range(g_now)]
            mov = [i for i in range(18) if counts[p[i]] > 1]
            if not mov:
                continue
            r_i = rng.choice(mov)
            tgt = rng.randrange(g_now)
            if tgt == p[r_i]:
                continue
            p[r_i] = tgt
        elif u < 0.52:
            # Two-root swap across groups
            a, b = rng.sample(range(18), 2)
            if p[a] == p[b]:
                continue
            p[a], p[b] = p[b], p[a]
        elif u < 0.64:
            # Whole-group rhyme swap
            g1, g2 = rng.sample(range(g_now), 2)
            st["partition"] = [g2 if x == g1 else (g1 if x == g2 else x) for x in p]
        elif u < 0.80:
            # Non-column tone key edit or swap
            if g_now <= k_cols:
                continue
            if rng.random() < 0.7:
                g = rng.randrange(k_cols, g_now)
                r = rng.randrange(3)
                gk[r][g] = rng.choice(TONE_REGIONS[r])
            elif g_now - k_cols >= 2:
                g1, g2 = rng.sample(range(k_cols, g_now), 2)
                r = rng.randrange(3)
                gk[r][g1], gk[r][g2] = gk[r][g2], gk[r][g1]
        elif allow_onset:
            # D<=2 onset moves
            sub = rng.random()
            if sub < 0.35:
                # Move zh/ch/sh or AEO
                which = rng.choice(["zh", "ch", "sh", "aeo"])
                choices = [k for k in SOUND_KEYS if not (ban_retro_p and which != "aeo" and k == "P")]
                k_ch = rng.choice(choices)
                if which == "aeo":
                    for n in ("A", "E", "O"):
                        fk[space.atom_idx["zero-" + n]] = k_ch
                else:
                    fk[space.atom_idx[which]] = k_ch
            elif sub < 0.60:
                # Swap 2 among zh/ch/sh/AEO
                a, b = rng.sample(["zh", "ch", "sh", "aeo"], 2)
                ka = fk[space.atom_idx["zero-A"]] if a == "aeo" else fk[space.atom_idx[a]]
                kb = fk[space.atom_idx["zero-A"]] if b == "aeo" else fk[space.atom_idx[b]]
                if ban_retro_p and ((a != "aeo" and kb == "P") or (b != "aeo" and ka == "P")):
                    continue
                if a == "aeo":
                    for n in ("A", "E", "O"):
                        fk[space.atom_idx["zero-" + n]] = kb
                else:
                    fk[space.atom_idx[a]] = kb
                if b == "aeo":
                    for n in ("A", "E", "O"):
                        fk[space.atom_idx["zero-" + n]] = ka
                else:
                    fk[space.atom_idx[b]] = ka
            else:
                # Compensated ordinary initial move (keeps D<=2!)
                moved = [i for i in space.ordinary_indices if fk[i] != space.atoms[i]["baselineKey"]]
                unmoved = [i for i in space.ordinary_indices if fk[i] == space.atoms[i]["baselineKey"]]
                if moved and rng.random() < 0.65:
                    i_rest = rng.choice(moved)
                    i_new = rng.choice(unmoved)
                    fk[i_rest] = space.atoms[i_rest]["baselineKey"]
                    fk[i_new] = rng.choice(SOUND_KEYS)
                else:
                    i_o = rng.choice(space.ordinary_indices)
                    fk[i_o] = rng.choice(SOUND_KEYS)
        else:
            continue

        if ban_retro_p and has_retro_on_p(space, st):
            continue
        m = valid_samecol_state(space, st, family)
        if m is None or m["carriers"] != 1 or m["wy"] > 0:
            continue
        if soft_budget:
            if m["d"] <= 3 and m["m"] <= 23 and m["guard"] <= 26:
                return st, m
        else:
            if is_admissible_d2(m, allow_wy=False):
                return st, m
    return None


def three_root_cycle_pass(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start_state: dict,
    family: str,
    limits: dict,
    board: Leaderboard,
    mode: str = "pure",
    tag: str = "3cyc",
    deadline: float | None = None,
) -> tuple[dict, dict, dict, int]:
    """Exhaustive 3-root cyclic shift over ALL C(18,3)*2 = 1,632 triples (a->p[b], b->p[c], c->p[a]).
    Preserves group sizes, rules, M, and guard identically! Runs in ~9s/pass with shared_first_keys=True."""
    cur = reorder_columns_first(start_state, family) or copy.deepcopy(start_state)
    cur_mem = valid_samecol_state(space, cur, family)
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    if not is_admissible_d2(cur_mem, allow_wy=False):
        return cur, cur_mem, cur_met, total_evals
    cur_obj = track_objective(cur_met, limits, mode, pen_scale=2.5)

    for _pass in range(4):
        if deadline is not None and time.perf_counter() >= deadline:
            break
        p = cur["partition"]
        cands = []
        seen = {space.state_key(cur)}
        for a, b, c in itertools.combinations(range(18), 3):
            ga, gb, gc = p[a], p[b], p[c]
            if ga == gb or gb == gc or ga == gc:
                continue
            for na, nb, nc in ((gb, gc, ga), (gc, ga, gb)):
                st_p = list(p)
                st_p[a], st_p[b], st_p[c] = na, nb, nc
                st = {
                    "firstKeys": list(cur["firstKeys"]),
                    "groupKeys": [list(r) for r in cur["groupKeys"]],
                    "partition": st_p,
                }
                k = space.state_key(st)
                if k not in seen:
                    seen.add(k)
                    cands.append((st, cur_mem))
        if not cands:
            break
        best_o = cur_obj
        best_hit = None
        for start in range(0, len(cands), 1024):
            if deadline is not None and time.perf_counter() >= deadline:
                break
            chunk = cands[start : start + 1024]
            mets = cpu.eval_states(space, [c[0] for c in chunk], shared_first_keys=True)
            total_evals += len(chunk)
            record_chunk_elites(board, family, chunk, mets, limits, tag)
            bi = min(range(len(mets)), key=lambda i: track_objective(mets[i], limits, mode, pen_scale=2.5))
            bo = track_objective(mets[bi], limits, mode, pen_scale=2.5)
            if bo < best_o - 1e-9:
                best_o = bo
                best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
        if best_hit is not None:
            cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
            cur, cur_mem, cur_met, n_ev = custom_descent(
                space, gpu, cpu, cur, family, limits, board, mode=mode, max_rounds=4, include_retro_pairs=False, tag=f"{tag}_d", deadline=deadline
            )
            total_evals += n_ev
            cur_obj = track_objective(cur_met, limits, mode, pen_scale=2.5)
        else:
            break
    return cur, cur_mem, cur_met, total_evals


def record_chunk_elites(
    board: Leaderboard,
    family: str,
    chunk: list[tuple[dict, dict]],
    mets: list[dict],
    limits: dict,
    tag: str,
) -> None:
    """Fast elite-only recording into Leaderboard (avoids calling board.record on thousands of weak neighbors)."""
    if not chunk:
        return
    idxs = set()
    idxs.add(min(range(len(mets)), key=lambda i: mets[i]["cktV52"]))
    idxs.add(min(range(len(mets)), key=lambda i: mets[i]["doubledV52"]))
    lp_cand = [i for i, m in enumerate(mets) if is_lp_strict(m, limits)]
    if lp_cand:
        idxs.add(min(lp_cand, key=lambda i: mets[i]["cktV52"]))
    bal_cand = [i for i, m in enumerate(mets) if is_balanced(m, limits)]
    if bal_cand:
        idxs.add(min(bal_cand, key=lambda i: mets[i]["cktV52"]))
    ergo_cand = [i for i, m in enumerate(mets) if is_ergo_strict(m, limits)]
    if ergo_cand:
        idxs.add(min(ergo_cand, key=lambda i: mets[i]["cktV52"]))
    for i in idxs:
        board.record(family, chunk[i][0], chunk[i][1], mets[i], tag)


def custom_descent(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start_state: dict,
    family: str,
    limits: dict,
    board: Leaderboard,
    mode: str = "pure",
    ban_retro_p: bool = False,
    max_rounds: int = 8,
    include_retro_pairs: bool = True,
    tag: str = "desc",
    deadline: float | None = None,
) -> tuple[dict, dict, dict, int]:
    """Mode-aware exact coordinate descent (pure / lp / balanced / ergo) + GPU Pareto relabeling."""
    cur = reorder_columns_first(start_state, family) or copy.deepcopy(start_state)
    cur_mem = valid_samecol_state(space, cur, family)
    if not is_admissible_d2(cur_mem, allow_wy=False):
        return cur, cur_mem, cpu.eval_states(space, [cur])[0], 1
    cur_met = cpu.eval_states(space, [cur])[0]
    board.record(family, cur, cur_mem, cur_met, tag)
    cur_obj = track_objective(cur_met, limits, mode, pen_scale=2.5)
    total_evals = 1
    k_cols = len(COLUMN_FAMILIES[family])

    def time_up() -> bool:
        return deadline is not None and time.perf_counter() >= deadline

    for _rd in range(max_rounds):
        if time_up():
            break
        improved = False
        g_count = len(cur["groupKeys"][0])
        p = cur["partition"]
        gk = cur["groupKeys"]
        seen = {space.state_key(cur)}

        def add_c(st: dict, bucket: list):
            if ban_retro_p and has_retro_on_p(space, st):
                return
            m = valid_samecol_state(space, st, family)
            if not is_admissible_d2(m, allow_wy=False):
                return
            k = space.state_key(st)
            if k not in seen:
                seen.add(k)
                bucket.append((st, m))

        # A. Exhaustive rhyme + non-col key neighborhood
        rhyme_c = []
        counts = [p.count(g) for g in range(g_count)]
        for r_i in range(18):
            if counts[p[r_i]] <= 1:
                continue
            for tgt in range(g_count):
                if tgt != p[r_i]:
                    st = copy.deepcopy(cur)
                    st["partition"][r_i] = tgt
                    add_c(st, rhyme_c)
        for a, b in itertools.combinations(range(18), 2):
            if p[a] != p[b]:
                st = copy.deepcopy(cur)
                st["partition"][a], st["partition"][b] = st["partition"][b], st["partition"][a]
                add_c(st, rhyme_c)
        for g1, g2 in itertools.combinations(range(g_count), 2):
            st = copy.deepcopy(cur)
            st["partition"] = [g2 if x == g1 else (g1 if x == g2 else x) for x in p]
            add_c(st, rhyme_c)
        for g in range(k_cols, g_count):
            for r in range(3):
                for k_ch in TONE_REGIONS[r]:
                    if k_ch != gk[r][g]:
                        st = copy.deepcopy(cur)
                        st["groupKeys"][r][g] = k_ch
                        add_c(st, rhyme_c)
        for g1, g2 in itertools.combinations(range(k_cols, g_count), 2):
            for r in range(3):
                if gk[r][g1] != gk[r][g2]:
                    st = copy.deepcopy(cur)
                    st["groupKeys"][r][g1], st["groupKeys"][r][g2] = gk[r][g2], gk[r][g1]
                    add_c(st, rhyme_c)

        if rhyme_c and not time_up():
            mets = cpu.eval_states(space, [c[0] for c in rhyme_c], shared_first_keys=True)
            total_evals += len(rhyme_c)
            record_chunk_elites(board, family, rhyme_c, mets, limits, tag)
            bi = min(range(len(mets)), key=lambda i: track_objective(mets[i], limits, mode, pen_scale=2.5))
            bo = track_objective(mets[bi], limits, mode, pen_scale=2.5)
            if bo < cur_obj - 1e-9:
                cur, cur_mem, cur_met, cur_obj = rhyme_c[bi][0], rhyme_c[bi][1], mets[bi], bo
                improved = True

        if time_up():
            break

        # B. Exhaustive D<=2 onset neighborhood
        onset_c = []
        fk = cur["firstKeys"]
        for name in ("zh", "ch", "sh"):
            idx = space.atom_idx[name]
            for k_ch in SOUND_KEYS:
                if k_ch != fk[idx]:
                    st = copy.deepcopy(cur)
                    st["firstKeys"][idx] = k_ch
                    add_c(st, onset_c)
        for k_ch in SOUND_KEYS:
            if k_ch != fk[space.atom_idx["zero-A"]]:
                st = copy.deepcopy(cur)
                for n in ("A", "E", "O"):
                    st["firstKeys"][space.atom_idx["zero-" + n]] = k_ch
                add_c(st, onset_c)
        for idx in space.ordinary_indices:
            for k_ch in SOUND_KEYS:
                if k_ch != fk[idx]:
                    st = copy.deepcopy(cur)
                    st["firstKeys"][idx] = k_ch
                    add_c(st, onset_c)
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
                        add_c(st, onset_c)
        all_idx = space.ordinary_indices + [space.atom_idx[n] for n in ("zh", "ch", "sh")]
        for a, b in itertools.combinations(all_idx, 2):
            if fk[a] != fk[b]:
                st = copy.deepcopy(cur)
                st["firstKeys"][a], st["firstKeys"][b] = fk[b], fk[a]
                add_c(st, onset_c)

        if onset_c and not time_up():
            best_o = cur_obj
            best_hit = None
            for start in range(0, len(onset_c), 1024):
                if time_up():
                    break
                chunk = onset_c[start : start + 1024]
                mets = cpu.eval_states(space, [c[0] for c in chunk], shared_first_keys=False)
                total_evals += len(chunk)
                record_chunk_elites(board, family, chunk, mets, limits, tag)
                bi = min(range(len(mets)), key=lambda i: track_objective(mets[i], limits, mode, pen_scale=2.5))
                bo = track_objective(mets[bi], limits, mode, pen_scale=2.5)
                if bo < best_o - 1e-9:
                    best_o = bo
                    best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
            if best_hit is not None:
                cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                improved = True

        if time_up():
            break

        # C. RTX 3070 GPU Exhaustive Pareto Relabeling!
        g_hits, g_ev = gpu_pareto_relabel(gpu, cpu, space, cur, family, limits, board, tag=f"{tag}_gpu")
        total_evals += g_ev
        if mode in g_hits:
            st_g, m_g, met_g = g_hits[mode]
            go = track_objective(met_g, limits, mode, pen_scale=2.5)
            if go < cur_obj - 1e-9:
                cur, cur_mem, cur_met, cur_obj = st_g, m_g, met_g, go
                improved = True

        # D. Exhaustive paired (zh/ch/sh/AEO) moves when converged
        if not improved and include_retro_pairs and not time_up():
            pair_c = []
            specials = [space.atom_idx["zh"], space.atom_idx["ch"], space.atom_idx["sh"], -1]
            for s1, s2 in itertools.combinations(specials, 2):
                for k1 in SOUND_KEYS:
                    if ban_retro_p and s1 != -1 and k1 == "P":
                        continue
                    for k2 in SOUND_KEYS:
                        if ban_retro_p and s2 != -1 and k2 == "P":
                            continue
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
                        add_c(st, pair_c)
            if pair_c:
                best_o = cur_obj
                best_hit = None
                for start in range(0, len(pair_c), 1024):
                    if time_up():
                        break
                    chunk = pair_c[start : start + 1024]
                    mets = cpu.eval_states(space, [c[0] for c in chunk], shared_first_keys=False)
                    total_evals += len(chunk)
                    record_chunk_elites(board, family, chunk, mets, limits, tag)
                    bi = min(range(len(mets)), key=lambda i: track_objective(mets[i], limits, mode, pen_scale=2.5))
                    bo = track_objective(mets[bi], limits, mode, pen_scale=2.5)
                    if bo < best_o - 1e-9:
                        best_o = bo
                        best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
                if best_hit is not None:
                    cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                    improved = True

        if not improved:
            break
    return cur, cur_mem, cur_met, total_evals


def run_coarse_fine_sa(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    seed_state: dict,
    family: str,
    limits: dict,
    board: Leaderboard,
    rng: random.Random,
    deadline: float,
    mode: str = "pure",
    steps: int = 1600,
    allow_onset: bool = True,
    allow_g_jump: bool = False,
    allowed_gs: tuple[int, ...] = (9, 10),
    ban_retro_p: bool = False,
    tag: str = "sa",
) -> tuple[dict, dict, dict, int]:
    """Coarse-to-fine alternating SA: first 45% allows soft M<=23/D<=3 barrier crossing,
    last 55% cools strictly inside D<=2, M<=21/24, wy=0, followed by exact descent + GPU relabel."""
    cur = reorder_columns_first(seed_state, family) or copy.deepcopy(seed_state)
    cur_mem = valid_samecol_state(space, cur, family)
    if cur_mem is None:
        return cur, cur_mem, cpu.eval_states(space, [cur])[0], 1
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    board.record(family, cur, cur_mem, cur_met, tag)

    best_adm = (copy.deepcopy(cur), cur_mem, cur_met) if is_admissible_d2(cur_mem, allow_wy=False) else None
    best_adm_obj = track_objective(cur_met, limits, mode, pen_scale=2.5) if best_adm else 1e9

    def energy(mem: dict, met: dict, frac: float) -> float:
        base = track_objective(met, limits, mode, pen_scale=1.0 + 2.0 * frac)
        pen = 0.0
        if mem["d"] > 2:
            pen += (0.04 + 0.40 * frac) * (mem["d"] - 2)
        if mem["m"] > 21:
            pen += (0.02 + 0.25 * frac) * (mem["m"] - 21)
        if mem["guard"] > 24:
            pen += (0.02 + 0.25 * frac) * (mem["guard"] - 24)
        return base + pen

    cur_e = energy(cur_mem, cur_met, 0.0)
    t_hi, t_lo = 0.014, 0.00006
    batch_sz = 8
    did_mid_gpu = False

    step = 0
    while step < steps and time.perf_counter() < deadline:
        frac = step / max(1, steps)
        temp = t_hi * ((t_lo / t_hi) ** frac)
        soft = frac < 0.45
        # Mid-chain RTX 3070 GPU exhaustive relabeling at 50% to align fresh partitions!
        if not did_mid_gpu and frac >= 0.50 and is_admissible_d2(cur_mem, allow_wy=False):
            did_mid_gpu = True
            g_h, g_ev = gpu_pareto_relabel(gpu, cpu, space, cur, family, limits, board, tag=f"{tag}_midgpu", topk_pure=64, topk_aux=24)
            total_evals += g_ev
            if mode in g_h:
                st_g, m_g, met_g = g_h[mode]
                ge = energy(m_g, met_g, frac)
                if ge < cur_e - 1e-9:
                    cur, cur_mem, cur_met, cur_e = st_g, m_g, met_g, ge
                    ao = track_objective(met_g, limits, mode, pen_scale=2.5)
                    if ao < best_adm_obj - 1e-12:
                        best_adm_obj = ao
                        best_adm = (copy.deepcopy(st_g), m_g, met_g)
        # Propose a small batch of parallel neighbors for fast C++ evaluation, then Metropolis pick
        props = []
        for _ in range(batch_sz):
            res = mutate_d2_sa(
                space,
                cur,
                family,
                rng,
                allow_onset=allow_onset,
                allow_g_jump=allow_g_jump,
                allowed_gs=allowed_gs,
                ban_retro_p=ban_retro_p,
                soft_budget=soft,
            )
            if res is not None:
                props.append(res)
        if not props:
            step += batch_sz
            continue
        same_fk = all(p_st["firstKeys"] == cur["firstKeys"] for p_st, _ in props)
        mets = cpu.eval_states(space, [p_st for p_st, _ in props], shared_first_keys=same_fk)
        total_evals += len(props)

        # Record any admissible discoveries and perform Metropolis transition on best/random proposal
        cand_es = []
        for (p_st, p_m), p_met in zip(props, mets):
            if is_admissible_d2(p_m, allow_wy=False):
                board.record(family, p_st, p_m, p_met, tag)
                ao = track_objective(p_met, limits, mode, pen_scale=2.5)
                if ao < best_adm_obj - 1e-12:
                    best_adm_obj = ao
                    best_adm = (copy.deepcopy(p_st), p_m, p_met)
            cand_es.append(energy(p_m, p_met, frac))

        # Pick best candidate in mini-batch (greedy-assisted SA) with 65% prob, random with 35%
        pick_i = min(range(len(cand_es)), key=lambda i: cand_es[i]) if rng.random() < 0.65 else rng.randrange(len(cand_es))
        de = cand_es[pick_i] - cur_e
        if de < 0 or rng.random() < math.exp(-de / max(temp, 1e-9)):
            cur, cur_mem, cur_met = props[pick_i][0], props[pick_i][1], mets[pick_i]
            cur_e = cand_es[pick_i]

        # Re-anchor strictly into admissible basin when entering fine phase
        if not soft and not is_admissible_d2(cur_mem, allow_wy=False) and best_adm is not None:
            cur, cur_mem, cur_met = copy.deepcopy(best_adm[0]), best_adm[1], best_adm[2]
            cur_e = energy(cur_mem, cur_met, frac)

        step += batch_sz

    # Polish best admissible hit with exact descent + GPU relabeling
    if best_adm is not None and time.perf_counter() < deadline:
        st_p, m_p, met_p, n_ev = custom_descent(
            space,
            gpu,
            cpu,
            best_adm[0],
            family,
            limits,
            board,
            mode=mode,
            ban_retro_p=ban_retro_p,
            max_rounds=4,
            include_retro_pairs=False,
            tag=f"{tag}_desc",
            deadline=deadline,
        )
        total_evals += n_ev
        return st_p, m_p, met_p, total_evals
    return cur, cur_mem, cur_met, total_evals


def atomic_save(path: Path, payload: dict) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    os.replace(tmp, path)


def build_diverse_templates(
    space: Toned2121Space,
    base_state: dict,
    s3_families: dict,
    rng: random.Random,
) -> list[tuple[str, dict]]:
    """Build 6 structurally diverse G=10 and G=9 rhyme-partition templates to decouple onset screening."""
    templates = [("liandao_g10", copy.deepcopy(base_state))]
    for fam in ("vsplit5", "wsx4", "wsz4"):
        ent = s3_families.get(fam, {}).get("pure_d2_wy0")
        if ent and ent.get("state"):
            templates.append((f"s3_{fam}_g10", copy.deepcopy(ent["state"])))
    # Add 2 diverse G=9 templates (from vsplit5 and wsx4 merged down to G=9)
    if s3_families.get("vsplit5", {}).get("pure_d2_wy0"):
        st9_a = make_g_down_state(s3_families["vsplit5"]["pure_d2_wy0"]["state"], "vsplit5", 9, rng)
        templates.append(("vsplit5_g9_a", st9_a))
    if s3_families.get("wsx4", {}).get("pure_d2_wy0"):
        st9_b = make_g_down_state(s3_families["wsx4"]["pure_d2_wy0"]["state"], "wsx4", 9, rng)
        templates.append(("wsx4_g9_b", st9_b))
    return templates[:6]


def main():
    parser = argparse.ArgumentParser(description="Stage 4: 12-hour strictly serial deep exploration")
    parser.add_argument("--hours", type=float, default=12.0, help="Total serial wall-clock budget in hours")
    parser.add_argument("--phase", type=str, default="all", help="Phase to run: 1, 2, 3, 4, 5, or all")
    parser.add_argument("--budget-minutes", type=float, default=0.0, help="Override budget (minutes) for single-phase run")
    parser.add_argument("--families", type=str, default="vsplit5,wsx4,wsz4", help="Comma-separated families to run")
    parser.add_argument("--g-list", type=str, default="9,8", help="Comma-separated G values for Phase 2 (e.g. 9,8 or 9)")
    parser.add_argument("--p3-gs", type=str, default="9,10", help="Comma-separated allowed G values for Phase 3/4/5")
    parser.add_argument("--p4-modes", type=str, default="lp,balanced,ergo", help="Comma-separated Phase 4 modes")
    parser.add_argument("--smoke", action="store_true", help="Fast ~45s end-to-end smoke test of all 5 phases")
    parser.add_argument("--resume", action="store_true", help="Resume from existing Stage 4 checkpoint JSON")
    parser.add_argument(
        "--out",
        type=str,
        default=str(ROOT / "research/notes/2026-12-01-samecol-2121-stage4-serial12h.json"),
        help="Output/checkpoint JSON path",
    )
    args = parser.parse_args()

    set_below_normal_priority()
    out_path = Path(args.out)
    if args.smoke and args.out.endswith("stage4-serial12h.json"):
        out_path = ROOT / "research/.cache/samecol-2121/stage4-smoke.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)

    run_phases = {"1", "2", "3", "4", "5"} if args.phase == "all" else {p.strip() for p in args.phase.split(",")}
    active_fams = tuple(f.strip() for f in args.families.split(",") if f.strip() in FAMILIES_ALL)
    p2_g_list = tuple(int(x.strip()) for x in args.g_list.split(",") if x.strip())
    allowed_gs_345 = tuple(int(x.strip()) for x in args.p3_gs.split(",") if x.strip())
    p4_mode_set = {m.strip() for m in args.p4_modes.split(",") if m.strip()}

    total_budget_sec = 45.0 if args.smoke else args.hours * 3600.0
    # Phase weights: 1.5h / 2.5h / 3.5h / 2.5h / 2.0h = 12.0h
    p_fracs = (1.5 / 12.0, 2.5 / 12.0, 3.5 / 12.0, 2.5 / 12.0, 2.0 / 12.0)

    def phase_budget_sec(idx: int) -> float:
        if args.budget_minutes > 0 and args.phase != "all":
            return args.budget_minutes * 60.0 / max(1, len(run_phases))
        return total_budget_sec * p_fracs[idx]

    space = Toned2121Space()
    ev = ExactV52Evaluator()
    gpu = GpuQapRelabeler(ev)
    cpu = FastCpuV52Scorer(ev, max_threads=6)
    rng = random.Random(20261201)

    t_global = time.perf_counter()
    try:
        base_state = load_7e_baseline()
        base_m = ev.evaluate(space, base_state)
        limits = {k: base_m[k] for k in ("pinky", "rightPinky", "maxFinger", "sameFingerOther")}

        # Load Stage 3 champions as warm starting records
        s3_path = ROOT / "research/notes/2026-11-30-samecol-2121-d2-breakthrough.json"
        s3_data = json.loads(s3_path.read_text(encoding="utf8"))

        resume_data = None
        if args.resume and out_path.exists():
            resume_data = json.loads(out_path.read_text(encoding="utf8"))
            log(f"Resuming Stage 4 from {out_path} (completed phases: {resume_data.get('completedPhases', [])})")

        board = Leaderboard(space, limits, init_data=resume_data)
        completed_phases: list[str] = list(resume_data.get("completedPhases", [])) if resume_data else []
        total_evals = int(resume_data.get("totalEvals", 0)) if resume_data else 0
        onset_basins: dict[str, dict[str, list[dict]]] = (
            resume_data.get("onsetBasins", {}) if resume_data else {}
        )

        # Always seed leaderboard with Stage 3 verified champions so we strictly improve on them
        for fam in FAMILIES_ALL:
            for role, ent in s3_data["families"].get(fam, {}).items():
                if ent and ent.get("state"):
                    met = cpu.eval_states(space, [ent["state"]])[0]
                    mm = valid_samecol_state(space, ent["state"], fam)
                    board.record(fam, ent["state"], mm, met, f"s3_{role}")

        def checkpoint(note: str = ""):
            payload = {
                "version": "samecol-2121-stage4-serial12h-v1",
                "constraints": {"maxD": 2, "maxM": 21, "maxGuard": 24, "wy": 0, "allowedG": [8, 9, 10]},
                "budgetHours": round(total_budget_sec / 3600.0, 4),
                "elapsedSeconds": time.perf_counter() - t_global,
                "totalEvals": total_evals,
                "completedPhases": completed_phases,
                "lastNote": note,
                "baseline": {
                    "id": "CR-REF-7e650f7a4c",
                    "state": base_state,
                    "metrics": {k: v for k, v in base_m.items() if k != "tracks"},
                    "tracks": base_m["tracks"],
                },
                "families": board.families,
                "byG": board.by_g,
                "onsetBasins": onset_basins,
            }
            atomic_save(out_path, payload)

        log(
            f"Stage 4 START | budget={total_budget_sec/3600:.2f}h ({'SMOKE' if args.smoke else 'FULL'}) | "
            f"baseline={base_m['cktV52']:.6f}"
        )
        for fam in FAMILIES_MAIN:
            log(f"  seed [{fam}] {board.summary_line(fam)}")
        checkpoint("init")

        # =========================================================================
        # PHASE 1: Decoupled Exhaustive D<=2 Onset x Diverse G=9/10 Partition Screen
        # =========================================================================
        p1_budget = phase_budget_sec(0)
        p1_deadline = time.perf_counter() + p1_budget
        if "1" in run_phases and "phase1" not in completed_phases:
            log(f"=== PHASE 1 START (budget={p1_budget/60:.1f} min): Decoupled D<=2 Onset Screen ===")
            templates = build_diverse_templates(space, base_state, s3_data["families"], rng)
            if args.smoke:
                templates = templates[:2]
            all_onsets = generate_exhaustive_d2_onsets(space)
            # Also add explicit right-hand home (H/J/K/L/N/M) non-P-retroflex & AEO variants!
            extra_fks = []
            seen_fp = {tuple(fk) for _, fk in all_onsets}
            for o1, t1 in [("k", "R"), ("k", "C"), ("k", "P"), ("k", "F"), ("k", "X"), ("l", "P"), ("j", "P")]:
                for o2, t2 in [("p", "S"), ("s", "C"), ("l", "S"), ("h", "S"), ("j", "S"), ("n", "S"), ("m", "S"), ("p", "F"), ("p", "C")]:
                    if o1 == o2 or t1 == t2:
                        continue
                    k1 = space.atoms[space.atom_idx[o1]]["baselineKey"]
                    k2 = space.atoms[space.atom_idx[o2]]["baselineKey"]
                    if t1 == k2 or t2 == k1:
                        continue
                    for p_zh, p_ch, p_sh in itertools.permutations(("E", k1, k2)):
                        for aeo in ("C", "R", "N", "H", "S"):
                            fk = list(space.baseline_first)
                            fk[space.atom_idx[o1]] = t1
                            fk[space.atom_idx[o2]] = t2
                            fk[space.atom_idx["zh"]] = p_zh
                            fk[space.atom_idx["ch"]] = p_ch
                            fk[space.atom_idx["sh"]] = p_sh
                            for n in ("A", "E", "O"):
                                fk[space.atom_idx["zero-" + n]] = aeo
                            tfk = tuple(fk)
                            if tfk not in seen_fp:
                                seen_fp.add(tfk)
                                extra_fks.append((f"ex_{o1}>{t1}_{o2}>{t2}_{p_zh}{p_ch}{p_sh}_{aeo}", fk))
            all_onsets.extend(extra_fks)
            if args.smoke:
                all_onsets = all_onsets[:300]
            log(f"Phase 1: screening {len(all_onsets)} D<=2 onsets across {len(templates)} diverse G=9/10 templates...")

            # Accumulate best score per onset fingerprint across templates
            p1_screen_deadline = time.perf_counter() + p1_budget * 0.65
            best_by_fp: dict[str, tuple[float, str, list[str], dict, bool]] = {}
            for t_name, tmpl in templates:
                if time.perf_counter() >= p1_screen_deadline:
                    break
                cands = []
                for lbl, fk in all_onsets:
                    st = {
                        "firstKeys": fk,
                        "groupKeys": [list(r) for r in tmpl["groupKeys"]],
                        "partition": list(tmpl["partition"]),
                    }
                    cands.append((lbl, st))
                for start in range(0, len(cands), 2048):
                    if time.perf_counter() >= p1_screen_deadline:
                        break
                    chunk = cands[start : start + 2048]
                    mets = cpu.eval_states(space, [c[1] for c in chunk], shared_first_keys=False)
                    total_evals += len(chunk)
                    for (lbl, st), met in zip(chunk, mets):
                        fp = onset_fingerprint(st)
                        no_p = not has_retro_on_p(space, st)
                        sc_v = met["cktV52"]
                        prev = best_by_fp.get(fp)
                        if prev is None or sc_v < prev[0]:
                            best_by_fp[fp] = (sc_v, f"{t_name}|{lbl}", st["firstKeys"], st, no_p)
                log(f"  template [{t_name}] screened ({len(cands)} evals, unique fps={len(best_by_fp)})")

            ranked_all = sorted(best_by_fp.values(), key=lambda x: x[0])
            ranked_nop = [x for x in ranked_all if x[4]]
            # Deduplicate by (zh,ch,sh + moved ordinary pair) so we keep genuinely diverse basins!
            def coarse_sig(fk: list[str]) -> tuple:
                mv = tuple(sorted((i, fk[i]) for i in space.ordinary_indices if fk[i] != space.atoms[i]["baselineKey"]))
                ret = (fk[space.atom_idx["zh"]], fk[space.atom_idx["ch"]], fk[space.atom_idx["sh"]])
                return (mv, ret)

            def pick_diverse(ranked_list, k_pick: int):
                out_p = []
                seen_s = set()
                for item in ranked_list:
                    sg = coarse_sig(item[2])
                    if sg not in seen_s:
                        seen_s.add(sg)
                        out_p.append(item)
                        if len(out_p) >= k_pick:
                            break
                return out_p

            k_unres = 3 if args.smoke else 16
            k_nop = 3 if args.smoke else 16
            top_unres = pick_diverse(ranked_all, k_unres)
            top_nop = pick_diverse(ranked_nop, k_nop)
            log(f"Phase 1: GPU-relabeling {len(top_unres)} unrestricted + {len(top_nop)} no-P diverse onset basins...")

            onset_basins = {}
            for fam in active_fams:
                onset_basins[fam] = {"unrestricted": [], "no_p": []}
                s3_st = board.families[fam]["pure_d2_wy0"]["state"]
                for bucket_name, pool in (("unrestricted", top_unres), ("no_p", top_nop)):
                    seen_b = set()
                    for sc_v, lbl, fk, tmpl_st, _np in pool:
                        if time.perf_counter() >= p1_deadline:
                            break
                        best_rel = None
                        for ref_st in (tmpl_st, s3_st):
                            st_try = {
                                "firstKeys": list(fk),
                                "groupKeys": [list(r) for r in ref_st["groupKeys"]],
                                "partition": list(ref_st["partition"]),
                            }
                            g_hits, g_ev = gpu_pareto_relabel(
                                gpu, cpu, space, st_try, fam, limits, board, tag=f"p1_{bucket_name}", topk_pure=96, topk_aux=32
                            )
                            total_evals += g_ev
                            mode_k = "pure" if bucket_name == "unrestricted" else "balanced"
                            hit = g_hits.get(mode_k) or g_hits.get("pure")
                            if hit and (best_rel is None or hit[2]["cktV52"] < best_rel[2]["cktV52"]):
                                best_rel = hit
                        if best_rel is not None:
                            fp = onset_fingerprint(best_rel[0])
                            if fp not in seen_b:
                                seen_b.add(fp)
                                onset_basins[fam][bucket_name].append(
                                    {
                                        "label": lbl,
                                        "cktV52": best_rel[2]["cktV52"],
                                        "lp": best_rel[2]["pinky"],
                                        "rp": best_rel[2]["rightPinky"],
                                        "sfb": best_rel[2]["sameFingerOther"],
                                        "g": best_rel[1]["g"],
                                        "state": best_rel[0],
                                    }
                                )
                    onset_basins[fam][bucket_name].sort(key=lambda x: x["cktV52"])
                u_best = f"{onset_basins[fam]['unrestricted'][0]['cktV52']:.6f}" if onset_basins[fam]["unrestricted"] else "None"
                n_best = f"{onset_basins[fam]['no_p'][0]['cktV52']:.6f}" if onset_basins[fam]["no_p"] else "None"
                log(
                    f"  Phase 1 [{fam}] basins ready: unres={len(onset_basins[fam]['unrestricted'])}(best {u_best}), "
                    f"no_p={len(onset_basins[fam]['no_p'])}(best {n_best}) | {board.summary_line(fam)}"
                )
            completed_phases.append("phase1")
            checkpoint("phase1_done")

        # =========================================================================
        # PHASE 2: Dedicated G=9 & G=8 Exploration (serial across active_fams)
        # =========================================================================
        p2_budget = phase_budget_sec(1)
        if "2" in run_phases and "phase2" not in completed_phases:
            log(f"=== PHASE 2 START (budget={p2_budget/60:.1f} min): Dedicated G={p2_g_list} Exploration ===")
            raw_w = {"vsplit5": 55.0, "wsx4": 55.0, "wsz4": 40.0, "center4": 25.0}
            w_sum = sum(raw_w[f] for f in active_fams)
            g_weights = {9: 0.72, 8: 0.28, 10: 0.50}
            gw_sum = sum(g_weights.get(g, 0.5) for g in p2_g_list)
            for fam in active_fams:
                fam_sec = p2_budget * (raw_w[fam] / w_sum)
                f_deadline = time.perf_counter() + fam_sec
                log(f"  Phase 2 [{fam}] budget={fam_sec/60:.1f} min")
                base_seeds = [board.families[fam]["pure_d2_wy0"]["state"]]
                for b in onset_basins.get(fam, {}).get("unrestricted", [])[: (2 if args.smoke else 8)]:
                    base_seeds.append(b["state"])
                for b in onset_basins.get(fam, {}).get("no_p", [])[: (1 if args.smoke else 4)]:
                    base_seeds.append(b["state"])

                for target_g in p2_g_list:
                    g_share = g_weights.get(target_g, 0.5) / gw_sum
                    g_deadline = min(f_deadline, time.perf_counter() + fam_sec * g_share)
                    round_i = 0
                    while time.perf_counter() < g_deadline:
                        src = base_seeds[round_i % len(base_seeds)]
                        st_g = make_g_down_state(src, fam, target_g, rng)
                        if rng.random() < 0.35:
                            st_g = ruin_and_recreate_partition(
                                space, st_g, fam, rng, n_ruin=rng.randint(3, 6), allow_g_jump=False, allowed_gs=(target_g,)
                            ) or st_g
                        sa_steps = 48 if args.smoke else 1400
                        st_p, m_p, met_p, n_ev = run_coarse_fine_sa(
                            space,
                            gpu,
                            cpu,
                            st_g,
                            fam,
                            limits,
                            board,
                            rng,
                            deadline=g_deadline,
                            mode="pure",
                            steps=sa_steps,
                            allow_onset=True,
                            allow_g_jump=False,
                            allowed_gs=(target_g,),
                            ban_retro_p=False,
                            tag=f"p2_g{target_g}_r{round_i}",
                        )
                        total_evals += n_ev
                        if (
                            not args.smoke
                            and m_p is not None
                            and is_admissible_d2(m_p, allow_wy=False)
                            and time.perf_counter() < g_deadline - 20
                            and (board.by_g[fam][str(target_g)] is None or met_p["cktV52"] <= board.by_g[fam][str(target_g)]["metrics"]["cktV52"] + 0.008)
                        ):
                            st2, m2, met2, n_ev2 = two_root_exact_pass(space, gpu, cpu, st_p, fam, limits, ergo_weight=0.0)
                            total_evals += n_ev2
                            board.record(fam, st2, m2, met2, f"p2_g{target_g}_2r")
                        round_i += 1
                        if round_i % 3 == 0:
                            bg = board.by_g[fam][str(target_g)]
                            bg_s = f"{bg['metrics']['cktV52']:.6f}(M={bg['mem']['m']}/{bg['mem']['guard']})" if bg else "None"
                            log(f"    P2 [{fam} G={target_g}] rd={round_i} evals={total_evals} bestG={bg_s} | {board.summary_line(fam)}")
                            checkpoint(f"phase2_{fam}_g{target_g}_r{round_i}")
                        if args.smoke and round_i >= 1:
                            break
                checkpoint(f"phase2_{fam}_done")
            completed_phases.append("phase2")
            checkpoint("phase2_done")

        # =========================================================================
        # PHASE 3: Multi-Basin Deep Alternating SA + LNS Ruin-and-Recreate
        # =========================================================================
        p3_budget = phase_budget_sec(2)
        if "3" in run_phases and "phase3" not in completed_phases:
            log(f"=== PHASE 3 START (budget={p3_budget/60:.1f} min): Multi-Basin Deep SA + LNS (G={allowed_gs_345}) ===")
            raw_w = {"vsplit5": 85.0, "wsx4": 75.0, "wsz4": 50.0, "center4": 30.0}
            w_sum = sum(raw_w[f] for f in active_fams)
            allow_gj = len(allowed_gs_345) > 1
            for fam in active_fams:
                fam_sec = p3_budget * (raw_w[fam] / w_sum)
                f_deadline = time.perf_counter() + fam_sec
                basins = [board.families[fam]["pure_d2_wy0"]["state"]]
                if 9 in allowed_gs_345 and board.by_g[fam]["9"]:
                    basins.append(board.by_g[fam]["9"]["state"])
                for b in onset_basins.get(fam, {}).get("unrestricted", [])[: (2 if args.smoke else 10)]:
                    basins.append(b["state"])
                log(f"  Phase 3 [{fam}] budget={fam_sec/60:.1f} min | {len(basins)} diverse basins")

                rd = 0
                while time.perf_counter() < f_deadline:
                    # Mix 3 distinct escape operators so we truly explore NEW G=10 basins:
                    #   - 30% completely fresh random G=10, rules<=5 partition on Top-8 free-{K,P} onset basins
                    #   - 30% full non-column 5-triple topology reshake
                    #   - 40% large-neighborhood ruin-and-recreate (4-7 roots)
                    mode_pick = rd % 10
                    if mode_pick in (1, 4, 7) and 10 in allowed_gs_345:
                        fk_src = basins[rd % len(basins)]["firstKeys"]
                        perturbed = make_fresh_g10_state(space, fk_src, fam, rng) or basins[rd % len(basins)]
                        g_h, g_ev = gpu_pareto_relabel(gpu, cpu, space, perturbed, fam, limits, board, tag=f"p3_fresh_r{rd}", topk_pure=64, topk_aux=16)
                        total_evals += g_ev
                        if "pure" in g_h:
                            perturbed = g_h["pure"][0]
                        sa_steps = 48 if args.smoke else 3600
                    elif mode_pick in (2, 5, 8):
                        seed = board.families[fam]["pure_d2_wy0"]["state"] if rd % 2 == 0 else basins[rd % len(basins)]
                        perturbed = shake_noncol_topology(space, seed, fam, rng) or seed
                        sa_steps = 48 if args.smoke else 3200
                    else:
                        seed = board.families[fam]["pure_d2_wy0"]["state"] if rd % 4 == 0 else basins[rd % len(basins)]
                        n_ruin = rng.randint(4, 7)
                        perturbed = ruin_and_recreate_partition(
                            space, seed, fam, rng, n_ruin=n_ruin, allow_g_jump=allow_gj, allowed_gs=allowed_gs_345
                        ) or seed
                        sa_steps = 48 if args.smoke else 3200
                    st_p, m_p, met_p, n_ev = run_coarse_fine_sa(
                        space,
                        gpu,
                        cpu,
                        perturbed,
                        fam,
                        limits,
                        board,
                        rng,
                        deadline=f_deadline,
                        mode="pure",
                        steps=sa_steps,
                        allow_onset=True,
                        allow_g_jump=allow_gj,
                        allowed_gs=allowed_gs_345,
                        ban_retro_p=False,
                        tag=f"p3_r{rd}",
                    )
                    total_evals += n_ev
                    if (
                        not args.smoke
                        and m_p is not None
                        and is_admissible_d2(m_p, allow_wy=False)
                        and time.perf_counter() < f_deadline - 25
                        and met_p["cktV52"] <= board.families[fam]["pure_d2_wy0"]["metrics"]["cktV52"] + 0.015
                    ):
                        st2, m2, met2, n_ev2 = two_root_exact_pass(space, gpu, cpu, st_p, fam, limits, ergo_weight=0.0)
                        total_evals += n_ev2
                        board.record(fam, st2, m2, met2, f"p3_r{rd}_2r")
                        st3, m3, met3, n_ev3 = two_step_rhyme_polish(space, gpu, cpu, st2, fam, limits, ergo_weight=0.0)
                        total_evals += n_ev3
                        board.record(fam, st3, m3, met3, f"p3_r{rd}_2s")
                    rd += 1
                    if rd % 2 == 0:
                        log(f"    P3 [{fam}] rd={rd} last={met_p['cktV52']:.6f} evals={total_evals} | {board.summary_line(fam)}")
                        checkpoint(f"phase3_{fam}_r{rd}")
                    if args.smoke and rd >= 1:
                        break
                checkpoint(f"phase3_{fam}_done")
            completed_phases.append("phase3")
            checkpoint("phase3_done")

        # =========================================================================
        # PHASE 4: Dedicated Pareto Ergonomics Frontier Sprint (lp / balanced / ergo)
        # =========================================================================
        p4_budget = phase_budget_sec(3)
        if "4" in run_phases and "phase4" not in completed_phases:
            log(f"=== PHASE 4 START (budget={p4_budget/60:.1f} min): Pareto Ergonomics ({sorted(p4_mode_set)}) ===")
            raw_w = {"vsplit5": 60.0, "wsx4": 60.0, "wsz4": 30.0, "center4": 25.0}
            w_sum = sum(raw_w[f] for f in active_fams)
            allow_gj = len(allowed_gs_345) > 1
            for fam in active_fams:
                f_budget = p4_budget * (raw_w[fam] / w_sum)
                log(f"  Phase 4 [{fam}] budget={f_budget/60:.1f} min")
                all_sub = [("lp", 0.35, False), ("balanced", 0.35, False), ("ergo", 0.30, True)]
                sub_tracks = [s for s in all_sub if s[0] in p4_mode_set]
                sh_sum = sum(s[1] for s in sub_tracks) or 1.0
                for mode, share, ban_p in sub_tracks:
                    t_deadline = time.perf_counter() + f_budget * (share / sh_sum)
                    seeds = []
                    if mode == "lp":
                        if board.families[fam]["lpStrict_d2_wy0"]:
                            seeds.append(board.families[fam]["lpStrict_d2_wy0"]["state"])
                        seeds.append(board.families[fam]["pure_d2_wy0"]["state"])
                        if 9 in allowed_gs_345 and board.by_g[fam]["9"]:
                            seeds.append(board.by_g[fam]["9"]["state"])
                    elif mode == "balanced":
                        if board.families[fam]["balanced_d2_wy0"]:
                            seeds.append(board.families[fam]["balanced_d2_wy0"]["state"])
                        for b in onset_basins.get(fam, {}).get("unrestricted", []):
                            if b.get("rp", 1.0) <= 0.066:
                                seeds.append(b["state"])
                        for b in onset_basins.get(fam, {}).get("no_p", [])[: (2 if args.smoke else 4)]:
                            seeds.append(b["state"])
                        if not seeds:
                            seeds.append(board.families[fam]["pure_d2_wy0"]["state"])
                    else:
                        if board.families[fam]["ergoStrict_d2_wy0"]:
                            seeds.append(board.families[fam]["ergoStrict_d2_wy0"]["state"])
                        for b in onset_basins.get(fam, {}).get("no_p", [])[: (2 if args.smoke else 10)]:
                            seeds.append(b["state"])
                        if not seeds:
                            seeds.append(base_state)

                    rd = 0
                    while time.perf_counter() < t_deadline:
                        src = seeds[rd % len(seeds)]
                        pert = (
                            ruin_and_recreate_partition(
                                space, src, fam, rng, n_ruin=rng.randint(3, 5), allow_g_jump=allow_gj, allowed_gs=allowed_gs_345
                            )
                            if rd > 0
                            else src
                        ) or src
                        sa_steps = 48 if args.smoke else 1400
                        st_p, m_p, met_p, n_ev = run_coarse_fine_sa(
                            space,
                            gpu,
                            cpu,
                            pert,
                            fam,
                            limits,
                            board,
                            rng,
                            deadline=t_deadline,
                            mode=mode,
                            steps=sa_steps,
                            allow_onset=True,
                            allow_g_jump=allow_gj,
                            allowed_gs=allowed_gs_345,
                            ban_retro_p=ban_p,
                            tag=f"p4_{mode}_r{rd}",
                        )
                        total_evals += n_ev
                        rd += 1
                        if rd % 2 == 0:
                            log(f"    P4 [{fam} {mode}] rd={rd} evals={total_evals} | {board.summary_line(fam)}")
                            checkpoint(f"phase4_{fam}_{mode}_r{rd}")
                        if args.smoke and rd >= 1:
                            break
                checkpoint(f"phase4_{fam}_done")
            completed_phases.append("phase4")
            checkpoint("phase4_done")

        # =========================================================================
        # PHASE 5: Grand Finals Cross-Pollination + Ultra-Deep ILS + GPU Top-512 Polish
        # =========================================================================
        p5_budget = phase_budget_sec(4)
        if "5" in run_phases and "phase5" not in completed_phases:
            log(f"=== PHASE 5 START (budget={p5_budget/60:.1f} min): Grand Finals Cross-Pollination & Polish ===")
            p5_fams = FAMILIES_ALL if args.phase == "all" else active_fams
            raw_w = {"vsplit5": 45.0, "wsx4": 40.0, "wsz4": 25.0, "center4": 10.0}
            w_sum = sum(raw_w[f] for f in p5_fams)
            allow_gj = len(allowed_gs_345) > 1
            for fam in p5_fams:
                fam_sec = p5_budget * (raw_w[fam] / w_sum)
                f_deadline = time.perf_counter() + fam_sec
                cross_seeds = []
                for src_f in FAMILIES_ALL:
                    for tr in ("pure_d2_wy0", "lpStrict_d2_wy0", "balanced_d2_wy0", "ergoStrict_d2_wy0"):
                        ent = board.families[src_f].get(tr)
                        if ent and ent.get("state"):
                            cross_seeds.append(ent["state"])
                    for gs in ("9", "10"):
                        ent = board.by_g[src_f].get(gs)
                        if ent and ent.get("state"):
                            cross_seeds.append(ent["state"])
                uniq_cross = []
                seen_k = set()
                for st in cross_seeds:
                    k = space.state_key(st)
                    if k not in seen_k:
                        seen_k.add(k)
                        uniq_cross.append(st)

                log(f"  Phase 5 [{fam}] cross-pollinating {len(uniq_cross)} elites (budget={fam_sec/60:.1f} min)")
                for st in uniq_cross:
                    if time.perf_counter() >= f_deadline:
                        break
                    _, g_ev = gpu_pareto_relabel(
                        gpu, cpu, space, st, fam, limits, board, tag="p5_xpoll", topk_pure=(64 if args.smoke else 512), topk_aux=96
                    )
                    total_evals += g_ev

                # Surgical pass 1: Exhaustive 3-root cyclic shift + 2-root + 2-step + GPU Top-512 on EVERY track champion!
                track_specs = [
                    ("pure", "pure_d2_wy0", False, 0.0),
                    ("lp", "lpStrict_d2_wy0", False, 2.5),
                    ("balanced", "balanced_d2_wy0", False, 2.5),
                    ("ergo", "ergoStrict_d2_wy0", True, 3.0),
                ]
                for mode, tr_key, ban_p, ew in track_specs:
                    if time.perf_counter() >= f_deadline:
                        break
                    ent = board.families[fam].get(tr_key)
                    if not ent or not ent.get("state"):
                        continue
                    src_st = ent["state"]
                    st_c, m_c, met_c, n_ev_c = three_root_cycle_pass(
                        space, gpu, cpu, src_st, fam, limits, board, mode=mode, tag=f"p5_3cyc_{mode}", deadline=f_deadline
                    )
                    total_evals += n_ev_c
                    if not args.smoke and time.perf_counter() < f_deadline - 20:
                        st_d, m_d, met_d, n_ev_d = custom_descent(
                            space, gpu, cpu, st_c, fam, limits, board, mode=mode, ban_retro_p=ban_p, max_rounds=6, include_retro_pairs=True, tag=f"p5_sdesc_{mode}", deadline=f_deadline
                        )
                        total_evals += n_ev_d
                        if mode in ("pure", "ergo"):
                            st2, m2, met2, n_ev2 = two_root_exact_pass(space, gpu, cpu, st_d, fam, limits, ergo_weight=ew)
                            total_evals += n_ev2
                            board.record(fam, st2, m2, met2, f"p5_2r_{mode}")
                            st3, m3, met3, n_ev3 = two_step_rhyme_polish(space, gpu, cpu, st2, fam, limits, ergo_weight=ew)
                            total_evals += n_ev3
                            board.record(fam, st3, m3, met3, f"p5_2s_{mode}")
                            _, g_ev = gpu_pareto_relabel(
                                gpu, cpu, space, st3, fam, limits, board, tag=f"p5_gpu512_{mode}", topk_pure=512, topk_aux=128
                            )
                            total_evals += g_ev
                log(f"    P5 [{fam}] surgical pass done evals={total_evals} | {board.summary_line(fam)}")
                checkpoint(f"phase5_{fam}_surgical")

                # Surgical pass 2: Targeted ILS + 3-root cyclic + 2-root across pure / lp / balanced until deadline
                rd = 0
                mode_cycle = ("pure", "balanced", "lp", "pure", "balanced", "ergo")
                while time.perf_counter() < f_deadline:
                    mode = mode_cycle[rd % len(mode_cycle)]
                    tr_map = {
                        "pure": "pure_d2_wy0",
                        "lp": "lpStrict_d2_wy0",
                        "balanced": "balanced_d2_wy0",
                        "ergo": "ergoStrict_d2_wy0",
                    }
                    base_ent = board.families[fam].get(tr_map[mode]) or board.families[fam]["pure_d2_wy0"]
                    src = base_ent["state"]
                    ban_p = mode == "ergo"
                    cand = ruin_and_recreate_partition(
                        space, src, fam, rng, n_ruin=rng.randint(2, 4), allow_g_jump=(mode != "pure" and allow_gj), allowed_gs=((10,) if mode == "pure" else allowed_gs_345)
                    ) or src
                    st_d, m_d, met_d, n_ev = custom_descent(
                        space, gpu, cpu, cand, fam, limits, board, mode=mode, ban_retro_p=ban_p, max_rounds=6, include_retro_pairs=(rd % 2 == 0), tag=f"p5_ils{rd}_{mode}", deadline=f_deadline
                    )
                    total_evals += n_ev
                    if not args.smoke and time.perf_counter() < f_deadline - 20:
                        st_c, m_c, met_c, n_ev_c = three_root_cycle_pass(
                            space, gpu, cpu, st_d, fam, limits, board, mode=mode, tag=f"p5_ils{rd}_3cyc", deadline=f_deadline
                        )
                        total_evals += n_ev_c
                        if mode == "pure" and met_c["cktV52"] <= board.families[fam]["pure_d2_wy0"]["metrics"]["cktV52"] + 0.010:
                            st2, m2, met2, n_ev2 = two_root_exact_pass(space, gpu, cpu, st_c, fam, limits, ergo_weight=0.0)
                            total_evals += n_ev2
                            board.record(fam, st2, m2, met2, f"p5_ils{rd}_2r")
                            st3, m3, met3, n_ev3 = two_step_rhyme_polish(space, gpu, cpu, st2, fam, limits, ergo_weight=0.0)
                            total_evals += n_ev3
                            board.record(fam, st3, m3, met3, f"p5_ils{rd}_2s")
                            _, g_ev = gpu_pareto_relabel(
                                gpu, cpu, space, st3, fam, limits, board, tag=f"p5_ils{rd}_gpu512", topk_pure=512, topk_aux=128
                            )
                            total_evals += g_ev
                    rd += 1
                    if rd % 2 == 0:
                        log(f"    P5 [{fam}] rd={rd} mode={mode} evals={total_evals} | {board.summary_line(fam)}")
                        checkpoint(f"phase5_{fam}_r{rd}")
                    if args.smoke and rd >= 1:
                        break
                checkpoint(f"phase5_{fam}_done")
            completed_phases.append("phase5")

        # Final exact Numba cross-check of EVERY saved finalist!
        log("=== FINAL EXACT NUMBA VERIFICATION ===")
        max_diff = 0.0
        for fam in FAMILIES_ALL:
            for tr in TRACK_NAMES:
                ent = board.families[fam][tr]
                if ent is None:
                    continue
                exact = ev.evaluate(space, ent["state"])
                diff = abs(exact["cktV52"] - ent["metrics"]["cktV52"])
                max_diff = max(max_diff, diff)
                assert diff < 1e-11, f"Mismatch on {fam}:{tr}: {diff}"
                ent["metrics"] = {k: v for k, v in exact.items() if k != "tracks"}
                ent["tracks"] = exact["tracks"]
        log(f"ALL STAGE 4 FINALISTS EXACTLY VERIFIED BY NUMBA (max_diff={max_diff:.2e})!")
        for fam in FAMILIES_ALL:
            log(f"  FINAL [{fam}] {board.summary_line(fam)}")
        checkpoint("completed")
    finally:
        cpu.close()
        gpu.close()


if __name__ == "__main__":
    main()
