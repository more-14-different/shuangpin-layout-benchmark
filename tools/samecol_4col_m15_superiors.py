"""Dedicated Exhaustive Hunter for 4-Column Same-Rhyme M <= 15/20, Both-Pinky-Low Layouts
Strictly Superior to `wsx4_m15_bp_9187` (9.187327, M=15/20, D=2, occ=426, lp=9.051%, rp=5.194%, sfb=5.79%).

Innovations:
  1. Screens ALL 9 ergonomically clean 4-column families on 21-key QWERTY (AVUIO excluded):
       - wsx4            : WSX, EDC, TGB, YHN (classic touch-typing 4-col)
       - center4         : EDX, RFC, TGB, YHN (slanted center 4-col)
       - wsz4            : WSZ, EDX, RFC, YHB (slanted left + YHB)
       - edc_plm4        : EDC, TGB, YHN, PLM (frees high-freq W/S/X!)
       - wsx_edc_yhn_plm4: WSX, EDC, YHN, PLM (frees T/G/B!)
       - wsx_tgb_yhn_plm4: WSX, TGB, YHN, PLM (frees E/D/C!)
       - wsx_edc_tgb_plm4: WSX, EDC, TGB, PLM (frees Y/H/N!)
       - rfc_tgb_yhn_plm4: RFC, TGB, YHN, PLM (frees left hand W/E/S/D/Z/X!)
       - wsz_edx_rfc_tgb4: WSZ, EDX, RFC, TGB (frees entire right hand Y/P/H/J/K/L/N/M!)
  2. Explores BOTH M<=15/20 paths:
       - Path A: G=8, D=2, merges=3, rules<=5 (M=15/20 or 14/20)
       - Path B: G=8, D=1, merges=3, rules<=6 (M=15/19, D=1! Allows 6 multi-root groups!)
  3. Seeds from wsx5_plm_m15_bp_9188 (relaxing 5th col PLM on wsx4!), free0_m15_bp_9160 (436 buckets!),
     wsx4_m15_bp_9187, wsz4_m15_bp_9188, and 1-merges of wsx4_m17/m18_9159, plus 18 top low-pinky D<=2 onsets.
  4. 5 strict both-pinky-low Pareto tracks (all M<=15/20, lp<=9.06%, rp<=5.331%):
       - bp_speed   : fastest CKT v5.2 (crush 9.187327!)
       - bp_lowRp   : rp <= 4.75% (low right pinky + fast!)
       - bp_lowSfb  : rp <= 4.75% AND sfb <= 5.45%
       - bp_ergoAll4: ALL 4 ergonomics strictly <= liandao (lp<=9.0325%, rp<=5.331%, mf<=27.83%, sfb<=5.78%)
       - d1_m15_19  : D=1, M<=15/19, rules<=6, lp<=9.06%, rp<=5.331%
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
from samecol_m15_d2_hunt import (
    build_fk,
    count_occ,
    random_g8_part,
    random_gk8,
    reorder_cols_first,
)

# Register ALL 9 clean 4-column families!
FOUR_COL_FAMS = {
    "wsx4":             (("W", "S", "X"), ("E", "D", "C"), ("T", "G", "B"), ("Y", "H", "N")),
    "center4":          (("E", "D", "X"), ("R", "F", "C"), ("T", "G", "B"), ("Y", "H", "N")),
    "wsz4":             (("W", "S", "Z"), ("E", "D", "X"), ("R", "F", "C"), ("Y", "H", "B")),
    "edc_plm4":         (("E", "D", "C"), ("T", "G", "B"), ("Y", "H", "N"), ("P", "L", "M")),
    "wsx_edc_yhn_plm4": (("W", "S", "X"), ("E", "D", "C"), ("Y", "H", "N"), ("P", "L", "M")),
    "wsx_tgb_yhn_plm4": (("W", "S", "X"), ("T", "G", "B"), ("Y", "H", "N"), ("P", "L", "M")),
    "wsx_edc_tgb_plm4": (("W", "S", "X"), ("E", "D", "C"), ("T", "G", "B"), ("P", "L", "M")),
    "rfc_tgb_yhn_plm4": (("R", "F", "C"), ("T", "G", "B"), ("Y", "H", "N"), ("P", "L", "M")),
    "wsz_edx_rfc_tgb4": (("W", "S", "Z"), ("E", "D", "X"), ("R", "F", "C"), ("T", "G", "B")),
}
for _k, _v in FOUR_COL_FAMS.items():
    COLUMN_FAMILIES[_k] = _v

TRACKS = ("bp_speed", "bp_lowRp", "bp_lowSfb", "bp_ergoAll4", "d1_m15_19")
LP_TIGHT = 0.0906
RP_LOW = 0.0475
SFB_LOW = 0.0545


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def valid_4col_m15(space: Toned2121Space, st: dict, fam: str) -> dict | None:
    cols = COLUMN_FAMILIES[fam]
    gk = st["groupKeys"]
    if len(gk[0]) != 8:
        return None
    for g in range(4):
        if (gk[0][g], gk[1][g], gk[2][g]) != cols[g]:
            return None
    mm = space.memory(st)
    if mm is None:
        return None
    if mm["m"] > 15 or mm["guard"] > 20 or mm["d"] > 2 or mm["wy"] != 0 or mm["carriers"] != 1:
        return None
    return mm


def obj_4col(m: dict, limits: dict, track: str, scale: float = 2.0) -> float:
    v = m["cktV52"]
    lp_lim = limits["pinky"] if track == "bp_ergoAll4" else LP_TIGHT
    rp_lim = RP_LOW if track in ("bp_lowRp", "bp_lowSfb") else limits["rightPinky"]
    el = max(0.0, m["pinky"] - lp_lim)
    er = max(0.0, m["rightPinky"] - rp_lim)
    pen = 22.0 * el + 22.0 * er + 180.0 * (el * el + er * er)
    if track == "bp_lowSfb":
        es = max(0.0, m["sameFingerOther"] - SFB_LOW)
        em = max(0.0, m["maxFinger"] - limits["maxFinger"])
        pen += 12.0 * es + 80.0 * es * es + 3.0 * em
    elif track == "bp_ergoAll4":
        es = max(0.0, m["sameFingerOther"] - limits["sameFingerOther"])
        em = max(0.0, m["maxFinger"] - limits["maxFinger"])
        pen += 12.0 * es + 80.0 * es * es + 4.0 * em
    return v + scale * pen


def mutate_4col(
    st: dict,
    fam: str,
    rng: random.Random,
    onset_pool: list[list[str]],
    max_rules: int = 5,
    strong: bool = False,
) -> dict | None:
    cand = copy.deepcopy(st)
    p = cand["partition"]
    gk = cand["groupKeys"]
    n_ops = rng.randint(2, 3) if strong else 1
    for _ in range(n_ops):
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
            perm = list(range(4))
            rng.shuffle(perm)
            for i in range(18):
                if p[i] < 4:
                    p[i] = perm[p[i]]
        elif op == "noncol_key_edit":
            r = rng.choice([0, 2])
            row = gk[r]
            dups = [g for g in range(4, 8) if row.count(row[g]) > 1]
            if not dups:
                g1, g2 = rng.sample(range(4, 8), 2)
                row[g1], row[g2] = row[g2], row[g1]
            else:
                g_mv = rng.choice(dups)
                old_k = row[g_mv]
                row[g_mv] = rng.choice([k for k in TONE_REGIONS[r] if k != old_k])
        elif op == "noncol_key_swap":
            r = rng.randrange(3)
            g1, g2 = rng.sample(range(4, 8), 2)
            gk[r][g1], gk[r][g2] = gk[r][g2], gk[r][g1]
        elif op == "onset_sw":
            cand["firstKeys"] = list(rng.choice(onset_pool))

    if sum(p.count(g) > 1 for g in range(8)) > max_rules or len(set(p)) != 8:
        return None
    if any(len(set(gk[r])) != len(TONE_REGIONS[r]) for r in range(3)):
        return None
    if len({(gk[0][g], gk[1][g], gk[2][g]) for g in range(8)}) != 8:
        return None
    return cand


class FourColBoard:
    def __init__(self, space: Toned2121Space, limits: dict, fam: str):
        self.space = space
        self.limits = limits
        self.fam = fam
        self.best: dict[str, dict | None] = {t: None for t in TRACKS}
        self.archive: dict[str, list[dict]] = {t: [] for t in TRACKS}

    def record(self, st: dict, m: dict, tag: str) -> None:
        reord = reorder_cols_first(st, self.fam)
        if reord is None:
            return
        mm = valid_4col_m15(self.space, reord, self.fam)
        if mm is None:
            return
        sc, lp, rp = m["cktV52"], m["pinky"], m["rightPinky"]
        if lp > LP_TIGHT + 1e-9 or rp > self.limits["rightPinky"] + 1e-9:
            return
        mf, sfb = m["maxFinger"], m["sameFingerOther"]

        hits = ["bp_speed"]
        if rp <= RP_LOW + 1e-9:
            hits.append("bp_lowRp")
            if sfb <= SFB_LOW + 1e-9:
                hits.append("bp_lowSfb")
        if (
            lp <= self.limits["pinky"] + 1e-12
            and rp <= self.limits["rightPinky"] + 1e-12
            and mf <= self.limits["maxFinger"] + 1e-12
            and sfb <= self.limits["sameFingerOther"] + 1e-12
        ):
            hits.append("bp_ergoAll4")
        if mm["d"] <= 1 and mm["guard"] <= 19:
            hits.append("d1_m15_19")

        ent = None
        for tr in hits:
            cur = self.best[tr]
            arch = self.archive[tr]
            need_a = len(arch) < 12 or sc < arch[-1]["metrics"]["cktV52"] - 1e-9
            if cur is None or sc < cur["metrics"]["cktV52"] - 1e-12 or need_a:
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
                if cur is None or sc < cur["metrics"]["cktV52"] - 1e-12:
                    self.best[tr] = copy.deepcopy(ent)
                if need_a:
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
                    if len(arch) > 12:
                        del arch[12:]

    def summary(self) -> str:
        out = []
        for tr in TRACKS:
            e = self.best[tr]
            if not e:
                out.append(f"{tr}=None")
            else:
                m = e["metrics"]
                out.append(f"{tr}={m['cktV52']:.5f}(occ={m['occupiedBuckets']},lp={m['pinky']*100:.2f}%,rp={m['rightPinky']*100:.2f}%,sfb={m['sameFingerOther']*100:.2f}%)")
        return " | ".join(out)


def gpu_relabel_4col(space, gpu, cpu, st, fam, limits, board, track, tag):
    perms = enumerate_family_perms(st, fam)
    if len(perms) == 0:
        return None
    gpu_wait_friendly()
    sc = gpu.prepare(space, st)
    res = gpu.score_perms(perms, sc)
    lp_lim = limits["pinky"] if track == "bp_ergoAll4" else LP_TIGHT
    rp_lim = RP_LOW if track in ("bp_lowRp", "bp_lowSfb") else limits["rightPinky"]
    el = np.maximum(0.0, res[:, 2] - lp_lim)
    er = np.maximum(0.0, res[:, 3] - rp_lim)
    pen = res[:, 0] + 25.0 * (el + er) + 200.0 * (el * el + er * er)
    if track == "bp_lowSfb":
        es = np.maximum(0.0, res[:, 5] - SFB_LOW)
        pen += 12.0 * es + 80.0 * es * es
    elif track == "bp_ergoAll4":
        es = np.maximum(0.0, res[:, 5] - limits["sameFingerOther"])
        em = np.maximum(0.0, res[:, 4] - limits["maxFinger"])
        pen += 12.0 * es + 80.0 * es * es + 4.0 * em
    idx = list(dict.fromkeys(list(np.argsort(pen)[:36]) + list(np.argsort(res[:, 0])[:8])))
    cands = [apply_perm_to_state(st, perms[i]) for i in idx]
    mets = cpu.eval_states(space, cands)
    best = None
    best_o = 1e9
    for c, m in zip(cands, mets):
        board.record(c, m, tag)
        o = obj_4col(m, limits, track, 2.5)
        if o < best_o:
            best_o = o
            best = (c, m)
    return best


def polish_4col(space, cpu, gpu, st, fam, limits, opool, board, track, tag, max_rules=5, do_2move=True):
    cur = copy.deepcopy(st)
    cur_m = cpu.eval_states(space, [cur])[0]
    cur_o = obj_4col(cur_m, limits, track, 2.5)
    board.record(cur, cur_m, tag)

    for outer in range(3 if do_2move else 1):
        # 1-move exact batched descent
        for _ in range(10):
            batch = []
            p0 = cur["partition"]
            gk0 = cur["groupKeys"]
            counts = [p0.count(g) for g in range(8)]
            for ri in range(18):
                if counts[p0[ri]] <= 1: continue
                for ng in range(8):
                    if ng == p0[ri]: continue
                    c = copy.deepcopy(cur)
                    c["partition"][ri] = ng
                    if sum(c["partition"].count(g) > 1 for g in range(8)) <= max_rules:
                        batch.append(c)
            for a in range(18):
                for b in range(a + 1, 18):
                    if p0[a] != p0[b]:
                        c = copy.deepcopy(cur)
                        c["partition"][a], c["partition"][b] = c["partition"][b], c["partition"][a]
                        batch.append(c)
            for g1 in range(8):
                for g2 in range(g1 + 1, 8):
                    c = copy.deepcopy(cur)
                    c["partition"] = [g2 if x == g1 else (g1 if x == g2 else x) for x in p0]
                    batch.append(c)
            for r in range(3):
                for g1 in range(4, 8):
                    for g2 in range(g1 + 1, 8):
                        if gk0[r][g1] != gk0[r][g2]:
                            c = copy.deepcopy(cur)
                            c["groupKeys"][r][g1], c["groupKeys"][r][g2] = gk0[r][g2], gk0[r][g1]
                            if len({(c["groupKeys"][0][g], c["groupKeys"][1][g], c["groupKeys"][2][g]) for g in range(8)}) == 8:
                                batch.append(c)
            for r in (0, 2):
                for g_mv in range(4, 8):
                    if gk0[r].count(gk0[r][g_mv]) <= 1: continue
                    for nk in TONE_REGIONS[r]:
                        if nk == gk0[r][g_mv]: continue
                        c = copy.deepcopy(cur)
                        c["groupKeys"][r][g_mv] = nk
                        if len({(c["groupKeys"][0][g], c["groupKeys"][1][g], c["groupKeys"][2][g]) for g in range(8)}) == 8:
                            batch.append(c)
            for fk in opool:
                if fk != cur["firstKeys"]:
                    c = copy.deepcopy(cur)
                    c["firstKeys"] = list(fk)
                    batch.append(c)
            if not batch:
                break
            mets = cpu.eval_states(space, batch)
            imp = False
            for c, m in zip(batch, mets):
                board.record(c, m, tag)
                o = obj_4col(m, limits, track, 2.5)
                if o < cur_o - 1e-10:
                    cur, cur_m, cur_o = c, m, o
                    imp = True
            if not imp:
                break

        # GPU QAP relabel
        rg = gpu_relabel_4col(space, gpu, cpu, cur, fam, limits, board, track, f"{tag}_gpu")
        if rg and obj_4col(rg[1], limits, track, 2.5) < cur_o - 1e-10:
            cur, cur_m = rg
            cur_o = obj_4col(cur_m, limits, track, 2.5)

        if not do_2move:
            break

        # Coupled 2-root simultaneous moves + (1-root + key-edit) + (key-edit + onset)
        p0 = cur["partition"]
        gk0 = cur["groupKeys"]
        counts = [p0.count(g) for g in range(8)]
        one_moves = []
        for ri in range(18):
            if counts[p0[ri]] <= 1: continue
            for ng in range(8):
                if ng == p0[ri]: continue
                c = copy.deepcopy(cur)
                c["partition"][ri] = ng
                if sum(c["partition"].count(g) > 1 for g in range(8)) <= max_rules + 1:
                    one_moves.append((ri, ng, c))
        improved_2 = False
        if one_moves:
            ms1 = cpu.eval_states(space, [x[2] for x in one_moves])
            ranked1 = sorted(range(len(one_moves)), key=lambda i: obj_4col(ms1[i], limits, track, 2.0))[:34]
            pair_batch = []
            seen_p = set()
            for ai in range(len(ranked1)):
                r1, g1, _ = one_moves[ranked1[ai]]
                for bi in range(ai + 1, len(ranked1)):
                    r2, g2, _ = one_moves[ranked1[bi]]
                    if r1 == r2: continue
                    p2 = list(p0); p2[r1] = g1; p2[r2] = g2
                    if len(set(p2)) == 8 and sum(p2.count(g) > 1 for g in range(8)) <= max_rules:
                        tp = tuple(p2)
                        if tp not in seen_p:
                            seen_p.add(tp)
                            c = copy.deepcopy(cur); c["partition"] = p2
                            pair_batch.append(c)
            # Key edits
            key_edits = []
            for r in (0, 2):
                for g_mv in range(4, 8):
                    if gk0[r].count(gk0[r][g_mv]) <= 1: continue
                    for nk in TONE_REGIONS[r]:
                        if nk == gk0[r][g_mv]: continue
                        gkn = [list(row) for row in gk0]; gkn[r][g_mv] = nk
                        if len({(gkn[0][g], gkn[1][g], gkn[2][g]) for g in range(8)}) == 8:
                            key_edits.append(gkn)
            for idx1 in ranked1[:12]:
                r1, g1, c1 = one_moves[idx1]
                if sum(c1["partition"].count(g) > 1 for g in range(8)) <= max_rules:
                    for gkn in key_edits[:18]:
                        c = copy.deepcopy(c1); c["groupKeys"] = copy.deepcopy(gkn)
                        pair_batch.append(c)
            if pair_batch:
                ms2 = cpu.eval_states(space, pair_batch)
                for c, m in zip(pair_batch, ms2):
                    board.record(c, m, f"{tag}_m2")
                    o = obj_4col(m, limits, track, 2.5)
                    if o < cur_o - 1e-10:
                        cur, cur_m, cur_o = c, m, o
                        improved_2 = True
        if not improved_2:
            break
    return cur, cur_m


def main():
    parser = argparse.ArgumentParser(description="Exhaustive 4-col M<=15/20 both-pinky-low hunter")
    parser.add_argument("--minutes", type=float, default=16.0)
    parser.add_argument("--out", type=str, default=str(ROOT / "research/.cache/samecol-2121/4col-m15-superiors.json"))
    args = parser.parse_args()

    set_below_normal_priority()
    t0 = time.perf_counter()
    space = Toned2121Space()
    ev = ExactV52Evaluator()
    cpu = FastCpuV52Scorer(ev, max_threads=8)
    gpu = GpuQapRelabeler(ev)
    rng = random.Random(202612031)

    try:
        base_m = ev.evaluate(space, load_7e_baseline())
        limits = {k: base_m[k] for k in ("pinky", "rightPinky", "maxFinger", "sameFingerOther")}
        fr = json.loads((ROOT / "research/notes/2026-12-01-samecol-2121-frontier.json").read_text(encoding="utf8"))

        def find_fr(lid):
            for val in fr.values():
                arr = val if isinstance(val, list) else (val.get("layouts") or val.get("siblings") if isinstance(val, dict) else None)
                if isinstance(arr, list):
                    for x in arr:
                        if isinstance(x, dict) and x.get("id") == lid:
                            return x["state"]
            return None

        # Comprehensive low-pinky D<=2 onset library (18 onsets!)
        on_d2 = [
            build_fk(space, [("k", "C"), ("p", "S")], "K", "P", "E", "R"),
            build_fk(space, [("k", "S"), ("p", "C")], "K", "P", "E", "R"),
            build_fk(space, [("k", "R"), ("p", "S")], "K", "P", "E", "C"),
            build_fk(space, [("k", "C"), ("p", "N")], "K", "P", "E", "R"),
            build_fk(space, [("k", "N"), ("p", "S")], "K", "P", "E", "R"),
            build_fk(space, [("k", "C"), ("p", "R")], "K", "P", "E", "S"),
            build_fk(space, [("k", "F"), ("p", "S")], "K", "P", "E", "R"),
            build_fk(space, [("k", "S"), ("p", "R")], "K", "P", "E", "C"),
            build_fk(space, [("k", "C"), ("p", "F")], "K", "P", "E", "R"),
            build_fk(space, [("k", "R"), ("p", "C")], "K", "P", "E", "S"),
            build_fk(space, [("k", "J"), ("p", "S")], "K", "P", "E", "R"),
            build_fk(space, [("k", "S"), ("p", "N")], "K", "P", "E", "R"),
            build_fk(space, [("k", "R"), ("p", "N")], "K", "P", "E", "C"),
            build_fk(space, [("k", "F"), ("p", "C")], "K", "P", "E", "R"),
        ]
        on_strict_lp = [
            build_fk(space, [("k", "P"), ("s", "C")], "K", "S", "E", "R"),
            build_fk(space, [("k", "P"), ("c", "S")], "K", "C", "E", "R"),
            build_fk(space, [("k", "P"), ("s", "C")], "E", "S", "K", "R"),
            build_fk(space, [("k", "P"), ("x", "S")], "K", "X", "E", "R"),
        ]
        on_d1 = [
            build_fk(space, [("k", "S")], "K", "P", "E", "R"),
            build_fk(space, [("k", "C")], "K", "P", "E", "R"),
            build_fk(space, [("k", "R")], "K", "P", "E", "C"),
            build_fk(space, [("k", "F")], "K", "P", "E", "R"),
            build_fk(space, [("p", "S")], "K", "P", "E", "R"),
            build_fk(space, [("p", "C")], "K", "P", "E", "R"),
        ]
        opools = {
            "bp_speed": on_d2 + on_strict_lp[:2],
            "bp_lowRp": on_d2,
            "bp_lowSfb": on_d2 + on_strict_lp[:2],
            "bp_ergoAll4": on_strict_lp + on_d2[:3],
            "d1_m15_19": on_d1,
        }

        # Rich seed pool of elite G=8 partitions + direct champion states!
        st_wsx5_9188 = find_fr("wsx5_plm_m15_bp_9188")
        st_wsx4_9187 = find_fr("wsx4_m15_bp_9187")
        st_wsz4_9188 = find_fr("wsz4_m15_bp_9188")
        st_free0_9160 = find_fr("free0_m15_bp_9160")
        st_free0_9155 = find_fr("free0_m15_rp64_9155")
        st_vs5_9210 = find_fr("vsplit5_g8_m15_bothPinky_9210")
        st_wsx4_9208 = find_fr("wsx4_g8_m15_20_9208")

        elite_parts = [
            st_free0_9160["partition"],
            st_wsx5_9188["partition"],
            st_wsx4_9187["partition"],
            st_wsz4_9188["partition"],
            st_free0_9155["partition"],
            st_vs5_9210["partition"],
            st_wsx4_9208["partition"],
        ]
        # Add 1-merge reductions from wsx4_m17_bothPinky_9159 and wsz4_m16_bothPinky_9183!
        for sid in ("wsx4_m17_bothPinky_9159", "wsz4_m16_bothPinky_9183"):
            st9 = find_fr(sid)
            p9 = st9["partition"]
            for g1, g2 in itertools.combinations(range(9), 2):
                p8 = [g1 if x == g2 else (x - 1 if x > g2 else x) for x in p9]
                if sum(p8.count(g) > 1 for g in range(8)) <= 5:
                    elite_parts.append(p8)
        # Deduplicate partitions
        uniq_parts, seen_sig = [], set()
        for p in elite_parts:
            mp = {}
            sig = tuple(mp.setdefault(x, len(mp)) for x in p)
            if sig not in seen_sig:
                seen_sig.add(sig)
                uniq_parts.append(p)
        log(f"Loaded {len(uniq_parts)} distinct elite G=8 partitions + 18 low-pinky D<=2 onsets.")

        # =========================================================================
        # PHASE 1: Fast Screen across ALL 9 4-column families (~3.5 minutes!)
        # =========================================================================
        log("\n================ PHASE 1: Fast Screen Across ALL 9 4-Col Families ================")
        boards: dict[str, FourColBoard] = {}
        screen_scores = []

        for fam in FOUR_COL_FAMS:
            ft0 = time.perf_counter()
            board = FourColBoard(space, limits, fam)
            boards[fam] = board

            # Direct GPU QAP on free0_9160 + wsx5_9188 + wsx4_9187 + wsz4_9188 if compatible!
            for ref_st, rtag in ((st_free0_9160, "ref_9160"), (st_wsx5_9188, "ref_9188"), (st_wsx4_9187, "ref_9187"), (st_wsz4_9188, "ref_wsz4")):
                gpu_relabel_4col(space, gpu, cpu, ref_st, fam, limits, board, "bp_speed", rtag)
                gpu_relabel_4col(space, gpu, cpu, ref_st, fam, limits, board, "bp_lowRp", rtag)

            # Evaluate elite partitions + random partitions with diverse random gk8 + onsets
            cands = []
            for p in uniq_parts[:35]:
                for _ in range(2):
                    cands.append({
                        "firstKeys": list(rng.choice(on_d2[:6])),
                        "groupKeys": random_gk8(fam, rng, allow_p_dup=True),
                        "partition": list(p),
                    })
            for _ in range(30):
                cands.append({
                    "firstKeys": list(rng.choice(on_d2[:8])),
                    "groupKeys": random_gk8(fam, rng, allow_p_dup=True),
                    "partition": random_g8_part(rng, 5),
                })
            # Also D=1 seeds (rules=6!)
            for _ in range(18):
                cands.append({
                    "firstKeys": list(rng.choice(on_d1[:3])),
                    "groupKeys": random_gk8(fam, rng, allow_p_dup=True),
                    "partition": random_g8_part(rng, 6),
                })
            mets = cpu.eval_states(space, cands)
            for c, m in zip(cands, mets):
                board.record(c, m, "p1_seed")

            # Quick GPU QAP on top 6 screen hits!
            ranked = sorted(range(len(cands)), key=lambda i: obj_4col(mets[i], limits, "bp_speed", 2.0))[:6]
            for idx in ranked:
                gpu_relabel_4col(space, gpu, cpu, cands[idx], fam, limits, board, "bp_speed", "p1_gpu")

            # Quick 1-round 16-chain SA (220 steps) + 1-move polish!
            sched_p1 = ["bp_speed"] * 8 + ["bp_lowRp"] * 4 + ["bp_ergoAll4"] * 2 + ["d1_m15_19"] * 2
            chains = []
            for ci, tr in enumerate(sched_p1):
                arch = board.archive[tr]
                if arch and ci < len(arch):
                    chains.append(copy.deepcopy(arch[ci]["state"]))
                elif board.archive["bp_speed"]:
                    c = copy.deepcopy(rng.choice(board.archive["bp_speed"][:4])["state"])
                    c["firstKeys"] = list(rng.choice(opools[tr]))
                    chains.append(c)
                else:
                    chains.append({
                        "firstKeys": list(rng.choice(opools[tr])),
                        "groupKeys": random_gk8(fam, rng, allow_p_dup=True),
                        "partition": random_g8_part(rng, 6 if tr == "d1_m15_19" else 5),
                    })
            cur_ms = cpu.eval_states(space, chains)
            for step in range(220):
                frac = step / 219.0
                temp = 0.028 * ((0.0004 / 0.028) ** frac)
                scale = 1.4 + 1.4 * frac
                prop, pidx = [], []
                for ci, tr in enumerate(sched_p1):
                    mv = mutate_4col(chains[ci], fam, rng, opools[tr], 6 if tr == "d1_m15_19" else 5, strong=(step < 50 and rng.random() < 0.3))
                    if mv is not None:
                        prop.append(mv); pidx.append(ci)
                if not prop:
                    continue
                ms = cpu.eval_states(space, prop)
                for ci, c, m in zip(pidx, prop, ms):
                    tr = sched_p1[ci]
                    board.record(c, m, "p1_sa")
                    on = obj_4col(m, limits, tr, scale)
                    oo = obj_4col(cur_ms[ci], limits, tr, scale)
                    if on < oo or rng.random() < math.exp((oo - on) / max(temp, 1e-9)):
                        chains[ci], cur_ms[ci] = c, m

            for tr in ("bp_speed", "bp_lowRp"):
                if board.best[tr]:
                    polish_4col(space, cpu, gpu, board.best[tr]["state"], fam, limits, opools[tr], board, tr, "p1_pol", max_rules=5, do_2move=False)
            best_sc = board.best["bp_speed"]["metrics"]["cktV52"] if board.best["bp_speed"] else 99.0
            screen_scores.append((best_sc, fam))
            log(f"  [P1 {fam:17s}] ({time.perf_counter()-ft0:.0f}s): {board.summary()}")

        screen_scores.sort()
        log("\n=== Phase 1 Ranking of ALL 9 4-Column Families ===")
        for sc, fam in screen_scores:
            log(f"  {fam:18s}: bp_speed={sc:.5f}")

        # Pick TOP 5 families (always include wsx4!) for Phase 2 Deep Multi-Round Hunt!
        deep_fams = []
        for _, fam in screen_scores:
            if fam not in deep_fams:
                deep_fams.append(fam)
            if len(deep_fams) >= 5:
                break
        if "wsx4" not in deep_fams:
            deep_fams[-1] = "wsx4"

        rem_sec = max(120.0, args.minutes * 60.0 - (time.perf_counter() - t0))
        log(f"\n================ PHASE 2: Deep Hunt on Top {len(deep_fams)} Families ({rem_sec/60:.1f} min) ================")
        log(f"  Selected families: {deep_fams}")

        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        sched_p2 = (
            ["bp_speed"] * 6
            + ["bp_lowRp"] * 4
            + ["bp_lowSfb"] * 2
            + ["bp_ergoAll4"] * 2
            + ["d1_m15_19"] * 2
        )

        # Give extra weight to #1, #2, and wsx4
        f_weights = [1.35 if i < 2 or f == "wsx4" else 0.95 for i, f in enumerate(deep_fams)]
        fw_sum = sum(f_weights)

        for fi, fam in enumerate(deep_fams):
            ft0 = time.perf_counter()
            fbud = rem_sec * f_weights[fi] / fw_sum
            board = boards[fam]
            log(f"\n--- DEEP: {fam} (budget {fbud:.0f}s) ---")

            sa_bud = fbud * 0.65
            r_i = 0
            while time.perf_counter() - ft0 < sa_bud:
                r_i += 1
                chains = []
                for ci, tr in enumerate(sched_p2):
                    arch = board.archive[tr]
                    if arch and rng.random() < 0.78:
                        st = copy.deepcopy(rng.choice(arch[:min(6, len(arch))])["state"])
                        # LNS ruin 2..5 moves
                        for _ in range(rng.randint(2, 5)):
                            mv = mutate_4col(st, fam, rng, opools[tr], 6 if tr == "d1_m15_19" else 5, strong=False)
                            if mv is not None:
                                st = mv
                        chains.append(st)
                    else:
                        chains.append({
                            "firstKeys": list(rng.choice(opools[tr])),
                            "groupKeys": random_gk8(fam, rng, allow_p_dup=True),
                            "partition": random_g8_part(rng, 6 if tr == "d1_m15_19" else 5),
                        })
                cur_ms = cpu.eval_states(space, chains)
                for step in range(420):
                    if time.perf_counter() - ft0 >= sa_bud:
                        break
                    frac = step / 419.0
                    temp = 0.025 * ((0.00025 / 0.025) ** frac)
                    scale = 1.4 + 1.4 * frac
                    prop, pidx = [], []
                    for ci, tr in enumerate(sched_p2):
                        mv = mutate_4col(chains[ci], fam, rng, opools[tr], 6 if tr == "d1_m15_19" else 5, strong=(step < 80 and rng.random() < 0.3))
                        if mv is not None:
                            prop.append(mv); pidx.append(ci)
                    if not prop:
                        continue
                    ms = cpu.eval_states(space, prop)
                    for ci, c, m in zip(pidx, prop, ms):
                        tr = sched_p2[ci]
                        board.record(c, m, f"p2_sa_r{r_i}")
                        on = obj_4col(m, limits, tr, scale)
                        oo = obj_4col(cur_ms[ci], limits, tr, scale)
                        if on < oo or rng.random() < math.exp((oo - on) / max(temp, 1e-9)):
                            chains[ci], cur_ms[ci] = c, m

                # End-of-round GPU QAP on top of each track
                for tr in TRACKS:
                    if board.best[tr]:
                        gpu_relabel_4col(space, gpu, cpu, board.best[tr]["state"], fam, limits, board, tr, f"p2_gpu_r{r_i}")
                log(f"  [{fam}] R{r_i} ({time.perf_counter()-ft0:.0f}s): {board.summary()}")

            # Final deep 2-move + GPU QAP polish on top 2 distinct basins of EVERY track!
            for tr in TRACKS:
                if time.perf_counter() - ft0 > fbud * 1.18:
                    break
                mr = 6 if tr == "d1_m15_19" else 5
                for pi, ent in enumerate(list(board.archive[tr])[:2]):
                    polish_4col(space, cpu, gpu, ent["state"], fam, limits, opools[tr], board, tr, f"p2_pol_{pi}", max_rules=mr, do_2move=True)
            log(f"  [{fam}] FINAL ({time.perf_counter()-ft0:.0f}s): {board.summary()}")

            # Save checkpoint after each family
            save_obj = {
                "meta": {"minutes": args.minutes, "targetBaseline": "wsx4_m15_bp_9187 (9.187327)", "families": list(FOUR_COL_FAMS.keys()), "deepFamilies": deep_fams},
                "families": {f: {"cols": ["".join(c) for c in FOUR_COL_FAMS[f]], "best": boards[f].best} for f in FOUR_COL_FAMS},
            }
            out_path.write_text(json.dumps(save_obj, indent=2, ensure_ascii=False), encoding="utf8")

        # Final leaderboard across ALL 9 families!
        log("\n================ FINAL 4-COL M<=15/20 BOTH-PINKY-LOW LEADERBOARD ================")
        for tr in TRACKS:
            log(f"--- Track {tr} ---")
            rows = []
            for fam in FOUR_COL_FAMS:
                e = boards[fam].best[tr]
                if e:
                    rows.append((e["metrics"]["cktV52"], fam, e["metrics"], e["state"]))
            rows.sort(key=lambda x: x[0])
            for sc, fam, m, st in rows[:6]:
                moved = [f"{space.atoms[i]['name']}>{st['firstKeys'][i]}" for i in space.ordinary_indices if st["firstKeys"][i] != space.atoms[i]["baselineKey"]]
                zh, ch, sh, aeo = st["firstKeys"][space.atom_idx["zh"]], st["firstKeys"][space.atom_idx["ch"]], st["firstKeys"][space.atom_idx["sh"]], st["firstKeys"][space.atom_idx["zero-A"]]
                groups = [" ".join(space.roots[i] for i in range(18) if st["partition"][i] == g) for g in range(8)]
                triples = [st["groupKeys"][0][g] + st["groupKeys"][1][g] + st["groupKeys"][2][g] for g in range(8)]
                log(
                    f"  {fam:17s} | v52={sc:.5f} dbl={m['doubledV52']:.5f} occ={m['occupiedBuckets']:3d} "
                    f"M={m['m']}/{m['guard']} D={m['d']} lp={m['pinky']*100:.2f}% rp={m['rightPinky']*100:.2f}% "
                    f"mf={m['maxFinger']*100:.2f}% sfb={m['sameFingerOther']*100:.2f}% home={m['homeS2']*100:.2f}% [{','.join(moved)}|zh={zh} ch={ch} sh={sh} AEO={aeo}]"
                )
                log(f"                    | {' | '.join(f'{t}:{g}' for t, g in zip(triples, groups))}")
        log(f"Done in {(time.perf_counter()-t0)/60.0:.1f} min -> {out_path}")
    finally:
        gpu.close()
        cpu.close()


if __name__ == "__main__":
    main()
