"""Low-M (M<=18/22 and M<=19/23, D<=2, wy=0) + Low-Right-Pinky (rp<=5.33% and rp<=5.80%)
Explorer for 5-col vsplit5 and 4-col wsx4.

Key structural breakthrough being exploited:
  In word2, rightPinky (P) load = P-onset-load + P-4th-tone-rhyme-load.
  Previously sh->P had rp=7.45% ONLY because a massive 3-4 root rhyme group ALSO sat on upper-row P!
  At G=9, D=2, wy=0:
    1. M<=18/22 (merges=6, rules<=5): placing a tiny single-root rhyme (ou/er/v) on upper-row P
       with sh->P / zh->P / ch->P cuts rp dramatically!
    2. M<=18..19/23 (merges=7, SKIPPING upper-row P completely -> ZERO rhyme hits on P!):
       still 2-3 FULL memory points below liandao (21/24), yet even sh->P drops rp from 7.45%
       down into ~4.0%-4.8% (STRICTLY BELOW liandao's 5.33%!!), while keeping the full
       free-{K,P} speed engine!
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

TRACKS = (
    "rpStrict_m18",      # rp <= 5.331%, M <= 18, guard <= 22
    "rpStrict_m19",      # rp <= 5.331%, M <= 19, guard <= 23 (allows skipping P on upper row!)
    "rpMild_m18",        # rp <= 5.80%,  M <= 18, guard <= 22
    "rpMild_m19",        # rp <= 5.80%,  M <= 19, guard <= 23
    "bothPinky_m19",     # lp <= 9.06% AND rp <= 5.331%, M <= 19, guard <= 23
    "ergoStrict_m19",    # all 4 ergonomics <= liandao, M <= 19, guard <= 23
)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def ok_mem(mem: dict | None, max_m: int = 19, max_guard: int = 23, max_d: int = 2) -> bool:
    if mem is None:
        return False
    return (
        mem["m"] <= max_m
        and mem["guard"] <= max_guard
        and mem["d"] <= max_d
        and mem["wy"] == 0
        and mem["carriers"] == 1
    )


def obj_fn(met: dict, mem: dict, limits: dict, mode: str, scale: float = 2.5) -> float:
    base = met["cktV52"]
    rp_lim = limits["rightPinky"]
    lp_lim = limits["pinky"]
    if mode == "rpStrict":
        ex = max(0.0, met["rightPinky"] - rp_lim)
        return base + scale * (10.0 * ex + 60.0 * ex * ex)
    if mode == "rpMild":
        ex = max(0.0, met["rightPinky"] - 0.0580)
        return base + scale * (10.0 * ex + 60.0 * ex * ex)
    if mode == "bothPinky":
        er = max(0.0, met["rightPinky"] - rp_lim)
        el = max(0.0, met["pinky"] - 0.0905)
        return base + scale * (10.0 * er + 8.0 * el + 50.0 * (er * er + el * el))
    if mode == "ergoStrict":
        er = max(0.0, met["rightPinky"] - rp_lim)
        el = max(0.0, met["pinky"] - lp_lim)
        em = max(0.0, met["maxFinger"] - limits["maxFinger"])
        es = max(0.0, met["sameFingerOther"] - limits["sameFingerOther"])
        return base + scale * (8.0 * er + 7.0 * el + 3.0 * em + 6.0 * es)
    return base


class LowRpBoard:
    def __init__(self, space: Toned2121Space, limits: dict, fam: str):
        self.space = space
        self.limits = limits
        self.fam = fam
        self.best: dict[str, dict | None] = {t: None for t in TRACKS}

    def record(self, state: dict, mem: dict | None, met: dict, tag: str) -> None:
        if not ok_mem(mem, max_m=19, max_guard=23):
            return
        reord = reorder_columns_first(state, self.fam)
        if reord is None:
            return
        mm = valid_samecol_state(self.space, reord, self.fam)
        if not ok_mem(mm, max_m=19, max_guard=23):
            return
        fm = dict(mm)
        fm.update(met)
        ent = {"key": self.space.state_key(reord), "tag": tag, "mem": mm, "metrics": fm, "state": copy.deepcopy(reord)}

        def upd(tr: str):
            cur = self.best[tr]
            if cur is None or fm["cktV52"] < cur["metrics"]["cktV52"] - 1e-12:
                self.best[tr] = copy.deepcopy(ent)

        is_m18 = mm["m"] <= 18 and mm["guard"] <= 22
        rp_strict = fm["rightPinky"] <= self.limits["rightPinky"] + 1e-12
        rp_mild = fm["rightPinky"] <= 0.0580 + 1e-12
        if rp_strict:
            upd("rpStrict_m19")
            if is_m18:
                upd("rpStrict_m18")
            if fm["pinky"] <= 0.0906:
                upd("bothPinky_m19")
        if rp_mild:
            upd("rpMild_m19")
            if is_m18:
                upd("rpMild_m18")
        if is_ergo_strict(fm, self.limits):
            upd("ergoStrict_m19")

    def summary(self) -> str:
        def f(tr: str) -> str:
            e = self.best[tr]
            if not e:
                return "None"
            m = e["metrics"]
            return f"{m['cktV52']:.5f}(M{e['mem']['m']}/{e['mem']['guard']},rp{m['rightPinky']*100:.2f}%)"
        return " ".join(f"{t}={f(t)}" for t in TRACKS)


def record_elites(board: LowRpBoard, chunk: list[tuple[dict, dict]], mets: list[dict], limits: dict, tag: str):
    if not chunk:
        return
    idxs = set()
    for cond in (
        lambda i: mets[i]["rightPinky"] <= limits["rightPinky"] + 1e-12,
        lambda i: mets[i]["rightPinky"] <= limits["rightPinky"] + 1e-12 and chunk[i][1]["m"] <= 18 and chunk[i][1]["guard"] <= 22,
        lambda i: mets[i]["rightPinky"] <= 0.0580,
        lambda i: mets[i]["rightPinky"] <= 0.0580 and chunk[i][1]["m"] <= 18 and chunk[i][1]["guard"] <= 22,
        lambda i: mets[i]["rightPinky"] <= limits["rightPinky"] + 1e-12 and mets[i]["pinky"] <= 0.0906,
        lambda i: is_ergo_strict(mets[i], limits),
    ):
        cand = [i for i in range(len(mets)) if cond(i)]
        if cand:
            idxs.add(min(cand, key=lambda i: mets[i]["cktV52"]))
    for i in idxs:
        board.record(chunk[i][0], chunk[i][1], mets[i], tag)


def gpu_relabel_lowrp(
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    space: Toned2121Space,
    state: dict,
    fam: str,
    limits: dict,
    board: LowRpBoard,
    tag: str,
    topk: int = 128,
) -> tuple[dict[str, tuple[dict, dict, dict]], int]:
    perms = enumerate_family_perms(state, fam)
    n_tot = len(perms)
    if n_tot == 0:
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

    rp_l = limits["rightPinky"]
    for mask, k in (
        (qap[:, 3] <= rp_l + 0.004, topk),
        (qap[:, 3] <= 0.0610, topk),
        ((qap[:, 3] <= rp_l + 0.004) & (qap[:, 2] <= 0.0930), max(48, topk // 2)),
        ((qap[:, 3] <= rp_l + 0.004) & (qap[:, 2] <= limits["pinky"] + 0.004) & (qap[:, 5] <= limits["sameFingerOther"] + 1e-12), max(48, topk // 2)),
    ):
        if np.any(mask):
            si = np.flatnonzero(mask)
            add_top(si, qap[si, 0], k)
    if not pick:
        add_top(np.arange(n_tot), qap[:, 3], min(64, n_tot))

    picked = sorted(pick)
    cands = [apply_perm_to_state(state, perms[i]) for i in picked]
    mets = cpu.eval_states(space, cands, shared_first_keys=True)
    best_by: dict[str, tuple[dict, dict, dict]] = {}
    for st_c, met in zip(cands, mets):
        reord = reorder_columns_first(st_c, fam)
        if reord is None:
            continue
        mm = valid_samecol_state(space, reord, fam)
        if not ok_mem(mm):
            continue
        board.record(reord, mm, met, tag)
        for mode in ("rpStrict", "rpMild", "bothPinky", "ergoStrict"):
            v = obj_fn(met, mm, limits, mode)
            prev = best_by.get(mode)
            if prev is None or v < obj_fn(prev[2], prev[1], limits, mode) - 1e-12:
                best_by[mode] = (reord, mm, met)
    return best_by, len(cands)


def strip_upper_p(state: dict, fam: str, rng: random.Random) -> dict:
    """Replace any upper-row 'P' on non-column groups with another upper-row key (QWERTY),
    giving ZERO 4th-tone rhyme hits on right pinky P!"""
    st = reorder_columns_first(state, fam) or copy.deepcopy(state)
    k_cols = len(COLUMN_FAMILIES[fam])
    gk = st["groupKeys"]
    g_count = len(gk[0])
    alt_keys = [k for k in TONE_REGIONS[0] if k != "P"]
    for g in range(k_cols, g_count):
        if gk[0][g] == "P":
            # Prefer least-used upper key among QWERTY
            counts = [(gk[0].count(k), rng.random(), k) for k in alt_keys]
            counts.sort()
            gk[0][g] = counts[0][2]
    return st


def descent_lowrp(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start: dict,
    fam: str,
    limits: dict,
    board: LowRpBoard,
    mode: str,
    max_m: int,
    max_guard: int,
    max_rounds: int = 6,
    include_retro_pairs: bool = False,
    deadline: float | None = None,
    tag: str = "desc",
) -> tuple[dict, dict, dict, int]:
    cur = reorder_columns_first(start, fam) or copy.deepcopy(start)
    cur_mem = valid_samecol_state(space, cur, fam)
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    if not ok_mem(cur_mem, max_m=max_m, max_guard=max_guard):
        return cur, cur_mem, cur_met, total_evals
    board.record(cur, cur_mem, cur_met, tag)
    cur_obj = obj_fn(cur_met, cur_mem, limits, mode)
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
            if not ok_mem(m, max_m=max_m, max_guard=max_guard):
                return
            k = space.state_key(st)
            if k not in seen:
                seen.add(k)
                bucket.append((st, m))

        # A. Exhaustive rhyme + non-col key neighborhood (allows leaving P unused when max_guard>=23!)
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
            bi = min(range(len(mets)), key=lambda i: obj_fn(mets[i], rc[i][1], limits, mode))
            bo = obj_fn(mets[bi], rc[bi][1], limits, mode)
            if bo < cur_obj - 1e-9:
                cur, cur_mem, cur_met, cur_obj = rc[bi][0], rc[bi][1], mets[bi], bo
                improved = True

        if t_up():
            break

        # B. Exhaustive D<=2 onset neighborhood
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
        for ir in moved:
            for inw in unmoved:
                bk = space.atoms[inw]["baselineKey"]
                for k_ch in SOUND_KEYS:
                    if k_ch != bk:
                        st = copy.deepcopy(cur)
                        st["firstKeys"][ir] = space.atoms[ir]["baselineKey"]
                        st["firstKeys"][inw] = k_ch
                        add_c(st, oc)
        all_i = space.ordinary_indices + [space.atom_idx[n] for n in ("zh", "ch", "sh")]
        for a, b in itertools.combinations(all_i, 2):
            if fk[a] != fk[b]:
                st = copy.deepcopy(cur)
                st["firstKeys"][a], st["firstKeys"][b] = fk[b], fk[a]
                add_c(st, oc)

        if oc and not t_up():
            best_o = cur_obj
            best_hit = None
            for start_i in range(0, len(oc), 1024):
                if t_up():
                    break
                chunk = oc[start_i : start_i + 1024]
                mets = cpu.eval_states(space, [c[0] for c in chunk], shared_first_keys=False)
                total_evals += len(chunk)
                record_elites(board, chunk, mets, limits, tag)
                bi = min(range(len(mets)), key=lambda i: obj_fn(mets[i], chunk[i][1], limits, mode))
                bo = obj_fn(mets[bi], chunk[bi][1], limits, mode)
                if bo < best_o - 1e-9:
                    best_o = bo
                    best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
            if best_hit is not None:
                cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                improved = True

        if t_up():
            break

        # C. GPU low-RP relabeling
        gh, gev = gpu_relabel_lowrp(gpu, cpu, space, cur, fam, limits, board, tag=f"{tag}_gpu")
        total_evals += gev
        if mode in gh:
            sg, mg, metg = gh[mode]
            if ok_mem(mg, max_m=max_m, max_guard=max_guard):
                go = obj_fn(metg, mg, limits, mode)
                if go < cur_obj - 1e-9:
                    cur, cur_mem, cur_met, cur_obj = sg, mg, metg, go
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
                for start_i in range(0, len(pc), 1024):
                    if t_up():
                        break
                    chunk = pc[start_i : start_i + 1024]
                    mets = cpu.eval_states(space, [c[0] for c in chunk], shared_first_keys=False)
                    total_evals += len(chunk)
                    record_elites(board, chunk, mets, limits, tag)
                    bi = min(range(len(mets)), key=lambda i: obj_fn(mets[i], chunk[i][1], limits, mode))
                    bo = obj_fn(mets[bi], chunk[bi][1], limits, mode)
                    if bo < best_o - 1e-9:
                        best_o = bo
                        best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
                if best_hit is not None:
                    cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                    improved = True

        if not improved:
            break
    return cur, cur_mem, cur_met, total_evals


def surgical_2_3_lowrp(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start: dict,
    fam: str,
    limits: dict,
    board: LowRpBoard,
    mode: str,
    max_m: int,
    max_guard: int,
    deadline: float | None = None,
    tag: str = "surg",
) -> tuple[dict, dict, dict, int]:
    cur = reorder_columns_first(start, fam) or copy.deepcopy(start)
    cur_mem = valid_samecol_state(space, cur, fam)
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    if not ok_mem(cur_mem, max_m=max_m, max_guard=max_guard):
        return cur, cur_mem, cur_met, total_evals
    cur_obj = obj_fn(cur_met, cur_mem, limits, mode)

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
            for si in range(0, len(c3), 1024):
                if t_up():
                    break
                chunk = c3[si : si + 1024]
                mets = cpu.eval_states(space, [x[0] for x in chunk], shared_first_keys=True)
                total_evals += len(chunk)
                record_elites(board, chunk, mets, limits, f"{tag}_3c")
                bi = min(range(len(mets)), key=lambda i: obj_fn(mets[i], chunk[i][1], limits, mode))
                bo = obj_fn(mets[bi], chunk[bi][1], limits, mode)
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
                        st_p = list(p)
                        st_p[a] = ga
                        st_p[b] = gb
                        if len(set(st_p)) != g_count:
                            continue
                        if sum(st_p.count(g) > 1 for g in range(g_count)) > max_rules:
                            continue
                        st = {"firstKeys": list(cur["firstKeys"]), "groupKeys": [list(r) for r in cur["groupKeys"]], "partition": st_p}
                        m = valid_samecol_state(space, st, fam)
                        if ok_mem(m, max_m=max_m, max_guard=max_guard):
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
                    bi = min(range(len(mets)), key=lambda i: obj_fn(mets[i], chunk[i][1], limits, mode))
                    bo = obj_fn(mets[bi], chunk[bi][1], limits, mode)
                    if bo < best_o - 1e-9:
                        best_o = bo
                        best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
                if best_hit is not None:
                    cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                    improved = True

        if improved and not t_up():
            cur, cur_mem, cur_met, nev = descent_lowrp(
                space, gpu, cpu, cur, fam, limits, board, mode=mode, max_m=max_m, max_guard=max_guard, max_rounds=4, deadline=deadline, tag=f"{tag}_d"
            )
            total_evals += nev
            cur_obj = obj_fn(cur_met, cur_mem, limits, mode)
        else:
            break
    return cur, cur_mem, cur_met, total_evals


def mutate_lowrp(
    space: Toned2121Space,
    state: dict,
    fam: str,
    rng: random.Random,
    max_m: int,
    max_guard: int,
    soft: bool = False,
) -> tuple[dict, dict] | None:
    k_cols = len(COLUMN_FAMILIES[fam])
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
            ri = rng.choice(mov)
            tgt = rng.randrange(g_now)
            if tgt == p[ri]:
                continue
            p[ri] = tgt
        elif u < 0.52:
            a, b = rng.sample(range(18), 2)
            if p[a] == p[b]:
                continue
            p[a], p[b] = p[b], p[a]
        elif u < 0.64:
            g1, g2 = rng.sample(range(g_now), 2)
            st["partition"] = [g2 if x == g1 else (g1 if x == g2 else x) for x in p]
        elif u < 0.84:
            if g_now <= k_cols:
                continue
            g = rng.randrange(k_cols, g_now)
            r = rng.randrange(3)
            # Bias away from putting upper-row rhyme on P when max_guard>=23!
            if r == 0 and max_guard >= 23 and rng.random() < 0.75:
                gk[0][g] = rng.choice([k for k in TONE_REGIONS[0] if k != "P"])
            else:
                gk[r][g] = rng.choice(TONE_REGIONS[r])
        else:
            sub = rng.random()
            if sub < 0.50:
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
                if moved and rng.random() < 0.65:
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
                return st, m
        else:
            if ok_mem(m, max_m=max_m, max_guard=max_guard):
                return st, m
    return None


def sa_lowrp(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    seed: dict,
    fam: str,
    limits: dict,
    board: LowRpBoard,
    rng: random.Random,
    deadline: float,
    mode: str,
    max_m: int,
    max_guard: int,
    steps: int = 2000,
    tag: str = "sa",
) -> tuple[dict, dict, dict, int]:
    cur = reorder_columns_first(seed, fam) or copy.deepcopy(seed)
    cur_mem = valid_samecol_state(space, cur, fam)
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    if cur_mem is None:
        return cur, cur_mem, cur_met, total_evals
    board.record(cur, cur_mem, cur_met, tag)
    best_adm = (copy.deepcopy(cur), cur_mem, cur_met) if ok_mem(cur_mem, max_m=max_m, max_guard=max_guard) else None
    best_obj = obj_fn(cur_met, cur_mem, limits, mode) if best_adm else 1e9

    def energy(mem: dict, met: dict, frac: float) -> float:
        e = obj_fn(met, mem, limits, mode, scale=1.2 + 2.2 * frac)
        if mem["m"] > max_m:
            e += (0.03 + 0.30 * frac) * (mem["m"] - max_m)
        if mem["guard"] > max_guard:
            e += (0.03 + 0.30 * frac) * (mem["guard"] - max_guard)
        if mem["d"] > 2:
            e += (0.05 + 0.40 * frac) * (mem["d"] - 2)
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
        if not did_mid and frac >= 0.50 and ok_mem(cur_mem, max_m=max_m, max_guard=max_guard):
            did_mid = True
            gh, gev = gpu_relabel_lowrp(gpu, cpu, space, cur, fam, limits, board, tag=f"{tag}_mid", topk=64)
            total_evals += gev
            if mode in gh:
                sg, mg, metg = gh[mode]
                if ok_mem(mg, max_m=max_m, max_guard=max_guard):
                    ge = energy(mg, metg, frac)
                    if ge < cur_e - 1e-9:
                        cur, cur_mem, cur_met, cur_e = sg, mg, metg, ge
                        ao = obj_fn(metg, mg, limits, mode)
                        if ao < best_obj - 1e-12:
                            best_obj = ao
                            best_adm = (copy.deepcopy(sg), mg, metg)
        props = []
        for _ in range(batch_sz):
            r = mutate_lowrp(space, cur, fam, rng, max_m=max_m, max_guard=max_guard, soft=soft)
            if r is not None:
                props.append(r)
        if not props:
            step += batch_sz
            continue
        same_fk = all(ps["firstKeys"] == cur["firstKeys"] for ps, _ in props)
        mets = cpu.eval_states(space, [ps for ps, _ in props], shared_first_keys=same_fk)
        total_evals += len(props)
        es = []
        for (ps, pm), pmet in zip(props, mets):
            if ok_mem(pm, max_m=max_m, max_guard=max_guard):
                board.record(ps, pm, pmet, tag)
                ao = obj_fn(pmet, pm, limits, mode)
                if ao < best_obj - 1e-12:
                    best_obj = ao
                    best_adm = (copy.deepcopy(ps), pm, pmet)
            es.append(energy(pm, pmet, frac))
        pi = min(range(len(es)), key=lambda i: es[i]) if rng.random() < 0.65 else rng.randrange(len(es))
        de = es[pi] - cur_e
        if de < 0 or rng.random() < math.exp(-de / max(temp, 1e-9)):
            cur, cur_mem, cur_met, cur_e = props[pi][0], props[pi][1], mets[pi], es[pi]
        if not soft and not ok_mem(cur_mem, max_m=max_m, max_guard=max_guard) and best_adm is not None:
            cur, cur_mem, cur_met = copy.deepcopy(best_adm[0]), best_adm[1], best_adm[2]
            cur_e = energy(cur_mem, cur_met, frac)
        step += batch_sz

    if best_adm is not None and time.perf_counter() < deadline:
        sd, md, metd, nev = descent_lowrp(
            space, gpu, cpu, best_adm[0], fam, limits, board, mode=mode, max_m=max_m, max_guard=max_guard, max_rounds=4, deadline=deadline, tag=f"{tag}_d"
        )
        total_evals += nev
        return sd, md, metd, total_evals
    return cur, cur_mem, cur_met, total_evals


def make_g9_from_g10(state: dict, fam: str, rng: random.Random) -> dict:
    st = reorder_columns_first(state, fam) or copy.deepcopy(state)
    k_cols = len(COLUMN_FAMILIES[fam])
    p = st["partition"]
    gk = st["groupKeys"]
    while len(gk[0]) > 9:
        g_now = len(gk[0])
        drop_g = rng.randrange(k_cols, g_now)
        sizes = [(p.count(g), rng.random(), g) for g in range(g_now) if g != drop_g]
        sizes.sort()
        tgt_g = sizes[0][2]
        new_tgt = tgt_g - 1 if tgt_g > drop_g else tgt_g
        for i in range(18):
            if p[i] == drop_g:
                p[i] = new_tgt
            elif p[i] > drop_g:
                p[i] -= 1
        for r in range(3):
            del gk[r][drop_g]
    return st


def main():
    parser = argparse.ArgumentParser(description="Low-M (<=18/22 & <=19/23) + Low-Right-Pinky explorer")
    parser.add_argument("--minutes", type=float, default=26.0)
    parser.add_argument("--out", type=str, default=str(ROOT / "research/.cache/samecol-2121/lowm-lowrp.json"))
    args = parser.parse_args()

    set_below_normal_priority()
    budget_sec = args.minutes * 60.0
    t0 = time.perf_counter()

    space = Toned2121Space()
    ev = ExactV52Evaluator()
    gpu = GpuQapRelabeler(ev)
    cpu = FastCpuV52Scorer(ev, max_threads=6)
    rng = random.Random(202612017)

    try:
        base_state = load_7e_baseline()
        base_m = ev.evaluate(space, base_state)
        limits = {k: base_m[k] for k in ("pinky", "rightPinky", "maxFinger", "sameFingerOther")}
        frontier = json.loads((ROOT / "research/notes/2026-12-01-samecol-2121-frontier.json").read_text(encoding="utf8"))
        fmap = {r["id"]: r["state"] for r in frontier["frontier"]}
        sibmap = {r["id"]: r["state"] for r in frontier["vsplit5LowMemorySiblings"]["siblings"]}

        all_results = {}
        total_evals = 0

        # Strictly serial: vsplit5 (62%) -> wsx4 (38%)
        for fam, f_share in (("vsplit5", 0.62), ("wsx4", 0.38)):
            f_sec = budget_sec * f_share
            f_end = time.perf_counter() + f_sec
            board = LowRpBoard(space, limits, fam)
            log(f"=== FAMILY [{fam}] budget={f_sec/60:.1f} min ===")

            # Build rich G=9 seeds WITH and WITHOUT upper-row P stripped!
            seeds = []
            if fam == "vsplit5":
                base_g9s = [sibmap["vsplit5_g9_pure_dbl"], sibmap["vsplit5_g9_lp"], fmap["vsplit5_g9_lowM_5col"]]
            else:
                base_g9s = [make_g9_from_g10(fmap["wsx4_pure_lp_4col"], fam, rng) for _ in range(3)]
                # Also convert vsplit5 G=9 pure into wsx4 via GPU!
                gh0, gev0 = gpu_relabel_lowrp(gpu, cpu, space, sibmap["vsplit5_g9_pure_dbl"], fam, limits, board, tag="init_x", topk=128)
                total_evals += gev0
                for v in gh0.values():
                    base_g9s.append(v[0])

            # Test sh->P, zh->P, ch->P, and k->P WITH upper-row P stripped (ZERO rhyme hits on P!) AND unstripped!
            onset_tweaks = [
                ("shP_kRpS_C", [("k", "R"), ("p", "S")], "K", "E", "P", "C"),
                ("zhP_kRpS_C", [("k", "R"), ("p", "S")], "P", "E", "K", "C"),
                ("chP_kRpS_C", [("k", "R"), ("p", "S")], "K", "P", "E", "C"),
                ("shP_kRpS_N", [("k", "R"), ("p", "S")], "K", "E", "P", "N"),
                ("zhP_kRpS_N", [("k", "R"), ("p", "S")], "P", "E", "K", "N"),
                ("shP_kCpS_R", [("k", "C"), ("p", "S")], "K", "E", "P", "R"),
                ("zhP_kCpS_R", [("k", "C"), ("p", "S")], "P", "E", "K", "R"),
                ("chP_kCpS_R", [("k", "C"), ("p", "S")], "K", "P", "E", "R"),
                ("kPsC_KSE_R", [("k", "P"), ("s", "C")], "K", "S", "E", "R"),
            ]
            for b_st in base_g9s[:2]:
                for lbl, moves, zhk, chk, shk, aeo in onset_tweaks:
                    for strip_p in (True, False):
                        st = copy.deepcopy(b_st)
                        fk = list(space.baseline_first)
                        for nm, kch in moves:
                            fk[space.atom_idx[nm]] = kch
                        fk[space.atom_idx["zh"]] = zhk
                        fk[space.atom_idx["ch"]] = chk
                        fk[space.atom_idx["sh"]] = shk
                        for n in ("A", "E", "O"):
                            fk[space.atom_idx["zero-" + n]] = aeo
                        st["firstKeys"] = fk
                        if strip_p:
                            st = strip_upper_p(st, fam, rng)
                        m = valid_samecol_state(space, st, fam)
                        if ok_mem(m, max_m=19, max_guard=23):
                            met = cpu.eval_states(space, [st])[0]
                            total_evals += 1
                            board.record(st, m, met, f"seed_{lbl}_{'noP' if strip_p else 'wP'}")
                            seeds.append(st)
                            if met["rightPinky"] <= 0.062 and met["cktV52"] < 9.18:
                                _, gev = gpu_relabel_lowrp(gpu, cpu, space, st, fam, limits, board, tag=f"sg_{lbl}", topk=96)
                                total_evals += gev
            log(f"  [{fam}] Seed sweep done (evals={total_evals}) | {board.summary()}")

            # Dedicated serial optimization across the 5 high-impact sub-tracks
            sub_plan = [
                ("rpStrict", "rpStrict_m19", 19, 23, 0.34),
                ("bothPinky", "bothPinky_m19", 19, 23, 0.24),
                ("rpStrict", "rpStrict_m18", 18, 22, 0.18),
                ("rpMild", "rpMild_m18", 18, 22, 0.14),
                ("ergoStrict", "ergoStrict_m19", 19, 23, 0.10),
            ]
            rem_sec = max(10.0, f_end - time.perf_counter())
            for mode, tr_key, max_m, max_guard, share in sub_plan:
                dl = min(f_end, time.perf_counter() + rem_sec * share)
                rd = 0
                while time.perf_counter() < dl:
                    ent = board.best[tr_key] or board.best["rpStrict_m19"] or board.best["rpMild_m19"]
                    src = ent["state"] if ent else seeds[rd % len(seeds)]
                    if rd == 0:
                        sd, md, metd, nev = descent_lowrp(
                            space, gpu, cpu, src, fam, limits, board, mode=mode, max_m=max_m, max_guard=max_guard, max_rounds=6, include_retro_pairs=True, deadline=dl, tag=f"{tr_key}_d0"
                        )
                        total_evals += nev
                        if time.perf_counter() < dl - 10:
                            _, _, _, nev2 = surgical_2_3_lowrp(
                                space, gpu, cpu, sd, fam, limits, board, mode=mode, max_m=max_m, max_guard=max_guard, deadline=dl, tag=f"{tr_key}_s0"
                            )
                            total_evals += nev2
                    else:
                        # Perturb cleanly (keeping P stripped on m19 tracks!)
                        sp, mp, metp, nev = sa_lowrp(
                            space, gpu, cpu, src, fam, limits, board, rng, deadline=dl, mode=mode, max_m=max_m, max_guard=max_guard, steps=1800, tag=f"{tr_key}_sa{rd}"
                        )
                        total_evals += nev
                        if mp and ok_mem(mp, max_m=max_m, max_guard=max_guard) and time.perf_counter() < dl - 12:
                            _, _, _, nev2 = surgical_2_3_lowrp(
                                space, gpu, cpu, sp, fam, limits, board, mode=mode, max_m=max_m, max_guard=max_guard, deadline=dl, tag=f"{tr_key}_s{rd}"
                            )
                            total_evals += nev2
                    rd += 1
                log(f"  [{fam} {tr_key}] done (rd={rd}, evals={total_evals}) | {board.summary()}")

            # Exact Numba verification for family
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
                    "version": "samecol-2121-lowm-lowrp-v1",
                    "elapsedSeconds": time.perf_counter() - t0,
                    "totalEvals": total_evals,
                    "baseline": {
                        "id": "CR-REF-7e650f7a4c",
                        "state": base_state,
                        "metrics": {k: v for k, v in base_m.items() if k != "tracks"},
                    },
                    "families": all_results,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf8",
        )
        log(f"ALL LOW-M LOW-RP FINALISTS EXACTLY VERIFIED BY NUMBA (evals={total_evals})!")
    finally:
        cpu.close()
        gpu.close()


if __name__ == "__main__":
    main()
