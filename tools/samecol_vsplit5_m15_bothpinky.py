"""Dedicated Deep Explorer for 5-Col `vsplit5` (WSZ EDX RFC TGB YHN) at M <= 15
with BOTH Pinkies Strictly Low (lp <= 9.06%, rp <= 5.331%).

Explores ALL mathematical paths to M <= 15 on 5-col vsplit5 (wy=0, carriers=1):
  Path A: G=8, D=2, merges=3, rules<=5 -> M=15/20 (3 singletons + 5 rules, ZERO home-row merges!)
  Path B: G=8, D=1, merges=3, rules<=6 -> M=15/19, D=1 (single moved initial + 6 rules!)
  Path C: G=8, D=2, merges=3, rules<=4 -> M=14/20 (4 singletons + 4 rules, 7 points below liandao!)
  Path D: G=7, D=2, merges=1, rules<=6 -> M=14/19 or 15/19 (quick check in sweep)

Key algorithmic upgrades specifically for 5-col vsplit5 M<=15 both-pinky-low:
  1. Pinky-safe G=8 non-col triple generator: NEVER duplicates Q/P on upper row or Z on lower row!
  2. WSZ-light partition seeding: seeds light roots (ou, er, ao, o, v, e ei, en ng o ong v) on WSZ,
     plus direct lp-fixing ports from vsplit5_g8_m15_pure_9142 (9.1415) & wsx4_g8_m15_20_9208 (9.2077)!
  3. True exact-verified Top-8 low-RP D<=2 onsets + D=1 onsets + strict-ergoAll4 (k->P,s->C) onsets.
  4. Multi-basin LNS ruin-and-recreate + deep SA (soft rules=6 cooling to rules=5) + exhaustive 2/3-root polish.

6 Tracks:
  1. m15_bp       : M<=15/20, D<=2, lp<=9.06%, rp<=5.331% (main target: crush 9.2265, hunt <9.20!)
  2. m15_lowRpSfb : M<=15/20, D<=2, lp<=9.05%, rp<=4.75%, sfb<=5.65%
  3. m15_ergoAll4 : M<=15/20, D<=2, ALL 4 ergonomics strictly <= liandao! (crush 9.2429!)
  4. m15_d1_bp    : M<=15/19, D<=1, lp<=9.08%, rp<=5.331%
  5. m14_bp       : M<=14/20, D<=2, lp<=9.08%, rp<=5.331% (extreme M=14/20!)
  6. m15_lp93     : M<=15/20, D<=2, lp<=9.35%, rp<=5.00% (Pareto knee diagnostic)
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
FAM = "vsplit5"
TRACKS = ("m15_bp", "m15_lowRpSfb", "m15_ergoAll4", "m15_d1_bp", "m14_bp", "m15_lp93")
LP_TIGHT = 0.0906
RP_LOW = 0.0475
SFB_LOW = 0.0565
LP_KNEE = 0.0935
HIGH_FREQ_ROOTS = [10, 16, 0, 5, 2, 1, 3, 4, 6, 7, 8, 11, 13, 15]


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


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


def is_ergo_strict(met: dict, limits: dict) -> bool:
    return (
        met["pinky"] <= limits["pinky"] + 1e-12
        and met["rightPinky"] <= limits["rightPinky"] + 1e-12
        and met["maxFinger"] <= limits["maxFinger"] + 1e-12
        and met["sameFingerOther"] <= limits["sameFingerOther"] + 1e-12
    )


def random_partition(g_count: int, max_rules: int, rng: random.Random, exact_rules: int | None = None) -> list[int]:
    """Generate a diverse random partition of 18 roots into g_count non-empty groups with rules <= max_rules."""
    target_rules = exact_rules if exact_rules is not None else max_rules
    n_single = g_count - target_rules
    assert 0 <= n_single < g_count and target_rules >= 1
    pool = list(range(18))
    weights = [3.5 if r in HIGH_FREQ_ROOTS[:6] else (2.0 if r in HIGH_FREQ_ROOTS else 0.7) for r in pool]
    singles = []
    avail = list(pool)
    w_avail = list(weights)
    for _ in range(n_single):
        chosen = rng.choices(avail, weights=w_avail, k=1)[0]
        idx = avail.index(chosen)
        singles.append(avail.pop(idx))
        w_avail.pop(idx)
    rem = avail
    rng.shuffle(rem)
    groups: list[list[int]] = [[r] for r in singles]
    multi_groups: list[list[int]] = [[rem[2 * i], rem[2 * i + 1]] for i in range(target_rules)]
    for r in rem[2 * target_rules :]:
        multi_groups[rng.randrange(target_rules)].append(r)
    groups.extend(multi_groups)
    rng.shuffle(groups)
    part = [0] * 18
    for gi, grp in enumerate(groups):
        for r in grp:
            part[r] = gi
    return part


def build_fk(space: Toned2121Space, moves: list[tuple[str, str]], zhk: str, chk: str, shk: str, aeo: str) -> list[str]:
    fk = list(space.baseline_first)
    for nm, kch in moves:
        fk[space.atom_idx[nm]] = kch
    fk[space.atom_idx["zh"]] = zhk
    fk[space.atom_idx["ch"]] = chk
    fk[space.atom_idx["sh"]] = shk
    for n in ("A", "E", "O"):
        fk[space.atom_idx["zero-" + n]] = aeo
    return fk


def ok_mem(mem: dict | None, max_m: int = 15, max_guard: int = 20, max_d: int = 2, req_g: int | None = None) -> bool:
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


def obj_m15(met: dict, limits: dict, mode: str = "bp", scale: float = 2.5) -> float:
    base = met["cktV52"]
    if mode == "lp93":
        el = max(0.0, met["pinky"] - LP_KNEE)
        er = max(0.0, met["rightPinky"] - 0.0500)
        return base + scale * (12.0 * el + 12.0 * er + 80.0 * (el * el + er * er))
    lp_lim = limits["pinky"] if mode == "ergoAll4" else (0.0905 if mode == "lowRpSfb" else (0.0908 if mode in ("d1", "m14") else LP_TIGHT))
    rp_lim = RP_LOW if mode == "lowRpSfb" else limits["rightPinky"]
    el = max(0.0, met["pinky"] - lp_lim)
    er = max(0.0, met["rightPinky"] - rp_lim)
    pen = 12.0 * el + 12.0 * er + 80.0 * (el * el + er * er)
    if mode == "ergoAll4":
        em = max(0.0, met["maxFinger"] - limits["maxFinger"])
        es = max(0.0, met["sameFingerOther"] - limits["sameFingerOther"])
        pen += 3.5 * em + 9.0 * es + 60.0 * es * es
    elif mode == "lowRpSfb":
        em = max(0.0, met["maxFinger"] - limits["maxFinger"])
        es = max(0.0, met["sameFingerOther"] - SFB_LOW)
        pen += 3.0 * em + 10.0 * es + 70.0 * es * es
    return base + scale * pen


def pinky_safe_vsplit5_gk8(rng: random.Random) -> list[list[str]]:
    """Generate pinky-safe G=8 groupKeys for vsplit5 (NEVER duplicates Q/P on upper or Z on lower!)."""
    cols = COLUMN_FAMILIES[FAM]
    for _ in range(100):
        u_extra = ["Q", "P", rng.choice(["W", "E", "R", "T", "Y"])]
        h_extra = ["J", "K", "L"]
        l_extra = ["M", rng.choice(["X", "C", "B", "N", "M"]), rng.choice(["X", "C", "B", "N", "M"])]
        rng.shuffle(u_extra)
        rng.shuffle(h_extra)
        rng.shuffle(l_extra)
        gk = [
            [c[0] for c in cols] + u_extra,
            [c[1] for c in cols] + h_extra,
            [c[2] for c in cols] + l_extra,
        ]
        triples = [(gk[0][g], gk[1][g], gk[2][g]) for g in range(8)]
        if len(set(triples)) == 8:
            return gk
    raise RuntimeError("Failed to generate pinky-safe G=8 groupKeys")


def pinky_safe_vsplit5_gk7(rng: random.Random) -> list[list[str]]:
    """Generate valid G=7 groupKeys for vsplit5 (5 cols + 2 non-cols: Q/P upper, 2 of J/K/L home, M + non-Z lower)."""
    cols = COLUMN_FAMILIES[FAM]
    u_extra = ["Q", "P"]
    h_extra = rng.sample(["J", "K", "L"], 2)
    l_extra = ["M", rng.choice(["X", "C", "B", "N", "M"])]
    rng.shuffle(u_extra)
    rng.shuffle(h_extra)
    rng.shuffle(l_extra)
    return [
        [c[0] for c in cols] + u_extra,
        [c[1] for c in cols] + h_extra,
        [c[2] for c in cols] + l_extra,
    ]


class V5M15Board:
    def __init__(self, space: Toned2121Space, limits: dict):
        self.space = space
        self.limits = limits
        self.best: dict[str, dict | None] = {t: None for t in TRACKS}
        self.archive: list[dict] = []

    def _add_arch(self, ent: dict) -> None:
        sig = (tuple(ent["state"]["partition"]), tuple(ent["state"]["firstKeys"]))
        for i, old in enumerate(self.archive):
            if old["key"] == ent["key"]:
                return
            if (tuple(old["state"]["partition"]), tuple(old["state"]["firstKeys"])) == sig:
                if ent["metrics"]["cktV52"] < old["metrics"]["cktV52"] - 1e-12:
                    self.archive[i] = copy.deepcopy(ent)
                return
        self.archive.append(copy.deepcopy(ent))
        self.archive.sort(key=lambda e: e["metrics"]["cktV52"])
        if len(self.archive) > 20:
            del self.archive[20:]

    def record(self, state: dict, mem: dict | None, met: dict, tag: str) -> None:
        if not ok_mem(mem, 15, 20, 2):
            return
        reord = reorder_columns_first(state, FAM)
        if reord is None:
            return
        mm = valid_samecol_state(self.space, reord, FAM)
        if not ok_mem(mm, 15, 20, 2):
            return
        fm = dict(mm)
        fm.update(met)
        if fm["rightPinky"] > self.limits["rightPinky"] + 1e-12 or fm["pinky"] > LP_KNEE + 1e-12:
            return
        ent = {"key": self.space.state_key(reord), "tag": tag, "mem": mm, "metrics": fm, "state": copy.deepcopy(reord)}

        def upd(tr: str) -> None:
            cur = self.best[tr]
            if cur is None or fm["cktV52"] < cur["metrics"]["cktV52"] - 1e-12:
                self.best[tr] = copy.deepcopy(ent)

        if fm["rightPinky"] <= 0.0500 + 1e-12 and fm["pinky"] <= LP_KNEE + 1e-12:
            upd("m15_lp93")
        if is_ergo_strict(fm, self.limits):
            upd("m15_ergoAll4")
        if fm["pinky"] <= 0.0908 + 1e-12:
            if mm["m"] <= 14:
                upd("m14_bp")
            if mm["d"] <= 1 and mm["guard"] <= 19:
                upd("m15_d1_bp")
        if fm["pinky"] <= LP_TIGHT + 1e-12:
            upd("m15_bp")
            self._add_arch(ent)
            if fm["pinky"] <= 0.0905 + 1e-12 and fm["rightPinky"] <= RP_LOW + 1e-12 and fm["sameFingerOther"] <= SFB_LOW + 1e-12:
                upd("m15_lowRpSfb")

    def summary(self) -> str:
        def f(tr: str) -> str:
            e = self.best[tr]
            if not e:
                return "None"
            m = e["metrics"]
            return f"{m['cktV52']:.5f}(G{e['mem']['g']}M{e['mem']['m']}/{e['mem']['guard']}D{e['mem']['d']},lp{m['pinky']*100:.2f}%,rp{m['rightPinky']*100:.2f}%,sfb{m['sameFingerOther']*100:.2f}%)"
        return " | ".join(f"{t}={f(t)}" for t in TRACKS)


def record_elites(board: V5M15Board, chunk: list[tuple[dict, dict]], mets: list[dict], limits: dict, tag: str) -> None:
    if not chunk:
        return
    rp_l = limits["rightPinky"]
    idxs = set()
    conds = (
        lambda i: mets[i]["pinky"] <= LP_TIGHT + 1e-12 and mets[i]["rightPinky"] <= rp_l + 1e-12,
        lambda i: mets[i]["pinky"] <= 0.0905 + 1e-12 and mets[i]["rightPinky"] <= RP_LOW + 1e-12 and mets[i]["sameFingerOther"] <= SFB_LOW + 1e-12,
        lambda i: is_ergo_strict(mets[i], limits),
        lambda i: mets[i]["pinky"] <= 0.0908 + 1e-12 and mets[i]["rightPinky"] <= rp_l + 1e-12 and chunk[i][1]["d"] <= 1,
        lambda i: mets[i]["pinky"] <= 0.0908 + 1e-12 and mets[i]["rightPinky"] <= rp_l + 1e-12 and chunk[i][1]["m"] <= 14,
        lambda i: mets[i]["pinky"] <= LP_KNEE + 1e-12 and mets[i]["rightPinky"] <= 0.0500 + 1e-12,
    )
    for cond in conds:
        cand = [i for i in range(len(mets)) if ok_mem(chunk[i][1], 15, 20, 2) and cond(i)]
        if cand:
            idxs.add(min(cand, key=lambda i: mets[i]["cktV52"]))
    for i in idxs:
        board.record(chunk[i][0], chunk[i][1], mets[i], tag)


def gpu_relabel_v5(
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    space: Toned2121Space,
    state: dict,
    limits: dict,
    board: V5M15Board,
    max_m: int,
    max_guard: int,
    max_d: int,
    mode: str,
    tag: str,
    topk: int = 160,
) -> tuple[tuple[dict, dict, dict] | None, int]:
    perms = enumerate_family_perms(state, FAM)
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
    lp_cap = 0.0965 if mode == "lp93" else 0.0935
    for mask, k in (
        ((qap[:, 2] <= lp_cap) & (qap[:, 3] <= rp_l + 0.004), topk),
        ((qap[:, 2] <= limits["pinky"] + 0.0025) & (qap[:, 3] <= rp_l + 0.003) & (qap[:, 5] <= limits["sameFingerOther"] + 0.002), max(64, topk // 2)),
        ((qap[:, 2] <= 0.0930) & (qap[:, 3] <= RP_LOW + 0.004) & (qap[:, 5] <= SFB_LOW + 0.003), max(64, topk // 2)),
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
        reord = reorder_columns_first(st_c, FAM)
        if reord is None:
            continue
        mm = valid_samecol_state(space, reord, FAM)
        if not ok_mem(mm, 15, 20, 2):
            continue
        board.record(reord, mm, met, tag)
        if ok_mem(mm, max_m, max_guard, max_d):
            o = obj_m15(met, limits, mode)
            if o < best_o - 1e-12:
                best_o = o
                best_hit = (reord, mm, met)
    return best_hit, len(cands)


def descent_v5(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start: dict,
    limits: dict,
    board: V5M15Board,
    max_m: int,
    max_guard: int,
    max_d: int,
    mode: str = "bp",
    max_rounds: int = 7,
    include_retro_pairs: bool = False,
    deadline: float | None = None,
    tag: str = "desc",
) -> tuple[dict, dict, dict, int]:
    cur = reorder_columns_first(start, FAM) or copy.deepcopy(start)
    cur_mem = valid_samecol_state(space, cur, FAM)
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    if not ok_mem(cur_mem, max_m, max_guard, max_d):
        return cur, cur_mem, cur_met, total_evals
    board.record(cur, cur_mem, cur_met, tag)
    cur_obj = obj_m15(cur_met, limits, mode)
    k_cols = 5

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
            m = valid_samecol_state(space, st, FAM)
            if not ok_mem(m, max_m, max_guard, max_d):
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
        # Coupled 2-key non-col move (unlocks unique Q/P/M keys!)
        for r in range(3):
            rcnt = {k: gk[r].count(k) for k in TONE_REGIONS[r]}
            dups = [g for g in range(k_cols, g_count) if rcnt[gk[r][g]] >= 2]
            uniqs = [g for g in range(k_cols, g_count) if rcnt[gk[r][g]] == 1]
            for g_u in uniqs:
                old_k = gk[r][g_u]
                for g_d in dups:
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
                record_elites(board, chunk, mets, limits, tag)
                bi = min(range(len(mets)), key=lambda i: obj_m15(mets[i], limits, mode))
                bo = obj_m15(mets[bi], limits, mode)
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
                bi = min(range(len(mets)), key=lambda i: obj_m15(mets[i], limits, mode))
                bo = obj_m15(mets[bi], limits, mode)
                if bo < best_o - 1e-9:
                    best_o = bo
                    best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
            if best_hit is not None:
                cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                improved = True

        if t_up():
            break

        gh, gev = gpu_relabel_v5(gpu, cpu, space, cur, limits, board, max_m, max_guard, max_d, mode, tag=f"{tag}_gpu")
        total_evals += gev
        if gh is not None and obj_m15(gh[2], limits, mode) < cur_obj - 1e-9:
            cur, cur_mem, cur_met, cur_obj = gh[0], gh[1], gh[2], obj_m15(gh[2], limits, mode)
            improved = True

        if not improved and include_retro_pairs and not t_up():
            pc = []
            specials = [space.atom_idx["zh"], space.atom_idx["ch"], space.atom_idx["sh"], -1]
            forbid_idx = {space.atom_idx["zh"], space.atom_idx["sh"]}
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
                    record_elites(board, chunk, mets, limits, tag)
                    bi = min(range(len(mets)), key=lambda i: obj_m15(mets[i], limits, mode))
                    bo = obj_m15(mets[bi], limits, mode)
                    if bo < best_o - 1e-9:
                        best_o = bo
                        best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
                if best_hit is not None:
                    cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                    improved = True

        if not improved:
            break
    return cur, cur_mem, cur_met, total_evals


def surgical_v5(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start: dict,
    limits: dict,
    board: V5M15Board,
    max_m: int,
    max_guard: int,
    max_d: int,
    mode: str = "bp",
    deadline: float | None = None,
    tag: str = "surg",
) -> tuple[dict, dict, dict, int]:
    cur = reorder_columns_first(start, FAM) or copy.deepcopy(start)
    cur_mem = valid_samecol_state(space, cur, FAM)
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    if not ok_mem(cur_mem, max_m, max_guard, max_d):
        return cur, cur_mem, cur_met, total_evals
    cur_obj = obj_m15(cur_met, limits, mode)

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
                bi = min(range(len(mets)), key=lambda i: obj_m15(mets[i], limits, mode))
                bo = obj_m15(mets[bi], limits, mode)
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
                        m = valid_samecol_state(space, st, FAM)
                        if ok_mem(m, max_m, max_guard, max_d):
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
                    bi = min(range(len(mets)), key=lambda i: obj_m15(mets[i], limits, mode))
                    bo = obj_m15(mets[bi], limits, mode)
                    if bo < best_o - 1e-9:
                        best_o = bo
                        best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
                if best_hit is not None:
                    cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                    improved = True

        if improved and not t_up():
            cur, cur_mem, cur_met, nev = descent_v5(
                space, gpu, cpu, cur, limits, board, max_m, max_guard, max_d, mode, max_rounds=4, deadline=deadline, tag=f"{tag}_d"
            )
            total_evals += nev
            cur_obj = obj_m15(cur_met, limits, mode)
        else:
            break
    return cur, cur_mem, cur_met, total_evals


def lns_v5(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    src: dict,
    limits: dict,
    board: V5M15Board,
    onsets: list[tuple[str, list[str]]],
    rng: random.Random,
    deadline: float,
    max_m: int,
    max_guard: int,
    max_d: int,
    mode: str,
    tag: str,
) -> tuple[dict | None, dict | None, dict | None, int]:
    total_evals = 0
    g_count = 8
    d_used = min(max_d, valid_samecol_state(space, src, FAM)["d"] if valid_samecol_state(space, src, FAM) else max_d)
    max_rules = max(1, min(7, max_m - (5 + d_used + 3)))

    st = copy.deepcopy(src)
    u = rng.random()
    if u < 0.35:
        st["partition"] = random_partition(g_count, max_rules, rng, exact_rules=max_rules)
        st["groupKeys"] = pinky_safe_vsplit5_gk8(rng)
    elif u < 0.72:
        p = list(st["partition"])
        n_ruin = rng.randint(4, 7)
        for _ in range(45):
            sp = list(p)
            for ri in rng.sample(range(18), n_ruin):
                sp[ri] = rng.randrange(g_count)
            if len(set(sp)) == g_count and sum(sp.count(g) > 1 for g in range(g_count)) <= max_rules:
                st["partition"] = sp
                break
        if rng.random() < 0.60:
            st["groupKeys"] = pinky_safe_vsplit5_gk8(rng)
    else:
        st["groupKeys"] = pinky_safe_vsplit5_gk8(rng)

    if rng.random() < 0.45 and onsets:
        st["firstKeys"] = list(rng.choice(onsets)[1])

    mm = valid_samecol_state(space, st, FAM)
    if not ok_mem(mm, max_m, max_guard, max_d):
        return None, None, None, total_evals

    gh, gev = gpu_relabel_v5(gpu, cpu, space, st, limits, board, max_m, max_guard, max_d, mode, tag=f"{tag}_g", topk=128)
    total_evals += gev
    if gh is None or time.perf_counter() >= deadline:
        return (gh[0], gh[1], gh[2], total_evals) if gh else (None, None, None, total_evals)

    sd, md, metd, nev = descent_v5(
        space, gpu, cpu, gh[0], limits, board, max_m, max_guard, max_d, mode,
        max_rounds=5, deadline=deadline, tag=f"{tag}_d"
    )
    total_evals += nev
    return sd, md, metd, total_evals


def sa_v5(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    seed: dict,
    limits: dict,
    board: V5M15Board,
    rng: random.Random,
    deadline: float,
    max_m: int,
    max_guard: int,
    max_d: int,
    mode: str = "bp",
    steps: int = 2400,
    tag: str = "sa",
) -> tuple[dict, dict, dict, int]:
    cur = reorder_columns_first(seed, FAM) or copy.deepcopy(seed)
    cur_mem = valid_samecol_state(space, cur, FAM)
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    if cur_mem is None:
        return cur, cur_mem, cur_met, total_evals
    board.record(cur, cur_mem, cur_met, tag)
    best_adm = (copy.deepcopy(cur), cur_mem, cur_met) if ok_mem(cur_mem, max_m, max_guard, max_d) else None
    best_obj = obj_m15(cur_met, limits, mode) if best_adm else 1e9

    def energy(mem: dict, met: dict, frac: float) -> float:
        e = obj_m15(met, limits, mode, scale=1.2 + 2.4 * frac)
        if mem["m"] > max_m:
            e += (0.04 + 0.35 * frac) * (mem["m"] - max_m)
        if mem["guard"] > max_guard:
            e += (0.04 + 0.35 * frac) * (mem["guard"] - max_guard)
        if mem["d"] > max_d:
            e += (0.06 + 0.45 * frac) * (mem["d"] - max_d)
        return e

    cur_e = energy(cur_mem, cur_met, 0.0)
    t_hi, t_lo = 0.016, 0.00005
    batch_sz = 8
    did_mid = False
    step = 0
    while step < steps and time.perf_counter() < deadline:
        frac = step / max(1, steps)
        temp = t_hi * ((t_lo / t_hi) ** frac)
        soft = frac < 0.42
        if not did_mid and frac >= 0.50 and ok_mem(cur_mem, max_m, max_guard, max_d):
            did_mid = True
            gh, gev = gpu_relabel_v5(gpu, cpu, space, cur, limits, board, max_m, max_guard, max_d, mode, tag=f"{tag}_mid", topk=96)
            total_evals += gev
            if gh is not None:
                ge = energy(gh[1], gh[2], frac)
                if ge < cur_e - 1e-9:
                    cur, cur_mem, cur_met, cur_e = gh[0], gh[1], gh[2], ge
                    ao = obj_m15(gh[2], limits, mode)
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
                elif u < 0.78:
                    r = rng.randrange(3)
                    rcnt = {k: gk[r].count(k) for k in TONE_REGIONS[r]}
                    dups = [g for g in range(5, g_now) if rcnt[gk[r][g]] >= 2]
                    uniqs = [g for g in range(5, g_now) if rcnt[gk[r][g]] == 1]
                    if dups and uniqs and rng.random() < 0.55:
                        gu = rng.choice(uniqs)
                        gd = rng.choice(dups)
                        old_k = gk[r][gu]
                        gk[r][gu] = rng.choice(TONE_REGIONS[r])
                        gk[r][gd] = old_k
                    else:
                        g = rng.randrange(5, g_now)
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
                m = valid_samecol_state(space, st, FAM)
                if m is None or m["carriers"] != 1 or m["wy"] > 0:
                    continue
                if soft:
                    if m["m"] <= max_m + 2 and m["guard"] <= min(21, max_guard + 1) and m["d"] <= max_d + 1:
                        props.append((st, m))
                        break
                else:
                    if ok_mem(m, max_m, max_guard, max_d):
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
            if ok_mem(pm, 15, 20, 2):
                board.record(ps, pm, pmet, tag)
            if ok_mem(pm, max_m, max_guard, max_d):
                ao = obj_m15(pmet, limits, mode)
                if ao < best_obj - 1e-12:
                    best_obj = ao
                    best_adm = (copy.deepcopy(ps), pm, pmet)
            es.append(energy(pm, pmet, frac))
        pi = min(range(len(es)), key=lambda i: es[i]) if rng.random() < 0.65 else rng.randrange(len(es))
        de = es[pi] - cur_e
        if de < 0 or rng.random() < math.exp(-de / max(temp, 1e-9)):
            cur, cur_mem, cur_met, cur_e = props[pi][0], props[pi][1], mets[pi], es[pi]
        if not soft and not ok_mem(cur_mem, max_m, max_guard, max_d) and best_adm is not None:
            cur, cur_mem, cur_met = copy.deepcopy(best_adm[0]), best_adm[1], best_adm[2]
            cur_e = energy(cur_mem, cur_met, frac)
        step += batch_sz

    if best_adm is not None and time.perf_counter() < deadline:
        sd, md, metd, nev = descent_v5(
            space, gpu, cpu, best_adm[0], limits, board, max_m, max_guard, max_d, mode, max_rounds=4, deadline=deadline, tag=f"{tag}_d"
        )
        total_evals += nev
        return sd, md, metd, total_evals
    return cur, cur_mem, cur_met, total_evals


def main():
    parser = argparse.ArgumentParser(description="Deep 5-col vsplit5 M<=15 both-pinky-low explorer")
    parser.add_argument("--minutes", type=float, default=35.0)
    parser.add_argument("--out", type=str, default=str(ROOT / "research/.cache/samecol-2121/vsplit5-m15-bothpinky.json"))
    args = parser.parse_args()

    set_below_normal_priority()
    budget_sec = args.minutes * 60.0
    t0 = time.perf_counter()
    f_end = t0 + budget_sec

    space = Toned2121Space()
    ev = ExactV52Evaluator()
    gpu = GpuQapRelabeler(ev)
    cpu = FastCpuV52Scorer(ev, max_threads=6)
    rng = random.Random(202612020)

    try:
        base_state = load_7e_baseline()
        base_m = ev.evaluate(space, base_state)
        limits = {k: base_m[k] for k in ("pinky", "rightPinky", "maxFinger", "sameFingerOther")}
        frontier = json.loads((ROOT / "research/notes/2026-12-01-samecol-2121-frontier.json").read_text(encoding="utf8"))
        tmap = {r["id"]: r["state"] for r in frontier["m16DeepMemoryTrench"]["layouts"]}
        v8map = {r["id"]: r["state"] for r in frontier["vsplit5G8UltraLowMemory"]["layouts"]}

        # TRUE exact-verified Top-8 low-RP D<=2 onsets + D=1 + strict-ergoAll4
        bp_onsets = [
            ("kCpS_KPE_R", build_fk(space, [("k", "C"), ("p", "S")], "K", "P", "E", "R")),
            ("kSpC_KPE_R", build_fk(space, [("k", "S"), ("p", "C")], "K", "P", "E", "R")),
            ("kRpS_KPE_C", build_fk(space, [("k", "R"), ("p", "S")], "K", "P", "E", "C")),
            ("kCpN_KPE_R", build_fk(space, [("k", "C"), ("p", "N")], "K", "P", "E", "R")),
            ("kNpS_KPE_R", build_fk(space, [("k", "N"), ("p", "S")], "K", "P", "E", "R")),
            ("kCpR_KPE_S", build_fk(space, [("k", "C"), ("p", "R")], "K", "P", "E", "S")),
        ]
        strict_onsets = [
            ("kPsC_KSE_R", build_fk(space, [("k", "P"), ("s", "C")], "K", "S", "E", "R")),
            ("kPcS_KCE_R", build_fk(space, [("k", "P"), ("c", "S")], "K", "C", "E", "R")),
            ("kPsC_ESK_R", build_fk(space, [("k", "P"), ("s", "C")], "E", "S", "K", "R")),
        ]
        d1_onsets = [
            ("d1_kS_KPE_R", build_fk(space, [("k", "S")], "K", "P", "E", "R")),
            ("d1_kS_KPE_C", build_fk(space, [("k", "S")], "K", "P", "E", "C")),
            ("d1_kC_KPE_R", build_fk(space, [("k", "C")], "K", "P", "E", "R")),
            ("d1_kP_KSE_R", build_fk(space, [("k", "P")], "K", "S", "E", "R")),
        ]

        board = V5M15Board(space, limits)
        total_evals = 0
        log(f"=== 5-COL VSPLIT5 M<=15 BOTH-PINKY-LOW DEEP EXPLORER budget={args.minutes:.1f} min ===")

        # Seed existing vsplit5_g8_m15_ergoAll4_9243 directly
        st_e4_seed = v8map["vsplit5_g8_m15_ergoAll4_9243"]
        board.record(st_e4_seed, valid_samecol_state(space, st_e4_seed, FAM), cpu.eval_states(space, [st_e4_seed])[0], "seed_e4")
        total_evals += 1

        # 1. Build rich G=8 (rules=5 -> M=15/20, rules=4 -> M=14/20, rules=6 -> M=15/19 D=1) + G=7 seed pool!
        elite_parts_r5 = [
            ("v5_g8_m15_9142", v8map["vsplit5_g8_m15_pure_9142"]["partition"]),
            ("wsx4_g8_m15_9208", tmap["wsx4_g8_m15_20_9208"]["partition"]),
            ("v5_g8_m15_e4", v8map["vsplit5_g8_m15_ergoAll4_9243"]["partition"]),
        ]
        # Fresh diverse G=8 rules=5 partitions (40!) + rules=4 (12!) + G=7 rules=6 (8!)
        fresh_r5 = [(f"fr8r5_{i}", random_partition(8, 5, rng, exact_rules=5)) for i in range(40)]
        fresh_r4 = [(f"fr8r4_{i}", random_partition(8, 4, rng, exact_rules=4)) for i in range(12)]
        fresh_r6 = [(f"fr8r6_{i}", random_partition(8, 6, rng, exact_rules=6)) for i in range(12)]
        fresh_g7 = [(f"fr7r6_{i}", random_partition(7, 6, rng, exact_rules=6)) for i in range(8)]

        hits_bp, hits_e4, hits_d1, hits_m14 = [], [], [], []

        # 1a. Elite G=8 rules=5 partitions x ALL 6 bp_onsets + 3 strict_onsets x 3 pinky-safe non-col topologies!
        for pname, part in elite_parts_r5:
            for olbl, ofk in bp_onsets:
                for ti in range(3):
                    st = {"firstKeys": list(ofk), "groupKeys": pinky_safe_vsplit5_gk8(rng), "partition": list(part)}
                    gh, gev = gpu_relabel_v5(gpu, cpu, space, st, limits, board, 15, 20, 2, "bp", tag=f"ep_{pname}_{olbl}_{ti}", topk=96)
                    total_evals += gev
                    if gh:
                        hits_bp.append((obj_m15(gh[2], limits, "bp"), f"{pname}_{olbl}", gh[0]))
            for olbl, ofk in strict_onsets:
                for ti in range(2):
                    st = {"firstKeys": list(ofk), "groupKeys": pinky_safe_vsplit5_gk8(rng), "partition": list(part)}
                    gh, gev = gpu_relabel_v5(gpu, cpu, space, st, limits, board, 15, 20, 2, "ergoAll4", tag=f"e4_{pname}_{olbl}_{ti}", topk=96)
                    total_evals += gev
                    if gh:
                        hits_e4.append((obj_m15(gh[2], limits, "ergoAll4"), f"{pname}_{olbl}", gh[0]))

        # 1b. Fresh G=8 rules=5, rules=4, rules=6 (D=1), and G=7 (M=14/19)
        for pname, part in fresh_r5:
            olbl, ofk = bp_onsets[int(pname.split("_")[1]) % 4]
            st = {"firstKeys": list(ofk), "groupKeys": pinky_safe_vsplit5_gk8(rng), "partition": list(part)}
            gh, gev = gpu_relabel_v5(gpu, cpu, space, st, limits, board, 15, 20, 2, "bp", tag=f"sw_{pname}", topk=80)
            total_evals += gev
            if gh:
                hits_bp.append((obj_m15(gh[2], limits, "bp"), pname, gh[0]))

        for pname, part in fresh_r4:
            olbl, ofk = bp_onsets[int(pname.split("_")[1]) % 3]
            st = {"firstKeys": list(ofk), "groupKeys": pinky_safe_vsplit5_gk8(rng), "partition": list(part)}
            gh, gev = gpu_relabel_v5(gpu, cpu, space, st, limits, board, 14, 20, 2, "m14", tag=f"sw_{pname}", topk=80)
            total_evals += gev
            if gh:
                hits_m14.append((obj_m15(gh[2], limits, "m14"), pname, gh[0]))

        for pname, part in fresh_r6 + [("port_v5_16", v8map["vsplit5_g8_m16_pure_9138"]["partition"]), ("port_wsx4_16", tmap["wsx4_g8_m16_20_9203"]["partition"])]:
            for olbl, ofk in d1_onsets[:2]:
                st = {"firstKeys": list(ofk), "groupKeys": pinky_safe_vsplit5_gk8(rng), "partition": list(part)}
                gh, gev = gpu_relabel_v5(gpu, cpu, space, st, limits, board, 15, 19, 1, "d1", tag=f"d1_{pname}_{olbl}", topk=80)
                total_evals += gev
                if gh:
                    hits_d1.append((obj_m15(gh[2], limits, "d1"), pname, gh[0]))

        for pname, part in fresh_g7:
            st = {"firstKeys": list(bp_onsets[0][1]), "groupKeys": pinky_safe_vsplit5_gk7(rng), "partition": list(part)}
            _, gev = gpu_relabel_v5(gpu, cpu, space, st, limits, board, 15, 19, 2, "bp", tag=f"g7_{pname}", topk=64)
            total_evals += gev

        # Fast descent on top sweep hits for each channel!
        for hlist, mm_m, mm_g, mm_d, mode, cap in (
            (hits_bp, 15, 20, 2, "bp", 6),
            (hits_e4, 15, 20, 2, "ergoAll4", 3),
            (hits_d1, 15, 19, 1, "d1", 3),
            (hits_m14, 14, 20, 2, "m14", 3),
        ):
            hlist.sort(key=lambda x: x[0])
            for _, nm, st_h in hlist[:cap]:
                if time.perf_counter() >= f_end - 90:
                    break
                _, _, _, nev = descent_v5(
                    space, gpu, cpu, st_h, limits, board, mm_m, mm_g, mm_d, mode,
                    max_rounds=5, deadline=min(f_end, time.perf_counter() + 25), tag=f"hd_{nm}"
                )
                total_evals += nev
        log(f"  [Sweep+Init] done (evals={total_evals}, arch={len(board.archive)}) | {board.summary()}")

        # 2. Dedicated multi-basin deep optimization across ALL 6 tracks!
        rem_sec = max(30.0, f_end - time.perf_counter())
        plan = [
            ("m15_bp", 15, 20, 2, "bp", 0.36, bp_onsets[:4]),
            ("m15_lowRpSfb", 15, 20, 2, "lowRpSfb", 0.16, bp_onsets[:3]),
            ("m15_ergoAll4", 15, 20, 2, "ergoAll4", 0.18, strict_onsets),
            ("m15_d1_bp", 15, 19, 1, "d1", 0.12, d1_onsets),
            ("m14_bp", 14, 20, 2, "m14", 0.10, bp_onsets[:3]),
            ("m15_lp93", 15, 20, 2, "lp93", 0.08, bp_onsets[:3]),
        ]
        for tr_key, max_m, max_guard, max_d, mode, share, use_onsets in plan:
            dl = min(f_end, time.perf_counter() + rem_sec * share)
            rd = 0
            while time.perf_counter() < dl:
                ent = board.best[tr_key] or board.best["m15_bp"]
                if ent is None:
                    break
                if rd == 0:
                    sd, md, metd, nev = descent_v5(
                        space, gpu, cpu, ent["state"], limits, board, max_m, max_guard, max_d, mode,
                        max_rounds=7, include_retro_pairs=True, deadline=dl, tag=f"{tr_key}_d0"
                    )
                    total_evals += nev
                    if time.perf_counter() < dl - 10:
                        _, _, _, nev2 = surgical_v5(
                            space, gpu, cpu, sd, limits, board, max_m, max_guard, max_d, mode, deadline=dl, tag=f"{tr_key}_s0"
                        )
                        total_evals += nev2
                elif rd % 2 == 1:
                    src_state = ent["state"]
                    if mode in ("bp", "lowRpSfb", "lp93") and board.archive and rng.random() < 0.45:
                        cands_a = [e for e in board.archive if ok_mem(e["mem"], max_m, max_guard, max_d)]
                        if cands_a:
                            src_state = rng.choice(cands_a)["state"]
                    sl, ml, metl, nev = lns_v5(
                        space, gpu, cpu, src_state, limits, board, use_onsets, rng, dl, max_m, max_guard, max_d, mode, tag=f"{tr_key}_lns{rd}"
                    )
                    total_evals += nev
                    if sl is not None and ml and ok_mem(ml, max_m, max_guard, max_d) and time.perf_counter() < dl - 10:
                        cur_b = board.best[tr_key]
                        if cur_b is None or metl["cktV52"] <= cur_b["metrics"]["cktV52"] + 0.008:
                            _, _, _, nev2 = surgical_v5(
                                space, gpu, cpu, sl, limits, board, max_m, max_guard, max_d, mode, deadline=dl, tag=f"{tr_key}_ls{rd}"
                            )
                            total_evals += nev2
                else:
                    sp, mp, metp, nev = sa_v5(
                        space, gpu, cpu, ent["state"], limits, board, rng, dl, max_m, max_guard, max_d, mode, steps=2400, tag=f"{tr_key}_sa{rd}"
                    )
                    total_evals += nev
                    if mp and ok_mem(mp, max_m, max_guard, max_d) and time.perf_counter() < dl - 10:
                        _, _, _, nev2 = surgical_v5(
                            space, gpu, cpu, sp, limits, board, max_m, max_guard, max_d, mode, deadline=dl, tag=f"{tr_key}_ss{rd}"
                        )
                        total_evals += nev2
                rd += 1
            log(f"  [vsplit5 {tr_key}] done (rd={rd}, evals={total_evals}) | {board.summary()}")

        # Final GPU Top-512 exact polish & Numba verification
        for tr in TRACKS:
            ent = board.best[tr]
            if not ent:
                continue
            mm = ent["mem"]
            mode = "ergoAll4" if tr == "m15_ergoAll4" else ("lowRpSfb" if tr == "m15_lowRpSfb" else ("d1" if tr == "m15_d1_bp" else ("m14" if tr == "m14_bp" else ("lp93" if tr == "m15_lp93" else "bp"))))
            _, gev = gpu_relabel_v5(gpu, cpu, space, ent["state"], limits, board, mm["m"], mm["guard"], mm["d"], mode, tag=f"f512_{tr}", topk=512)
            total_evals += gev
        for tr in TRACKS:
            ent = board.best[tr]
            if not ent:
                continue
            exact = ev.evaluate(space, ent["state"])
            diff = abs(exact["cktV52"] - ent["metrics"]["cktV52"])
            assert diff < 1e-11, f"Numba diff {diff} on {tr}"
            ent["metrics"] = {k: v for k, v in exact.items() if k != "tracks"}
            ent["tracks"] = exact["tracks"]

        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(
                {
                    "version": "samecol-2121-vsplit5-m15-bothpinky-v1",
                    "elapsedSeconds": time.perf_counter() - t0,
                    "totalEvals": total_evals,
                    "baseline": {"id": "CR-REF-7e650f7a4c", "state": base_state, "metrics": {k: v for k, v in base_m.items() if k != "tracks"}},
                    "families": {"vsplit5": board.best},
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf8",
        )
        log(f"5-COL VSPLIT5 M<=15 BOTH-PINKY-LOW DEEP SEARCH COMPLETE & EXACTLY VERIFIED (evals={total_evals})!")
    finally:
        cpu.close()
        gpu.close()


if __name__ == "__main__":
    main()
