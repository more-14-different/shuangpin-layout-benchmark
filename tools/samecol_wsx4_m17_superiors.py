"""Dedicated Hunter for Layouts Strictly Superior to `wsx4_m17_rp476`
(9.161817, M=17/22, lp=9.05%, rp=4.76%, mf=25.79%, sfb=5.49%, home=38.81%).

Hard floor for ALL 5 tiers (strict D<=2, wy=0, carriers=1):
  BOTH pinkies strictly low: lp <= 9.10% AND rp <= 5.331% (strictly <= liandao!)
  (plus dedicated tier4 requiring ALL 4 ergonomics strictly <= liandao!)

Tiers tracked per family (strictly serial: wsx4 18m -> center4 10m -> vsplit5 7m):
  1. m17_bp       : M <= 17, guard <= 22, lp <= 9.10%, rp <= 5.331%
  2. m18_bp       : M <= 18, guard <= 22, lp <= 9.10%, rp <= 5.331%
  3. m20_bp       : M <= 20, guard <= 24, lp <= 9.10%, rp <= 5.331%
  4. m20_ergoAll4 : M <= 20, guard <= 24, ALL 4 ergonomics strictly <= liandao!
  5. m21_bp       : M <= 21, guard <= 24, lp <= 9.10%, rp <= 5.331%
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

TRACKS = ("m17_bp", "m18_bp", "m20_bp", "m20_ergoAll4", "m21_bp")
LP_CAP = 0.0910


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def ok_mem(mem: dict | None, max_m: int = 21, max_guard: int = 24, max_d: int = 2) -> bool:
    if mem is None:
        return False
    return (
        mem["m"] <= max_m
        and mem["guard"] <= max_guard
        and mem["d"] <= max_d
        and mem["wy"] == 0
        and mem["carriers"] == 1
    )


def obj_bp(met: dict, limits: dict, ergo_all4: bool = False, scale: float = 2.5) -> float:
    base = met["cktV52"]
    el = max(0.0, met["pinky"] - (limits["pinky"] if ergo_all4 else 0.0906))
    er = max(0.0, met["rightPinky"] - limits["rightPinky"])
    pen = 10.0 * el + 12.0 * er + 60.0 * (el * el + er * er)
    if ergo_all4:
        em = max(0.0, met["maxFinger"] - limits["maxFinger"])
        es = max(0.0, met["sameFingerOther"] - limits["sameFingerOther"])
        pen += 3.0 * em + 8.0 * es + 50.0 * es * es
    return base + scale * pen


class BothPinkyBoard:
    def __init__(self, space: Toned2121Space, limits: dict, fam: str):
        self.space = space
        self.limits = limits
        self.fam = fam
        self.best: dict[str, dict | None] = {t: None for t in TRACKS}

    def record(self, state: dict, mem: dict | None, met: dict, tag: str) -> None:
        if not ok_mem(mem, 21, 24, 2):
            return
        reord = reorder_columns_first(state, self.fam)
        if reord is None:
            return
        mm = valid_samecol_state(self.space, reord, self.fam)
        if not ok_mem(mm, 21, 24, 2):
            return
        fm = dict(mm)
        fm.update(met)
        bp_ok = fm["pinky"] <= LP_CAP + 1e-12 and fm["rightPinky"] <= self.limits["rightPinky"] + 1e-12
        if not bp_ok:
            return
        ent = {"key": self.space.state_key(reord), "tag": tag, "mem": mm, "metrics": fm, "state": copy.deepcopy(reord)}

        def upd(tr: str):
            cur = self.best[tr]
            if cur is None or fm["cktV52"] < cur["metrics"]["cktV52"] - 1e-12:
                self.best[tr] = copy.deepcopy(ent)

        upd("m21_bp")
        if mm["m"] <= 20:
            upd("m20_bp")
            if is_ergo_strict(fm, self.limits):
                upd("m20_ergoAll4")
        if mm["m"] <= 18 and mm["guard"] <= 22:
            upd("m18_bp")
        if mm["m"] <= 17 and mm["guard"] <= 22:
            upd("m17_bp")

    def summary(self) -> str:
        def f(tr: str) -> str:
            e = self.best[tr]
            if not e:
                return "None"
            m = e["metrics"]
            return f"{m['cktV52']:.5f}(G{e['mem']['g']}M{e['mem']['m']}/{e['mem']['guard']},lp{m['pinky']*100:.2f}%,rp{m['rightPinky']*100:.2f}%,sfb{m['sameFingerOther']*100:.2f}%)"
        return " | ".join(f"{t}={f(t)}" for t in TRACKS)


def record_elites(board: BothPinkyBoard, chunk: list[tuple[dict, dict]], mets: list[dict], limits: dict, tag: str):
    if not chunk:
        return
    rp_l = limits["rightPinky"]
    idxs = set()
    for cond in (
        lambda i: mets[i]["pinky"] <= LP_CAP and mets[i]["rightPinky"] <= rp_l + 1e-12 and chunk[i][1]["m"] <= 17 and chunk[i][1]["guard"] <= 22,
        lambda i: mets[i]["pinky"] <= LP_CAP and mets[i]["rightPinky"] <= rp_l + 1e-12 and chunk[i][1]["m"] <= 18 and chunk[i][1]["guard"] <= 22,
        lambda i: mets[i]["pinky"] <= LP_CAP and mets[i]["rightPinky"] <= rp_l + 1e-12 and chunk[i][1]["m"] <= 20,
        lambda i: is_ergo_strict(mets[i], limits) and chunk[i][1]["m"] <= 20,
        lambda i: mets[i]["pinky"] <= LP_CAP and mets[i]["rightPinky"] <= rp_l + 1e-12,
    ):
        cand = [i for i in range(len(mets)) if cond(i)]
        if cand:
            idxs.add(min(cand, key=lambda i: mets[i]["cktV52"]))
    for i in idxs:
        board.record(chunk[i][0], chunk[i][1], mets[i], tag)


def gpu_relabel_bp(
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    space: Toned2121Space,
    state: dict,
    fam: str,
    limits: dict,
    board: BothPinkyBoard,
    max_m: int,
    max_guard: int,
    ergo_all4: bool,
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
        ((qap[:, 2] <= 0.0935) & (qap[:, 3] <= rp_l + 0.004), topk),
        ((qap[:, 2] <= limits["pinky"] + 0.004) & (qap[:, 3] <= rp_l + 0.004) & (qap[:, 5] <= limits["sameFingerOther"] + 1e-12), max(64, topk // 2)),
        (qap[:, 3] <= rp_l + 0.004, max(48, topk // 3)),
    ):
        if np.any(mask):
            si = np.flatnonzero(mask)
            add_top(si, qap[si, 0], k)
    if not pick:
        add_top(np.arange(n_tot), qap[:, 2] + qap[:, 3], min(64, n_tot))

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
        if not ok_mem(mm, 21, 24, 2):
            continue
        board.record(reord, mm, met, tag)
        if ok_mem(mm, max_m, max_guard, 2):
            o = obj_bp(met, limits, ergo_all4)
            if o < best_o - 1e-12:
                best_o = o
                best_hit = (reord, mm, met)
    return best_hit, len(cands)


def descent_bp(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start: dict,
    fam: str,
    limits: dict,
    board: BothPinkyBoard,
    max_m: int,
    max_guard: int,
    ergo_all4: bool = False,
    max_rounds: int = 6,
    include_retro_pairs: bool = False,
    deadline: float | None = None,
    tag: str = "desc",
) -> tuple[dict, dict, dict, int]:
    cur = reorder_columns_first(start, fam) or copy.deepcopy(start)
    cur_mem = valid_samecol_state(space, cur, fam)
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    if not ok_mem(cur_mem, max_m, max_guard, 2):
        return cur, cur_mem, cur_met, total_evals
    board.record(cur, cur_mem, cur_met, tag)
    cur_obj = obj_bp(cur_met, limits, ergo_all4)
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
            if not ok_mem(m, max_m, max_guard, 2):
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
            bi = min(range(len(mets)), key=lambda i: obj_bp(mets[i], limits, ergo_all4))
            bo = obj_bp(mets[bi], limits, ergo_all4)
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
                    if name in ("sh", "zh") and k_ch == "P":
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
                record_elites(board, chunk, mets, limits, tag)
                bi = min(range(len(mets)), key=lambda i: obj_bp(mets[i], limits, ergo_all4))
                bo = obj_bp(mets[bi], limits, ergo_all4)
                if bo < best_o - 1e-9:
                    best_o = bo
                    best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
            if best_hit is not None:
                cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                improved = True

        if t_up():
            break

        gh, gev = gpu_relabel_bp(gpu, cpu, space, cur, fam, limits, board, max_m, max_guard, ergo_all4, tag=f"{tag}_gpu")
        total_evals += gev
        if gh is not None and obj_bp(gh[2], limits, ergo_all4) < cur_obj - 1e-9:
            cur, cur_mem, cur_met, cur_obj = gh[0], gh[1], gh[2], obj_bp(gh[2], limits, ergo_all4)
            improved = True

        if not improved and include_retro_pairs and not t_up():
            pc = []
            specials = [space.atom_idx["zh"], space.atom_idx["ch"], space.atom_idx["sh"], -1]
            for s1, s2 in itertools.combinations(specials, 2):
                for k1 in SOUND_KEYS:
                    if s1 in (space.atom_idx["zh"], space.atom_idx["sh"]) and k1 == "P":
                        continue
                    for k2 in SOUND_KEYS:
                        if s2 in (space.atom_idx["zh"], space.atom_idx["sh"]) and k2 == "P":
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
                    record_elites(board, chunk, mets, limits, tag)
                    bi = min(range(len(mets)), key=lambda i: obj_bp(mets[i], limits, ergo_all4))
                    bo = obj_bp(mets[bi], limits, ergo_all4)
                    if bo < best_o - 1e-9:
                        best_o = bo
                        best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
                if best_hit is not None:
                    cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                    improved = True

        if not improved:
            break
    return cur, cur_mem, cur_met, total_evals


def surgical_2_3_bp(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start: dict,
    fam: str,
    limits: dict,
    board: BothPinkyBoard,
    max_m: int,
    max_guard: int,
    ergo_all4: bool = False,
    deadline: float | None = None,
    tag: str = "surg",
) -> tuple[dict, dict, dict, int]:
    cur = reorder_columns_first(start, fam) or copy.deepcopy(start)
    cur_mem = valid_samecol_state(space, cur, fam)
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    if not ok_mem(cur_mem, max_m, max_guard, 2):
        return cur, cur_mem, cur_met, total_evals
    cur_obj = obj_bp(cur_met, limits, ergo_all4)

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
                bi = min(range(len(mets)), key=lambda i: obj_bp(mets[i], limits, ergo_all4))
                bo = obj_bp(mets[bi], limits, ergo_all4)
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
                        if ok_mem(m, max_m, max_guard, 2):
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
                    bi = min(range(len(mets)), key=lambda i: obj_bp(mets[i], limits, ergo_all4))
                    bo = obj_bp(mets[bi], limits, ergo_all4)
                    if bo < best_o - 1e-9:
                        best_o = bo
                        best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
                if best_hit is not None:
                    cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                    improved = True

        if improved and not t_up():
            cur, cur_mem, cur_met, nev = descent_bp(
                space, gpu, cpu, cur, fam, limits, board, max_m, max_guard, ergo_all4, max_rounds=4, deadline=deadline, tag=f"{tag}_d"
            )
            total_evals += nev
            cur_obj = obj_bp(cur_met, limits, ergo_all4)
        else:
            break
    return cur, cur_mem, cur_met, total_evals


def sa_bp(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    seed: dict,
    fam: str,
    limits: dict,
    board: BothPinkyBoard,
    rng: random.Random,
    deadline: float,
    max_m: int,
    max_guard: int,
    ergo_all4: bool = False,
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
    best_adm = (copy.deepcopy(cur), cur_mem, cur_met) if ok_mem(cur_mem, max_m, max_guard, 2) else None
    best_obj = obj_bp(cur_met, limits, ergo_all4) if best_adm else 1e9

    def energy(mem: dict, met: dict, frac: float) -> float:
        e = obj_bp(met, limits, ergo_all4, scale=1.2 + 2.2 * frac)
        if mem["m"] > max_m:
            e += (0.04 + 0.35 * frac) * (mem["m"] - max_m)
        if mem["guard"] > max_guard:
            e += (0.04 + 0.35 * frac) * (mem["guard"] - max_guard)
        if mem["d"] > 2:
            e += (0.06 + 0.45 * frac) * (mem["d"] - 2)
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
        if not did_mid and frac >= 0.50 and ok_mem(cur_mem, max_m, max_guard, 2):
            did_mid = True
            gh, gev = gpu_relabel_bp(gpu, cpu, space, cur, fam, limits, board, max_m, max_guard, ergo_all4, tag=f"{tag}_mid", topk=64)
            total_evals += gev
            if gh is not None:
                ge = energy(gh[1], gh[2], frac)
                if ge < cur_e - 1e-9:
                    cur, cur_mem, cur_met, cur_e = gh[0], gh[1], gh[2], ge
                    ao = obj_bp(gh[2], limits, ergo_all4)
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
                elif u < 0.85:
                    if g_now <= k_cols:
                        continue
                    g = rng.randrange(k_cols, g_now)
                    r = rng.randrange(3)
                    gk[r][g] = rng.choice(TONE_REGIONS[r])
                else:
                    if rng.random() < 0.55:
                        which = rng.choice(["zh", "ch", "sh", "aeo"])
                        choices = [k for k in SOUND_KEYS if not (which in ("zh", "sh") and k == "P")]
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
                if soft:
                    if m["m"] <= max_m + 2 and m["guard"] <= min(24, max_guard + 1) and m["d"] <= 3:
                        props.append((st, m))
                        break
                else:
                    if ok_mem(m, max_m, max_guard, 2):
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
            if ok_mem(pm, 21, 24, 2):
                board.record(ps, pm, pmet, tag)
            if ok_mem(pm, max_m, max_guard, 2):
                ao = obj_bp(pmet, limits, ergo_all4)
                if ao < best_obj - 1e-12:
                    best_obj = ao
                    best_adm = (copy.deepcopy(ps), pm, pmet)
            es.append(energy(pm, pmet, frac))
        pi = min(range(len(es)), key=lambda i: es[i]) if rng.random() < 0.65 else rng.randrange(len(es))
        de = es[pi] - cur_e
        if de < 0 or rng.random() < math.exp(-de / max(temp, 1e-9)):
            cur, cur_mem, cur_met, cur_e = props[pi][0], props[pi][1], mets[pi], es[pi]
        if not soft and not ok_mem(cur_mem, max_m, max_guard, 2) and best_adm is not None:
            cur, cur_mem, cur_met = copy.deepcopy(best_adm[0]), best_adm[1], best_adm[2]
            cur_e = energy(cur_mem, cur_met, frac)
        step += batch_sz

    if best_adm is not None and time.perf_counter() < deadline:
        sd, md, metd, nev = descent_bp(
            space, gpu, cpu, best_adm[0], fam, limits, board, max_m, max_guard, ergo_all4, max_rounds=4, deadline=deadline, tag=f"{tag}_d"
        )
        total_evals += nev
        return sd, md, metd, total_evals
    return cur, cur_mem, cur_met, total_evals


def main():
    parser = argparse.ArgumentParser(description="Hunt layouts strictly superior to wsx4_m17_rp476 (both pinkies low + low M)")
    parser.add_argument("--minutes", type=float, default=35.0)
    parser.add_argument("--out", type=str, default=str(ROOT / "research/.cache/samecol-2121/wsx4-m17-superiors.json"))
    args = parser.parse_args()

    set_below_normal_priority()
    budget_sec = args.minutes * 60.0
    t0 = time.perf_counter()

    space = Toned2121Space()
    ev = ExactV52Evaluator()
    gpu = GpuQapRelabeler(ev)
    cpu = FastCpuV52Scorer(ev, max_threads=6)
    rng = random.Random(202612015)

    try:
        base_state = load_7e_baseline()
        base_m = ev.evaluate(space, base_state)
        limits = {k: base_m[k] for k in ("pinky", "rightPinky", "maxFinger", "sameFingerOther")}
        frontier = json.loads((ROOT / "research/notes/2026-12-01-samecol-2121-frontier.json").read_text(encoding="utf8"))
        fmap = {r["id"]: r["state"] for r in frontier["frontier"]}
        sibmap = {r["id"]: r["state"] for r in frontier["vsplit5LowMemorySiblings"]["siblings"]}
        lrpmap = {r["id"]: r["state"] for r in frontier["lowMLowRightPinkyFrontier"]["layouts"]}
        udmmap = {r["id"]: r["state"] for r in frontier["ultraLowDMLowRightPinkyFrontier"]["layouts"]}

        # Rich pool of ch->P (both sh->K AND zh->K!!) + no-P onset variants!
        chp_onsets = [
            # Key new hypothesis: sh->K (higher freq on RIGHT hand!), ch->P (low rp!), zh->E!
            ("kRpS_EKP_C", [("k", "R"), ("p", "S")], "E", "P", "K", "C"),
            ("kRpS_EKP_N", [("k", "R"), ("p", "S")], "E", "P", "K", "N"),
            ("kRpS_KPE_C", [("k", "R"), ("p", "S")], "K", "P", "E", "C"),
            ("kRpS_KPE_N", [("k", "R"), ("p", "S")], "K", "P", "E", "N"),
            ("kCpS_EKP_R", [("k", "C"), ("p", "S")], "E", "P", "K", "R"),
            ("kCpS_KPE_R", [("k", "C"), ("p", "S")], "K", "P", "E", "R"),
            ("kFpS_EKP_C", [("k", "F"), ("p", "S")], "E", "P", "K", "C"),
            ("kFpS_KPE_C", [("k", "F"), ("p", "S")], "K", "P", "E", "C"),
            ("kSpC_EKP_R", [("k", "S"), ("p", "C")], "E", "P", "K", "R"),
            ("kSpC_KPE_R", [("k", "S"), ("p", "C")], "K", "P", "E", "R"),
            ("kRpF_EKP_C", [("k", "R"), ("p", "F")], "E", "P", "K", "C"),
            ("kRpF_KPE_C", [("k", "R"), ("p", "F")], "K", "P", "E", "C"),
            ("kPsC_KSE_R", [("k", "P"), ("s", "C")], "K", "S", "E", "R"),
            ("kPsC_ESK_R", [("k", "P"), ("s", "C")], "E", "S", "K", "R"),
        ]

        all_results = {}
        total_evals = 0

        for fam, f_share in (("wsx4", 0.52), ("center4", 0.28), ("vsplit5", 0.20)):
            f_sec = budget_sec * f_share
            f_end = time.perf_counter() + f_sec
            board = BothPinkyBoard(space, limits, fam)
            log(f"=== FAMILY [{fam}] budget={f_sec/60:.1f} min ===")

            # Gather G=9 (M<=17, M<=18) AND G=10 (M<=20, M<=21) templates!
            tmpls = [
                ("m17_wsx", udmmap["wsx4_m17_rp476"]),
                ("m18_v5", lrpmap["vsplit5_chP_m18_bothPinky"]),
                ("m20_wsx", lrpmap["wsx4_chP_m20_rp481"]),
                ("m20_v5", lrpmap["vsplit5_chP_m20_rp439"]),
                ("g10_wsx", fmap["wsx4_pure_lp_4col"]),
                ("g10_c4", fmap["center4_lp_4col"]),
            ]

            # 1. Rapid onset x template GPU Pareto relabeling sweep!
            for tname, tmpl in tmpls:
                for lbl, moves, zhk, chk, shk, aeo in chp_onsets:
                    st = copy.deepcopy(tmpl)
                    fk = list(space.baseline_first)
                    for nm, kch in moves:
                        fk[space.atom_idx[nm]] = kch
                    fk[space.atom_idx["zh"]] = zhk
                    fk[space.atom_idx["ch"]] = chk
                    fk[space.atom_idx["sh"]] = shk
                    for n in ("A", "E", "O"):
                        fk[space.atom_idx["zero-" + n]] = aeo
                    st["firstKeys"] = fk
                    mm = space.memory(st)
                    if not ok_mem(mm, 21, 24, 2):
                        continue
                    _, gev = gpu_relabel_bp(gpu, cpu, space, st, fam, limits, board, mm["m"], mm["guard"], False, tag=f"sw_{tname}_{lbl}", topk=96)
                    total_evals += gev
            log(f"  [{fam}] Sweep done (evals={total_evals}) | {board.summary()}")

            # 2. Dedicated serial deep optimization across ALL 5 tiers!
            rem_sec = max(15.0, f_end - time.perf_counter())
            plan = [
                ("m17_bp", 17, 22, False, 0.24),
                ("m18_bp", 18, 22, False, 0.22),
                ("m20_bp", 20, 24, False, 0.22),
                ("m20_ergoAll4", 20, 24, True, 0.16),
                ("m21_bp", 21, 24, False, 0.16),
            ]
            for tr_key, max_m, max_guard, ea4, share in plan:
                dl = min(f_end, time.perf_counter() + rem_sec * share)
                rd = 0
                while time.perf_counter() < dl:
                    ent = board.best[tr_key] or board.best["m20_bp"] or board.best["m21_bp"]
                    if ent is None:
                        break
                    src = ent["state"]
                    if rd == 0:
                        sd, md, metd, nev = descent_bp(
                            space, gpu, cpu, src, fam, limits, board, max_m, max_guard, ea4, max_rounds=6, include_retro_pairs=True, deadline=dl, tag=f"{tr_key}_d0"
                        )
                        total_evals += nev
                        if time.perf_counter() < dl - 10:
                            _, _, _, nev2 = surgical_2_3_bp(space, gpu, cpu, sd, fam, limits, board, max_m, max_guard, ea4, deadline=dl, tag=f"{tr_key}_s0")
                            total_evals += nev2
                    else:
                        sp, mp, metp, nev = sa_bp(
                            space, gpu, cpu, src, fam, limits, board, rng, deadline=dl, max_m=max_m, max_guard=max_guard, ergo_all4=ea4, steps=1800, tag=f"{tr_key}_sa{rd}"
                        )
                        total_evals += nev
                        if mp and ok_mem(mp, max_m, max_guard, 2) and time.perf_counter() < dl - 12:
                            _, _, _, nev2 = surgical_2_3_bp(space, gpu, cpu, sp, fam, limits, board, max_m, max_guard, ea4, deadline=dl, tag=f"{tr_key}_s{rd}")
                            total_evals += nev2
                    rd += 1
                log(f"  [{fam} {tr_key}] done (rd={rd}, evals={total_evals}) | {board.summary()}")

            # Final GPU Top-512 exact polish & Numba verification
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
                    "version": "samecol-2121-wsx4-m17-superiors-v1",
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
        log(f"ALL BOTH-PINKY-LOW SUPERIORS EXACTLY VERIFIED BY NUMBA (evals={total_evals})!")
    finally:
        cpu.close()
        gpu.close()


if __name__ == "__main__":
    main()
