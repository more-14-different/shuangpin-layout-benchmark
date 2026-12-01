"""Dedicated Sibling Explorer for 5-column vsplit5 under the EXACT same ultra-low-memory
contract as `vsplit5_g9_lowM_5col`:
  - 5 full vertical columns: WSZ, EDX, RFC, TGB, YHN
  - M_lower <= 18, M_guard <= 22, D <= 2, wy = 0, carriers = 1
  - Exact same tone rows (QWERTYP / SDFGHJKL / ZXCBNM) & AVUIO/IVUAO (42310) 21/231/14 policy.

Searches 8 distinct sibling tracks strictly serially (resource-friendly: 6 CPU threads,
BELOW_NORMAL_PRIORITY_CLASS, RTX 3070 thermal guard):
  1. pure_m18      : Pure CKT v5.2 champion at M<=18/22 (target: beat 9.127114)
  2. lp_m18        : Low left-pinky (lp <= 9.05%) at M<=18/22 (beat liandao 9.1323!)
  3. balanced_m18  : Low right-pinky balanced (lp<=9.50%, rp<=6.50%, mf<=27.83%, sfb<=6.50%)
  4. sfb_m18       : Low same-finger (sfb <= 5.78%, matching/beating liandao!)
  5. dbl_m18       : Best doubledV52 at M<=18/22 (improve 8.8860 toward 8.8616)
  6. ergoStrict_m18: All 4 ergonomics strictly <= liandao at M<=18/22
  7. d1_m18        : Ultra-low initial displacement D <= 1 at M<=18/22 (allows guard=21 or 1 skipped pinky key!)
  8. m17_ultra     : Even lower memory M <= 17, guard <= 22 (rules <= 4 or D <= 1)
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
from samecol_d2_search import is_ergo_strict

FAMILY = "vsplit5"
K_COLS = len(COLUMN_FAMILIES[FAMILY])  # 5
TRACKS = (
    "pure_m18",
    "lp_m18",
    "balanced_m18",
    "sfb_m18",
    "dbl_m18",
    "ergoStrict_m18",
    "d1_m18",
    "m17_ultra",
)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def is_admissible_m18(mem: dict | None, max_m: int = 18, max_guard: int = 22, max_d: int = 2) -> bool:
    if mem is None:
        return False
    return (
        mem["m"] <= max_m
        and mem["guard"] <= max_guard
        and mem["d"] <= max_d
        and mem["wy"] == 0
        and mem["carriers"] == 1
    )


def has_retro_on_p(space: Toned2121Space, state: dict) -> bool:
    fk = state["firstKeys"]
    return any(fk[space.atom_idx[n]] == "P" for n in ("zh", "ch", "sh"))


def mode_objective(met: dict, mem: dict, limits: dict, mode: str, scale: float = 2.5) -> float:
    base = met["cktV52"]
    if mode == "pure":
        return base
    if mode == "lp":
        ex = max(0.0, met["pinky"] - 0.09035)
        return base + scale * (8.0 * ex + 40.0 * ex * ex)
    if mode == "balanced":
        p_lp = max(0.0, met["pinky"] - 0.0950)
        p_rp = max(0.0, met["rightPinky"] - 0.0650)
        p_mf = max(0.0, met["maxFinger"] - limits["maxFinger"])
        p_sf = max(0.0, met["sameFingerOther"] - 0.0650)
        return base + scale * (5.0 * p_lp + 6.0 * p_rp + 2.0 * p_mf + 4.0 * p_sf)
    if mode == "sfb":
        ex = max(0.0, met["sameFingerOther"] - limits["sameFingerOther"])
        return base + scale * (10.0 * ex + 50.0 * ex * ex)
    if mode == "dbl":
        return met["doubledV52"] + 0.08 * max(0.0, met["cktV52"] - 9.145)
    if mode == "ergo":
        p_lp = max(0.0, met["pinky"] - limits["pinky"])
        p_rp = max(0.0, met["rightPinky"] - limits["rightPinky"])
        p_mf = max(0.0, met["maxFinger"] - limits["maxFinger"])
        p_sf = max(0.0, met["sameFingerOther"] - limits["sameFingerOther"])
        return base + scale * (6.0 * p_lp + 6.0 * p_rp + 3.0 * p_mf + 5.0 * p_sf)
    if mode == "d1":
        return base + 0.30 * max(0, mem["d"] - 1)
    if mode == "m17":
        return base + 0.25 * max(0, mem["m"] - 17)
    return base


class SiblingBoard:
    def __init__(self, space: Toned2121Space, limits: dict):
        self.space = space
        self.limits = limits
        self.best: dict[str, dict | None] = {t: None for t in TRACKS}

    def record(self, state: dict, mem: dict | None, met: dict, tag: str) -> None:
        if not is_admissible_m18(mem):
            return
        reord = reorder_columns_first(state, FAMILY)
        if reord is None:
            return
        mm = valid_samecol_state(self.space, reord, FAMILY)
        if not is_admissible_m18(mm):
            return
        full_met = dict(mm)
        full_met.update(met)
        ent = {
            "key": self.space.state_key(reord),
            "tag": tag,
            "mem": mm,
            "metrics": full_met,
            "state": copy.deepcopy(reord),
        }

        def upd(tr: str, score_key: str = "cktV52"):
            cur = self.best[tr]
            if cur is None or full_met[score_key] < cur["metrics"][score_key] - 1e-12:
                self.best[tr] = copy.deepcopy(ent)

        upd("pure_m18")
        upd("dbl_m18", "doubledV52")
        if full_met["pinky"] <= 0.0906:
            upd("lp_m18")
        if (
            full_met["pinky"] <= 0.0950
            and full_met["rightPinky"] <= 0.0650
            and full_met["maxFinger"] <= self.limits["maxFinger"] + 1e-12
            and full_met["sameFingerOther"] <= 0.0650
        ):
            upd("balanced_m18")
        if full_met["sameFingerOther"] <= self.limits["sameFingerOther"] + 1e-12:
            upd("sfb_m18")
        if is_ergo_strict(full_met, self.limits):
            upd("ergoStrict_m18")
        if mm["d"] <= 1:
            upd("d1_m18")
        if mm["m"] <= 17:
            upd("m17_ultra")

    def summary(self) -> str:
        def f(tr: str, key: str = "cktV52") -> str:
            e = self.best[tr]
            return f"{e['metrics'][key]:.5f}(M{e['mem']['m']}D{e['mem']['d']})" if e else "None"
        return (
            f"pure={f('pure_m18')} lp={f('lp_m18')} bal={f('balanced_m18')} sfb={f('sfb_m18')} "
            f"dbl={f('dbl_m18','doubledV52')} ergo={f('ergoStrict_m18')} d1={f('d1_m18')} m17={f('m17_ultra')}"
        )


def record_elites(board: SiblingBoard, chunk: list[tuple[dict, dict]], mets: list[dict], limits: dict, tag: str):
    if not chunk:
        return
    idxs = set()
    idxs.add(min(range(len(mets)), key=lambda i: mets[i]["cktV52"]))
    idxs.add(min(range(len(mets)), key=lambda i: mets[i]["doubledV52"]))
    for cond in (
        lambda i: mets[i]["pinky"] <= 0.0906,
        lambda i: mets[i]["pinky"] <= 0.0950 and mets[i]["rightPinky"] <= 0.0650 and mets[i]["sameFingerOther"] <= 0.0650,
        lambda i: mets[i]["sameFingerOther"] <= limits["sameFingerOther"] + 1e-12,
        lambda i: is_ergo_strict(mets[i], limits),
        lambda i: chunk[i][1]["d"] <= 1,
        lambda i: chunk[i][1]["m"] <= 17,
    ):
        cand = [i for i in range(len(mets)) if cond(i)]
        if cand:
            idxs.add(min(cand, key=lambda i: mets[i]["cktV52"]))
    for i in idxs:
        board.record(chunk[i][0], chunk[i][1], mets[i], tag)


def gpu_pareto_m18(
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    space: Toned2121Space,
    state: dict,
    limits: dict,
    board: SiblingBoard,
    tag: str,
    topk: int = 160,
    topk_aux: int = 48,
) -> tuple[dict[str, tuple[dict, dict, dict]], int]:
    perms = enumerate_family_perms(state, FAMILY)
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

    all_i = np.arange(n_total)
    add_top(all_i, qap[:, 0], topk)
    add_top(all_i, qap[:, 1], max(48, topk_aux))
    for mask in (
        qap[:, 2] <= 0.0920,
        (qap[:, 2] <= 0.0970) & (qap[:, 3] <= 0.0670) & (qap[:, 5] <= 0.0660),
        qap[:, 5] <= limits["sameFingerOther"] + 0.002,
        (qap[:, 2] <= limits["pinky"] + 0.004) & (qap[:, 3] <= limits["rightPinky"] + 0.004) & (qap[:, 5] <= limits["sameFingerOther"] + 1e-12),
    ):
        if np.any(mask):
            si = np.flatnonzero(mask)
            add_top(si, qap[si, 0], topk_aux)

    picked = sorted(pick)
    cands = [apply_perm_to_state(state, perms[i]) for i in picked]
    mets = cpu.eval_states(space, cands, shared_first_keys=True)
    best_by: dict[str, tuple[dict, dict, dict]] = {}
    for st_c, met in zip(cands, mets):
        reord = reorder_columns_first(st_c, FAMILY)
        if reord is None:
            continue
        mm = valid_samecol_state(space, reord, FAMILY)
        if not is_admissible_m18(mm):
            continue
        board.record(reord, mm, met, tag)
        for mode in ("pure", "lp", "balanced", "sfb", "dbl", "ergo", "d1", "m17"):
            v = mode_objective(met, mm, limits, mode)
            prev = best_by.get(mode)
            if prev is None or v < mode_objective(prev[2], prev[1], limits, mode) - 1e-12:
                best_by[mode] = (reord, mm, met)
    return best_by, len(cands)


def descent_m18(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start_state: dict,
    limits: dict,
    board: SiblingBoard,
    mode: str,
    max_d: int = 2,
    max_m: int = 18,
    ban_retro_p: bool = False,
    max_rounds: int = 6,
    include_retro_pairs: bool = False,
    deadline: float | None = None,
    tag: str = "desc",
) -> tuple[dict, dict, dict, int]:
    cur = reorder_columns_first(start_state, FAMILY) or copy.deepcopy(start_state)
    cur_mem = valid_samecol_state(space, cur, FAMILY)
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    if not is_admissible_m18(cur_mem, max_m=max_m, max_d=max_d):
        return cur, cur_mem, cur_met, total_evals
    board.record(cur, cur_mem, cur_met, tag)
    cur_obj = mode_objective(cur_met, cur_mem, limits, mode)

    def t_up() -> bool:
        return deadline is not None and time.perf_counter() >= deadline

    for _rd in range(max_rounds):
        if t_up():
            break
        improved = False
        g_count = len(cur["groupKeys"][0])
        p = cur["partition"]
        gk = cur["groupKeys"]
        seen = {space.state_key(cur)}

        def add_c(st: dict, bucket: list):
            if ban_retro_p and has_retro_on_p(space, st):
                return
            m = valid_samecol_state(space, st, FAMILY)
            if not is_admissible_m18(m, max_m=max_m, max_d=max_d):
                return
            k = space.state_key(st)
            if k not in seen:
                seen.add(k)
                bucket.append((st, m))

        # A. Exhaustive rhyme + non-col key neighborhood
        rc = []
        counts = [p.count(g) for g in range(g_count)]
        for r_i in range(18):
            if counts[p[r_i]] <= 1:
                continue
            for tgt in range(g_count):
                if tgt != p[r_i]:
                    st = copy.deepcopy(cur)
                    st["partition"][r_i] = tgt
                    add_c(st, rc)
        for a, b in itertools.combinations(range(18), 2):
            if p[a] != p[b]:
                st = copy.deepcopy(cur)
                st["partition"][a], st["partition"][b] = st["partition"][b], st["partition"][a]
                add_c(st, rc)
        for g1, g2 in itertools.combinations(range(g_count), 2):
            st = copy.deepcopy(cur)
            st["partition"] = [g2 if x == g1 else (g1 if x == g2 else x) for x in p]
            add_c(st, rc)
        for g in range(K_COLS, g_count):
            for r in range(3):
                for k_ch in TONE_REGIONS[r]:
                    if k_ch != gk[r][g]:
                        st = copy.deepcopy(cur)
                        st["groupKeys"][r][g] = k_ch
                        add_c(st, rc)
        for g1, g2 in itertools.combinations(range(K_COLS, g_count), 2):
            for r in range(3):
                if gk[r][g1] != gk[r][g2]:
                    st = copy.deepcopy(cur)
                    st["groupKeys"][r][g1], st["groupKeys"][r][g2] = gk[r][g2], gk[r][g1]
                    add_c(st, rc)

        if rc and not t_up():
            mets = cpu.eval_states(space, [c[0] for c in rc], shared_first_keys=True)
            total_evals += len(rc)
            record_elites(board, rc, mets, limits, tag)
            bi = min(range(len(mets)), key=lambda i: mode_objective(mets[i], rc[i][1], limits, mode))
            bo = mode_objective(mets[bi], rc[bi][1], limits, mode)
            if bo < cur_obj - 1e-9:
                cur, cur_mem, cur_met, cur_obj = rc[bi][0], rc[bi][1], mets[bi], bo
                improved = True

        if t_up():
            break

        # B. Exhaustive onset neighborhood (within max_d)
        oc = []
        fk = cur["firstKeys"]
        for name in ("zh", "ch", "sh"):
            idx = space.atom_idx[name]
            for k_ch in SOUND_KEYS:
                if k_ch != fk[idx]:
                    st = copy.deepcopy(cur)
                    st["firstKeys"][idx] = k_ch
                    add_c(st, oc)
        for k_ch in SOUND_KEYS:
            if k_ch != fk[space.atom_idx["zero-A"]]:
                st = copy.deepcopy(cur)
                for n in ("A", "E", "O"):
                    st["firstKeys"][space.atom_idx["zero-" + n]] = k_ch
                add_c(st, oc)
        for idx in space.ordinary_indices:
            for k_ch in SOUND_KEYS:
                if k_ch != fk[idx]:
                    st = copy.deepcopy(cur)
                    st["firstKeys"][idx] = k_ch
                    add_c(st, oc)
        moved = [i for i in space.ordinary_indices if fk[i] != space.atoms[i]["baselineKey"]]
        unmoved = [i for i in space.ordinary_indices if fk[i] == space.atoms[i]["baselineKey"]]
        for i_r in moved:
            for i_n in unmoved:
                bk = space.atoms[i_n]["baselineKey"]
                for k_ch in SOUND_KEYS:
                    if k_ch != bk:
                        st = copy.deepcopy(cur)
                        st["firstKeys"][i_r] = space.atoms[i_r]["baselineKey"]
                        st["firstKeys"][i_n] = k_ch
                        add_c(st, oc)
        all_idx = space.ordinary_indices + [space.atom_idx[n] for n in ("zh", "ch", "sh")]
        for a, b in itertools.combinations(all_idx, 2):
            if fk[a] != fk[b]:
                st = copy.deepcopy(cur)
                st["firstKeys"][a], st["firstKeys"][b] = fk[b], fk[a]
                add_c(st, oc)

        if oc and not t_up():
            best_o = cur_obj
            best_hit = None
            for start in range(0, len(oc), 1024):
                if t_up():
                    break
                chunk = oc[start : start + 1024]
                mets = cpu.eval_states(space, [c[0] for c in chunk], shared_first_keys=False)
                total_evals += len(chunk)
                record_elites(board, chunk, mets, limits, tag)
                bi = min(range(len(mets)), key=lambda i: mode_objective(mets[i], chunk[i][1], limits, mode))
                bo = mode_objective(mets[bi], chunk[bi][1], limits, mode)
                if bo < best_o - 1e-9:
                    best_o = bo
                    best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
            if best_hit is not None:
                cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                improved = True

        if t_up():
            break

        # C. GPU Pareto relabeling
        g_hits, g_ev = gpu_pareto_m18(gpu, cpu, space, cur, limits, board, tag=f"{tag}_gpu")
        total_evals += g_ev
        if mode in g_hits:
            sg, mg, metg = g_hits[mode]
            if is_admissible_m18(mg, max_m=max_m, max_d=max_d):
                go = mode_objective(metg, mg, limits, mode)
                if go < cur_obj - 1e-9:
                    cur, cur_mem, cur_met, cur_obj = sg, mg, metg, go
                    improved = True

        if not improved and include_retro_pairs and not t_up():
            pc = []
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
                        add_c(st, pc)
            if pc:
                best_o = cur_obj
                best_hit = None
                for start in range(0, len(pc), 1024):
                    if t_up():
                        break
                    chunk = pc[start : start + 1024]
                    mets = cpu.eval_states(space, [c[0] for c in chunk], shared_first_keys=False)
                    total_evals += len(chunk)
                    record_elites(board, chunk, mets, limits, tag)
                    bi = min(range(len(mets)), key=lambda i: mode_objective(mets[i], chunk[i][1], limits, mode))
                    bo = mode_objective(mets[bi], chunk[bi][1], limits, mode)
                    if bo < best_o - 1e-9:
                        best_o = bo
                        best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
                if best_hit is not None:
                    cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                    improved = True
        if not improved:
            break
    return cur, cur_mem, cur_met, total_evals


def surgical_2_3_root_m18(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start_state: dict,
    limits: dict,
    board: SiblingBoard,
    mode: str,
    max_d: int = 2,
    max_m: int = 18,
    ban_retro_p: bool = False,
    deadline: float | None = None,
    tag: str = "surg",
) -> tuple[dict, dict, dict, int]:
    """Exhaustive 2-root simultaneous moves + 3-root cyclic shifts + 2-noncol-key coupled edits at M<=18/22."""
    cur = reorder_columns_first(start_state, FAMILY) or copy.deepcopy(start_state)
    cur_mem = valid_samecol_state(space, cur, FAMILY)
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    if not is_admissible_m18(cur_mem, max_m=max_m, max_d=max_d):
        return cur, cur_mem, cur_met, total_evals
    cur_obj = mode_objective(cur_met, cur_mem, limits, mode)

    def t_up() -> bool:
        return deadline is not None and time.perf_counter() >= deadline

    for _pass in range(3):
        if t_up():
            break
        improved = False
        p = cur["partition"]
        g_count = len(cur["groupKeys"][0])
        seen = {space.state_key(cur)}

        # 1. Exhaustive 3-root cyclic shifts (preserves rules, M, guard identically!)
        c3 = []
        for a, b, c in itertools.combinations(range(18), 3):
            ga, gb, gc = p[a], p[b], p[c]
            if ga == gb or gb == gc or ga == gc:
                continue
            for na, nb, nc in ((gb, gc, ga), (gc, ga, gb)):
                st_p = list(p)
                st_p[a], st_p[b], st_p[c] = na, nb, nc
                st = {"firstKeys": list(cur["firstKeys"]), "groupKeys": [list(r) for r in cur["groupKeys"]], "partition": st_p}
                k = space.state_key(st)
                if k not in seen:
                    seen.add(k)
                    c3.append((st, cur_mem))
        if c3 and not t_up():
            best_o = cur_obj
            best_hit = None
            for start in range(0, len(c3), 1024):
                if t_up():
                    break
                chunk = c3[start : start + 1024]
                mets = cpu.eval_states(space, [x[0] for x in chunk], shared_first_keys=True)
                total_evals += len(chunk)
                record_elites(board, chunk, mets, limits, f"{tag}_3c")
                bi = min(range(len(mets)), key=lambda i: mode_objective(mets[i], chunk[i][1], limits, mode))
                bo = mode_objective(mets[bi], chunk[bi][1], limits, mode)
                if bo < best_o - 1e-9:
                    best_o = bo
                    best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
            if best_hit is not None:
                cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                improved = True

        if t_up():
            break

        # 2. Exhaustive simultaneous 2-root moves (a->ga, b->gb) respecting M<=max_m!
        p = cur["partition"]
        c2 = []
        max_rules = max_m - (cur_mem["m"] - cur_mem["rules"])
        for a, b in itertools.combinations(range(18), 2):
            oa, ob = p[a], p[b]
            for ga in range(g_count):
                if ga == oa:
                    continue
                for gb in range(g_count):
                    if gb == ob:
                        continue
                    st_p = list(p)
                    st_p[a] = ga
                    st_p[b] = gb
                    if len(set(st_p)) != g_count:
                        continue
                    rules = sum(st_p.count(g) > 1 for g in range(g_count))
                    if rules > max_rules:
                        continue
                    st = {"firstKeys": list(cur["firstKeys"]), "groupKeys": [list(r) for r in cur["groupKeys"]], "partition": st_p}
                    m = valid_samecol_state(space, st, FAMILY)
                    if is_admissible_m18(m, max_m=max_m, max_d=max_d):
                        k = space.state_key(st)
                        if k not in seen:
                            seen.add(k)
                            c2.append((st, m))
        if c2 and not t_up():
            best_o = cur_obj
            best_hit = None
            for start in range(0, len(c2), 1024):
                if t_up():
                    break
                chunk = c2[start : start + 1024]
                mets = cpu.eval_states(space, [x[0] for x in chunk], shared_first_keys=True)
                total_evals += len(chunk)
                record_elites(board, chunk, mets, limits, f"{tag}_2r")
                bi = min(range(len(mets)), key=lambda i: mode_objective(mets[i], chunk[i][1], limits, mode))
                bo = mode_objective(mets[bi], chunk[bi][1], limits, mode)
                if bo < best_o - 1e-9:
                    best_o = bo
                    best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
            if best_hit is not None:
                cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                improved = True

        if improved and not t_up():
            cur, cur_mem, cur_met, n_ev = descent_m18(
                space, gpu, cpu, cur, limits, board, mode=mode, max_d=max_d, max_m=max_m, ban_retro_p=ban_retro_p, max_rounds=4, deadline=deadline, tag=f"{tag}_d"
            )
            total_evals += n_ev
            cur_obj = mode_objective(cur_met, cur_mem, limits, mode)
        else:
            break
    return cur, cur_mem, cur_met, total_evals


def mutate_g9(
    space: Toned2121Space,
    state: dict,
    rng: random.Random,
    max_d: int = 2,
    max_m: int = 18,
    ban_retro_p: bool = False,
    soft: bool = False,
) -> tuple[dict, dict] | None:
    for _ in range(30):
        st = copy.deepcopy(state)
        p = st["partition"]
        gk = st["groupKeys"]
        fk = st["firstKeys"]
        g_now = len(gk[0])
        u = rng.random()
        if u < 0.30:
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
            a, b = rng.sample(range(18), 2)
            if p[a] == p[b]:
                continue
            p[a], p[b] = p[b], p[a]
        elif u < 0.65:
            g1, g2 = rng.sample(range(g_now), 2)
            st["partition"] = [g2 if x == g1 else (g1 if x == g2 else x) for x in p]
        elif u < 0.82:
            if g_now <= K_COLS:
                continue
            if rng.random() < 0.72:
                g = rng.randrange(K_COLS, g_now)
                r = rng.randrange(3)
                gk[r][g] = rng.choice(TONE_REGIONS[r])
            elif g_now - K_COLS >= 2:
                g1, g2 = rng.sample(range(K_COLS, g_now), 2)
                r = rng.randrange(3)
                gk[r][g1], gk[r][g2] = gk[r][g2], gk[r][g1]
        else:
            sub = rng.random()
            if sub < 0.45:
                which = rng.choice(["zh", "ch", "sh", "aeo"])
                choices = [k for k in SOUND_KEYS if not (ban_retro_p and which != "aeo" and k == "P")]
                k_ch = rng.choice(choices)
                if which == "aeo":
                    for n in ("A", "E", "O"):
                        fk[space.atom_idx["zero-" + n]] = k_ch
                else:
                    fk[space.atom_idx[which]] = k_ch
            elif sub < 0.70:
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
                moved = [i for i in space.ordinary_indices if fk[i] != space.atoms[i]["baselineKey"]]
                unmoved = [i for i in space.ordinary_indices if fk[i] == space.atoms[i]["baselineKey"]]
                if moved and rng.random() < 0.65:
                    ir = rng.choice(moved)
                    if max_d <= 1 and len(moved) >= 1 and rng.random() < 0.35:
                        fk[ir] = space.atoms[ir]["baselineKey"]
                    else:
                        inw = rng.choice(unmoved)
                        fk[ir] = space.atoms[ir]["baselineKey"]
                        fk[inw] = rng.choice(SOUND_KEYS)
                else:
                    io = rng.choice(space.ordinary_indices)
                    fk[io] = rng.choice(SOUND_KEYS)
        if ban_retro_p and has_retro_on_p(space, st):
            continue
        m = valid_samecol_state(space, st, FAMILY)
        if m is None or m["carriers"] != 1 or m["wy"] > 0:
            continue
        if soft:
            if m["m"] <= max_m + 2 and m["guard"] <= 23 and m["d"] <= min(3, max_d + 1):
                return st, m
        else:
            if is_admissible_m18(m, max_m=max_m, max_d=max_d):
                return st, m
    return None


def ruin_g9(space: Toned2121Space, state: dict, rng: random.Random, max_m: int = 18, max_d: int = 2, n_ruin: int = 5) -> dict | None:
    for _ in range(80):
        st = copy.deepcopy(state)
        p = st["partition"]
        gk = st["groupKeys"]
        g_now = len(gk[0])
        ruined = rng.sample(range(18), min(n_ruin, 9))
        rem = [i for i in range(18) if i not in ruined]
        missing = [g for g in range(g_now) if all(p[i] != g for i in rem)]
        rng.shuffle(ruined)
        c = 0
        for g in missing:
            if c >= len(ruined):
                break
            p[ruined[c]] = g
            c += 1
        for r_i in ruined[c:]:
            p[r_i] = rng.randrange(g_now)
        for _k in range(rng.randint(0, 2)):
            g = rng.randrange(K_COLS, g_now)
            r = rng.randrange(3)
            gk[r][g] = rng.choice(TONE_REGIONS[r])
        m = valid_samecol_state(space, st, FAMILY)
        if is_admissible_m18(m, max_m=max_m, max_d=max_d):
            return st
    return None


def sa_m18(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    seed: dict,
    limits: dict,
    board: SiblingBoard,
    rng: random.Random,
    deadline: float,
    mode: str,
    max_d: int = 2,
    max_m: int = 18,
    ban_retro_p: bool = False,
    steps: int = 2400,
    tag: str = "sa",
) -> tuple[dict, dict, dict, int]:
    cur = reorder_columns_first(seed, FAMILY) or copy.deepcopy(seed)
    cur_mem = valid_samecol_state(space, cur, FAMILY)
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    if cur_mem is None:
        return cur, cur_mem, cur_met, total_evals
    board.record(cur, cur_mem, cur_met, tag)
    best_adm = (copy.deepcopy(cur), cur_mem, cur_met) if is_admissible_m18(cur_mem, max_m=max_m, max_d=max_d) else None
    best_obj = mode_objective(cur_met, cur_mem, limits, mode) if best_adm else 1e9

    def energy(mem: dict, met: dict, frac: float) -> float:
        e = mode_objective(met, mem, limits, mode, scale=1.2 + 2.0 * frac)
        if mem["m"] > max_m:
            e += (0.03 + 0.30 * frac) * (mem["m"] - max_m)
        if mem["guard"] > 22:
            e += (0.03 + 0.30 * frac) * (mem["guard"] - 22)
        if mem["d"] > max_d:
            e += (0.05 + 0.40 * frac) * (mem["d"] - max_d)
        return e

    cur_e = energy(cur_mem, cur_met, 0.0)
    t_hi, t_lo = 0.013, 0.00006
    batch_sz = 8
    did_mid = False
    step = 0
    while step < steps and time.perf_counter() < deadline:
        frac = step / max(1, steps)
        temp = t_hi * ((t_lo / t_hi) ** frac)
        soft = frac < 0.42
        if not did_mid and frac >= 0.50 and is_admissible_m18(cur_mem, max_m=max_m, max_d=max_d):
            did_mid = True
            gh, gev = gpu_pareto_m18(gpu, cpu, space, cur, limits, board, tag=f"{tag}_mid", topk=64, topk_aux=24)
            total_evals += gev
            if mode in gh:
                sg, mg, metg = gh[mode]
                if is_admissible_m18(mg, max_m=max_m, max_d=max_d):
                    ge = energy(mg, metg, frac)
                    if ge < cur_e - 1e-9:
                        cur, cur_mem, cur_met, cur_e = sg, mg, metg, ge
                        ao = mode_objective(metg, mg, limits, mode)
                        if ao < best_obj - 1e-12:
                            best_obj = ao
                            best_adm = (copy.deepcopy(sg), mg, metg)
        props = []
        for _ in range(batch_sz):
            r = mutate_g9(space, cur, rng, max_d=max_d, max_m=max_m, ban_retro_p=ban_retro_p, soft=soft)
            if r is not None:
                props.append(r)
        if not props:
            step += batch_sz
            continue
        same_fk = all(p_st["firstKeys"] == cur["firstKeys"] for p_st, _ in props)
        mets = cpu.eval_states(space, [p_st for p_st, _ in props], shared_first_keys=same_fk)
        total_evals += len(props)
        es = []
        for (ps, pm), pmet in zip(props, mets):
            if is_admissible_m18(pm, max_m=max_m, max_d=max_d):
                board.record(ps, pm, pmet, tag)
                ao = mode_objective(pmet, pm, limits, mode)
                if ao < best_obj - 1e-12:
                    best_obj = ao
                    best_adm = (copy.deepcopy(ps), pm, pmet)
            es.append(energy(pm, pmet, frac))
        pi = min(range(len(es)), key=lambda i: es[i]) if rng.random() < 0.65 else rng.randrange(len(es))
        de = es[pi] - cur_e
        if de < 0 or rng.random() < math.exp(-de / max(temp, 1e-9)):
            cur, cur_mem, cur_met, cur_e = props[pi][0], props[pi][1], mets[pi], es[pi]
        if not soft and not is_admissible_m18(cur_mem, max_m=max_m, max_d=max_d) and best_adm is not None:
            cur, cur_mem, cur_met = copy.deepcopy(best_adm[0]), best_adm[1], best_adm[2]
            cur_e = energy(cur_mem, cur_met, frac)
        step += batch_sz

    if best_adm is not None and time.perf_counter() < deadline:
        st_d, m_d, met_d, nev = descent_m18(
            space, gpu, cpu, best_adm[0], limits, board, mode=mode, max_d=max_d, max_m=max_m, ban_retro_p=ban_retro_p, max_rounds=4, deadline=deadline, tag=f"{tag}_d"
        )
        total_evals += nev
        return st_d, m_d, met_d, total_evals
    return cur, cur_mem, cur_met, total_evals


def main():
    parser = argparse.ArgumentParser(description="vsplit5 G=9 (M<=18, guard<=22, D<=2) sibling explorer")
    parser.add_argument("--minutes", type=float, default=35.0, help="Total serial budget in minutes")
    parser.add_argument("--out", type=str, default=str(ROOT / "research/.cache/samecol-2121/vsplit5-g9-siblings.json"))
    args = parser.parse_args()

    set_below_normal_priority()
    budget_sec = args.minutes * 60.0
    t0 = time.perf_counter()

    space = Toned2121Space()
    ev = ExactV52Evaluator()
    gpu = GpuQapRelabeler(ev)
    cpu = FastCpuV52Scorer(ev, max_threads=6)
    rng = random.Random(202612019)

    try:
        base_state = load_7e_baseline()
        base_m = ev.evaluate(space, base_state)
        limits = {k: base_m[k] for k in ("pinky", "rightPinky", "maxFinger", "sameFingerOther")}
        board = SiblingBoard(space, limits)

        frontier = json.loads((ROOT / "research/notes/2026-12-01-samecol-2121-frontier.json").read_text(encoding="utf8"))
        fmap = {r["id"]: r["state"] for r in frontier["frontier"]}
        g9_seed = fmap["vsplit5_g9_lowM_5col"]
        m_seed = valid_samecol_state(space, g9_seed, FAMILY)
        met_seed = cpu.eval_states(space, [g9_seed])[0]
        board.record(g9_seed, m_seed, met_seed, "seed_g9")
        total_evals = 1

        log(f"vsplit5 G=9 (M<=18/22, D<=2) Sibling Explorer START | budget={args.minutes:.1f} min | seed={met_seed['cktV52']:.6f}")

        # STAGE A (8% budget): Diverse onset & D<=1/D=0/zh<->sh/k->C,F,S sweep around g9_seed + GPU Pareto relabel
        t_a = time.perf_counter() + budget_sec * 0.08
        onset_variants = [
            ("kR_pS_KEP_C", [("k", "R"), ("p", "S")], "K", "E", "P", "C"),
            ("kR_pS_KEP_N", [("k", "R"), ("p", "S")], "K", "E", "P", "N"),
            ("kR_pS_PEK_C", [("k", "R"), ("p", "S")], "P", "E", "K", "C"),
            ("kR_pS_PEK_N", [("k", "R"), ("p", "S")], "P", "E", "K", "N"),
            ("kC_pS_KEP_R", [("k", "C"), ("p", "S")], "K", "E", "P", "R"),
            ("kC_pS_PEK_R", [("k", "C"), ("p", "S")], "P", "E", "K", "R"),
            ("kF_pS_KEP_C", [("k", "F"), ("p", "S")], "K", "E", "P", "C"),
            ("kS_pC_KEP_R", [("k", "S"), ("p", "C")], "K", "E", "P", "R"),
            ("kP_sC_KSE_R", [("k", "P"), ("s", "C")], "K", "S", "E", "R"),
            ("kP_sC_ESK_R", [("k", "P"), ("s", "C")], "E", "S", "K", "R"),
            # D=1 variants (guard=21, rules<=6 -> M<=18!)
            ("d1_kR_KSE_C", [("k", "R")], "K", "S", "E", "C"),
            ("d1_kC_KSE_R", [("k", "C")], "K", "S", "E", "R"),
            ("d1_kP_KSE_R", [("k", "P")], "K", "S", "E", "R"),
            ("d1_kP_KES_R", [("k", "P")], "K", "E", "S", "R"),
            ("d1_pS_PES_R", [("p", "S")], "P", "E", "S", "R"),
            ("d1_pS_SEP_R", [("p", "S")], "S", "E", "P", "R"),
            ("d1_sC_KSE_R", [("s", "C")], "K", "S", "E", "R"),
            ("d1_kF_KSE_R", [("k", "F")], "K", "S", "E", "R"),
            ("d1_lS_LSE_R", [("l", "S")], "L", "S", "E", "R"),
            # D=0 variants (guard=20, rules<=7 -> M<=18!)
            ("d0_KSE_R", [], "K", "S", "E", "R"),
            ("d0_ESK_R", [], "E", "S", "K", "R"),
            ("d0_HKE_R", [], "H", "K", "E", "R"),
            ("d0_JSE_R", [], "J", "S", "E", "R"),
        ]
        for lbl, moves, zhk, chk, shk, aeo in onset_variants:
            if time.perf_counter() >= t_a:
                break
            st = copy.deepcopy(g9_seed)
            fk = list(space.baseline_first)
            for nm, kch in moves:
                fk[space.atom_idx[nm]] = kch
            fk[space.atom_idx["zh"]] = zhk
            fk[space.atom_idx["ch"]] = chk
            fk[space.atom_idx["sh"]] = shk
            for n in ("A", "E", "O"):
                fk[space.atom_idx["zero-" + n]] = aeo
            st["firstKeys"] = fk
            _, gev = gpu_pareto_m18(gpu, cpu, space, st, limits, board, tag=f"A_{lbl}", topk=128, topk_aux=48)
            total_evals += gev
        log(f"Stage A done (evals={total_evals}) | {board.summary()}")

        # STAGE B (24% budget): Pure M<=18/22 + M<=17/22 deep surgical + LNS + SA
        t_b = time.perf_counter() + budget_sec * 0.24
        st_s, m_s, met_s, nev = surgical_2_3_root_m18(
            space, gpu, cpu, board.best["pure_m18"]["state"], limits, board, mode="pure", deadline=t_b, tag="B_surg0"
        )
        total_evals += nev
        rd = 0
        while time.perf_counter() < t_b:
            mode_b = "m17" if rd % 4 == 3 else "pure"
            mm_cap = 17 if mode_b == "m17" else 18
            src = (board.best["m17_ultra"] or board.best["pure_m18"])["state"] if mode_b == "m17" else board.best["pure_m18"]["state"]
            pert = ruin_g9(space, src, rng, max_m=mm_cap, max_d=2, n_ruin=rng.randint(3, 6)) or src
            sp, mp, metp, nev = sa_m18(
                space, gpu, cpu, pert, limits, board, rng, deadline=t_b, mode=mode_b, max_m=mm_cap, steps=2200, tag=f"B_{mode_b}_{rd}"
            )
            total_evals += nev
            if mp and is_admissible_m18(mp, max_m=mm_cap) and time.perf_counter() < t_b - 15:
                if metp["cktV52"] <= board.best["pure_m18"]["metrics"]["cktV52"] + 0.012 or mode_b == "m17":
                    _, _, _, nev2 = surgical_2_3_root_m18(
                        space, gpu, cpu, sp, limits, board, mode=mode_b, max_m=mm_cap, deadline=t_b, tag=f"B_{mode_b}_s{rd}"
                    )
                    total_evals += nev2
            rd += 1
            if rd % 2 == 0:
                log(f"  Stage B rd={rd} evals={total_evals} | {board.summary()}")

        # STAGE C (54% budget): Dedicated serial Pareto sprint across ALL 6 specialized sibling tracks!
        stage_c_specs = [
            ("lp", "lp_m18", 0.14, 2, 18, False),
            ("balanced", "balanced_m18", 0.11, 2, 18, False),
            ("sfb", "sfb_m18", 0.10, 2, 18, False),
            ("dbl", "dbl_m18", 0.08, 2, 18, False),
            ("d1", "d1_m18", 0.06, 1, 18, False),
            ("ergo", "ergoStrict_m18", 0.05, 2, 18, True),
        ]
        for mode, tr_key, frac, md, mm, ban_p in stage_c_specs:
            t_c = time.perf_counter() + budget_sec * frac
            log(f"Stage C [{tr_key}] budget={budget_sec*frac/60:.1f} min")
            rd = 0
            while time.perf_counter() < t_c:
                seed_ent = board.best[tr_key] or board.best["pure_m18"]
                src = seed_ent["state"]
                if rd == 0:
                    st_d, m_d, met_d, nev = descent_m18(
                        space, gpu, cpu, src, limits, board, mode=mode, max_d=md, max_m=mm, ban_retro_p=ban_p, max_rounds=6, include_retro_pairs=True, deadline=t_c, tag=f"C_{mode}_d0"
                    )
                    total_evals += nev
                    if time.perf_counter() < t_c - 15:
                        _, _, _, nev2 = surgical_2_3_root_m18(
                            space, gpu, cpu, st_d, limits, board, mode=mode, max_d=md, max_m=mm, ban_retro_p=ban_p, deadline=t_c, tag=f"C_{mode}_s0"
                        )
                        total_evals += nev2
                else:
                    pert = ruin_g9(space, src, rng, max_m=mm, max_d=md, n_ruin=rng.randint(3, 5)) or src
                    sp, mp, metp, nev = sa_m18(
                        space, gpu, cpu, pert, limits, board, rng, deadline=t_c, mode=mode, max_d=md, max_m=mm, ban_retro_p=ban_p, steps=2000, tag=f"C_{mode}_{rd}"
                    )
                    total_evals += nev
                    if mp and is_admissible_m18(mp, max_m=mm, max_d=md) and time.perf_counter() < t_c - 15:
                        _, _, _, nev2 = surgical_2_3_root_m18(
                            space, gpu, cpu, sp, limits, board, mode=mode, max_d=md, max_m=mm, ban_retro_p=ban_p, deadline=t_c, tag=f"C_{mode}_s{rd}"
                        )
                        total_evals += nev2
                rd += 1
            log(f"  Stage C [{tr_key}] done (rd={rd}, evals={total_evals}) | {board.summary()}")

        # STAGE D (14% budget): Final GPU Top-512 cross-pollination + surgical polish on all 8 sibling champions
        t_d = time.perf_counter() + budget_sec * 0.14
        log(f"Stage D: Final GPU Top-512 + surgical polish across all 8 sibling champions...")
        mode_for_tr = {
            "pure_m18": ("pure", 2, 18, False),
            "lp_m18": ("lp", 2, 18, False),
            "balanced_m18": ("balanced", 2, 18, False),
            "sfb_m18": ("sfb", 2, 18, False),
            "dbl_m18": ("dbl", 2, 18, False),
            "ergoStrict_m18": ("ergo", 2, 18, True),
            "d1_m18": ("d1", 1, 18, False),
            "m17_ultra": ("m17", 2, 17, False),
        }
        for tr in TRACKS:
            if time.perf_counter() >= t_d:
                break
            ent = board.best[tr]
            if not ent:
                continue
            mode, md, mm, ban_p = mode_for_tr[tr]
            _, gev = gpu_pareto_m18(gpu, cpu, space, ent["state"], limits, board, tag=f"D_g512_{tr}", topk=512, topk_aux=128)
            total_evals += gev
            ent = board.best[tr]
            if time.perf_counter() < t_d - 10:
                _, _, _, nev = surgical_2_3_root_m18(
                    space, gpu, cpu, ent["state"], limits, board, mode=mode, max_d=md, max_m=mm, ban_retro_p=ban_p, deadline=t_d, tag=f"D_s_{tr}"
                )
                total_evals += nev

        # Final Exact Numba Verification
        max_diff = 0.0
        for tr in TRACKS:
            ent = board.best[tr]
            if not ent:
                continue
            exact = ev.evaluate(space, ent["state"])
            diff = abs(exact["cktV52"] - ent["metrics"]["cktV52"])
            max_diff = max(max_diff, diff)
            assert diff < 1e-11, f"Numba mismatch on {tr}: {diff}"
            ent["metrics"] = {k: v for k, v in exact.items() if k != "tracks"}
            ent["tracks"] = exact["tracks"]

        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(
                {
                    "version": "samecol-2121-vsplit5-g9-siblings-v1",
                    "constraints": {"family": FAMILY, "maxM": 18, "maxGuard": 22, "maxD": 2, "wy": 0},
                    "elapsedSeconds": time.perf_counter() - t0,
                    "totalEvals": total_evals,
                    "baseline": {
                        "id": "CR-REF-7e650f7a4c",
                        "state": base_state,
                        "metrics": {k: v for k, v in base_m.items() if k != "tracks"},
                    },
                    "families": {FAMILY: board.best},
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf8",
        )
        log(f"ALL 8 SIBLING TRACKS EXACTLY VERIFIED BY NUMBA (max_diff={max_diff:.2e}, evals={total_evals})!")
        log(f"FINAL: {board.summary()}")
    finally:
        cpu.close()
        gpu.close()


if __name__ == "__main__":
    main()
