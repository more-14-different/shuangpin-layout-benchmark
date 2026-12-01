"""Dedicated Explorer for Ultra-Low M (M<=17) AND Ultra-Low D (D<=1 and D=0)
paired with Low Right Pinky (rp <= 5.33% strictly below liandao, AND rp <= 6.45% mild)
on 5-col vsplit5 and 4-col wsx4 under strict wy=0, carriers=1.

Tracks explored strictly serially per family (vsplit5 65% -> wsx4 35%):
  1. m17_rp64        : M <= 17, guard <= 22, D <= 2, rp <= 6.45%
  2. m17_rpStrict    : M <= 17, guard <= 22, D <= 2, rp <= 5.331%
  3. d1_rp64         : D <= 1,  M <= 20, guard <= 23, G in {9,10}, rp <= 6.45%
  4. d1_rpStrict     : D <= 1,  M <= 20, guard <= 23, G in {9,10}, rp <= 5.331%
  5. d1_m17_rpStrict : D <= 1,  M <= 17, guard <= 21, G = 9,      rp <= 5.331%
  6. d0_rpStrict     : D = 0,   M <= 19, guard <= 22, G in {9,10}, rp <= 5.331%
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

TRACKS = (
    "m17_rp64",
    "m17_rpStrict",
    "d1_rp64",
    "d1_rpStrict",
    "d1_m17_rpStrict",
    "d0_rpStrict",
)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def ok_box(mem: dict | None, max_m: int, max_guard: int, max_d: int) -> bool:
    if mem is None:
        return False
    return (
        mem["m"] <= max_m
        and mem["guard"] <= max_guard
        and mem["d"] <= max_d
        and mem["wy"] == 0
        and mem["carriers"] == 1
    )


def rp_obj(met: dict, rp_cap: float, scale: float = 2.5) -> float:
    ex = max(0.0, met["rightPinky"] - rp_cap)
    return met["cktV52"] + scale * (12.0 * ex + 80.0 * ex * ex)


class LowDMRpBoard:
    def __init__(self, space: Toned2121Space, limits: dict, fam: str):
        self.space = space
        self.limits = limits
        self.fam = fam
        self.best: dict[str, dict | None] = {t: None for t in TRACKS}

    def record(self, state: dict, mem: dict | None, met: dict, tag: str) -> None:
        if not ok_box(mem, max_m=20, max_guard=23, max_d=2):
            return
        reord = reorder_columns_first(state, self.fam)
        if reord is None:
            return
        mm = valid_samecol_state(self.space, reord, self.fam)
        if not ok_box(mm, max_m=20, max_guard=23, max_d=2):
            return
        fm = dict(mm)
        fm.update(met)
        ent = {"key": self.space.state_key(reord), "tag": tag, "mem": mm, "metrics": fm, "state": copy.deepcopy(reord)}

        def upd(tr: str):
            cur = self.best[tr]
            if cur is None or fm["cktV52"] < cur["metrics"]["cktV52"] - 1e-12:
                self.best[tr] = copy.deepcopy(ent)

        rp_s = fm["rightPinky"] <= self.limits["rightPinky"] + 1e-12
        rp_64 = fm["rightPinky"] <= 0.0645 + 1e-12
        if mm["m"] <= 17 and mm["guard"] <= 22:
            if rp_64:
                upd("m17_rp64")
            if rp_s:
                upd("m17_rpStrict")
        if mm["d"] <= 1 and mm["m"] <= 20 and mm["guard"] <= 23:
            if rp_64:
                upd("d1_rp64")
            if rp_s:
                upd("d1_rpStrict")
            if mm["m"] <= 17 and mm["guard"] <= 21 and rp_s:
                upd("d1_m17_rpStrict")
        if mm["d"] == 0 and mm["m"] <= 19 and mm["guard"] <= 22 and rp_s:
            upd("d0_rpStrict")

    def summary(self) -> str:
        def f(tr: str) -> str:
            e = self.best[tr]
            if not e:
                return "None"
            m = e["metrics"]
            return f"{m['cktV52']:.5f}(G{e['mem']['g']}M{e['mem']['m']}/{e['mem']['guard']}D{e['mem']['d']},rp{m['rightPinky']*100:.2f}%)"
        return " | ".join(f"{t}={f(t)}" for t in TRACKS)


def record_elites(board: LowDMRpBoard, chunk: list[tuple[dict, dict]], mets: list[dict], limits: dict, tag: str):
    if not chunk:
        return
    rp_l = limits["rightPinky"]
    idxs = set()
    for cond in (
        lambda i: chunk[i][1]["m"] <= 17 and chunk[i][1]["guard"] <= 22 and mets[i]["rightPinky"] <= 0.0645,
        lambda i: chunk[i][1]["m"] <= 17 and chunk[i][1]["guard"] <= 22 and mets[i]["rightPinky"] <= rp_l + 1e-12,
        lambda i: chunk[i][1]["d"] <= 1 and chunk[i][1]["m"] <= 20 and chunk[i][1]["guard"] <= 23 and mets[i]["rightPinky"] <= 0.0645,
        lambda i: chunk[i][1]["d"] <= 1 and chunk[i][1]["m"] <= 20 and chunk[i][1]["guard"] <= 23 and mets[i]["rightPinky"] <= rp_l + 1e-12,
        lambda i: chunk[i][1]["d"] <= 1 and chunk[i][1]["m"] <= 17 and chunk[i][1]["guard"] <= 21 and mets[i]["rightPinky"] <= rp_l + 1e-12,
        lambda i: chunk[i][1]["d"] == 0 and chunk[i][1]["m"] <= 19 and chunk[i][1]["guard"] <= 22 and mets[i]["rightPinky"] <= rp_l + 1e-12,
    ):
        cand = [i for i in range(len(mets)) if cond(i)]
        if cand:
            idxs.add(min(cand, key=lambda i: mets[i]["cktV52"]))
    for i in idxs:
        board.record(chunk[i][0], chunk[i][1], mets[i], tag)


def gpu_relabel_box(
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    space: Toned2121Space,
    state: dict,
    fam: str,
    limits: dict,
    board: LowDMRpBoard,
    rp_cap: float,
    max_m: int,
    max_guard: int,
    max_d: int,
    tag: str,
    topk: int = 128,
) -> tuple[tuple[dict, dict, dict] | None, int]:
    perms = enumerate_family_perms(state, fam)
    n_tot = len(perms)
    if n_tot == 0:
        return None, 0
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

    rp_l = limits["rightPinky"]
    for mask, k in (
        (qap[:, 3] <= rp_cap + 0.004, topk),
        (qap[:, 3] <= rp_l + 0.004, max(64, topk // 2)),
        (qap[:, 3] <= 0.0680, max(64, topk // 2)),
    ):
        if np.any(mask):
            si = np.flatnonzero(mask)
            add_top(si, qap[si, 0], k)
    if not pick:
        add_top(np.arange(n_tot), qap[:, 3], min(64, n_tot))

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
        if not ok_box(mm, 20, 23, 2):
            continue
        board.record(reord, mm, met, tag)
        if ok_box(mm, max_m, max_guard, max_d):
            o = rp_obj(met, rp_cap)
            if o < best_o - 1e-12:
                best_o = o
                best_hit = (reord, mm, met)
    return best_hit, len(cands)


def descent_box(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start: dict,
    fam: str,
    limits: dict,
    board: LowDMRpBoard,
    rp_cap: float,
    max_m: int,
    max_guard: int,
    max_d: int,
    max_rounds: int = 6,
    include_retro_pairs: bool = False,
    deadline: float | None = None,
    tag: str = "desc",
) -> tuple[dict, dict, dict, int]:
    cur = reorder_columns_first(start, fam) or copy.deepcopy(start)
    cur_mem = valid_samecol_state(space, cur, fam)
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    if not ok_box(cur_mem, max_m, max_guard, max_d):
        return cur, cur_mem, cur_met, total_evals
    board.record(cur, cur_mem, cur_met, tag)
    cur_obj = rp_obj(cur_met, rp_cap)
    k_cols = len(COLUMN_FAMILIES[fam])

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
            m = valid_samecol_state(space, st, fam)
            if not ok_box(m, max_m, max_guard, max_d):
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

        if rc and not t_up():
            mets = cpu.eval_states(space, [c[0] for c in rc], shared_first_keys=True)
            total_evals += len(rc)
            record_elites(board, rc, mets, limits, tag)
            bi = min(range(len(mets)), key=lambda i: rp_obj(mets[i], rp_cap))
            bo = rp_obj(mets[bi], rp_cap)
            if bo < cur_obj - 1e-9:
                cur, cur_mem, cur_met, cur_obj = rc[bi][0], rc[bi][1], mets[bi], bo
                improved = True

        if t_up():
            break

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
        if max_d >= 1:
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
                record_elites(board, chunk, mets, limits, tag)
                bi = min(range(len(mets)), key=lambda i: rp_obj(mets[i], rp_cap))
                bo = rp_obj(mets[bi], rp_cap)
                if bo < best_o - 1e-9:
                    best_o = bo
                    best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
            if best_hit is not None:
                cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                improved = True

        if t_up():
            break

        gh, gev = gpu_relabel_box(gpu, cpu, space, cur, fam, limits, board, rp_cap, max_m, max_guard, max_d, tag=f"{tag}_gpu")
        total_evals += gev
        if gh is not None and rp_obj(gh[2], rp_cap) < cur_obj - 1e-9:
            cur, cur_mem, cur_met, cur_obj = gh[0], gh[1], gh[2], rp_obj(gh[2], rp_cap)
            improved = True

        if not improved and include_retro_pairs and not t_up():
            pc = []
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
                    record_elites(board, chunk, mets, limits, tag)
                    bi = min(range(len(mets)), key=lambda i: rp_obj(mets[i], rp_cap))
                    bo = rp_obj(mets[bi], rp_cap)
                    if bo < best_o - 1e-9:
                        best_o = bo
                        best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
                if best_hit is not None:
                    cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                    improved = True

        if not improved:
            break
    return cur, cur_mem, cur_met, total_evals


def surgical_2_3_box(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start: dict,
    fam: str,
    limits: dict,
    board: LowDMRpBoard,
    rp_cap: float,
    max_m: int,
    max_guard: int,
    max_d: int,
    deadline: float | None = None,
    tag: str = "surg",
) -> tuple[dict, dict, dict, int]:
    cur = reorder_columns_first(start, fam) or copy.deepcopy(start)
    cur_mem = valid_samecol_state(space, cur, fam)
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    if not ok_box(cur_mem, max_m, max_guard, max_d):
        return cur, cur_mem, cur_met, total_evals
    cur_obj = rp_obj(cur_met, rp_cap)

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
                record_elites(board, chunk, mets, limits, f"{tag}_3c")
                bi = min(range(len(mets)), key=lambda i: rp_obj(mets[i], rp_cap))
                bo = rp_obj(mets[bi], rp_cap)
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
                        if ok_box(m, max_m, max_guard, max_d):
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
                    record_elites(board, chunk, mets, limits, f"{tag}_2r")
                    bi = min(range(len(mets)), key=lambda i: rp_obj(mets[i], rp_cap))
                    bo = rp_obj(mets[bi], rp_cap)
                    if bo < best_o - 1e-9:
                        best_o = bo
                        best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
                if best_hit is not None:
                    cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                    improved = True

        if improved and not t_up():
            cur, cur_mem, cur_met, nev = descent_box(
                space, gpu, cpu, cur, fam, limits, board, rp_cap, max_m, max_guard, max_d, max_rounds=4, deadline=deadline, tag=f"{tag}_d"
            )
            total_evals += nev
            cur_obj = rp_obj(cur_met, rp_cap)
        else:
            break
    return cur, cur_mem, cur_met, total_evals


def sa_box(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    seed: dict,
    fam: str,
    limits: dict,
    board: LowDMRpBoard,
    rng: random.Random,
    deadline: float,
    rp_cap: float,
    max_m: int,
    max_guard: int,
    max_d: int,
    steps: int = 2000,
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
    best_adm = (copy.deepcopy(cur), cur_mem, cur_met) if ok_box(cur_mem, max_m, max_guard, max_d) else None
    best_obj = rp_obj(cur_met, rp_cap) if best_adm else 1e9

    def energy(mem: dict, met: dict, frac: float) -> float:
        e = rp_obj(met, rp_cap, scale=1.2 + 2.2 * frac)
        if mem["m"] > max_m:
            e += (0.04 + 0.35 * frac) * (mem["m"] - max_m)
        if mem["guard"] > max_guard:
            e += (0.04 + 0.35 * frac) * (mem["guard"] - max_guard)
        if mem["d"] > max_d:
            e += (0.06 + 0.45 * frac) * (mem["d"] - max_d)
        return e

    cur_e = energy(cur_mem, cur_met, 0.0)
    t_hi, t_lo = 0.013, 0.00006
    batch_sz = 8
    did_mid = False
    step = 0
    while step < steps and time.perf_counter() < deadline:
        frac = step / max(1, steps)
        temp = t_hi * ((t_lo / t_hi) ** frac)
        soft = frac < 0.40
        if not did_mid and frac >= 0.50 and ok_box(cur_mem, max_m, max_guard, max_d):
            did_mid = True
            gh, gev = gpu_relabel_box(gpu, cpu, space, cur, fam, limits, board, rp_cap, max_m, max_guard, max_d, tag=f"{tag}_mid", topk=64)
            total_evals += gev
            if gh is not None:
                ge = energy(gh[1], gh[2], frac)
                if ge < cur_e - 1e-9:
                    cur, cur_mem, cur_met, cur_e = gh[0], gh[1], gh[2], ge
                    ao = rp_obj(gh[2], rp_cap)
                    if ao < best_obj - 1e-12:
                        best_obj = ao
                        best_adm = (copy.deepcopy(gh[0]), gh[1], gh[2])

        props = []
        for _ in range(batch_sz):
            for _try in range(25):
                st = copy.deepcopy(cur)
                p = st["partition"]
                gk = st["groupKeys"]
                fk = st["firstKeys"]
                g_now = len(gk[0])
                u = rng.random()
                if u < 0.32:
                    counts = [p.count(g) for g in range(g_now)]
                    mov = [i for i in range(18) if counts[p[i]] > 1]
                    if not mov:
                        continue
                    ri = rng.choice(mov)
                    tgt = rng.randrange(g_now)
                    if tgt == p[ri]:
                        continue
                    p[ri] = tgt
                elif u < 0.55:
                    a, b = rng.sample(range(18), 2)
                    if p[a] == p[b]:
                        continue
                    p[a], p[b] = p[b], p[a]
                elif u < 0.67:
                    g1, g2 = rng.sample(range(g_now), 2)
                    st["partition"] = [g2 if x == g1 else (g1 if x == g2 else x) for x in p]
                elif u < 0.84:
                    if g_now <= k_cols:
                        continue
                    g = rng.randrange(k_cols, g_now)
                    r = rng.randrange(3)
                    gk[r][g] = rng.choice(TONE_REGIONS[r])
                else:
                    if max_d == 0 or rng.random() < 0.55:
                        which = rng.choice(["zh", "ch", "sh", "aeo"])
                        k_ch = rng.choice(SOUND_KEYS)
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
                if soft:
                    if m["m"] <= max_m + 2 and m["guard"] <= min(24, max_guard + 1) and m["d"] <= min(2, max_d + 1):
                        props.append((st, m))
                        break
                else:
                    if ok_box(m, max_m, max_guard, max_d):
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
            if ok_box(pm, 20, 23, 2):
                board.record(ps, pm, pmet, tag)
            if ok_box(pm, max_m, max_guard, max_d):
                ao = rp_obj(pmet, rp_cap)
                if ao < best_obj - 1e-12:
                    best_obj = ao
                    best_adm = (copy.deepcopy(ps), pm, pmet)
            es.append(energy(pm, pmet, frac))
        pi = min(range(len(es)), key=lambda i: es[i]) if rng.random() < 0.65 else rng.randrange(len(es))
        de = es[pi] - cur_e
        if de < 0 or rng.random() < math.exp(-de / max(temp, 1e-9)):
            cur, cur_mem, cur_met, cur_e = props[pi][0], props[pi][1], mets[pi], es[pi]
        if not soft and not ok_box(cur_mem, max_m, max_guard, max_d) and best_adm is not None:
            cur, cur_mem, cur_met = copy.deepcopy(best_adm[0]), best_adm[1], best_adm[2]
            cur_e = energy(cur_mem, cur_met, frac)
        step += batch_sz

    if best_adm is not None and time.perf_counter() < deadline:
        sd, md, metd, nev = descent_box(
            space, gpu, cpu, best_adm[0], fam, limits, board, rp_cap, max_m, max_guard, max_d, max_rounds=4, deadline=deadline, tag=f"{tag}_d"
        )
        total_evals += nev
        return sd, md, metd, total_evals
    return cur, cur_mem, cur_met, total_evals


def generate_exhaustive_d1_d0_onsets(space: Toned2121Space) -> list[tuple[str, list[str]]]:
    """Exhaustively enumerate ALL D=1 single ordinary initial moves (freeing key K1 + E)
    x top low-RP retroflex placements + ALL D=0 retroflex placements!"""
    base_fk = list(space.baseline_first)
    out = []
    seen = set()

    def add(lbl: str, fk: list[str]):
        t = tuple(fk)
        if t not in seen:
            seen.add(t)
            out.append((lbl, fk))

    # 1. ALL D=1 moves: 18 ordinary initials x top 6 complementary targets (including R, C, S, F, P, X)
    #    Frees (E, k_vacated) -> place 2 of (zh, ch, sh) on (E, k_vacated), 3rd on low-collision partner (S/C/R/K/H/J/L/N/P)!
    for idx in space.ordinary_indices:
        nm = space.atoms[idx]["name"]
        bk = space.atoms[idx]["baselineKey"]
        targets = [k for k in ("R", "C", "S", "F", "P", "X", "Q", "Z", "D", "G", "H", "J", "N", "M") if k != bk]
        for t in targets:
            for third in ("S", "C", "R", "N", "H", "J", "L", "K", "P"):
                if third in ("E", bk):
                    continue
                for p_zh, p_ch, p_sh in itertools.permutations(("E", bk, third)):
                    # Skip sh->P since word4 theorem guarantees rp>=7.48%!
                    if p_sh == "P":
                        continue
                    for aeo in ("C", "R", "N"):
                        fk = list(base_fk)
                        fk[idx] = t
                        fk[space.atom_idx["zh"]] = p_zh
                        fk[space.atom_idx["ch"]] = p_ch
                        fk[space.atom_idx["sh"]] = p_sh
                        for n in ("A", "E", "O"):
                            fk[space.atom_idx["zero-" + n]] = aeo
                        add(f"d1_{nm}>{t}_{p_zh}{p_ch}{p_sh}_{aeo}", fk)
    # Prune cleanly by keeping diverse subset? Wait: 18*13*8*4*3 = ~22k -> filter to top right-hand/key moves (~6k)!
    # Better: filter to moves that vacate a right-hand key (H,J,K,L,N,M,P) OR low-freq (S,C,F,R,X,Q,Z)
    # and aeo in ("C","R") -> ~4,500 super-fast!
    filtered = []
    rh = set("HJKLNMP")
    for lbl, fk in out:
        mv = [space.atoms[i]["baselineKey"] for i in space.ordinary_indices if fk[i] != space.atoms[i]["baselineKey"]]
        aeo = fk[space.atom_idx["zero-A"]]
        if (mv and mv[0] in rh and aeo in ("C", "R")) or (mv and mv[0] in "SCFR" and aeo == "R"):
            filtered.append((lbl, fk))

    # 2. Exhaustive D=0 retroflex placements on E + right-hand / low-collision keys (no sh->P!)
    d0_keys = ("E", "S", "C", "K", "H", "J", "L", "N", "M", "R", "F", "P")
    for p_zh, p_ch, p_sh in itertools.permutations(d0_keys, 3):
        if "E" not in (p_zh, p_ch, p_sh) or p_sh == "P":
            continue
        fk = list(base_fk)
        fk[space.atom_idx["zh"]] = p_zh
        fk[space.atom_idx["ch"]] = p_ch
        fk[space.atom_idx["sh"]] = p_sh
        for n in ("A", "E", "O"):
            fk[space.atom_idx["zero-" + n]] = "R"
        filtered.append((f"d0_{p_zh}{p_ch}{p_sh}_R", fk))
    return filtered


def main():
    parser = argparse.ArgumentParser(description="Ultra-low M (<=17) & Ultra-low D (<=1, 0) + Low-RP Explorer")
    parser.add_argument("--minutes", type=float, default=35.0)
    parser.add_argument("--out", type=str, default=str(ROOT / "research/.cache/samecol-2121/lowdm-lowrp.json"))
    args = parser.parse_args()

    set_below_normal_priority()
    budget_sec = args.minutes * 60.0
    t0 = time.perf_counter()

    space = Toned2121Space()
    ev = ExactV52Evaluator()
    gpu = GpuQapRelabeler(ev)
    cpu = FastCpuV52Scorer(ev, max_threads=6)
    rng = random.Random(202612016)

    try:
        base_state = load_7e_baseline()
        base_m = ev.evaluate(space, base_state)
        limits = {k: base_m[k] for k in ("pinky", "rightPinky", "maxFinger", "sameFingerOther")}
        rp_l = limits["rightPinky"]
        frontier = json.loads((ROOT / "research/notes/2026-12-01-samecol-2121-frontier.json").read_text(encoding="utf8"))
        fmap = {r["id"]: r["state"] for r in frontier["frontier"]}
        sibmap = {r["id"]: r["state"] for r in frontier["vsplit5LowMemorySiblings"]["siblings"]}
        lrpmap = {r["id"]: r["state"] for r in frontier["lowMLowRightPinkyFrontier"]["layouts"]}

        d1_d0_onsets = generate_exhaustive_d1_d0_onsets(space)
        log(f"Generated {len(d1_d0_onsets)} exhaustive D<=1 & D=0 low-RP onsets!")

        all_results = {}
        total_evals = 0

        for fam, f_share in (("vsplit5", 0.65), ("wsx4", 0.35)):
            f_sec = budget_sec * f_share
            f_end = time.perf_counter() + f_sec
            board = LowDMRpBoard(space, limits, fam)
            log(f"=== FAMILY [{fam}] budget={f_sec/60:.1f} min ===")

            # Prepare G=10 and G=9 templates for this family
            if fam == "vsplit5":
                tmpl_g10 = fmap["vsplit5_pure_5col"]
                tmpl_g9 = sibmap["vsplit5_g9_m17"]
                m17_seeds = [sibmap["vsplit5_g9_m17"], lrpmap["vsplit5_chP_m18_rp439"]]
            else:
                tmpl_g10 = fmap["wsx4_pure_lp_4col"]
                # Build a clean wsx4 G=9 M<=17 template by GPU-relabeling vsplit5_g9_m17 into wsx4!
                gh0, gev0 = gpu_relabel_box(gpu, cpu, space, sibmap["vsplit5_g9_m17"], fam, limits, board, 0.0645, 17, 22, 2, tag="init_m17_x", topk=128)
                total_evals += gev0
                tmpl_g9 = gh0[0] if gh0 else tmpl_g10
                m17_seeds = [tmpl_g9]

            # 1. Exhaustive D<=1 & D=0 onset screen on BOTH G=10 and G=9 templates!
            top_d1_64, top_d1_strict, top_d0_strict = [], [], []
            for tname, tmpl in (("g10", tmpl_g10), ("g9", tmpl_g9)):
                cands = []
                for lbl, fk in d1_d0_onsets:
                    st = {"firstKeys": fk, "groupKeys": [list(r) for r in tmpl["groupKeys"]], "partition": list(tmpl["partition"])}
                    m = valid_samecol_state(space, st, fam)
                    if ok_box(m, 20, 23, 1):
                        cands.append((lbl, st, m))
                for si in range(0, len(cands), 2048):
                    chunk = cands[si : si + 2048]
                    mets = cpu.eval_states(space, [c[1] for c in chunk], shared_first_keys=False)
                    total_evals += len(chunk)
                    record_elites(board, [(c[1], c[2]) for c in chunk], mets, limits, f"scr_{tname}")
                    for (lbl, st, m), met in zip(chunk, mets):
                        if m["d"] <= 1 and met["rightPinky"] <= 0.0645:
                            top_d1_64.append((met["cktV52"], lbl, st))
                        if m["d"] <= 1 and met["rightPinky"] <= rp_l + 1e-12:
                            top_d1_strict.append((met["cktV52"], lbl, st))
                        if m["d"] == 0 and met["rightPinky"] <= rp_l + 1e-12:
                            top_d0_strict.append((met["cktV52"], lbl, st))
            top_d1_64.sort(key=lambda x: x[0])
            top_d1_strict.sort(key=lambda x: x[0])
            top_d0_strict.sort(key=lambda x: x[0])

            # GPU-relabel top-5 unique onset basins for each D<=1/D=0 bucket!
            for b_name, pool, cap, mm, mg, md in (
                ("d1_64", top_d1_64, 0.0645, 20, 23, 1),
                ("d1_s", top_d1_strict, rp_l, 20, 23, 1),
                ("d0_s", top_d0_strict, rp_l, 19, 22, 0),
            ):
                seen_fk = set()
                done_k = 0
                for _sc, lbl, st in pool:
                    fp = "".join(st["firstKeys"])
                    if fp in seen_fk:
                        continue
                    seen_fk.add(fp)
                    _, gev = gpu_relabel_box(gpu, cpu, space, st, fam, limits, board, cap, mm, mg, md, tag=f"p1_{b_name}", topk=128)
                    total_evals += gev
                    done_k += 1
                    if done_k >= 6:
                        break

            # Seed m17_rp64 and m17_rpStrict explicitly with zh->P and ch->P on M<=17 templates!
            for b_st in m17_seeds:
                for lbl, zhk, chk, shk in (("zhP", "P", "E", "K"), ("chP", "K", "P", "E")):
                    st = copy.deepcopy(b_st)
                    st["firstKeys"][space.atom_idx["zh"]] = zhk
                    st["firstKeys"][space.atom_idx["ch"]] = chk
                    st["firstKeys"][space.atom_idx["sh"]] = shk
                    # If M=18 (rules=5), merge 1 size-2 group to reach M=17 (rules=4)
                    m0 = valid_samecol_state(space, st, fam)
                    cand_m17 = [st] if ok_box(m0, 17, 22, 2) else []
                    if not cand_m17:
                        p0 = st["partition"]
                        g_c = len(st["groupKeys"][0])
                        for sg in [g for g in range(g_c) if p0.count(g) == 2]:
                            mems = [i for i in range(18) if p0[i] == sg]
                            for dst in [g for g in range(g_c) if p0.count(g) >= 2 and g != sg]:
                                for rm in mems:
                                    s2 = copy.deepcopy(st)
                                    s2["partition"][rm] = dst
                                    if ok_box(valid_samecol_state(space, s2, fam), 17, 22, 2):
                                        cand_m17.append(s2)
                    if cand_m17:
                        ms = cpu.eval_states(space, cand_m17, shared_first_keys=True)
                        total_evals += len(cand_m17)
                        bi = min(range(len(ms)), key=lambda i: ms[i]["cktV52"])
                        _, gev = gpu_relabel_box(gpu, cpu, space, cand_m17[bi], fam, limits, board, 0.0645 if lbl == "zhP" else rp_l, 17, 22, 2, tag=f"m17_{lbl}", topk=128)
                        total_evals += gev

            log(f"  [{fam}] Exhaustive D<=1/D=0 & M<=17 screen done (evals={total_evals}) | {board.summary()}")

            # 2. Dedicated serial polish + SA + 2/3-root surgical across ALL 6 tracks!
            rem_sec = max(15.0, f_end - time.perf_counter())
            plan = [
                ("m17_rp64", 0.0645, 17, 22, 2, 0.22),
                ("m17_rpStrict", rp_l, 17, 22, 2, 0.20),
                ("d1_rp64", 0.0645, 20, 23, 1, 0.18),
                ("d1_rpStrict", rp_l, 20, 23, 1, 0.18),
                ("d1_m17_rpStrict", rp_l, 17, 21, 1, 0.12),
                ("d0_rpStrict", rp_l, 19, 22, 0, 0.10),
            ]
            for tr_key, cap, mm, mg, md, share in plan:
                dl = min(f_end, time.perf_counter() + rem_sec * share)
                rd = 0
                while time.perf_counter() < dl:
                    ent = board.best[tr_key]
                    if ent is None:
                        break
                    src = ent["state"]
                    if rd == 0:
                        sd, md_m, metd, nev = descent_box(
                            space, gpu, cpu, src, fam, limits, board, cap, mm, mg, md, max_rounds=6, include_retro_pairs=True, deadline=dl, tag=f"{tr_key}_d0"
                        )
                        total_evals += nev
                        if time.perf_counter() < dl - 10:
                            _, _, _, nev2 = surgical_2_3_box(space, gpu, cpu, sd, fam, limits, board, cap, mm, mg, md, deadline=dl, tag=f"{tr_key}_s0")
                            total_evals += nev2
                    else:
                        sp, mp, metp, nev = sa_box(
                            space, gpu, cpu, src, fam, limits, board, rng, deadline=dl, rp_cap=cap, max_m=mm, max_guard=mg, max_d=md, steps=1800, tag=f"{tr_key}_sa{rd}"
                        )
                        total_evals += nev
                        if mp and ok_box(mp, mm, mg, md) and time.perf_counter() < dl - 12:
                            _, _, _, nev2 = surgical_2_3_box(space, gpu, cpu, sp, fam, limits, board, cap, mm, mg, md, deadline=dl, tag=f"{tr_key}_s{rd}")
                            total_evals += nev2
                    rd += 1
                log(f"  [{fam} {tr_key}] done (rd={rd}, evals={total_evals}) | {board.summary()}")

            # Exact Numba verification
            for tr in TRACKS:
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
                    "version": "samecol-2121-lowdm-lowrp-v1",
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
        log(f"ALL ULTRA-LOW D/M + LOW-RP FINALISTS EXACTLY VERIFIED BY NUMBA (evals={total_evals})!")
    finally:
        cpu.close()
        gpu.close()


if __name__ == "__main__":
    main()
