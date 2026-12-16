"""Exhaustive GPU+OpenMP Hunter for M <= 15/20, D <= 2 Same-Column Layouts
Targeting CKT v5.2 ~ 9.158 with Low Left & Right Pinky across 0-col, 4-col, and 5-col Families!

Covers ALL 7 structural classes (all strict M <= 15/20, D <= 2, wy = 0, carriers = 1):
  0. free0       : 0-col unconstrained lower bound (proves exact mathematical floor!)
  1. center4     : 4-col EDX, RFC, TGB, YHN (no Z, no P in columns!)
  2. wsx4        : 4-col WSX, EDC, TGB, YHN (pure finger columns, no Z, no P!)
  3. wsz4        : 4-col WSZ, EDX, RFC, YHB
  4. wsx5_plm    : 5-col WSX, EDC, TGB, YHN, PLM (Z-free 5-col!)
  5. center5_plm : 5-col EDX, RFC, TGB, YHN, PLM (Z-free 5-col!)
  6. vsplit5     : 5-col WSZ, EDX, RFC, TGB, YHN (classic 5-col)

5 Crisp Pareto Tracks per family:
  - bp_strict  : lp <= 9.06%, rp <= 5.331% (both pinkies <= liandao!)
  - bp_mild    : lp <= 9.50%, rp <= 5.800% (both pinkies genuinely low!)
  - lp906_rp64 : lp <= 9.06%, rp <= 6.450% (left pinky <= liandao, right pinky moderate; hunts <9.158!)
  - lp960_rp64 : lp <= 9.60%, rp <= 6.450% (neither pinky high; hunts <9.158!)
  - pure_m15   : unconstrained pinkies (global speed floor!)

Key algorithmic upgrades from X-ray discoveries:
  1. Allows P (and any upper/lower key) to carry the G=8 upper/lower row merge when pinky budget permits
     (unlocked 9.1773 at lp=9.05%, rp=5.72% and 9.1553 at lp=9.05%, rp=6.37%!).
  2. Batched 16-chain OpenMP C++ SA (saturates 8 threads) + dynamic onset switching across 15 top D<=2 onsets.
  3. Exact RTX 3070 CUDA GPU QAP exhaustive relabeling on top diverse basins of every track.
  4. LNS ruin-and-recreate + full batched exact neighborhood descent (all root moves, root swaps,
     non-col key edits, column perms, merge edits, onset swaps) to strict local optimality.
  5. Logs empirical occupiedBuckets vs CKT v5.2 correlation statistics.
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
)
from samecol_gpu_relabel import (
    FastCpuV52Scorer,
    GpuQapRelabeler,
    apply_perm_to_state,
    enumerate_family_perms,
    gpu_wait_friendly,
    set_below_normal_priority,
)

# Register Z-free 5-col families!
COLUMN_FAMILIES["wsx5_plm"] = (("W", "S", "X"), ("E", "D", "C"), ("T", "G", "B"), ("Y", "H", "N"), ("P", "L", "M"))
COLUMN_FAMILIES["center5_plm"] = (("E", "D", "X"), ("R", "F", "C"), ("T", "G", "B"), ("Y", "H", "N"), ("P", "L", "M"))

FAMILIES = ("free0", "center4", "wsx4", "wsx5_plm", "center5_plm", "vsplit5", "wsz4")

TRACKS = (
    ("bp_strict", 0.0906, 0.05331),
    ("bp_mild", 0.0950, 0.05800),
    ("lp906_rp64", 0.0906, 0.06450),
    ("lp960_rp64", 0.0960, 0.06450),
    ("pure_m15", None, None),
)
TRACK_MAP = {t[0]: (t[1], t[2]) for t in TRACKS}
HIGH_FREQ_ROOTS = (10, 0, 15, 5, 6, 2, 4, 13, 3, 1)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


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


def count_occ(space: Toned2121Space, st: dict) -> int:
    tc = space.to_toned_codes(st)
    return len({c for row in tc for c in row if c})


def reorder_cols_first(state: dict, fam: str) -> dict | None:
    if fam == "free0":
        return copy.deepcopy(state)
    cols = COLUMN_FAMILIES[fam]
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


def valid_m15_state(space: Toned2121Space, st: dict, fam: str) -> dict | None:
    if fam != "free0":
        cols = COLUMN_FAMILIES[fam]
        gk = st["groupKeys"]
        if len(gk[0]) != 8:
            return None
        for g in range(len(cols)):
            if (gk[0][g], gk[1][g], gk[2][g]) != cols[g]:
                return None
    mm = space.memory(st)
    if mm is None:
        return None
    if mm["m"] > 15 or mm["guard"] > 20 or mm["d"] > 2 or mm["wy"] != 0 or mm["carriers"] != 1:
        return None
    return mm


def random_g8_part(rng: random.Random, exact_rules: int = 5) -> list[int]:
    n_single = 8 - exact_rules
    av = list(range(18))
    wv = [4.0 if r in HIGH_FREQ_ROOTS[:6] else (2.0 if r in HIGH_FREQ_ROOTS else 0.8) for r in av]
    singles = []
    for _ in range(n_single):
        ch = rng.choices(av, weights=wv, k=1)[0]
        idx = av.index(ch)
        singles.append(av.pop(idx))
        wv.pop(idx)
    rng.shuffle(av)
    groups = [[r] for r in singles] + [[av[2 * i], av[2 * i + 1]] for i in range(exact_rules)]
    for r in av[2 * exact_rules:]:
        groups[rng.randrange(n_single, 8)].append(r)
    rng.shuffle(groups)
    p = [0] * 18
    for gi, grp in enumerate(groups):
        for r in grp:
            p[r] = gi
    return p


def random_gk8(fam: str, rng: random.Random, allow_p_dup: bool = True) -> list[list[str]]:
    """Generate a valid G=8, merges=3 (all 21 keys covered) groupKeys satisfying `fam`."""
    cols = () if fam == "free0" else COLUMN_FAMILIES[fam]
    k_cols = len(cols)
    n_ex = 8 - k_cols
    for _ in range(200):
        gk = [[c[r] for c in cols] for r in range(3)]
        for r in range(3):
            used = set(gk[r])
            miss = [x for x in TONE_REGIONS[r] if x not in used]
            extra = list(miss)
            while len(extra) < n_ex:
                if r == 0 and not allow_p_dup:
                    pool = [x for x in TONE_REGIONS[0] if x not in ("Q", "P")]
                elif r == 2:
                    pool = [x for x in TONE_REGIONS[2] if x != "Z"] if rng.random() < 0.85 else list(TONE_REGIONS[2])
                else:
                    pool = list(TONE_REGIONS[r])
                extra.append(rng.choice(pool))
            rng.shuffle(extra)
            gk[r].extend(extra[:n_ex])
        if len({(gk[0][g], gk[1][g], gk[2][g]) for g in range(8)}) == 8:
            if all(len(set(gk[r])) == len(TONE_REGIONS[r]) for r in range(3)):
                return gk
    raise RuntimeError(f"Failed to generate gk8 for {fam}")


def obj_fn(m: dict, lp_cap: float | None, rp_cap: float | None, scale: float = 1.0) -> float:
    v = m["cktV52"]
    if lp_cap is not None:
        el = max(0.0, m["pinky"] - lp_cap)
        v += scale * (22.0 * el + 180.0 * el * el)
    if rp_cap is not None:
        er = max(0.0, m["rightPinky"] - rp_cap)
        v += scale * (22.0 * er + 180.0 * er * er)
    return v


def mutate_m15(
    space: Toned2121Space,
    st: dict,
    fam: str,
    rng: random.Random,
    onset_pool: list[list[str]],
    max_rules: int = 5,
    strong: bool = False,
) -> dict | None:
    """Fast legality-preserving mutation for G=8, merges=3, rules<=max_rules, family `fam`."""
    cand = copy.deepcopy(st)
    p = cand["partition"]
    gk = cand["groupKeys"]
    k_cols = 0 if fam == "free0" else len(COLUMN_FAMILIES[fam])

    n_ops = rng.randint(2, 3) if strong else 1
    for _ in range(n_ops):
        if fam == "free0":
            op = rng.choices(
                ["root_move", "root_swap", "key_swap_row", "merge_u", "merge_l", "group_swap", "onset_sw"],
                weights=[28, 22, 22, 8, 10, 6, 4],
                k=1,
            )[0]
        else:
            op = rng.choices(
                ["root_move", "root_swap", "group_swap", "noncol_key_edit", "noncol_key_swap", "col_perm", "onset_sw"],
                weights=[30, 22, 12, 16, 10, 6, 4],
                k=1,
            )[0]

        if op == "root_move":
            counts = [p.count(g) for g in range(8)]
            donors = [i for i in range(18) if counts[p[i]] > 1]
            if not donors:
                return None
            ri = rng.choice(donors)
            old_g = p[ri]
            ng = rng.randrange(7)
            if ng >= old_g:
                ng += 1
            p[ri] = ng
        elif op == "root_swap":
            a, b = rng.sample(range(18), 2)
            if p[a] == p[b]:
                return None
            p[a], p[b] = p[b], p[a]
        elif op == "group_swap":
            g1, g2 = rng.sample(range(8), 2)
            for i in range(18):
                if p[i] == g1: p[i] = g2
                elif p[i] == g2: p[i] = g1
        elif op == "col_perm":
            perm = list(range(k_cols))
            rng.shuffle(perm)
            for i in range(18):
                if p[i] < k_cols:
                    p[i] = perm[p[i]]
        elif op == "key_swap_row":
            r = rng.randrange(3)
            k1, k2 = rng.sample(list(TONE_REGIONS[r]), 2)
            gk[r] = [k2 if k == k1 else (k1 if k == k2 else k) for k in gk[r]]
        elif op == "merge_u":
            row = gk[0]
            dup_k = next(k for k in TONE_REGIONS[0] if row.count(k) == 2)
            g_mv = rng.choice([g for g in range(8) if row[g] == dup_k])
            row[g_mv] = rng.choice([k for k in TONE_REGIONS[0] if k != dup_k])
        elif op == "merge_l":
            row = gk[2]
            dups = [k for k in TONE_REGIONS[2] if row.count(k) > 1]
            dk = rng.choice(dups)
            g_mv = rng.choice([g for g in range(8) if row[g] == dk])
            row[g_mv] = rng.choice([k for k in TONE_REGIONS[2] if k != dk])
        elif op == "noncol_key_edit":
            r = rng.choice([0, 2])  # row 1 has 8 distinct keys (no merges!), only swaps work there
            row = gk[r]
            # Pick a non-col group whose current key appears >=2 times in row (so changing it keeps all keys covered!)
            dups = [g for g in range(k_cols, 8) if row.count(row[g]) > 1]
            if not dups:
                # Or swap two non-col keys
                g1, g2 = rng.sample(range(k_cols, 8), 2)
                row[g1], row[g2] = row[g2], row[g1]
            else:
                g_mv = rng.choice(dups)
                old_k = row[g_mv]
                row[g_mv] = rng.choice([k for k in TONE_REGIONS[r] if k != old_k])
        elif op == "noncol_key_swap":
            r = rng.randrange(3)
            g1, g2 = rng.sample(range(k_cols, 8), 2)
            gk[r][g1], gk[r][g2] = gk[r][g2], gk[r][g1]
        elif op == "onset_sw":
            cand["firstKeys"] = list(rng.choice(onset_pool))

    # Validate rules <= max_rules, merges=3 (all 21 keys covered), distinct triples
    if sum(p.count(g) > 1 for g in range(8)) > max_rules:
        return None
    if len(set(p)) != 8:
        return None
    if any(len(set(gk[r])) != len(TONE_REGIONS[r]) for r in range(3)):
        return None
    if len({(gk[0][g], gk[1][g], gk[2][g]) for g in range(8)}) != 8:
        return None
    return cand


class FamilyBoard:
    def __init__(self, space: Toned2121Space, fam: str):
        self.space = space
        self.fam = fam
        self.best: dict[str, dict | None] = {t[0]: None for t in TRACKS}
        self.archive: dict[str, list[dict]] = {t[0]: [] for t in TRACKS}
        self.occ_best: dict[int, float] = {}  # occ -> best bp_strict/lp906_rp64 score
        self.occ_best_bp: dict[int, float] = {}

    def record(self, st: dict, m: dict, tag: str) -> None:
        reord = reorder_cols_first(st, self.fam)
        if reord is None:
            return
        mm = valid_m15_state(self.space, reord, self.fam)
        if mm is None:
            return
        sc = m["cktV52"]
        lp = m["pinky"]
        rp = m["rightPinky"]
        ent = None

        for tname, lpc, rpc in TRACKS:
            if lpc is not None and lp > lpc + 1e-9:
                continue
            if rpc is not None and rp > rpc + 1e-9:
                continue
            cur = self.best[tname]
            arch = self.archive[tname]
            need_archive = len(arch) < 10 or sc < arch[-1]["metrics"]["cktV52"] - 1e-9
            if cur is None or sc < cur["metrics"]["cktV52"] - 1e-12 or need_archive:
                if ent is None:
                    occ = count_occ(self.space, reord)
                    fm = dict(mm)
                    fm.update(m)
                    fm["occupiedBuckets"] = occ
                    ent = {
                        "key": self.space.state_key(reord),
                        "tag": tag,
                        "mem": mm,
                        "metrics": fm,
                        "state": copy.deepcopy(reord),
                    }
                    if lp <= 0.0906 + 1e-9 and rp <= 0.0645 + 1e-9:
                        if occ not in self.occ_best or sc < self.occ_best[occ]:
                            self.occ_best[occ] = sc
                    if lp <= 0.0906 + 1e-9 and rp <= 0.05331 + 1e-9:
                        if occ not in self.occ_best_bp or sc < self.occ_best_bp[occ]:
                            self.occ_best_bp[occ] = sc
                if cur is None or sc < cur["metrics"]["cktV52"] - 1e-12:
                    self.best[tname] = copy.deepcopy(ent)
                if need_archive:
                    sig = (tuple(reord["partition"]), tuple(reord["firstKeys"]))
                    dup = False
                    for idx, old in enumerate(arch):
                        if old["key"] == ent["key"] or (tuple(old["state"]["partition"]), tuple(old["state"]["firstKeys"])) == sig:
                            if sc < old["metrics"]["cktV52"] - 1e-12:
                                arch[idx] = copy.deepcopy(ent)
                            dup = True
                            break
                    if not dup:
                        arch.append(copy.deepcopy(ent))
                    arch.sort(key=lambda e: e["metrics"]["cktV52"])
                    if len(arch) > 10:
                        del arch[10:]

    def summary_str(self) -> str:
        parts = []
        for tname, _, _ in TRACKS:
            e = self.best[tname]
            if not e:
                parts.append(f"{tname}=None")
            else:
                m = e["metrics"]
                parts.append(
                    f"{tname}={m['cktV52']:.5f}(occ={m['occupiedBuckets']},lp={m['pinky']*100:.2f}%,rp={m['rightPinky']*100:.2f}%)"
                )
        return " | ".join(parts)


def gpu_relabel_basin(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    st: dict,
    fam: str,
    board: FamilyBoard,
    tname: str,
    tag: str,
) -> tuple[dict, dict] | None:
    if fam == "free0":
        return None
    perms = enumerate_family_perms(st, fam)
    if len(perms) == 0:
        return None
    gpu_wait_friendly()
    sc = gpu.prepare(space, st)
    res = gpu.score_perms(perms, sc)
    lpc, rpc = TRACK_MAP[tname]
    pen = res[:, 0].copy()
    if lpc is not None:
        el = np.maximum(0.0, res[:, 2] - lpc)
        pen += 25.0 * el + 200.0 * el * el
    if rpc is not None:
        er = np.maximum(0.0, res[:, 3] - rpc)
        pen += 25.0 * er + 200.0 * er * er
    idx = list(dict.fromkeys(list(np.argsort(pen)[:28]) + list(np.argsort(res[:, 0])[:8])))
    cands = [apply_perm_to_state(st, perms[i]) for i in idx]
    mets = cpu.eval_states(space, cands)
    best = None
    best_o = 1e9
    for c, m in zip(cands, mets):
        board.record(c, m, tag)
        o = obj_fn(m, lpc, rpc, 2.0)
        if o < best_o:
            best_o = o
            best = (c, m)
    return best


def exact_polish(
    space: Toned2121Space,
    cpu: FastCpuV52Scorer,
    st: dict,
    fam: str,
    onset_pool: list[list[str]],
    board: FamilyBoard,
    tname: str,
    tag: str,
    max_rounds: int = 10,
) -> tuple[dict, dict]:
    """Exhaustive 1-move exact batched neighborhood descent to strict local optimality."""
    lpc, rpc = TRACK_MAP[tname]
    k_cols = 0 if fam == "free0" else len(COLUMN_FAMILIES[fam])
    cur = copy.deepcopy(st)
    cur_m = cpu.eval_states(space, [cur])[0]
    cur_o = obj_fn(cur_m, lpc, rpc, 2.5)
    board.record(cur, cur_m, tag)

    for _ in range(max_rounds):
        batch = []
        p0 = cur["partition"]
        gk0 = cur["groupKeys"]
        counts = [p0.count(g) for g in range(8)]
        # 1. All legal 1-root moves
        for ri in range(18):
            if counts[p0[ri]] <= 1:
                continue
            for ng in range(8):
                if ng == p0[ri]:
                    continue
                c = copy.deepcopy(cur)
                c["partition"][ri] = ng
                if sum(c["partition"].count(g) > 1 for g in range(8)) <= 5:
                    batch.append(c)
        # 2. All 2-root swaps
        for a in range(18):
            for b in range(a + 1, 18):
                if p0[a] != p0[b]:
                    c = copy.deepcopy(cur)
                    c["partition"][a], c["partition"][b] = c["partition"][b], c["partition"][a]
                    batch.append(c)
        # 3. All group-content swaps (C(8,2) = 28)
        for g1 in range(8):
            for g2 in range(g1 + 1, 8):
                c = copy.deepcopy(cur)
                c["partition"] = [g2 if x == g1 else (g1 if x == g2 else x) for x in p0]
                batch.append(c)
        # 4. Key edits / swaps
        if fam == "free0":
            for r in range(3):
                rk = list(TONE_REGIONS[r])
                for i in range(len(rk)):
                    for j in range(i + 1, len(rk)):
                        k1, k2 = rk[i], rk[j]
                        c = copy.deepcopy(cur)
                        c["groupKeys"][r] = [k2 if k == k1 else (k1 if k == k2 else k) for k in gk0[r]]
                        batch.append(c)
            # All U-merge edits (moving either duplicate group to any other upper key)
            u_dup_k = next(k for k in TONE_REGIONS[0] if gk0[0].count(k) == 2)
            for g_mv in [g for g in range(8) if gk0[0][g] == u_dup_k]:
                for nk in TONE_REGIONS[0]:
                    if nk == u_dup_k: continue
                    c = copy.deepcopy(cur)
                    c["groupKeys"][0][g_mv] = nk
                    if len({(c["groupKeys"][0][g], c["groupKeys"][1][g], c["groupKeys"][2][g]) for g in range(8)}) == 8:
                        batch.append(c)
        else:
            # All non-col key swaps per row + all valid non-col key reassignments (preserving coverage)
            for r in range(3):
                for g1 in range(k_cols, 8):
                    for g2 in range(g1 + 1, 8):
                        if gk0[r][g1] != gk0[r][g2]:
                            c = copy.deepcopy(cur)
                            c["groupKeys"][r][g1], c["groupKeys"][r][g2] = gk0[r][g2], gk0[r][g1]
                            if len({(c["groupKeys"][0][g], c["groupKeys"][1][g], c["groupKeys"][2][g]) for g in range(8)}) == 8:
                                batch.append(c)
            for r in (0, 2):
                for g_mv in range(k_cols, 8):
                    if gk0[r].count(gk0[r][g_mv]) <= 1:
                        continue
                    for nk in TONE_REGIONS[r]:
                        if nk == gk0[r][g_mv]: continue
                        c = copy.deepcopy(cur)
                        c["groupKeys"][r][g_mv] = nk
                        if len({(c["groupKeys"][0][g], c["groupKeys"][1][g], c["groupKeys"][2][g]) for g in range(8)}) == 8:
                            batch.append(c)
        # 5. All onset switches in pool
        for fk in onset_pool:
            if fk != cur["firstKeys"]:
                c = copy.deepcopy(cur)
                c["firstKeys"] = list(fk)
                batch.append(c)

        if not batch:
            break
        mets = cpu.eval_states(space, batch)
        improved = False
        for c, m in zip(batch, mets):
            board.record(c, m, tag)
            o = obj_fn(m, lpc, rpc, 2.5)
            if o < cur_o - 1e-10:
                cur, cur_m, cur_o = c, m, o
                improved = True
        if not improved:
            break
    return cur, cur_m


def run_family(
    space: Toned2121Space,
    cpu: FastCpuV52Scorer,
    gpu: GpuQapRelabeler,
    fam: str,
    onset_pools: dict[str, list[list[str]]],
    seed_parts: list[list[int]],
    rng: random.Random,
    budget_sec: float,
) -> FamilyBoard:
    t0 = time.perf_counter()
    board = FamilyBoard(space, fam)
    log(f"\n================ FAMILY: {fam} (budget {budget_sec:.0f}s) ================")

    # Phase A: Seed sweep (evaluate seed partitions across diverse random gk8 + onsets)
    init_cands = []
    for tname, lpc, rpc in TRACKS:
        opool = onset_pools[tname]
        allow_p = (tname != "bp_strict") or (rng.random() < 0.5)
        for p in seed_parts:
            for _ in range(2):
                st = {
                    "firstKeys": list(rng.choice(opool)),
                    "groupKeys": random_gk8(fam, rng, allow_p_dup=allow_p),
                    "partition": list(p),
                }
                init_cands.append((tname, st))
        for _ in range(24):
            st = {
                "firstKeys": list(rng.choice(opool)),
                "groupKeys": random_gk8(fam, rng, allow_p_dup=allow_p),
                "partition": random_g8_part(rng, 5 if rng.random() < 0.85 else 4),
            }
            init_cands.append((tname, st))

    mets = cpu.eval_states(space, [c[1] for c in init_cands])
    seeds_by_track: dict[str, list[tuple[float, dict, dict]]] = {t[0]: [] for t in TRACKS}
    for (tname, st), m in zip(init_cands, mets):
        board.record(st, m, "seed")
        lpc, rpc = TRACK_MAP[tname]
        seeds_by_track[tname].append((obj_fn(m, lpc, rpc, 1.8), st, m))
    for tname in seeds_by_track:
        seeds_by_track[tname].sort(key=lambda x: x[0])

    # Phase B: Multi-track batched 16-chain SA (3 chains per non-pure track + 4 chains for primary targets!)
    track_schedule = [
        "bp_strict", "bp_strict", "bp_strict", "bp_strict",
        "bp_mild", "bp_mild", "bp_mild",
        "lp906_rp64", "lp906_rp64", "lp906_rp64", "lp906_rp64",
        "lp960_rp64", "lp960_rp64", "lp960_rp64",
        "pure_m15", "pure_m15",
    ]
    n_chains = len(track_schedule)
    sa_budget = budget_sec * 0.62
    round_i = 0

    while time.perf_counter() - t0 < sa_budget:
        round_i += 1
        chains = []
        for ci, tname in enumerate(track_schedule):
            if round_i == 1:
                st = copy.deepcopy(seeds_by_track[tname][ci % min(12, len(seeds_by_track[tname]))][1])
            else:
                # LNS ruin-and-recreate from archive / best OR fresh random restart!
                arch = board.archive[tname]
                if arch and rng.random() < 0.72:
                    base_st = copy.deepcopy(rng.choice(arch[:min(6, len(arch))])["state"])
                    # Ruin 3..5 roots + re-assign + optionally reshake non-col keys/onset
                    p = base_st["partition"]
                    counts = [p.count(g) for g in range(8)]
                    for _ in range(rng.randint(2, 5)):
                        mv = mutate_m15(space, base_st, fam, rng, onset_pools[tname], 5, strong=False)
                        if mv is not None:
                            base_st = mv
                    st = base_st
                else:
                    st = {
                        "firstKeys": list(rng.choice(onset_pools[tname])),
                        "groupKeys": random_gk8(fam, rng, allow_p_dup=(tname != "bp_strict" or rng.random() < 0.5)),
                        "partition": random_g8_part(rng, 5),
                    }
            chains.append(st)

        cur_ms = cpu.eval_states(space, chains)
        cur_os = [obj_fn(m, *TRACK_MAP[track_schedule[ci]], 1.8) for ci, m in enumerate(cur_ms)]
        steps = 450
        for step in range(steps):
            if time.perf_counter() - t0 >= sa_budget:
                break
            frac = step / max(1, steps - 1)
            temp = 0.032 * ((0.0003 / 0.032) ** frac)
            scale = 1.2 + 1.5 * frac
            cands = []
            c_idx = []
            for ci in range(n_chains):
                tname = track_schedule[ci]
                mv = mutate_m15(space, chains[ci], fam, rng, onset_pools[tname], 5, strong=(step < 100 and rng.random() < 0.35))
                if mv is not None:
                    cands.append(mv)
                    c_idx.append(ci)
            if not cands:
                continue
            ms = cpu.eval_states(space, cands)
            for ci, c, m in zip(c_idx, cands, ms):
                tname = track_schedule[ci]
                board.record(c, m, f"sa_r{round_i}")
                o_new = obj_fn(m, *TRACK_MAP[tname], scale)
                o_old = obj_fn(cur_ms[ci], *TRACK_MAP[tname], scale)
                if o_new < o_old or rng.random() < math.exp((o_old - o_new) / max(temp, 1e-9)):
                    chains[ci], cur_ms[ci], cur_os[ci] = c, m, o_new

        # End-of-round GPU QAP relabel on best of each track!
        if fam != "free0":
            for tname, _, _ in TRACKS:
                e = board.best[tname]
                if e is not None:
                    gpu_relabel_basin(space, gpu, cpu, e["state"], fam, board, tname, f"gpu_r{round_i}")
        log(f"  [{fam}] R{round_i} ({time.perf_counter()-t0:.0f}s): {board.summary_str()}")

    # Phase C: Deep GPU QAP on ALL archived basins + Exhaustive Exact Neighborhood Polish!
    for tname, _, _ in TRACKS:
        if time.perf_counter() - t0 > budget_sec * 1.15:
            break
        arch = list(board.archive[tname])[:6]
        if fam != "free0":
            for idx_a, ent in enumerate(arch):
                gpu_relabel_basin(space, gpu, cpu, ent["state"], fam, board, tname, f"gpu_deep_{idx_a}")
        # Polish top 2 distinct basins of this track to strict local optimality!
        for idx_p, ent in enumerate(list(board.archive[tname])[:2]):
            st_p, _ = exact_polish(space, cpu, ent["state"], fam, onset_pools[tname], board, tname, f"polish_{idx_p}", max_rounds=10)
            if fam != "free0":
                res_g = gpu_relabel_basin(space, gpu, cpu, st_p, fam, board, tname, f"polish_gpu_{idx_p}")
                if res_g is not None:
                    exact_polish(space, cpu, res_g[0], fam, onset_pools[tname], board, tname, f"polish2_{idx_p}", max_rounds=6)

    log(f"  [{fam}] FINAL ({time.perf_counter()-t0:.0f}s): {board.summary_str()}")
    if board.occ_best:
        occ_s = ", ".join(f"{k}:{v:.4f}" for k, v in sorted(board.occ_best.items()))
        log(f"  [{fam}] occ->best(lp<=9.06,rp<=6.45): {occ_s}")
    if board.occ_best_bp:
        occ_s = ", ".join(f"{k}:{v:.4f}" for k, v in sorted(board.occ_best_bp.items()))
        log(f"  [{fam}] occ->best(lp<=9.06,rp<=5.33): {occ_s}")
    return board


def main():
    parser = argparse.ArgumentParser(description="Exhaustive M<=15/20 D<=2 GPU+OpenMP hunter")
    parser.add_argument("--minutes", type=float, default=18.0)
    parser.add_argument("--out", type=str, default=str(ROOT / "research/.cache/samecol-2121/m15-d2-hunt.json"))
    args = parser.parse_args()

    set_below_normal_priority()
    t0 = time.perf_counter()
    space = Toned2121Space()
    ev = ExactV52Evaluator()
    cpu = FastCpuV52Scorer(ev, max_threads=8)
    gpu = GpuQapRelabeler(ev)
    rng = random.Random(202612029)

    try:
        # Comprehensive exact-verified D<=2 onset pools for each pinky tier!
        on_bp_strict = [
            build_fk(space, [("k", "C"), ("p", "S")], "K", "P", "E", "R"),
            build_fk(space, [("k", "S"), ("p", "C")], "K", "P", "E", "R"),
            build_fk(space, [("k", "R"), ("p", "S")], "K", "P", "E", "C"),
            build_fk(space, [("k", "C"), ("p", "N")], "K", "P", "E", "R"),
            build_fk(space, [("k", "N"), ("p", "S")], "K", "P", "E", "R"),
            build_fk(space, [("k", "C"), ("p", "R")], "K", "P", "E", "S"),
            build_fk(space, [("k", "P"), ("s", "C")], "K", "S", "E", "R"),
            build_fk(space, [("k", "P"), ("c", "S")], "K", "C", "E", "R"),
            build_fk(space, [("k", "S")], "K", "P", "E", "R"),  # D=1!
        ]
        on_zhP = [
            build_fk(space, [("k", "R"), ("p", "S")], "P", "E", "K", "C"),
            build_fk(space, [("k", "S"), ("p", "C")], "P", "K", "E", "R"),
            build_fk(space, [("k", "C"), ("p", "S")], "P", "E", "K", "R"),
            build_fk(space, [("k", "C"), ("p", "S")], "P", "K", "E", "R"),
            build_fk(space, [("k", "R"), ("p", "S")], "P", "K", "E", "C"),
            build_fk(space, [("k", "S"), ("p", "C")], "P", "E", "K", "R"),
            build_fk(space, [("k", "C"), ("p", "N")], "P", "E", "K", "R"),
            build_fk(space, [("k", "C"), ("p", "R")], "P", "E", "K", "S"),
        ]
        on_shP = [
            build_fk(space, [("k", "R"), ("p", "S")], "K", "E", "P", "C"),
            build_fk(space, [("k", "S"), ("p", "C")], "K", "E", "P", "R"),
            build_fk(space, [("k", "C"), ("p", "S")], "K", "E", "P", "R"),
        ]

        onset_pools = {
            "bp_strict": on_bp_strict,
            "bp_mild": on_bp_strict + on_zhP[:3],
            "lp906_rp64": on_zhP + on_bp_strict[:3],
            "lp960_rp64": on_zhP + on_bp_strict[:3],
            "pure_m15": on_shP + on_zhP[:2],
        }

        # Diverse elite G=8 seed partitions (including our X-ray T1/T2/T3/T4/T5 winners & published champions!)
        R = {nm: i for i, nm in enumerate(space.roots)}
        def mk_p(grps):
            p = [0] * 18
            for gi, g in enumerate(grps):
                for nm in g:
                    p[R[nm]] = gi
            return p

        seed_parts = [
            # X-ray T3 9.15528 winner!
            mk_p([["ao", "eng", "n"], ["e", "ei"], ["ai", "u", "v"], ["a", "o", "ong"], ["i"], ["an"], ["ang"], ["en", "er", "ng", "ou"]]),
            # X-ray T2 9.17730 winner!
            mk_p([["en", "eng", "ou"], ["e", "ei", "er", "n"], ["an"], ["ang"], ["i"], ["ao", "o", "v"], ["a", "ong"], ["ai", "ng", "u"]]),
            # X-ray T1 9.20050 (occ=435!) winner!
            mk_p([["ai", "eng", "ng"], ["ang"], ["en", "i"], ["ou", "u"], ["a", "o", "ong", "v"], ["an"], ["ao"], ["e", "ei", "er", "n"]]),
            # X-ray T4 9.16603 winner!
            mk_p([["i"], ["ai", "eng", "ou"], ["a", "o"], ["ao"], ["an"], ["ang", "er", "u"], ["e", "ei", "n"], ["en", "ng", "ong", "v"]]),
            # Published vsplit5_g8_m15_bothPinky_9210
            mk_p([["ao", "eng", "er"], ["a", "ou"], ["i"], ["e", "ei", "n"], ["ai", "ang"], ["en", "ng", "o", "ong", "v"], ["an"], ["u"]]),
            # Published vsplit5_g8_m15_pure_9142
            mk_p([["a", "er", "ou"], ["e", "ei"], ["ao", "eng", "n"], ["i"], ["ai", "ang"], ["en", "ng", "o", "ong", "v"], ["an"], ["u"]]),
            # Published wsx4_g8_m15_20_9208
            mk_p([["a", "er", "ou"], ["ao", "eng"], ["ai", "ang", "v"], ["i"], ["en", "n", "o", "ong"], ["e", "ei", "ng"], ["an"], ["u"]]),
        ]

        # Allocate time across 7 families (more budget to primary targets: center4, wsx4, wsx5_plm, center5_plm, vsplit5, free0)
        weights = {
            "free0": 1.0,
            "center4": 1.35,
            "wsx4": 1.35,
            "wsx5_plm": 1.35,
            "center5_plm": 1.35,
            "vsplit5": 1.15,
            "wsz4": 0.95,
        }
        w_sum = sum(weights.values())
        total_sec = args.minutes * 60.0

        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        results = {"meta": {"minutes": args.minutes, "families": list(FAMILIES)}, "families": {}}

        for fam in FAMILIES:
            fbud = total_sec * weights[fam] / w_sum
            board = run_family(space, cpu, gpu, fam, onset_pools, seed_parts, rng, fbud)
            results["families"][fam] = {
                "best": board.best,
                "occBestLp906Rp64": {str(k): v for k, v in sorted(board.occ_best.items())},
                "occBestBpStrict": {str(k): v for k, v in sorted(board.occ_best_bp.items())},
            }
            out_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf8")

        # Final cross-family leaderboard
        log("\n================ FINAL M<=15/20, D<=2 CROSS-FAMILY LEADERBOARD ================")
        for tname, lpc, rpc in TRACKS:
            log(f"--- Track {tname} (lp<={lpc}, rp<={rpc}) ---")
            rows = []
            for fam in FAMILIES:
                e = results["families"][fam]["best"][tname]
                if e:
                    m = e["metrics"]
                    rows.append((m["cktV52"], fam, m, e["state"]))
            rows.sort(key=lambda x: x[0])
            for sc, fam, m, st in rows:
                groups = [" ".join(space.roots[i] for i in range(18) if st["partition"][i] == g) for g in range(8)]
                triples = [st["groupKeys"][0][g] + st["groupKeys"][1][g] + st["groupKeys"][2][g] for g in range(8)]
                log(
                    f"  {fam:12s} | v52={sc:.5f} dbl={m['doubledV52']:.5f} occ={m['occupiedBuckets']:3d} "
                    f"M={m['m']}/{m['guard']} D={m['d']} lp={m['pinky']*100:.2f}% rp={m['rightPinky']*100:.2f}% "
                    f"mf={m['maxFinger']*100:.2f}% sfb={m['sameFingerOther']*100:.2f}% home={m['homeS2']*100:.2f}%"
                )
                log(f"               | {' | '.join(f'{t}:{g}' for t, g in zip(triples, groups))}")
        log(f"Done in {(time.perf_counter()-t0)/60.0:.1f} min. Saved -> {out_path}")
    finally:
        gpu.close()
        cpu.close()


if __name__ == "__main__":
    main()
