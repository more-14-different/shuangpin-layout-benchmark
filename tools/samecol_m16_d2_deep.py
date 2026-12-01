"""Dedicated Deep Explorer for the M <= 16, D <= 2 (wy=0, carriers=1) Memory Trench
targeting `wsz4_m16_bothPinky_9183` (9.182543, G=9, M=16/22, D=2, lp=9.035%, rp=4.756%, sfb=5.57%).

Explores ALL 3 mathematical paths to M_lower <= 16, D <= 2 across ALL 4 column families
in strict serial order (wsx4 -> wsz4 -> vsplit5 -> center4):
  Path 1: G=9, D=2, merges=6, rules<=3 -> M=16/22 (6 singletons + 3 multi-root rules)
  Path 2: G=8, D=2, merges=3, rules<=6 -> M=16/20 (EVEN LOWER guard=20! Also rules<=5 -> M=15/20!)
  Path 3: G=9, D=1, merges=6, rules<=4 -> M=16/21 (EVEN LOWER D=1 AND guard=21!)

Tracks per family:
  1. m16_bp       : M<=16/22, D<=2, lp<=9.06%, rp<=5.331% (direct head-to-head vs wsz4_m16_bothPinky_9183!)
  2. m16_g8_bp    : G=8, M<=16/20, D<=2, lp<=9.06%, rp<=5.331% (dedicated G=8 M_guard=20 track!)
  3. m15_bp       : M<=15/22, D<=2, lp<=9.08%, rp<=5.331% (ultra-deep M<=15 trench!)
  4. m16_d1_bp    : M<=16/21, D<=1, lp<=9.08%, rp<=5.331% (single-moved-initial M<=16/21!)
  5. m16_ergoAll4 : M<=16/22, D<=2, ALL 4 ergonomics strictly <= liandao!
  6. m16_rp65     : M<=16/22, D<=2, rp<=6.50% (zh->P low-right-pinky speed check!)
  7. m16_pure     : M<=16/22, D<=2, unconstrained pinkies (absolute physical speed ceiling of M<=16!)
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
from samecol_m17_bothpinky_deep import (
    LP_TIGHT,
    LP_WIDE,
    log,
    random_partition,
    random_valid_group_keys,
)
from samecol_m17_bothpinky_round2 import build_fk

TRACKS_M16 = (
    "m16_bp",
    "m16_g8_bp",
    "m15_bp",
    "m16_d1_bp",
    "m16_ergoAll4",
    "m16_rp65",
    "m16_pure",
)


def ok_m16(mem: dict | None, max_m: int = 16, max_guard: int = 22, max_d: int = 2, req_g: int | None = None) -> bool:
    if mem is None:
        return False
    if req_g is not None and mem["g"] != req_g:
        return False
    return (
        mem["m"] <= max_m
        and mem["guard"] <= max_guard
        and mem["d"] <= max_d
        and mem["wy"] == 0
        and mem["carriers"] == 1
    )


def obj_m16(met: dict, limits: dict, mode: str = "bp", scale: float = 2.5) -> float:
    base = met["cktV52"]
    if mode == "pure":
        return base
    if mode == "rp65":
        er = max(0.0, met["rightPinky"] - 0.0650)
        return base + scale * (10.0 * er + 60.0 * er * er)
    lp_lim = limits["pinky"] if mode == "ergoAll4" else (0.0908 if mode in ("d1", "m15") else LP_TIGHT)
    el = max(0.0, met["pinky"] - lp_lim)
    er = max(0.0, met["rightPinky"] - limits["rightPinky"])
    pen = 12.0 * el + 12.0 * er + 80.0 * (el * el + er * er)
    if mode == "ergoAll4":
        em = max(0.0, met["maxFinger"] - limits["maxFinger"])
        es = max(0.0, met["sameFingerOther"] - limits["sameFingerOther"])
        pen += 3.5 * em + 9.0 * es + 60.0 * es * es
    return base + scale * pen


class M16Board:
    def __init__(self, space: Toned2121Space, limits: dict, fam: str):
        self.space = space
        self.limits = limits
        self.fam = fam
        self.best: dict[str, dict | None] = {t: None for t in TRACKS_M16}
        self.archive_bp: list[dict] = []
        self.archive_g8: list[dict] = []

    def _add_arch(self, arch: list[dict], ent: dict, cap: int = 16) -> None:
        sig = (tuple(ent["state"]["partition"]), tuple(ent["state"]["firstKeys"]))
        for i, old in enumerate(arch):
            if old["key"] == ent["key"]:
                return
            if (tuple(old["state"]["partition"]), tuple(old["state"]["firstKeys"])) == sig:
                if ent["metrics"]["cktV52"] < old["metrics"]["cktV52"] - 1e-12:
                    arch[i] = copy.deepcopy(ent)
                return
        arch.append(copy.deepcopy(ent))
        arch.sort(key=lambda e: e["metrics"]["cktV52"])
        if len(arch) > cap:
            del arch[cap:]

    def record(self, state: dict, mem: dict | None, met: dict, tag: str) -> None:
        if not ok_m16(mem, 16, 22, 2):
            return
        reord = reorder_columns_first(state, self.fam)
        if reord is None:
            return
        mm = valid_samecol_state(self.space, reord, self.fam)
        if not ok_m16(mm, 16, 22, 2):
            return
        fm = dict(mm)
        fm.update(met)
        ent = {"key": self.space.state_key(reord), "tag": tag, "mem": mm, "metrics": fm, "state": copy.deepcopy(reord)}

        def upd(tr: str) -> None:
            cur = self.best[tr]
            if cur is None or fm["cktV52"] < cur["metrics"]["cktV52"] - 1e-12:
                self.best[tr] = copy.deepcopy(ent)

        upd("m16_pure")
        if fm["rightPinky"] <= 0.0650 + 1e-12:
            upd("m16_rp65")
        if fm["rightPinky"] <= self.limits["rightPinky"] + 1e-12:
            if is_ergo_strict(fm, self.limits):
                upd("m16_ergoAll4")
            if fm["pinky"] <= LP_TIGHT + 1e-12:
                upd("m16_bp")
                self._add_arch(self.archive_bp, ent)
                if mm["g"] == 8 and mm["guard"] <= 20:
                    upd("m16_g8_bp")
                    self._add_arch(self.archive_g8, ent)
            if fm["pinky"] <= 0.0908 + 1e-12:
                if mm["m"] <= 15:
                    upd("m15_bp")
                if mm["d"] <= 1 and mm["guard"] <= 21:
                    upd("m16_d1_bp")

    def summary(self) -> str:
        def f(tr: str) -> str:
            e = self.best[tr]
            if not e:
                return "None"
            m = e["metrics"]
            return (
                f"{m['cktV52']:.5f}(G{e['mem']['g']}M{e['mem']['m']}/{e['mem']['guard']}D{e['mem']['d']},"
                f"lp{m['pinky']*100:.2f}%,rp{m['rightPinky']*100:.2f}%,sfb{m['sameFingerOther']*100:.2f}%)"
            )
        return " | ".join(f"{t}={f(t)}" for t in TRACKS_M16)


def record_elites_m16(board: M16Board, chunk: list[tuple[dict, dict]], mets: list[dict], limits: dict, tag: str) -> None:
    if not chunk:
        return
    rp_l = limits["rightPinky"]
    idxs = set()
    conds = (
        lambda i: True,
        lambda i: mets[i]["rightPinky"] <= 0.0650 + 1e-12,
        lambda i: mets[i]["pinky"] <= LP_TIGHT + 1e-12 and mets[i]["rightPinky"] <= rp_l + 1e-12,
        lambda i: mets[i]["pinky"] <= LP_TIGHT + 1e-12 and mets[i]["rightPinky"] <= rp_l + 1e-12 and chunk[i][1]["g"] == 8,
        lambda i: mets[i]["pinky"] <= 0.0908 + 1e-12 and mets[i]["rightPinky"] <= rp_l + 1e-12 and chunk[i][1]["m"] <= 15,
        lambda i: mets[i]["pinky"] <= 0.0908 + 1e-12 and mets[i]["rightPinky"] <= rp_l + 1e-12 and chunk[i][1]["d"] <= 1,
        lambda i: is_ergo_strict(mets[i], limits),
    )
    for cond in conds:
        cand = [i for i in range(len(mets)) if ok_m16(chunk[i][1], 16, 22, 2) and cond(i)]
        if cand:
            idxs.add(min(cand, key=lambda i: mets[i]["cktV52"]))
    for i in idxs:
        board.record(chunk[i][0], chunk[i][1], mets[i], tag)


def gpu_relabel_m16(
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    space: Toned2121Space,
    state: dict,
    fam: str,
    limits: dict,
    board: M16Board,
    max_m: int,
    max_guard: int,
    max_d: int,
    req_g: int | None,
    mode: str,
    tag: str,
    topk: int = 160,
) -> tuple[tuple[dict, dict, dict] | None, int]:
    perms = enumerate_family_perms(state, fam)
    n_tot = len(perms)
    if n_tot == 0:
        return None, 0
    gpu_wait_friendly()
    sc = gpu.prepare(space, state)
    qap = gpu.score_perms(perms, sc)

    pick = set()

    def add_top(idx_arr: np.ndarray, scores: np.ndarray, k: int) -> None:
        if len(idx_arr) == 0:
            return
        k = min(k, len(idx_arr))
        if k < len(idx_arr):
            part = np.argpartition(scores, k - 1)[:k]
            pick.update(idx_arr[part].tolist())
        else:
            pick.update(idx_arr.tolist())

    rp_l = limits["rightPinky"]
    if mode == "pure":
        add_top(np.arange(n_tot), qap[:, 0], topk)
        mask_rp = qap[:, 3] <= 0.067
        if np.any(mask_rp):
            si = np.flatnonzero(mask_rp)
            add_top(si, qap[si, 0], max(48, topk // 3))
    elif mode == "rp65":
        mask_rp = qap[:, 3] <= 0.067
        if np.any(mask_rp):
            si = np.flatnonzero(mask_rp)
            add_top(si, qap[si, 0], topk)
        add_top(np.arange(n_tot), qap[:, 0], max(48, topk // 3))
    else:
        for mask, k in (
            ((qap[:, 2] <= 0.0935) & (qap[:, 3] <= rp_l + 0.004), topk),
            ((qap[:, 2] <= limits["pinky"] + 0.0025) & (qap[:, 3] <= rp_l + 0.003) & (qap[:, 5] <= limits["sameFingerOther"] + 0.002), max(64, topk // 2)),
            (qap[:, 3] <= rp_l + 0.004, max(48, topk // 3)),
        ):
            if np.any(mask):
                si = np.flatnonzero(mask)
                add_top(si, qap[si, 0], k)
    if not pick:
        add_top(np.arange(n_tot), qap[:, 0], min(64, n_tot))

    picked = sorted(pick)
    cands = [apply_perm_to_state(state, perms[i]) for i in picked]
    mets = cpu.eval_states(space, cands, shared_first_keys=True)
    best_hit = None
    best_o = 1e9
    for st_c, met in zip(cands, mets):
        reord = reorder_columns_first(st_c, fam)
        if reord is None:
            continue
        mm = valid_samecol_state(space, reord, fam)
        if not ok_m16(mm, 16, 22, 2):
            continue
        board.record(reord, mm, met, tag)
        if ok_m16(mm, max_m, max_guard, max_d, req_g):
            o = obj_m16(met, limits, mode)
            if o < best_o - 1e-12:
                best_o = o
                best_hit = (reord, mm, met)
    return best_hit, len(cands)


def descent_m16(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start: dict,
    fam: str,
    limits: dict,
    board: M16Board,
    max_m: int,
    max_guard: int,
    max_d: int,
    req_g: int | None,
    mode: str = "bp",
    max_rounds: int = 6,
    include_retro_pairs: bool = False,
    deadline: float | None = None,
    tag: str = "desc",
) -> tuple[dict, dict, dict, int]:
    cur = reorder_columns_first(start, fam) or copy.deepcopy(start)
    cur_mem = valid_samecol_state(space, cur, fam)
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    if not ok_m16(cur_mem, max_m, max_guard, max_d, req_g):
        return cur, cur_mem, cur_met, total_evals
    board.record(cur, cur_mem, cur_met, tag)
    cur_obj = obj_m16(cur_met, limits, mode)
    k_cols = len(COLUMN_FAMILIES[fam])
    forbid_p = () if mode == "pure" else (("sh",) if mode == "rp65" else ("sh", "zh"))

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

        def add_c(st: dict, bucket: list) -> None:
            m = valid_samecol_state(space, st, fam)
            if not ok_m16(m, max_m, max_guard, max_d, req_g):
                return
            k = space.state_key(st)
            if k not in seen:
                seen.add(k)
                bucket.append((st, m))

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
        for g in range(k_cols, g_count):
            for r in range(3):
                for k_ch in TONE_REGIONS[r]:
                    if k_ch != gk[r][g]:
                        st = copy.deepcopy(cur)
                        st["groupKeys"][r][g] = k_ch
                        add_c(st, rc)
        for g1, g2 in itertools.combinations(range(k_cols, g_count), 2):
            for r in range(3):
                if gk[r][g1] != gk[r][g2]:
                    st = copy.deepcopy(cur)
                    st["groupKeys"][r][g1], st["groupKeys"][r][g2] = gk[r][g2], gk[r][g1]
                    add_c(st, rc)
        # Coupled 2-key non-col move (unlocks unique keys!)
        for r in range(3):
            row_counts = {k: gk[r].count(k) for k in TONE_REGIONS[r]}
            dup_noncol = [g for g in range(k_cols, g_count) if row_counts[gk[r][g]] >= 2]
            uniq_noncol = [g for g in range(k_cols, g_count) if row_counts[gk[r][g]] == 1]
            for g_u in uniq_noncol:
                old_k = gk[r][g_u]
                for g_d in dup_noncol:
                    for new_k in TONE_REGIONS[r]:
                        if new_k == old_k:
                            continue
                        st = copy.deepcopy(cur)
                        st["groupKeys"][r][g_u] = new_k
                        st["groupKeys"][r][g_d] = old_k
                        add_c(st, rc)

        if rc and not t_up():
            best_o = cur_obj
            best_hit = None
            for si in range(0, len(rc), 1024):
                if t_up():
                    break
                chunk = rc[si : si + 1024]
                mets = cpu.eval_states(space, [c[0] for c in chunk], shared_first_keys=True)
                total_evals += len(chunk)
                record_elites_m16(board, chunk, mets, limits, tag)
                bi = min(range(len(mets)), key=lambda i: obj_m16(mets[i], limits, mode))
                bo = obj_m16(mets[bi], limits, mode)
                if bo < best_o - 1e-9:
                    best_o = bo
                    best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
            if best_hit is not None:
                cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                improved = True

        if t_up():
            break

        oc = []
        fk = cur["firstKeys"]
        for name in ("zh", "ch", "sh"):
            idx = space.atom_idx[name]
            for k_ch in SOUND_KEYS:
                if k_ch != fk[idx]:
                    if name in forbid_p and k_ch == "P":
                        continue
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
        for ir in moved:
            for inw in unmoved:
                bk = space.atoms[inw]["baselineKey"]
                for k_ch in SOUND_KEYS:
                    if k_ch != bk:
                        st = copy.deepcopy(cur)
                        st["firstKeys"][ir] = space.atoms[ir]["baselineKey"]
                        st["firstKeys"][inw] = k_ch
                        add_c(st, oc)

        if oc and not t_up():
            best_o = cur_obj
            best_hit = None
            for si in range(0, len(oc), 1024):
                if t_up():
                    break
                chunk = oc[si : si + 1024]
                mets = cpu.eval_states(space, [c[0] for c in chunk], shared_first_keys=False)
                total_evals += len(chunk)
                record_elites_m16(board, chunk, mets, limits, tag)
                bi = min(range(len(mets)), key=lambda i: obj_m16(mets[i], limits, mode))
                bo = obj_m16(mets[bi], limits, mode)
                if bo < best_o - 1e-9:
                    best_o = bo
                    best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
            if best_hit is not None:
                cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                improved = True

        if t_up():
            break

        gh, gev = gpu_relabel_m16(gpu, cpu, space, cur, fam, limits, board, max_m, max_guard, max_d, req_g, mode, tag=f"{tag}_gpu")
        total_evals += gev
        if gh is not None and obj_m16(gh[2], limits, mode) < cur_obj - 1e-9:
            cur, cur_mem, cur_met, cur_obj = gh[0], gh[1], gh[2], obj_m16(gh[2], limits, mode)
            improved = True

        if not improved and include_retro_pairs and not t_up():
            pc = []
            specials = [space.atom_idx["zh"], space.atom_idx["ch"], space.atom_idx["sh"], -1]
            forbid_idx = {space.atom_idx[n] for n in forbid_p}
            for s1, s2 in itertools.combinations(specials, 2):
                for k1 in SOUND_KEYS:
                    if s1 in forbid_idx and k1 == "P":
                        continue
                    for k2 in SOUND_KEYS:
                        if s2 in forbid_idx and k2 == "P":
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
                for si in range(0, len(pc), 1024):
                    if t_up():
                        break
                    chunk = pc[si : si + 1024]
                    mets = cpu.eval_states(space, [c[0] for c in chunk], shared_first_keys=False)
                    total_evals += len(chunk)
                    record_elites_m16(board, chunk, mets, limits, tag)
                    bi = min(range(len(mets)), key=lambda i: obj_m16(mets[i], limits, mode))
                    bo = obj_m16(mets[bi], limits, mode)
                    if bo < best_o - 1e-9:
                        best_o = bo
                        best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
                if best_hit is not None:
                    cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                    improved = True

        if not improved:
            break
    return cur, cur_mem, cur_met, total_evals


def surgical_2_3_m16(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start: dict,
    fam: str,
    limits: dict,
    board: M16Board,
    max_m: int,
    max_guard: int,
    max_d: int,
    req_g: int | None,
    mode: str = "bp",
    deadline: float | None = None,
    tag: str = "surg",
) -> tuple[dict, dict, dict, int]:
    cur = reorder_columns_first(start, fam) or copy.deepcopy(start)
    cur_mem = valid_samecol_state(space, cur, fam)
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    if not ok_m16(cur_mem, max_m, max_guard, max_d, req_g):
        return cur, cur_mem, cur_met, total_evals
    cur_obj = obj_m16(cur_met, limits, mode)

    def t_up() -> bool:
        return deadline is not None and time.perf_counter() >= deadline

    for _pass in range(3):
        if t_up():
            break
        improved = False
        p = cur["partition"]
        g_count = len(cur["groupKeys"][0])
        seen = {space.state_key(cur)}
        c3 = []
        for a, b, c in itertools.combinations(range(18), 3):
            ga, gb, gc = p[a], p[b], p[c]
            if ga == gb or gb == gc or ga == gc:
                continue
            for na, nb, nc in ((gb, gc, ga), (gc, ga, gb)):
                sp = list(p)
                sp[a], sp[b], sp[c] = na, nb, nc
                st = {"firstKeys": list(cur["firstKeys"]), "groupKeys": [list(r) for r in cur["groupKeys"]], "partition": sp}
                k = space.state_key(st)
                if k not in seen:
                    seen.add(k)
                    c3.append((st, cur_mem))
        if c3 and not t_up():
            best_o = cur_obj
            best_hit = None
            for si in range(0, len(c3), 1024):
                if t_up():
                    break
                chunk = c3[si : si + 1024]
                mets = cpu.eval_states(space, [x[0] for x in chunk], shared_first_keys=True)
                total_evals += len(chunk)
                record_elites_m16(board, chunk, mets, limits, f"{tag}_3c")
                bi = min(range(len(mets)), key=lambda i: obj_m16(mets[i], limits, mode))
                bo = obj_m16(mets[bi], limits, mode)
                if bo < best_o - 1e-9:
                    best_o = bo
                    best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
            if best_hit is not None:
                cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                improved = True

        if not t_up():
            p = cur["partition"]
            max_rules = max_m - (cur_mem["m"] - cur_mem["rules"])
            c2 = []
            for a, b in itertools.combinations(range(18), 2):
                oa, ob = p[a], p[b]
                for ga in range(g_count):
                    if ga == oa:
                        continue
                    for gb in range(g_count):
                        if gb == ob:
                            continue
                        sp = list(p)
                        sp[a] = ga
                        sp[b] = gb
                        if len(set(sp)) != g_count:
                            continue
                        if sum(sp.count(g) > 1 for g in range(g_count)) > max_rules:
                            continue
                        st = {"firstKeys": list(cur["firstKeys"]), "groupKeys": [list(r) for r in cur["groupKeys"]], "partition": sp}
                        m = valid_samecol_state(space, st, fam)
                        if ok_m16(m, max_m, max_guard, max_d, req_g):
                            k = space.state_key(st)
                            if k not in seen:
                                seen.add(k)
                                c2.append((st, m))
            if c2 and not t_up():
                best_o = cur_obj
                best_hit = None
                for si in range(0, len(c2), 1024):
                    if t_up():
                        break
                    chunk = c2[si : si + 1024]
                    mets = cpu.eval_states(space, [x[0] for x in chunk], shared_first_keys=True)
                    total_evals += len(chunk)
                    record_elites_m16(board, chunk, mets, limits, f"{tag}_2r")
                    bi = min(range(len(mets)), key=lambda i: obj_m16(mets[i], limits, mode))
                    bo = obj_m16(mets[bi], limits, mode)
                    if bo < best_o - 1e-9:
                        best_o = bo
                        best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
                if best_hit is not None:
                    cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                    improved = True

        if improved and not t_up():
            cur, cur_mem, cur_met, nev = descent_m16(
                space, gpu, cpu, cur, fam, limits, board, max_m, max_guard, max_d, req_g, mode, max_rounds=4, deadline=deadline, tag=f"{tag}_d"
            )
            total_evals += nev
            cur_obj = obj_m16(cur_met, limits, mode)
        else:
            break
    return cur, cur_mem, cur_met, total_evals


def lns_m16(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    src: dict,
    fam: str,
    limits: dict,
    board: M16Board,
    onsets: list[tuple[str, list[str]]],
    rng: random.Random,
    deadline: float,
    max_m: int,
    max_guard: int,
    max_d: int,
    req_g: int | None,
    mode: str,
    tag: str,
) -> tuple[dict | None, dict | None, dict | None, int]:
    total_evals = 0
    g_count = req_g if req_g is not None else len(src["groupKeys"][0])
    d_used = min(max_d, valid_samecol_state(space, src, fam)["d"] if valid_samecol_state(space, src, fam) else max_d)
    merges = 3 if g_count == 8 else 6
    max_rules = max(1, min(g_count - 1, max_m - (5 + d_used + merges)))

    st = copy.deepcopy(src)
    u = rng.random()
    if u < 0.35:
        st["partition"] = random_partition(g_count, max_rules, rng, exact_rules=max_rules)
        if rng.random() < 0.65:
            st["groupKeys"] = random_valid_group_keys(fam, g_count, rng)
    elif u < 0.72:
        p = list(st["partition"])
        n_ruin = rng.randint(4, 7)
        for _try in range(45):
            sp = list(p)
            for ri in rng.sample(range(18), n_ruin):
                sp[ri] = rng.randrange(g_count)
            if len(set(sp)) == g_count and sum(sp.count(g) > 1 for g in range(g_count)) <= max_rules:
                st["partition"] = sp
                break
        if rng.random() < 0.50:
            st["groupKeys"] = random_valid_group_keys(fam, g_count, rng)
    else:
        st["groupKeys"] = random_valid_group_keys(fam, g_count, rng)

    if rng.random() < 0.40 and onsets:
        st["firstKeys"] = list(rng.choice(onsets)[1])

    mm = valid_samecol_state(space, st, fam)
    if not ok_m16(mm, max_m, max_guard, max_d, req_g):
        return None, None, None, total_evals

    gh, gev = gpu_relabel_m16(gpu, cpu, space, st, fam, limits, board, max_m, max_guard, max_d, req_g, mode, tag=f"{tag}_g", topk=112)
    total_evals += gev
    if gh is None or time.perf_counter() >= deadline:
        return (gh[0], gh[1], gh[2], total_evals) if gh else (None, None, None, total_evals)

    sd, md, metd, nev = descent_m16(
        space, gpu, cpu, gh[0], fam, limits, board, max_m, max_guard, max_d, req_g, mode,
        max_rounds=5, include_retro_pairs=False, deadline=deadline, tag=f"{tag}_d"
    )
    total_evals += nev
    return sd, md, metd, total_evals


def sa_m16(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    seed: dict,
    fam: str,
    limits: dict,
    board: M16Board,
    rng: random.Random,
    deadline: float,
    max_m: int,
    max_guard: int,
    max_d: int,
    req_g: int | None,
    mode: str = "bp",
    steps: int = 2200,
    tag: str = "sa",
) -> tuple[dict, dict, dict, int]:
    k_cols = len(COLUMN_FAMILIES[fam])
    cur = reorder_columns_first(seed, fam) or copy.deepcopy(seed)
    cur_mem = valid_samecol_state(space, cur, fam)
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    if cur_mem is None:
        return cur, cur_mem, cur_met, total_evals
    board.record(cur, cur_mem, cur_met, tag)
    best_adm = (copy.deepcopy(cur), cur_mem, cur_met) if ok_m16(cur_mem, max_m, max_guard, max_d, req_g) else None
    best_obj = obj_m16(cur_met, limits, mode) if best_adm else 1e9
    forbid_p = () if mode == "pure" else (("sh",) if mode == "rp65" else ("sh", "zh"))

    def energy(mem: dict, met: dict, frac: float) -> float:
        e = obj_m16(met, limits, mode, scale=1.2 + 2.4 * frac)
        if mem["m"] > max_m:
            e += (0.04 + 0.35 * frac) * (mem["m"] - max_m)
        if mem["guard"] > max_guard:
            e += (0.04 + 0.35 * frac) * (mem["guard"] - max_guard)
        if mem["d"] > max_d:
            e += (0.06 + 0.45 * frac) * (mem["d"] - max_d)
        return e

    cur_e = energy(cur_mem, cur_met, 0.0)
    t_hi, t_lo = 0.015, 0.00005
    batch_sz = 8
    did_mid = False
    step = 0
    while step < steps and time.perf_counter() < deadline:
        frac = step / max(1, steps)
        temp = t_hi * ((t_lo / t_hi) ** frac)
        soft = frac < 0.42
        if not did_mid and frac >= 0.50 and ok_m16(cur_mem, max_m, max_guard, max_d, req_g):
            did_mid = True
            gh, gev = gpu_relabel_m16(gpu, cpu, space, cur, fam, limits, board, max_m, max_guard, max_d, req_g, mode, tag=f"{tag}_mid", topk=80)
            total_evals += gev
            if gh is not None:
                ge = energy(gh[1], gh[2], frac)
                if ge < cur_e - 1e-9:
                    cur, cur_mem, cur_met, cur_e = gh[0], gh[1], gh[2], ge
                    ao = obj_m16(gh[2], limits, mode)
                    if ao < best_obj - 1e-12:
                        best_obj = ao
                        best_adm = (copy.deepcopy(gh[0]), gh[1], gh[2])

        props = []
        for _ in range(batch_sz):
            for _try in range(28):
                st = copy.deepcopy(cur)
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
                    ri = rng.choice(mov)
                    tgt = rng.randrange(g_now)
                    if tgt == p[ri]:
                        continue
                    p[ri] = tgt
                elif u < 0.50:
                    a, b = rng.sample(range(18), 2)
                    if p[a] == p[b]:
                        continue
                    p[a], p[b] = p[b], p[a]
                elif u < 0.62:
                    g1, g2 = rng.sample(range(g_now), 2)
                    st["partition"] = [g2 if x == g1 else (g1 if x == g2 else x) for x in p]
                elif u < 0.74:
                    if g_now <= k_cols + 1:
                        continue
                    r = rng.randrange(3)
                    rcnt = {k: gk[r].count(k) for k in TONE_REGIONS[r]}
                    dups = [g for g in range(k_cols, g_now) if rcnt[gk[r][g]] >= 2]
                    uniqs = [g for g in range(k_cols, g_now) if rcnt[gk[r][g]] == 1]
                    if dups and uniqs:
                        gu = rng.choice(uniqs)
                        gd = rng.choice(dups)
                        old_k = gk[r][gu]
                        gk[r][gu] = rng.choice(TONE_REGIONS[r])
                        gk[r][gd] = old_k
                    else:
                        g = rng.randrange(k_cols, g_now)
                        gk[r][g] = rng.choice(TONE_REGIONS[r])
                elif u < 0.85:
                    if g_now <= k_cols:
                        continue
                    g = rng.randrange(k_cols, g_now)
                    r = rng.randrange(3)
                    gk[r][g] = rng.choice(TONE_REGIONS[r])
                else:
                    if rng.random() < 0.55:
                        which = rng.choice(["zh", "ch", "sh", "aeo"])
                        choices = [k for k in SOUND_KEYS if not (which in forbid_p and k == "P")]
                        k_ch = rng.choice(choices)
                        if which == "aeo":
                            for n in ("A", "E", "O"):
                                fk[space.atom_idx["zero-" + n]] = k_ch
                        else:
                            fk[space.atom_idx[which]] = k_ch
                    else:
                        moved = [i for i in space.ordinary_indices if fk[i] != space.atoms[i]["baselineKey"]]
                        unmoved = [i for i in space.ordinary_indices if fk[i] == space.atoms[i]["baselineKey"]]
                        if moved and rng.random() < 0.7:
                            ir = rng.choice(moved)
                            inw = rng.choice(unmoved)
                            fk[ir] = space.atoms[ir]["baselineKey"]
                            fk[inw] = rng.choice(SOUND_KEYS)
                        else:
                            fk[rng.choice(space.ordinary_indices)] = rng.choice(SOUND_KEYS)
                m = valid_samecol_state(space, st, fam)
                if m is None or m["carriers"] != 1 or m["wy"] > 0:
                    continue
                if req_g is not None and m["g"] != req_g:
                    continue
                if soft:
                    if m["m"] <= max_m + 2 and m["guard"] <= min(23, max_guard + 1) and m["d"] <= max_d + 1:
                        props.append((st, m))
                        break
                else:
                    if ok_m16(m, max_m, max_guard, max_d, req_g):
                        props.append((st, m))
                        break
        if not props:
            step += batch_sz
            continue
        same_fk = all(ps["firstKeys"] == cur["firstKeys"] for ps, _ in props)
        mets = cpu.eval_states(space, [ps for ps, _ in props], shared_first_keys=same_fk)
        total_evals += len(props)
        es = []
        for (ps, pm), pmet in zip(props, mets):
            if ok_m16(pm, 16, 22, 2):
                board.record(ps, pm, pmet, tag)
            if ok_m16(pm, max_m, max_guard, max_d, req_g):
                ao = obj_m16(pmet, limits, mode)
                if ao < best_obj - 1e-12:
                    best_obj = ao
                    best_adm = (copy.deepcopy(ps), pm, pmet)
            es.append(energy(pm, pmet, frac))
        pi = min(range(len(es)), key=lambda i: es[i]) if rng.random() < 0.65 else rng.randrange(len(es))
        de = es[pi] - cur_e
        if de < 0 or rng.random() < math.exp(-de / max(temp, 1e-9)):
            cur, cur_mem, cur_met, cur_e = props[pi][0], props[pi][1], mets[pi], es[pi]
        if not soft and not ok_m16(cur_mem, max_m, max_guard, max_d, req_g) and best_adm is not None:
            cur, cur_mem, cur_met = copy.deepcopy(best_adm[0]), best_adm[1], best_adm[2]
            cur_e = energy(cur_mem, cur_met, frac)
        step += batch_sz

    if best_adm is not None and time.perf_counter() < deadline:
        sd, md, metd, nev = descent_m16(
            space, gpu, cpu, best_adm[0], fam, limits, board, max_m, max_guard, max_d, req_g, mode, max_rounds=4, deadline=deadline, tag=f"{tag}_d"
        )
        total_evals += nev
        return sd, md, metd, total_evals
    return cur, cur_mem, cur_met, total_evals


def collapse_rules4_to_rules3(part: list[int], g_count: int) -> list[list[int]]:
    """Deterministically generate all natural rules=4 -> rules=3 (6-singleton) collapses of a G=9 partition."""
    groups = [[r for r in range(18) if part[r] == g] for g in range(g_count)]
    multi = [g for g in range(g_count) if len(groups[g]) >= 2]
    out = []
    for g_keep in multi:
        other_multi = [g for g in multi if g != g_keep]
        for keep_r in groups[g_keep]:
            rem = [r for r in groups[g_keep] if r != keep_r]
            for tgt in other_multi:
                sp = list(part)
                for r in rem:
                    sp[r] = tgt
                if len(set(sp)) == g_count and sum(sp.count(g) > 1 for g in range(g_count)) <= 3:
                    out.append(sp)
    return out


def main():
    parser = argparse.ArgumentParser(description="Deep multi-path explorer for M<=16, D<=2 memory trench")
    parser.add_argument("--minutes", type=float, default=40.0)
    parser.add_argument("--out", type=str, default=str(ROOT / "research/.cache/samecol-2121/m16-d2-deep.json"))
    args = parser.parse_args()

    set_below_normal_priority()
    budget_sec = args.minutes * 60.0
    t0 = time.perf_counter()

    space = Toned2121Space()
    ev = ExactV52Evaluator()
    gpu = GpuQapRelabeler(ev)
    cpu = FastCpuV52Scorer(ev, max_threads=6)
    rng = random.Random(202612018)

    try:
        base_state = load_7e_baseline()
        base_m = ev.evaluate(space, base_state)
        limits = {k: base_m[k] for k in ("pinky", "rightPinky", "maxFinger", "sameFingerOther")}
        frontier = json.loads((ROOT / "research/notes/2026-12-01-samecol-2121-frontier.json").read_text(encoding="utf8"))
        bmap = {r["id"]: r["state"] for r in frontier["bothPinkyLowSuperiors"]["layouts"]}
        dmap = {r["id"]: r["state"] for r in frontier["m17DeepBothPinkyExploration"]["layouts"]}
        udmmap = {r["id"]: r["state"] for r in frontier["ultraLowDMLowRightPinkyFrontier"]["layouts"]}

        ref_m16 = dmap["wsz4_m16_bothPinky_9183"]
        ref_m17 = bmap["wsx4_m17_bothPinky_9159"]

        bp_onsets = [
            ("kCpS_KPE_R", build_fk(space, [("k", "C"), ("p", "S")], "K", "P", "E", "R")),
            ("kSpC_KPE_R", build_fk(space, [("k", "S"), ("p", "C")], "K", "P", "E", "R")),
            ("kRpS_KPE_C", build_fk(space, [("k", "R"), ("p", "S")], "K", "P", "E", "C")),
            ("kCpN_KPE_R", build_fk(space, [("k", "C"), ("p", "N")], "K", "P", "E", "R")),
        ]
        d1_onsets = [
            ("d1_kS_KPE_C", build_fk(space, [("k", "S")], "K", "P", "E", "C")),
            ("d1_kS_KPE_R", build_fk(space, [("k", "S")], "K", "P", "E", "R")),
            ("d1_kC_KPE_R", build_fk(space, [("k", "C")], "K", "P", "E", "R")),
            ("d1_pS_PKE_R", build_fk(space, [("p", "S")], "P", "K", "E", "R")),
        ]
        strict_onsets = [
            ("kPsC_KSE_R", build_fk(space, [("k", "P"), ("s", "C")], "K", "S", "E", "R")),
            ("kPcS_KCE_R", build_fk(space, [("k", "P"), ("c", "S")], "K", "C", "E", "R")),
        ]
        rp65_onsets = [
            ("kRpS_PEK_C", build_fk(space, [("k", "R"), ("p", "S")], "P", "E", "K", "C")),
            ("kCpS_PEK_R", build_fk(space, [("k", "C"), ("p", "S")], "P", "E", "K", "R")),
        ]
        pure_onsets = [
            ("kRpS_KEP_C", build_fk(space, [("k", "R"), ("p", "S")], "K", "E", "P", "C")),
            ("kCpS_KEP_R", build_fk(space, [("k", "C"), ("p", "S")], "K", "E", "P", "R")),
            ("kRpS_PEK_C", build_fk(space, [("k", "R"), ("p", "S")], "P", "E", "K", "C")),
        ]

        # Build rich deterministic rules=3 collapses of ref_m17 + ref_m16!
        collapses_17 = collapse_rules4_to_rules3(ref_m17["partition"], 9)
        rng.shuffle(collapses_17)
        elite_r3_parts = [
            ("wsz4_m16_ref", ref_m16["partition"]),
        ] + [(f"c17_{i}", p) for i, p in enumerate(collapses_17[:14])]

        all_results = {}
        total_evals = 0

        fam_plan = (
            ("wsx4", 0.38),
            ("wsz4", 0.26),
            ("vsplit5", 0.20),
            ("center4", 0.16),
        )

        for fam, f_share in fam_plan:
            f_sec = budget_sec * f_share
            f_end = time.perf_counter() + f_sec
            board = M16Board(space, limits, fam)
            has_g8 = len(COLUMN_FAMILIES[fam]) <= 4
            log(f"=== M<=16 FAMILY [{fam}] budget={f_sec/60:.1f} min (has_g8={has_g8}) ===")

            # Seed existing M=16 reference directly if compatible
            if reorder_columns_first(ref_m16, fam) is not None:
                m0 = cpu.eval_states(space, [ref_m16])[0]
                total_evals += 1
                board.record(ref_m16, valid_samecol_state(space, ref_m16, fam), m0, "seed_ref_m16")

            # 1a. Sweep elite rules=3 partitions x bp_onsets, strict_onsets, rp65_onsets, pure_onsets
            hits_bp, hits_g8, hits_d1, hits_e4, hits_rp65, hits_pure = [], [], [], [], [], []
            gk9_base = ref_m17["groupKeys"] if fam == "wsx4" else (ref_m16["groupKeys"] if fam == "wsz4" else random_valid_group_keys(fam, 9, rng))

            for pname, part in elite_r3_parts:
                # bp onsets
                for olbl, ofk in bp_onsets[: (3 if pname == "wsz4_m16_ref" else 1)]:
                    for gk in (gk9_base, random_valid_group_keys(fam, 9, rng)):
                        st = {"firstKeys": list(ofk), "groupKeys": copy.deepcopy(gk), "partition": list(part)}
                        gh, gev = gpu_relabel_m16(gpu, cpu, space, st, fam, limits, board, 16, 22, 2, None, "bp", tag=f"r3_{pname}_{olbl}", topk=80)
                        total_evals += gev
                        if gh:
                            hits_bp.append((obj_m16(gh[2], limits, "bp"), f"{pname}_{olbl}", gh[0]))
                # strict ergoAll4
                if pname in ("wsz4_m16_ref", "c17_0", "c17_1", "c17_2"):
                    st = {"firstKeys": list(strict_onsets[0][1]), "groupKeys": copy.deepcopy(gk9_base), "partition": list(part)}
                    gh, gev = gpu_relabel_m16(gpu, cpu, space, st, fam, limits, board, 16, 22, 2, None, "ergoAll4", tag=f"e4_{pname}", topk=80)
                    total_evals += gev
                    if gh:
                        hits_e4.append((obj_m16(gh[2], limits, "ergoAll4"), pname, gh[0]))
                # rp65 & pure
                if pname in ("wsz4_m16_ref", "c17_0", "c17_1", "c17_2", "c17_3"):
                    for on_lbl, on_fk, m_mode, h_arr in (
                        ("rp65", rp65_onsets[0][1], "rp65", hits_rp65),
                        ("pure", pure_onsets[0][1], "pure", hits_pure),
                    ):
                        st = {"firstKeys": list(on_fk), "groupKeys": copy.deepcopy(gk9_base), "partition": list(part)}
                        gh, gev = gpu_relabel_m16(gpu, cpu, space, st, fam, limits, board, 16, 22, 2, None, m_mode, tag=f"{on_lbl}_{pname}", topk=80)
                        total_evals += gev
                        if gh:
                            h_arr.append((obj_m16(gh[2], limits, m_mode), pname, gh[0]))

            # 1b. Fresh random G=9 rules=3 (M=16/22) partitions!
            for fi in range(18 if fam in ("wsx4", "wsz4") else 10):
                st = {
                    "firstKeys": list(bp_onsets[fi % 3][1]),
                    "groupKeys": random_valid_group_keys(fam, 9, rng),
                    "partition": random_partition(9, 3, rng, exact_rules=3),
                }
                gh, gev = gpu_relabel_m16(gpu, cpu, space, st, fam, limits, board, 16, 22, 2, None, "bp", tag=f"fr9r3_{fi}", topk=72)
                total_evals += gev
                if gh:
                    hits_bp.append((obj_m16(gh[2], limits, "bp"), f"fr9r3_{fi}", gh[0]))

            # 1c. Path 2: Fresh G=8 rules=6 (M=16/20) AND rules=5 (M=15/20) partitions!
            if has_g8:
                for fi in range(18 if fam in ("wsx4", "wsz4") else 10):
                    exact_r = 6 if fi < 14 else 5
                    st = {
                        "firstKeys": list(bp_onsets[fi % 3][1]),
                        "groupKeys": random_valid_group_keys(fam, 8, rng),
                        "partition": random_partition(8, exact_r, rng, exact_rules=exact_r),
                    }
                    gh, gev = gpu_relabel_m16(gpu, cpu, space, st, fam, limits, board, 16, 20, 2, 8, "bp", tag=f"fr8r{exact_r}_{fi}", topk=72)
                    total_evals += gev
                    if gh:
                        hits_g8.append((obj_m16(gh[2], limits, "bp"), f"fr8r{exact_r}_{fi}", gh[0]))

            # 1d. Path 3: G=9 D=1 rules=4 (M=16/21)!
            for olbl, ofk in d1_onsets[:3]:
                for part_src in (ref_m17["partition"], udmmap["wsx4_d1_m17_rp522"]["partition"], random_partition(9, 4, rng, exact_rules=4)):
                    st = {"firstKeys": list(ofk), "groupKeys": copy.deepcopy(gk9_base), "partition": list(part_src)}
                    mm = valid_samecol_state(space, st, fam)
                    if ok_m16(mm, 16, 21, 1):
                        gh, gev = gpu_relabel_m16(gpu, cpu, space, st, fam, limits, board, 16, 21, 1, None, "d1", tag=f"d1_{olbl}", topk=80)
                        total_evals += gev
                        if gh:
                            hits_d1.append((obj_m16(gh[2], limits, "d1"), olbl, gh[0]))

            # Immediate fast descent on top sweep hits for bp and g8
            for hlist, mm_m, mm_g, mm_d, req_g, m_mode, cap in (
                (hits_bp, 16, 22, 2, None, "bp", 3),
                (hits_g8, 16, 20, 2, 8, "bp", 3),
                (hits_d1, 16, 21, 1, None, "d1", 2),
                (hits_e4, 16, 22, 2, None, "ergoAll4", 2),
            ):
                hlist.sort(key=lambda x: x[0])
                for _, nm, st_h in hlist[:cap]:
                    if time.perf_counter() >= f_end - 30:
                        break
                    _, _, _, nev = descent_m16(
                        space, gpu, cpu, st_h, fam, limits, board, mm_m, mm_g, mm_d, req_g, m_mode,
                        max_rounds=4, deadline=min(f_end, time.perf_counter() + 20), tag=f"hd_{nm}"
                    )
                    total_evals += nev
            log(f"  [{fam}] Sweep done (evals={total_evals}) | {board.summary()}")

            # 2. Dedicated serial deep optimization per track!
            rem_sec = max(15.0, f_end - time.perf_counter())
            if has_g8:
                plan = [
                    ("m16_bp", 16, 22, 2, None, "bp", 0.30, bp_onsets),
                    ("m16_g8_bp", 16, 20, 2, 8, "bp", 0.18, bp_onsets),
                    ("m15_bp", 15, 22, 2, None, "m15", 0.12, bp_onsets),
                    ("m16_d1_bp", 16, 21, 1, None, "d1", 0.10, d1_onsets[:3]),
                    ("m16_ergoAll4", 16, 22, 2, None, "ergoAll4", 0.10, strict_onsets),
                    ("m16_rp65", 16, 22, 2, None, "rp65", 0.10, rp65_onsets),
                    ("m16_pure", 16, 22, 2, None, "pure", 0.10, pure_onsets),
                ]
            else:
                plan = [
                    ("m16_bp", 16, 22, 2, None, "bp", 0.34, bp_onsets),
                    ("m15_bp", 15, 22, 2, None, "m15", 0.12, bp_onsets),
                    ("m16_d1_bp", 16, 21, 1, None, "d1", 0.12, d1_onsets[:3]),
                    ("m16_ergoAll4", 16, 22, 2, None, "ergoAll4", 0.10, strict_onsets),
                    ("m16_rp65", 16, 22, 2, None, "rp65", 0.16, rp65_onsets),
                    ("m16_pure", 16, 22, 2, None, "pure", 0.16, pure_onsets),
                ]

            for tr_key, max_m, max_guard, max_d, req_g, mode, share, use_onsets in plan:
                dl = min(f_end, time.perf_counter() + rem_sec * share)
                rd = 0
                while time.perf_counter() < dl:
                    ent = board.best[tr_key]
                    if ent is None and tr_key == "m15_bp":
                        # Seed m15 from G=8 rules=5 or G=9 rules=2
                        g_try = 8 if has_g8 else 9
                        r_try = 5 if has_g8 else 2
                        st0 = {"firstKeys": list(bp_onsets[0][1]), "groupKeys": random_valid_group_keys(fam, g_try, rng), "partition": random_partition(g_try, r_try, rng, exact_rules=r_try)}
                        gh, gev = gpu_relabel_m16(gpu, cpu, space, st0, fam, limits, board, 15, 22, 2, None, "m15", tag="m15_init", topk=96)
                        total_evals += gev
                        ent = board.best[tr_key]
                    if ent is None:
                        break
                    if rd == 0:
                        sd, md, metd, nev = descent_m16(
                            space, gpu, cpu, ent["state"], fam, limits, board, max_m, max_guard, max_d, req_g, mode,
                            max_rounds=6, include_retro_pairs=True, deadline=dl, tag=f"{tr_key}_d0"
                        )
                        total_evals += nev
                        if time.perf_counter() < dl - 10:
                            _, _, _, nev2 = surgical_2_3_m16(
                                space, gpu, cpu, sd, fam, limits, board, max_m, max_guard, max_d, req_g, mode, deadline=dl, tag=f"{tr_key}_s0"
                            )
                            total_evals += nev2
                    elif rd % 2 == 1:
                        src_state = ent["state"]
                        arch = board.archive_g8 if req_g == 8 else board.archive_bp
                        if mode == "bp" and arch and rng.random() < 0.40:
                            src_state = rng.choice(arch)["state"]
                        sl, ml, metl, nev = lns_m16(
                            space, gpu, cpu, src_state, fam, limits, board, use_onsets, rng, dl, max_m, max_guard, max_d, req_g, mode, tag=f"{tr_key}_lns{rd}"
                        )
                        total_evals += nev
                        if sl is not None and ml and ok_m16(ml, max_m, max_guard, max_d, req_g) and time.perf_counter() < dl - 10:
                            cur_b = board.best[tr_key]
                            if cur_b is None or metl["cktV52"] <= cur_b["metrics"]["cktV52"] + 0.008:
                                _, _, _, nev2 = surgical_2_3_m16(
                                    space, gpu, cpu, sl, fam, limits, board, max_m, max_guard, max_d, req_g, mode, deadline=dl, tag=f"{tr_key}_ls{rd}"
                                )
                                total_evals += nev2
                    else:
                        sp, mp, metp, nev = sa_m16(
                            space, gpu, cpu, ent["state"], fam, limits, board, rng, dl, max_m, max_guard, max_d, req_g, mode, steps=2000, tag=f"{tr_key}_sa{rd}"
                        )
                        total_evals += nev
                        if mp and ok_m16(mp, max_m, max_guard, max_d, req_g) and time.perf_counter() < dl - 10:
                            _, _, _, nev2 = surgical_2_3_m16(
                                space, gpu, cpu, sp, fam, limits, board, max_m, max_guard, max_d, req_g, mode, deadline=dl, tag=f"{tr_key}_ss{rd}"
                            )
                            total_evals += nev2
                    rd += 1
                log(f"  [{fam} {tr_key}] done (rd={rd}, evals={total_evals}) | {board.summary()}")

            # Final GPU Top-512 polish & Numba verification
            for tr in TRACKS_M16:
                ent = board.best[tr]
                if not ent:
                    continue
                mm = ent["mem"]
                mode = "pure" if tr == "m16_pure" else ("rp65" if tr == "m16_rp65" else ("ergoAll4" if tr == "m16_ergoAll4" else ("d1" if tr == "m16_d1_bp" else ("m15" if tr == "m15_bp" else "bp"))))
                req_g = 8 if tr == "m16_g8_bp" else None
                _, gev = gpu_relabel_m16(gpu, cpu, space, ent["state"], fam, limits, board, mm["m"], mm["guard"], mm["d"], req_g, mode, tag=f"f512_{tr}", topk=512)
                total_evals += gev
            for tr in TRACKS_M16:
                ent = board.best[tr]
                if not ent:
                    continue
                exact = ev.evaluate(space, ent["state"])
                diff = abs(exact["cktV52"] - ent["metrics"]["cktV52"])
                assert diff < 1e-11, f"Numba diff {diff} on {fam}:{tr}"
                ent["metrics"] = {k: v for k, v in exact.items() if k != "tracks"}
                ent["tracks"] = exact["tracks"]
            all_results[fam] = board.best

        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(
                {
                    "version": "samecol-2121-m16-d2-deep-v1",
                    "elapsedSeconds": time.perf_counter() - t0,
                    "totalEvals": total_evals,
                    "baseline": {"id": "CR-REF-7e650f7a4c", "state": base_state, "metrics": {k: v for k, v in base_m.items() if k != "tracks"}},
                    "families": all_results,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf8",
        )
        log(f"M<=16 D<=2 DEEP SEARCH COMPLETE & EXACTLY VERIFIED BY NUMBA (evals={total_evals})!")
    finally:
        cpu.close()
        gpu.close()


if __name__ == "__main__":
    main()
