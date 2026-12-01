"""Deep Multi-Basin Hunter for Layouts Strictly Superior to `wsx4_m17_bothPinky_9159`
(9.158661, G=9, M=17/22, D=2, wy=0, lp=9.035%, rp=4.717%, mf=26.301%, sfb=5.712%, home=38.855%).

Upgrades over `samecol_wsx4_m17_superiors.py`:
  1. Systematic exhaustive low-collision D<=2 onset discovery across BOTH:
       - Class A: ch->P + any freed fast key (not just k->R/C/F/S!)
       - Class B: NO retroflex on P (p stays on P, or k->P, freeing 2 fast keys for zh/ch/sh + E!)
  2. Fresh random G=9 (rules<=4 -> M=17/22, rules=5 -> M=18/22) AND G=8 (M<=16..17/20)
     partitions + valid row-covering non-column triple generators (escaping RKM: en ng o ong v!).
  3. Coupled 2-key non-column moves in descent (breaking the merges=6 unique-key lock!).
  4. LNS Ruin-and-Recreate (ruin 3..6 roots + reshake non-col triples + onset switch -> GPU relabel -> descent).
  5. All 4 column families in strict serial order: wsx4 -> center4 -> wsz4 -> vsplit5.
  6. 6 crisp frontier tracks (all strict D<=2, wy=0, carriers=1, rp <= liandao 5.331%):
       - m17_bp       : M<=17/22, lp<=9.06%, rp<=5.331%
       - m17_ergoAll4 : M<=17/22, ALL 4 ergonomics strictly <= liandao (lp<=9.0324%!)
       - m17_lowSfb   : M<=17/22, lp<=9.05%, rp<=4.75%, sfb<=5.50%
       - m18_bp       : M<=18/22, lp<=9.06%, rp<=5.331%
       - m16_bp       : M<=16/22 (G=8 M<=16/20 or G=9 rules<=3), lp<=9.10%, rp<=5.331%
       - m20_ergoAll4 : M<=20/24, ALL 4 ergonomics strictly <= liandao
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

TRACKS = ("m17_bp", "m17_ergoAll4", "m17_lowSfb", "m18_bp", "m16_bp", "m20_ergoAll4")
LP_TIGHT = 0.0906
LP_WIDE = 0.0910
RP_LOW_SFB = 0.0475
SFB_LOW = 0.0550

# High-frequency roots that often perform well as singletons
HIGH_FREQ_ROOTS = [10, 16, 0, 5, 2, 1, 3, 4, 6, 7, 8, 11, 13, 15]


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def ok_mem(mem: dict | None, max_m: int = 20, max_guard: int = 24, max_d: int = 2) -> bool:
    if mem is None:
        return False
    return (
        mem["m"] <= max_m
        and mem["guard"] <= max_guard
        and mem["d"] <= max_d
        and mem["wy"] == 0
        and mem["carriers"] == 1
    )


def obj_track(met: dict, limits: dict, mode: str = "bp", scale: float = 2.5) -> float:
    base = met["cktV52"]
    rp_lim = RP_LOW_SFB if mode == "lowSfb" else limits["rightPinky"]
    lp_lim = limits["pinky"] if mode == "ergoAll4" else (0.0905 if mode == "lowSfb" else LP_TIGHT)
    el = max(0.0, met["pinky"] - lp_lim)
    er = max(0.0, met["rightPinky"] - rp_lim)
    pen = 12.0 * el + 12.0 * er + 80.0 * (el * el + er * er)
    if mode == "ergoAll4":
        em = max(0.0, met["maxFinger"] - limits["maxFinger"])
        es = max(0.0, met["sameFingerOther"] - limits["sameFingerOther"])
        pen += 3.5 * em + 9.0 * es + 60.0 * es * es
    elif mode == "lowSfb":
        em = max(0.0, met["maxFinger"] - limits["maxFinger"])
        es = max(0.0, met["sameFingerOther"] - SFB_LOW)
        pen += 3.0 * em + 10.0 * es + 70.0 * es * es
    return base + scale * pen


class DeepBoard:
    def __init__(self, space: Toned2121Space, limits: dict, fam: str):
        self.space = space
        self.limits = limits
        self.fam = fam
        self.best: dict[str, dict | None] = {t: None for t in TRACKS}
        # Diverse elite archive (top 12 distinct states for M<=18/22 both-pinky-low)
        self.archive: list[dict] = []

    def _add_archive(self, ent: dict) -> None:
        if ent["mem"]["m"] > 18 or ent["mem"]["guard"] > 22:
            return
        k = ent["key"]
        for i, old in enumerate(self.archive):
            if old["key"] == k:
                return
        # Keep diverse partitions (by partition tuple + onset signature)
        sig = (tuple(ent["state"]["partition"]), tuple(ent["state"]["firstKeys"]))
        for i, old in enumerate(self.archive):
            osig = (tuple(old["state"]["partition"]), tuple(old["state"]["firstKeys"]))
            if osig == sig:
                if ent["metrics"]["cktV52"] < old["metrics"]["cktV52"] - 1e-12:
                    self.archive[i] = copy.deepcopy(ent)
                return
        self.archive.append(copy.deepcopy(ent))
        self.archive.sort(key=lambda e: (0 if e["mem"]["m"] <= 17 else 1, e["metrics"]["cktV52"]))
        if len(self.archive) > 16:
            self.archive = self.archive[:16]

    def record(self, state: dict, mem: dict | None, met: dict, tag: str) -> None:
        if not ok_mem(mem, 20, 24, 2):
            return
        reord = reorder_columns_first(state, self.fam)
        if reord is None:
            return
        mm = valid_samecol_state(self.space, reord, self.fam)
        if not ok_mem(mm, 20, 24, 2):
            return
        fm = dict(mm)
        fm.update(met)
        rp_ok = fm["rightPinky"] <= self.limits["rightPinky"] + 1e-12
        if not rp_ok or fm["pinky"] > LP_WIDE + 1e-12:
            return
        ent = {"key": self.space.state_key(reord), "tag": tag, "mem": mm, "metrics": fm, "state": copy.deepcopy(reord)}

        def upd(tr: str) -> None:
            cur = self.best[tr]
            if cur is None or fm["cktV52"] < cur["metrics"]["cktV52"] - 1e-12:
                self.best[tr] = copy.deepcopy(ent)

        if is_ergo_strict(fm, self.limits):
            upd("m20_ergoAll4")
            if mm["m"] <= 17 and mm["guard"] <= 22:
                upd("m17_ergoAll4")
        if mm["m"] <= 16 and mm["guard"] <= 22:
            upd("m16_bp")
        if fm["pinky"] <= LP_TIGHT + 1e-12:
            if mm["m"] <= 18 and mm["guard"] <= 22:
                upd("m18_bp")
                self._add_archive(ent)
            if mm["m"] <= 17 and mm["guard"] <= 22:
                upd("m17_bp")
                if (
                    fm["pinky"] <= 0.0905 + 1e-12
                    and fm["rightPinky"] <= RP_LOW_SFB + 1e-12
                    and fm["sameFingerOther"] <= SFB_LOW + 1e-12
                ):
                    upd("m17_lowSfb")

    def summary(self) -> str:
        def f(tr: str) -> str:
            e = self.best[tr]
            if not e:
                return "None"
            m = e["metrics"]
            return (
                f"{m['cktV52']:.5f}(G{e['mem']['g']}M{e['mem']['m']}/{e['mem']['guard']},"
                f"lp{m['pinky']*100:.2f}%,rp{m['rightPinky']*100:.2f}%,sfb{m['sameFingerOther']*100:.2f}%)"
            )
        return " | ".join(f"{t}={f(t)}" for t in TRACKS)


def record_elites(board: DeepBoard, chunk: list[tuple[dict, dict]], mets: list[dict], limits: dict, tag: str) -> None:
    if not chunk:
        return
    rp_l = limits["rightPinky"]
    idxs = set()
    conds = (
        lambda i: mets[i]["pinky"] <= LP_TIGHT + 1e-12 and mets[i]["rightPinky"] <= rp_l + 1e-12 and chunk[i][1]["m"] <= 17 and chunk[i][1]["guard"] <= 22,
        lambda i: is_ergo_strict(mets[i], limits) and chunk[i][1]["m"] <= 17 and chunk[i][1]["guard"] <= 22,
        lambda i: mets[i]["pinky"] <= 0.0905 + 1e-12 and mets[i]["rightPinky"] <= RP_LOW_SFB + 1e-12 and mets[i]["sameFingerOther"] <= SFB_LOW + 1e-12 and chunk[i][1]["m"] <= 17 and chunk[i][1]["guard"] <= 22,
        lambda i: mets[i]["pinky"] <= LP_TIGHT + 1e-12 and mets[i]["rightPinky"] <= rp_l + 1e-12 and chunk[i][1]["m"] <= 18 and chunk[i][1]["guard"] <= 22,
        lambda i: mets[i]["pinky"] <= LP_WIDE + 1e-12 and mets[i]["rightPinky"] <= rp_l + 1e-12 and chunk[i][1]["m"] <= 16 and chunk[i][1]["guard"] <= 22,
        lambda i: is_ergo_strict(mets[i], limits) and chunk[i][1]["m"] <= 20,
    )
    for cond in conds:
        cand = [i for i in range(len(mets)) if cond(i)]
        if cand:
            idxs.add(min(cand, key=lambda i: mets[i]["cktV52"]))
    for i in idxs:
        board.record(chunk[i][0], chunk[i][1], mets[i], tag)


def random_valid_group_keys(fam: str, g_count: int, rng: random.Random) -> list[list[str]]:
    """Generate valid column-first groupKeys for G in {8, 9} with minimal merges (covering all keys in each row)."""
    cols = COLUMN_FAMILIES[fam]
    k_cols = len(cols)
    n_extra = g_count - k_cols
    assert n_extra >= 1
    for _ in range(200):
        gk: list[list[str]] = [[c[r] for c in cols] for r in range(3)]
        for r in range(3):
            used = set(gk[r])
            missing = [k for k in TONE_REGIONS[r] if k not in used]
            # Need n_extra keys covering all missing keys
            extra = list(missing)
            while len(extra) < n_extra:
                extra.append(rng.choice(TONE_REGIONS[r]))
            rng.shuffle(extra)
            gk[r].extend(extra[:n_extra])
        triples = [(gk[0][g], gk[1][g], gk[2][g]) for g in range(g_count)]
        if len(set(triples)) == g_count:
            return gk
    raise RuntimeError(f"Could not generate valid groupKeys for {fam} G={g_count}")


def random_partition(g_count: int, max_rules: int, rng: random.Random, exact_rules: int | None = None) -> list[int]:
    """Generate a diverse random partition of 18 roots into g_count non-empty groups with rules <= max_rules."""
    target_rules = exact_rules if exact_rules is not None else max_rules
    n_single = g_count - target_rules
    assert 0 <= n_single < g_count and target_rules >= 1
    # Bias singletons toward high-freq roots while keeping randomness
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
    rem = avail  # 18 - n_single roots -> distributed into target_rules groups each of size >= 2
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


def split_partition_to_rules5(part: list[int], g_count: int, rng: random.Random) -> list[int] | None:
    """Take a G=9, rules=4 partition (with a 5-root or 3+-root group) and split/redistribute into rules=5."""
    p = list(part)
    groups = [[r for r in range(18) if p[r] == g] for g in range(g_count)]
    singles = [g for g in range(g_count) if len(groups[g]) == 1]
    bigs = [g for g in range(g_count) if len(groups[g]) >= 3]
    if not singles or not bigs:
        return None
    sg = rng.choice(singles)
    bg = max(bigs, key=lambda g: len(groups[g])) if rng.random() < 0.7 else rng.choice(bigs)
    move_n = rng.randint(1, len(groups[bg]) - 2)
    chosen = rng.sample(groups[bg], move_n)
    for r in chosen:
        p[r] = sg
    return p


def discover_low_rp_onsets(
    space: Toned2121Space,
    cpu: FastCpuV52Scorer,
    template: dict,
    limits: dict,
    top_n: int = 24,
) -> list[tuple[str, list[str]]]:
    """Systematically discover the strongest D<=2 low-RP onset assignments (Class A: ch->P, Class B: no retroflex on P)."""
    # Compute final-root set per atom for fast syllable-overlap screening
    root_by_py: dict[int, int] = {}
    for i, a in enumerate(space.fixture["rhymeAtoms"]):
        for py in a["pinyin"]:
            root_by_py[py] = space.final_roots[i]
    atom_roots = []
    for a in space.atoms:
        atom_roots.append({root_by_py[py] for py in a["pinyin"]})

    # Map baselineKey -> ordinary atom index
    ord_by_key = {space.atoms[i]["baselineKey"]: i for i in space.ordinary_indices}
    non_pinky_keys = [k for k in SOUND_KEYS if k not in ("Q", "Z", "P")]

    def overlap(i1: int, target_key: str) -> int:
        if target_key not in ord_by_key:
            return 0
        return len(atom_roots[i1] & atom_roots[ord_by_key[target_key]])

    # Rank single moves x -> k (exclude moving q or z; exclude targeting Q or Z)
    p_idx = space.atom_idx["p"]
    p_moves = sorted(
        [(overlap(p_idx, k), k) for k in non_pinky_keys],
        key=lambda x: (x[0], x[1]),
    )[:12]

    single_moves = []
    for i in space.ordinary_indices:
        nm = space.atoms[i]["name"]
        bk = space.atoms[i]["baselineKey"]
        if nm in ("q", "z", "p", "w", "y"):
            continue
        for k in SOUND_KEYS:
            if k == bk or k in ("Q", "Z"):
                continue
            ov = overlap(i, k)
            single_moves.append((ov, nm, i, bk, k))
    single_moves.sort(key=lambda x: (x[0], x[1], x[4]))
    # Keep top 42 lowest-overlap single moves across diverse initials
    best_per_init: dict[str, int] = {}
    curated_moves = []
    for item in single_moves:
        nm = item[1]
        if best_per_init.get(nm, 0) >= 4:
            continue
        best_per_init[nm] = best_per_init.get(nm, 0) + 1
        curated_moves.append(item)
        if len(curated_moves) >= 48:
            break

    # Also ensure canonical moves are always included
    must_have = [
        ("k", "C"), ("k", "R"), ("k", "F"), ("k", "S"), ("k", "P"), ("k", "J"), ("k", "X"),
        ("s", "C"), ("s", "R"), ("c", "S"), ("f", "C"), ("f", "S"), ("f", "J"), ("f", "X"),
        ("h", "J"), ("h", "X"), ("j", "K"), ("j", "H"), ("j", "G"), ("j", "F"),
        ("x", "K"), ("x", "H"), ("x", "G"), ("x", "F"),
    ]
    seen_mv = {(m[1], m[4]) for m in curated_moves}
    for nm, tk in must_have:
        if (nm, tk) not in seen_mv:
            i = space.atom_idx[nm]
            curated_moves.append((overlap(i, tk), nm, i, space.atoms[i]["baselineKey"], tk))
            seen_mv.add((nm, tk))

    aeo_idx = [space.atom_idx["zero-" + n] for n in ("A", "E", "O")]
    zh_i, ch_i, sh_i = space.atom_idx["zh"], space.atom_idx["ch"], space.atom_idx["sh"]

    candidates: list[tuple[str, list[str]]] = []
    seen_fk: set[tuple[str, ...]] = set()

    def add_fk(label: str, fk: list[str]) -> None:
        t = tuple(fk)
        if t not in seen_fk:
            seen_fk.add(t)
            candidates.append((label, fk))

    # Class A: ch -> P, p -> tp, x -> tx (frees P and bk_x; E is naturally free!)
    for _, tp in p_moves[:8]:
        for _, nm, i, bk, tk in curated_moves:
            if tk == "P" or tk == bk:
                continue
            for zhk, shk in ((bk, "E"), ("E", bk)):
                for aeo in ("R", "C", "S", "N"):
                    if aeo in (zhk, shk, "P"):
                        continue
                    fk = list(space.baseline_first)
                    fk[p_idx] = tp
                    fk[i] = tk
                    fk[zh_i], fk[ch_i], fk[sh_i] = zhk, "P", shk
                    for ai in aeo_idx:
                        fk[ai] = aeo
                    add_fk(f"A_{nm}{tk}_p{tp}_{zhk}P{shk}_{aeo}", fk)

    # Class B: NO retroflex on P! p stays on P; move 2 initials (x1->t1, x2->t2) freeing bk1, bk2 (+ E)!
    top_b = curated_moves[:26]
    for m1, m2 in itertools.combinations(top_b, 2):
        _, nm1, i1, bk1, tk1 = m1
        _, nm2, i2, bk2, tk2 = m2
        if nm1 == nm2 or tk1 == bk2 or tk2 == bk1:
            continue
        if tk1 == "P" and tk2 == "P":
            continue
        # Avoid two high-overlap moves simultaneously
        if m1[0] + m2[0] > 4:
            continue
        for zhk, chk, shk in (
            (bk1, bk2, "E"),
            (bk2, bk1, "E"),
            ("E", bk2, bk1),
            ("E", bk1, bk2),
        ):
            aeo = "R" if "R" not in (zhk, chk, shk) else "C"
            fk = list(space.baseline_first)
            fk[i1] = tk1
            fk[i2] = tk2
            fk[zh_i], fk[ch_i], fk[sh_i] = zhk, chk, shk
            for ai in aeo_idx:
                fk[ai] = aeo
            add_fk(f"B_{nm1}{tk1}_{nm2}{tk2}_{zhk}{chk}{shk}_{aeo}", fk)

    # Evaluate all candidates on template in fast CPU batches
    log(f"Onset discovery: evaluating {len(candidates)} D<=2 Class A+B candidates on M=17 template...")
    scored = []
    for si in range(0, len(candidates), 1024):
        chunk = candidates[si : si + 1024]
        sts = [{"firstKeys": fk, "groupKeys": template["groupKeys"], "partition": template["partition"]} for _, fk in chunk]
        mets = cpu.eval_states(space, sts, shared_first_keys=False)
        for (lbl, fk), met in zip(chunk, mets):
            if met["rightPinky"] <= limits["rightPinky"] + 0.005 and met["pinky"] <= LP_WIDE + 0.005:
                sc = obj_track(met, limits, "bp", scale=2.0)
                scored.append((sc, met["cktV52"], met["pinky"], met["rightPinky"], lbl, fk))

    scored.sort(key=lambda x: x[0])
    # Select top_n diverse onsets (at most 2 sharing the same (zh, ch, sh) triple + moved initials)
    picked: list[tuple[str, list[str]]] = []
    cls_counts = {"A": 0, "B": 0}
    sig_counts: dict[tuple, int] = {}
    for sc, v52, lp, rp, lbl, fk in scored:
        cls = lbl[0]
        if cls == "A" and cls_counts["A"] >= int(top_n * 0.65) and cls_counts["B"] < top_n - int(top_n * 0.65):
            continue
        moved_sig = tuple((space.atoms[i]["name"], fk[i]) for i in space.ordinary_indices if fk[i] != space.atoms[i]["baselineKey"])
        retro_sig = (fk[zh_i], fk[ch_i], fk[sh_i])
        sig = (moved_sig, retro_sig)
        if sig_counts.get(sig, 0) >= 1:
            continue
        sig_counts[sig] = 1
        cls_counts[cls] += 1
        picked.append((lbl, fk))
        if len(picked) <= 12:
            log(f"  Onset#{len(picked):02d} {lbl:28s} v52={v52:.5f} lp={lp*100:.2f}% rp={rp*100:.2f}%")
        if len(picked) >= top_n:
            break
    log(f"Selected {len(picked)} diverse low-RP D<=2 onsets (ClassA={cls_counts['A']}, ClassB={cls_counts['B']})")
    return picked


def gpu_relabel_deep(
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    space: Toned2121Space,
    state: dict,
    fam: str,
    limits: dict,
    board: DeepBoard,
    max_m: int,
    max_guard: int,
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
    lp_l = limits["pinky"]
    sfb_l = limits["sameFingerOther"]
    for mask, k in (
        ((qap[:, 2] <= 0.0930) & (qap[:, 3] <= rp_l + 0.004), topk),
        ((qap[:, 2] <= lp_l + 0.0025) & (qap[:, 3] <= rp_l + 0.003) & (qap[:, 5] <= sfb_l + 0.002), max(80, topk // 2)),
        ((qap[:, 2] <= 0.0925) & (qap[:, 3] <= RP_LOW_SFB + 0.004) & (qap[:, 5] <= SFB_LOW + 0.003), max(64, topk // 2)),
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
        if not ok_mem(mm, 20, 24, 2):
            continue
        board.record(reord, mm, met, tag)
        if ok_mem(mm, max_m, max_guard, 2):
            o = obj_track(met, limits, mode)
            if o < best_o - 1e-12:
                best_o = o
                best_hit = (reord, mm, met)
    return best_hit, len(cands)


def descent_deep(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start: dict,
    fam: str,
    limits: dict,
    board: DeepBoard,
    max_m: int,
    max_guard: int,
    mode: str = "bp",
    max_rounds: int = 6,
    include_coupled_noncol: bool = True,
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
    cur_obj = obj_track(cur_met, limits, mode)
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

        def add_c(st: dict, bucket: list) -> None:
            m = valid_samecol_state(space, st, fam)
            if not ok_mem(m, max_m, max_guard, 2):
                return
            k = space.state_key(st)
            if k not in seen:
                seen.add(k)
                bucket.append((st, m))

        rc = []
        counts = [p.count(g) for g in range(g_count)]
        # 1. Single root move
        for r_i in range(18):
            if counts[p[r_i]] <= 1:
                continue
            for tgt in range(g_count):
                if tgt != p[r_i]:
                    st = copy.deepcopy(cur)
                    st["partition"][r_i] = tgt
                    add_c(st, rc)
        # 2. Pair root swap
        for a, b in itertools.combinations(range(18), 2):
            if p[a] != p[b]:
                st = copy.deepcopy(cur)
                st["partition"][a], st["partition"][b] = st["partition"][b], st["partition"][a]
                add_c(st, rc)
        # 3. Group swap
        for g1, g2 in itertools.combinations(range(g_count), 2):
            st = copy.deepcopy(cur)
            st["partition"] = [g2 if x == g1 else (g1 if x == g2 else x) for x in p]
            add_c(st, rc)
        # 4. Single non-col key edit
        for g in range(k_cols, g_count):
            for r in range(3):
                for k_ch in TONE_REGIONS[r]:
                    if k_ch != gk[r][g]:
                        st = copy.deepcopy(cur)
                        st["groupKeys"][r][g] = k_ch
                        add_c(st, rc)
        # 5. Pair non-col key swap
        for g1, g2 in itertools.combinations(range(k_cols, g_count), 2):
            for r in range(3):
                if gk[r][g1] != gk[r][g2]:
                    st = copy.deepcopy(cur)
                    st["groupKeys"][r][g1], st["groupKeys"][r][g2] = gk[r][g2], gk[r][g1]
                    add_c(st, rc)
        # 6. Coupled 2-key non-col move (unlocks unique keys under merges=6!)
        if include_coupled_noncol:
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
                record_elites(board, chunk, mets, limits, tag)
                bi = min(range(len(mets)), key=lambda i: obj_track(mets[i], limits, mode))
                bo = obj_track(mets[bi], limits, mode)
                if bo < best_o - 1e-9:
                    best_o = bo
                    best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
            if best_hit is not None:
                cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                improved = True

        if t_up():
            break

        # Onset coordinate moves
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
                bi = min(range(len(mets)), key=lambda i: obj_track(mets[i], limits, mode))
                bo = obj_track(mets[bi], limits, mode)
                if bo < best_o - 1e-9:
                    best_o = bo
                    best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
            if best_hit is not None:
                cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                improved = True

        if t_up():
            break

        gh, gev = gpu_relabel_deep(gpu, cpu, space, cur, fam, limits, board, max_m, max_guard, mode, tag=f"{tag}_gpu")
        total_evals += gev
        if gh is not None and obj_track(gh[2], limits, mode) < cur_obj - 1e-9:
            cur, cur_mem, cur_met, cur_obj = gh[0], gh[1], gh[2], obj_track(gh[2], limits, mode)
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
                    bi = min(range(len(mets)), key=lambda i: obj_track(mets[i], limits, mode))
                    bo = obj_track(mets[bi], limits, mode)
                    if bo < best_o - 1e-9:
                        best_o = bo
                        best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
                if best_hit is not None:
                    cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                    improved = True

        if not improved:
            break
    return cur, cur_mem, cur_met, total_evals


def surgical_2_3_deep(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start: dict,
    fam: str,
    limits: dict,
    board: DeepBoard,
    max_m: int,
    max_guard: int,
    mode: str = "bp",
    deadline: float | None = None,
    tag: str = "surg",
) -> tuple[dict, dict, dict, int]:
    cur = reorder_columns_first(start, fam) or copy.deepcopy(start)
    cur_mem = valid_samecol_state(space, cur, fam)
    cur_met = cpu.eval_states(space, [cur])[0]
    total_evals = 1
    if not ok_mem(cur_mem, max_m, max_guard, 2):
        return cur, cur_mem, cur_met, total_evals
    cur_obj = obj_track(cur_met, limits, mode)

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
                bi = min(range(len(mets)), key=lambda i: obj_track(mets[i], limits, mode))
                bo = obj_track(mets[bi], limits, mode)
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
                    bi = min(range(len(mets)), key=lambda i: obj_track(mets[i], limits, mode))
                    bo = obj_track(mets[bi], limits, mode)
                    if bo < best_o - 1e-9:
                        best_o = bo
                        best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
                if best_hit is not None:
                    cur, cur_mem, cur_met, cur_obj = best_hit[0], best_hit[1], best_hit[2], best_o
                    improved = True

        if improved and not t_up():
            cur, cur_mem, cur_met, nev = descent_deep(
                space, gpu, cpu, cur, fam, limits, board, max_m, max_guard, mode, max_rounds=4, deadline=deadline, tag=f"{tag}_d"
            )
            total_evals += nev
            cur_obj = obj_track(cur_met, limits, mode)
        else:
            break
    return cur, cur_mem, cur_met, total_evals


def lns_ruin_recreate(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    src: dict,
    fam: str,
    limits: dict,
    board: DeepBoard,
    onsets: list[tuple[str, list[str]]],
    rng: random.Random,
    deadline: float,
    max_m: int,
    max_guard: int,
    mode: str,
    tag: str,
) -> tuple[dict | None, dict | None, dict | None, int]:
    """Large Neighborhood Search: ruin 4..7 roots and/or non-col triples and/or onset -> GPU relabel -> descent."""
    total_evals = 0
    g_count = len(src["groupKeys"][0])
    # Determine max_rules from target M
    base_common = 3 + 1 + 2 + 1 + (3 if g_count == 8 else (6 if g_count == 9 else 9))
    max_rules = max(1, min(g_count - 1, max_m - base_common))

    st = copy.deepcopy(src)
    u = rng.random()
    if u < 0.30:
        # Complete fresh partition jump + optional fresh non-col triples!
        st["partition"] = random_partition(g_count, max_rules, rng)
        if rng.random() < 0.60:
            st["groupKeys"] = random_valid_group_keys(fam, g_count, rng)
    elif u < 0.72:
        # Partial ruin of 4..7 roots while strictly maintaining rules <= max_rules
        p = list(st["partition"])
        n_ruin = rng.randint(4, 7)
        for _try in range(40):
            sp = list(p)
            ruined = rng.sample(range(18), n_ruin)
            for ri in ruined:
                sp[ri] = rng.randrange(g_count)
            if len(set(sp)) == g_count and sum(sp.count(g) > 1 for g in range(g_count)) <= max_rules:
                st["partition"] = sp
                break
        if rng.random() < 0.50:
            st["groupKeys"] = random_valid_group_keys(fam, g_count, rng)
    else:
        # Pure non-col topology reshake (keep partition, regenerate non-col triples!)
        st["groupKeys"] = random_valid_group_keys(fam, g_count, rng)

    if rng.random() < 0.45 and onsets:
        st["firstKeys"] = list(rng.choice(onsets)[1])

    mm = valid_samecol_state(space, st, fam)
    if not ok_mem(mm, max_m, max_guard, 2):
        return None, None, None, total_evals

    gh, gev = gpu_relabel_deep(gpu, cpu, space, st, fam, limits, board, max_m, max_guard, mode, tag=f"{tag}_g", topk=112)
    total_evals += gev
    if gh is None or time.perf_counter() >= deadline:
        return (gh[0], gh[1], gh[2], total_evals) if gh else (None, None, None, total_evals)

    sd, md, metd, nev = descent_deep(
        space, gpu, cpu, gh[0], fam, limits, board, max_m, max_guard, mode,
        max_rounds=5, include_coupled_noncol=True, include_retro_pairs=False, deadline=deadline, tag=f"{tag}_d"
    )
    total_evals += nev
    return sd, md, metd, total_evals


def sa_deep(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    seed: dict,
    fam: str,
    limits: dict,
    board: DeepBoard,
    rng: random.Random,
    deadline: float,
    max_m: int,
    max_guard: int,
    mode: str = "bp",
    steps: int = 2400,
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
    best_obj = obj_track(cur_met, limits, mode) if best_adm else 1e9

    def energy(mem: dict, met: dict, frac: float) -> float:
        e = obj_track(met, limits, mode, scale=1.2 + 2.4 * frac)
        if mem["m"] > max_m:
            e += (0.04 + 0.35 * frac) * (mem["m"] - max_m)
        if mem["guard"] > max_guard:
            e += (0.04 + 0.35 * frac) * (mem["guard"] - max_guard)
        if mem["d"] > 2:
            e += (0.06 + 0.45 * frac) * (mem["d"] - 2)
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
        if not did_mid and frac >= 0.50 and ok_mem(cur_mem, max_m, max_guard, 2):
            did_mid = True
            gh, gev = gpu_relabel_deep(gpu, cpu, space, cur, fam, limits, board, max_m, max_guard, mode, tag=f"{tag}_mid", topk=80)
            total_evals += gev
            if gh is not None:
                ge = energy(gh[1], gh[2], frac)
                if ge < cur_e - 1e-9:
                    cur, cur_mem, cur_met, cur_e = gh[0], gh[1], gh[2], ge
                    ao = obj_track(gh[2], limits, mode)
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
                    # Coupled 2-key non-col move (unlocks unique keys!)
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
            if ok_mem(pm, 20, 24, 2):
                board.record(ps, pm, pmet, tag)
            if ok_mem(pm, max_m, max_guard, 2):
                ao = obj_track(pmet, limits, mode)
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
        sd, md, metd, nev = descent_deep(
            space, gpu, cpu, best_adm[0], fam, limits, board, max_m, max_guard, mode, max_rounds=4, deadline=deadline, tag=f"{tag}_d"
        )
        total_evals += nev
        return sd, md, metd, total_evals
    return cur, cur_mem, cur_met, total_evals


def main():
    parser = argparse.ArgumentParser(description="Deep multi-basin explorer to beat wsx4_m17_bothPinky_9159")
    parser.add_argument("--minutes", type=float, default=50.0)
    parser.add_argument("--out", type=str, default=str(ROOT / "research/.cache/samecol-2121/m17-bothpinky-deep.json"))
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
        frontier = json.loads((ROOT / "research/notes/2026-12-01-samecol-2121-frontier.json").read_text(encoding="utf8"))
        bmap = {r["id"]: r["state"] for r in frontier["bothPinkyLowSuperiors"]["layouts"]}
        udmmap = {r["id"]: r["state"] for r in frontier["ultraLowDMLowRightPinkyFrontier"]["layouts"]}
        lrpmap = {r["id"]: r["state"] for r in frontier["lowMLowRightPinkyFrontier"]["layouts"]}
        sibmap = {r["id"]: r["state"] for r in frontier["vsplit5LowMemorySiblings"]["siblings"]}

        champ_seed = bmap["wsx4_m17_bothPinky_9159"]
        # Stage 1: Systematic low-RP D<=2 onset discovery!
        top_onsets = discover_low_rp_onsets(space, cpu, champ_seed, limits, top_n=24)

        all_results = {}
        total_evals = 0

        fam_plan = (
            ("wsx4", 0.52),
            ("center4", 0.20),
            ("wsz4", 0.16),
            ("vsplit5", 0.12),
        )

        for fam, f_share in fam_plan:
            f_sec = budget_sec * f_share
            f_end = time.perf_counter() + f_sec
            board = DeepBoard(space, limits, fam)
            log(f"=== FAMILY [{fam}] budget={f_sec/60:.1f} min ===")

            # 1. Seed existing champions + fresh G=9 (rules=4, rules=5) + G=8 (rules=6) partitions!
            seed_templates: list[tuple[str, dict]] = []
            # Existing compatible seeds
            for nm, st in (
                ("champ_m17", champ_seed),
                ("wsx_rp476", udmmap["wsx4_m17_rp476"]),
                ("v5_m17", udmmap["vsplit5_m17_rp636"]),
                ("v5_g9_m17", sibmap["vsplit5_g9_m17"]),
                ("v5_m18_bp", lrpmap["vsplit5_chP_m18_bothPinky"]),
                ("wsx_m20_bp", bmap["wsx4_m20_bothPinky_9152"]),
                ("c4_e4_m20", bmap["center4_m20_ergoAll4_9181"]),
            ):
                # Re-map groupKeys if needed for target family while keeping partition!
                st_c = copy.deepcopy(st)
                if reorder_columns_first(st_c, fam) is None:
                    g_c = len(st_c["groupKeys"][0])
                    if g_c in (8, 9):
                        st_c["groupKeys"] = random_valid_group_keys(fam, g_c, rng)
                    else:
                        continue
                seed_templates.append((nm, st_c))

            # Explicit rules=5 splits from champ_m17 (breaking RKM: en ng o ong v!)
            for si in range(8):
                sp5 = split_partition_to_rules5(champ_seed["partition"], 9, rng)
                if sp5 is not None:
                    st5 = {
                        "firstKeys": list(champ_seed["firstKeys"]),
                        "groupKeys": random_valid_group_keys(fam, 9, rng) if si >= 4 else copy.deepcopy(seed_templates[0][1]["groupKeys"]),
                        "partition": sp5,
                    }
                    seed_templates.append((f"split5_{si}", st5))

            # Fresh random G=9 rules=4 (M=17/22) partitions!
            n_fresh = 22 if fam == "wsx4" else 12
            for fi in range(n_fresh):
                st_f = {
                    "firstKeys": list(top_onsets[fi % len(top_onsets)][1]),
                    "groupKeys": random_valid_group_keys(fam, 9, rng),
                    "partition": random_partition(9, 4, rng, exact_rules=4),
                }
                seed_templates.append((f"fresh9r4_{fi}", st_f))

            # Fresh random G=9 rules=5 (M=18/22) partitions!
            for fi in range(10 if fam == "wsx4" else 6):
                st_f = {
                    "firstKeys": list(top_onsets[fi % len(top_onsets)][1]),
                    "groupKeys": random_valid_group_keys(fam, 9, rng),
                    "partition": random_partition(9, 5, rng, exact_rules=5),
                }
                seed_templates.append((f"fresh9r5_{fi}", st_f))

            # Fresh G=8 (M<=16/20, rules=6) partitions! (only for 4-col families where G=8 has 4 non-cols!)
            if len(COLUMN_FAMILIES[fam]) <= 4:
                for fi in range(8 if fam == "wsx4" else 4):
                    st_8 = {
                        "firstKeys": list(top_onsets[fi % 8][1]),
                        "groupKeys": random_valid_group_keys(fam, 8, rng),
                        "partition": random_partition(8, 6, rng, exact_rules=6),
                    }
                    seed_templates.append((f"fresh8r6_{fi}", st_8))

            # Sweep 1a: Top 16 discovered onsets on top 3 core templates
            for tname, tmpl in seed_templates[:3]:
                for olbl, ofk in top_onsets[:16]:
                    st = copy.deepcopy(tmpl)
                    st["firstKeys"] = list(ofk)
                    mm = valid_samecol_state(space, st, fam)
                    if not ok_mem(mm, 20, 24, 2):
                        continue
                    _, gev = gpu_relabel_deep(gpu, cpu, space, st, fam, limits, board, mm["m"], mm["guard"], "bp", tag=f"osw_{tname}_{olbl}", topk=80)
                    total_evals += gev

            # Sweep 1b: All fresh & split templates through GPU Pareto relabeling + 1-round fast polish
            fresh_hits = []
            for tname, st in seed_templates[3:]:
                mm = valid_samecol_state(space, st, fam)
                if not ok_mem(mm, 20, 24, 2):
                    continue
                gh, gev = gpu_relabel_deep(gpu, cpu, space, st, fam, limits, board, mm["m"], mm["guard"], "bp", tag=f"fsw_{tname}", topk=96)
                total_evals += gev
                if gh is not None:
                    fresh_hits.append((obj_track(gh[2], limits, "bp"), tname, gh[0], gh[1]))

            # Descend top 6 fresh-partition hits immediately to see if a brand-new basin beats champ!
            fresh_hits.sort(key=lambda x: x[0])
            for _, tname, st_h, mm_h in fresh_hits[: (6 if fam == "wsx4" else 3)]:
                if time.perf_counter() >= f_end - 30:
                    break
                _, _, _, nev = descent_deep(
                    space, gpu, cpu, st_h, fam, limits, board, mm_h["m"], mm_h["guard"], "bp",
                    max_rounds=4, include_coupled_noncol=True, deadline=min(f_end, time.perf_counter() + 25), tag=f"fd_{tname}"
                )
                total_evals += nev
            log(f"  [{fam}] Sweep+Fresh done (evals={total_evals}, arch={len(board.archive)}) | {board.summary()}")

            # 2. Dedicated multi-basin deep optimization per track (alternating LNS basin-hop + SA + Surgical 2/3-root!)
            rem_sec = max(15.0, f_end - time.perf_counter())
            track_plan = [
                ("m17_bp", 17, 22, "bp", 0.34),
                ("m17_ergoAll4", 17, 22, "ergoAll4", 0.18),
                ("m17_lowSfb", 17, 22, "lowSfb", 0.14),
                ("m18_bp", 18, 22, "bp", 0.18),
                ("m16_bp", 16, 22, "bp", 0.08),
                ("m20_ergoAll4", 20, 24, "ergoAll4", 0.08),
            ]
            for tr_key, max_m, max_guard, mode, share in track_plan:
                dl = min(f_end, time.perf_counter() + rem_sec * share)
                rd = 0
                while time.perf_counter() < dl:
                    ent = board.best[tr_key] or board.best["m17_bp"] or board.best["m18_bp"]
                    if ent is None:
                        break
                    if rd == 0:
                        sd, md, metd, nev = descent_deep(
                            space, gpu, cpu, ent["state"], fam, limits, board, max_m, max_guard, mode,
                            max_rounds=7, include_coupled_noncol=True, include_retro_pairs=True, deadline=dl, tag=f"{tr_key}_d0"
                        )
                        total_evals += nev
                        if time.perf_counter() < dl - 10:
                            _, _, _, nev2 = surgical_2_3_deep(
                                space, gpu, cpu, sd, fam, limits, board, max_m, max_guard, mode, deadline=dl, tag=f"{tr_key}_s0"
                            )
                            total_evals += nev2
                    elif rd % 2 == 1:
                        # LNS Basin-Hopping Ruin-and-Recreate from best OR diverse archive member!
                        src_state = ent["state"]
                        if board.archive and rng.random() < 0.45:
                            arch_cands = [e for e in board.archive if e["mem"]["m"] <= max_m and e["mem"]["guard"] <= max_guard]
                            if arch_cands:
                                src_state = rng.choice(arch_cands)["state"]
                        sl, ml, metl, nev = lns_ruin_recreate(
                            space, gpu, cpu, src_state, fam, limits, board, top_onsets, rng, dl, max_m, max_guard, mode, tag=f"{tr_key}_lns{rd}"
                        )
                        total_evals += nev
                        if sl is not None and ml and ok_mem(ml, max_m, max_guard, 2) and time.perf_counter() < dl - 12:
                            # Only spend surgical polish if close to current best
                            cur_b = board.best[tr_key]
                            if cur_b is None or metl["cktV52"] <= cur_b["metrics"]["cktV52"] + 0.008:
                                _, _, _, nev2 = surgical_2_3_deep(
                                    space, gpu, cpu, sl, fam, limits, board, max_m, max_guard, mode, deadline=dl, tag=f"{tr_key}_ls{rd}"
                                )
                                total_evals += nev2
                    else:
                        # Deep SA with coupled non-col moves + mid-GPU + surgical polish!
                        sp, mp, metp, nev = sa_deep(
                            space, gpu, cpu, ent["state"], fam, limits, board, rng, dl, max_m, max_guard, mode, steps=2200, tag=f"{tr_key}_sa{rd}"
                        )
                        total_evals += nev
                        if mp and ok_mem(mp, max_m, max_guard, 2) and time.perf_counter() < dl - 12:
                            _, _, _, nev2 = surgical_2_3_deep(
                                space, gpu, cpu, sp, fam, limits, board, max_m, max_guard, mode, deadline=dl, tag=f"{tr_key}_ss{rd}"
                            )
                            total_evals += nev2
                    rd += 1
                log(f"  [{fam} {tr_key}] done (rd={rd}, evals={total_evals}) | {board.summary()}")

            # Final GPU Top-512 exact polish & Numba verification for each track
            for tr in TRACKS:
                ent = board.best[tr]
                if not ent:
                    continue
                mm = ent["mem"]
                mode = "ergoAll4" if "ergoAll4" in tr else ("lowSfb" if tr == "m17_lowSfb" else "bp")
                _, gev = gpu_relabel_deep(
                    gpu, cpu, space, ent["state"], fam, limits, board, mm["m"], mm["guard"], mode, tag=f"final512_{tr}", topk=512
                )
                total_evals += gev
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
                    "version": "samecol-2121-m17-bothpinky-deep-v1",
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
        log(f"DEEP M17/M18 BOTH-PINKY-LOW SEARCH COMPLETE & EXACTLY VERIFIED BY NUMBA (evals={total_evals})!")
    finally:
        cpu.close()
        gpu.close()


if __name__ == "__main__":
    main()
