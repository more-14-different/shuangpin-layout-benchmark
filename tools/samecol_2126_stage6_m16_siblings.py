"""Stage 6: Deep Mining of `qaz7` (7-Column, M <= 16/19, D <= 2) Sibling Portfolio.

Starting from the ultra-low-memory `qaz7_m16_zero1_5single` (7 cols, M=16/19, D=2, wy=0,
zero=1, rules=5, v52=8.566720, 2x=8.165647, 3x=7.8942, lp=10.00%, rp=7.49%, home=34.56%,
mf=27.60%, sfb=5.48%), systematically explores sibling solutions at the SAME (M <= 16/19)
or EVEN LOWER (M <= 15/19, M <= 16/18 with D=1, D=0) memory budgets across 8 Pareto axes:

  Track A (m16_best_1x)          : Pure 1x CKT v5.2 at strict M <= 16/19, D <= 2
  Track B (m16_best_2x3x)        : Pure 2x / 3x cognitive-perturbation robustness at M <= 16/19
  Track C (m16_rp_under_huandao) : High-speed with rp <= 5.09% (ch->P & non-P) at M <= 16/19
  Track D (m16_mid_rp_zhP)       : Balanced right pinky (rp <= 6.50%, zh->P/sh->K) at M <= 16/19
  Track E (m16_strict_all_ergo)  : ALL 5 ergonomics strictly <= 冰雪鹮道 + v52 < 8.6409 at M <= 16/19
  Track F (m16_ultra_ergo)       : Ultra-low SFB & high home & low pinky while beating 冰雪鹮道
  Track G (d1_m16_g18)           : Strictly lower D=1 & M_guard=18 (M <= 16/18, D <= 1)
  Track H (m15_ultra_low / d0)   : Strictly lower M_lower <= 15 (6+ single-root groups) & D=0

Resource-friendly: 10 CPU threads (BELOW_NORMAL_PRIORITY_CLASS) + RTX 4060 GPU with thermal guard.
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

from samecol_2126_common import (
    COLUMN_FAMILIES,
    FIRST_KEYS,
    KINDS,
    TONE_REGIONS,
    Toned2126Space,
    is_admissible,
)
from samecol_2126_engines import (
    FastCpu2126Scorer,
    GpuQap2126Relabeler,
    gpu_wait_friendly,
    set_below_normal_priority,
    solve_samecol_gpu_relabel,
)
from samecol_2126_stage2a_onsets import compute_onset_collision_matrix, make_base_first
from samecol_2126_stage2c_sa import mutate_once, valid_samecol_canonical
from samecol_2126_stage3_breakthrough import eval_chunked

FAM = "qaz7"
COLS = COLUMN_FAMILIES[FAM]
REST_R0 = [k for k in TONE_REGIONS[0] if k not in {c[0] for c in COLS}]  # I, O, P
REST_R1 = [k for k in TONE_REGIONS[1] if k not in {c[1] for c in COLS}]  # K, L
WEIGHTS = (1.0, 3.0, 1.0, 1.0)


def enrich_metric(met: dict, cpu: FastCpu2126Scorer) -> dict:
    """Attach exact tripleScoreV52 (3x cognitive cost) and 5x score directly from motor/eff."""
    p3 = 0.0
    p5 = 0.0
    for i, k in enumerate(KINDS):
        m = met["motorUpperMsV52"][k]
        cog = met["effectiveMsV52"][k] - m
        ref_m = float(cpu.ref_v52_motor[i])
        ref_c = float(cpu.ref_v52_cog[i])
        r3 = (m + 3.0 * cog) / (ref_m + 3.0 * ref_c)
        r5 = (m + 5.0 * cog) / (ref_m + 5.0 * ref_c)
        p3 += WEIGHTS[i] * (r3 ** 4)
        p5 += WEIGHTS[i] * (r5 ** 4)
    met["tripleScoreV52"] = float(10.0 * ((p3 / 6.0) ** 0.25))
    met["quintScoreV52"] = float(10.0 * ((p5 / 6.0) ** 0.25))
    return met


def eval_states_enriched(space: Toned2126Space, cpu: FastCpu2126Scorer, states: list[dict], chunk: int = 1024) -> list[dict]:
    mets = eval_chunked(space, cpu, states, chunk=chunk)
    for m in mets:
        enrich_metric(m, cpu)
    return mets


def eval_one_enriched(space: Toned2126Space, cpu: FastCpu2126Scorer, state: dict) -> dict:
    return enrich_metric(cpu.eval_state(space, state), cpu)


def load_baseline_and_seeds(space: Toned2126Space, cpu: FastCpu2126Scorer) -> dict:
    bundle = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-finalists-bundle.json").read_text(encoding="utf8")
    )
    by_id = {c["id"]: c for c in bundle["candidates"]}
    base_st = by_id["baseline_huandao_ec60a3637a99"]["state"]
    base_met = eval_one_enriched(space, cpu, base_st)
    m16_st = space.reorder_columns_first(by_id["qaz7_m16_zero1_5single"]["state"], FAM)
    m16_ergo_st = space.reorder_columns_first(by_id["qaz7_strict_ergo"]["state"], FAM)
    best_st = space.reorder_columns_first(by_id["qaz7_best_v52"]["state"], FAM)
    return {
        "baseline_state": base_st,
        "baseline_metrics": base_met,
        "m16_seed": m16_st,
        "m16_ergo_seed": m16_ergo_st,
        "best_r7_seed": best_st,
    }


def is_strict_all_ergo(met: dict, base: dict, tol: float = 1e-9) -> bool:
    return (
        met["leftPinkyPeak"] <= base["leftPinkyPeak"] + tol
        and met["rightPinkyPeak"] <= base["rightPinkyPeak"] + tol
        and met["minHome"] >= base["minHome"] - tol
        and met["maxFingerPeak"] <= base["maxFingerPeak"] + tol
        and met["charSFB"] <= base["charSFB"] + tol
    )


def make_rules_template(space: Toned2126Space, cpu: FastCpu2126Scorer, start_st: dict, target_rules: int) -> dict:
    """Create the best state with rules <= target_rules from start_st by greedy 1-root moves."""
    cur = copy.deepcopy(start_st)
    for _ in range(4):
        p = cur["partition"]
        cur_rules = sum(p.count(g) > 1 for g in range(10))
        if cur_rules <= target_rules:
            return cur
        counts = [p.count(g) for g in range(10)]
        cands = []
        for g in range(10):
            if counts[g] != 2:
                continue
            for ri in [i for i in range(18) if p[i] == g]:
                for tgt in range(10):
                    if tgt == g or counts[tgt] < 2:
                        continue
                    np_ = list(p)
                    np_[ri] = tgt
                    if sum(np_.count(x) > 1 for x in range(10)) < cur_rules:
                        cands.append({"firstKeys": list(cur["firstKeys"]), "groupKeys": [list(r) for r in cur["groupKeys"]], "partition": np_})
        if not cands:
            break
        mets = eval_states_enriched(space, cpu, cands)
        bi = min(range(len(mets)), key=lambda i: mets[i]["cktV52"])
        cur = cands[bi]
    return cur


def make_rules6_from_rules5(space: Toned2126Space, cpu: FastCpu2126Scorer, st5: dict) -> dict:
    """Best rules=6 state (splitting one 3/4-root group into a single-root group) for D=1/D=0 screening."""
    p = st5["partition"]
    counts = [p.count(g) for g in range(10)]
    singles = [g for g in range(10) if counts[g] == 1]
    big = [g for g in range(10) if counts[g] >= 3]
    cands = []
    for g in big:
        for ri in [i for i in range(18) if p[i] == g]:
            for tgt in singles:
                np_ = list(p)
                np_[ri] = tgt
                if sum(np_.count(x) > 1 for x in range(10)) <= 6:
                    cands.append({"firstKeys": list(st5["firstKeys"]), "groupKeys": [list(r) for r in st5["groupKeys"]], "partition": np_})
    if not cands:
        return copy.deepcopy(st5)
    mets = eval_states_enriched(space, cpu, cands)
    bi = min(range(len(mets)), key=lambda i: mets[i]["cktV52"])
    return cands[bi]


# ---------------------------------------------------------------------------
# Phase 6.1: Exhaustive Onset Screen across D=2, D=1 (M<=16/18), and D=0
# ---------------------------------------------------------------------------
def run_phase61(space: Toned2126Space, cpu: FastCpu2126Scorer, gpu: GpuQap2126Relabeler) -> dict:
    t0 = time.monotonic()
    info = load_baseline_and_seeds(space, cpu)
    base_met = info["baseline_metrics"]
    st_r5 = info["m16_seed"]
    st_r6 = make_rules6_from_rules5(space, cpu, st_r5)
    st_r7 = info["best_r7_seed"]
    st_r4 = make_rules_template(space, cpu, st_r5, 4)

    overlap = compute_onset_collision_matrix(space, cpu)
    key_to_home = {space.home_key[i]: i for i in space.ordinary_indices + space.wy_indices}
    base_fk = make_base_first(space)
    idx_zh = space.atom_idx["zh"]
    idx_ch = space.atom_idx["ch"]
    idx_sh = space.atom_idx["sh"]
    idx_w = space.atom_idx["zero-W"]
    idx_y = space.atom_idx["zero-Y"]
    aeo = space.aeo_indices

    def best_targets(atom_i: int, n: int, excl: set[str] = frozenset()) -> list[str]:
        hk = space.home_key.get(atom_i, "")
        arr = []
        for k in FIRST_KEYS:
            if k == hk or k == "V" or k in excl:
                continue
            arr.append((overlap[atom_i, key_to_home[k]], k))
        arr.sort()
        return [k for _, k in arr[:n]]

    # 1. D=2, wy=0 (M<=16/19, rules<=5) — rich pool including BOTH P-freed AND non-P (low-pinky) pairs!
    seen_d2: set[tuple[str, ...]] = set()
    cands_d2: list[tuple[str, list[str]]] = []

    def add_d2(tag: str, fk: list[str]):
        if len(set(fk)) != 21:
            return
        t = tuple(fk)
        if t not in seen_d2:
            seen_d2.add(t)
            cands_d2.append((tag, fk))

    add_d2("m16_anchor", list(st_r5["firstKeys"]))
    add_d2("ergo_anchor", list(info["m16_ergo_seed"]["firstKeys"]))
    add_d2("best_anchor", list(st_r7["firstKeys"]))

    # Broad single ordinary moves (top 5 per initial, plus extra coverage for low-pinky keys)
    picked = []
    seen_sm = set()
    for i in space.ordinary_indices:
        hk = space.home_key[i]
        n_keep = 5 if space.atom_names[i] in ("k", "p", "l", "n", "m", "h", "j", "f", "c", "q", "x", "r", "s") else 3
        for tk in best_targets(i, n_keep):
            if (i, tk) not in seen_sm:
                seen_sm.add((i, tk))
                picked.append((i, hk, tk))

    # All low-overlap D=2, wy=0 pairs (both P-containing and strictly non-P!)
    golden = set("KPLHJNMFDSRGC")
    for ia in range(len(picked)):
        i1, h1, t1 = picked[ia]
        for ib in range(ia + 1, len(picked)):
            i2, h2, t2 = picked[ib]
            if i1 == i2 or t1 == h2 or t2 == h1:
                continue
            if h1 not in golden and h2 not in golden:
                continue
            ov = overlap[i1, key_to_home[t1]] + overlap[i2, key_to_home[t2]]
            if ov > 2.5e8:
                continue
            for perm in itertools.permutations(("V", h1, h2)):
                fk = list(base_fk)
                fk[i1] = t1
                fk[i2] = t2
                fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                aeo_k = "R" if "R" not in (h1, h2) else ("C" if "C" not in (h1, h2) else "F")
                for ai in aeo:
                    fk[ai] = aeo_k
                tag = "D2_P" if ("P" in (h1, h2)) else "D2_noP"
                add_d2(tag, fk)

    # 2. EXHAUSTIVE D=1, wy=0 (M<=16/18, rules<=6, ONLY 1 ordinary initial displaced!)
    seen_d1: set[tuple[str, ...]] = set()
    cands_d1: list[tuple[str, list[str]]] = []

    def add_d1(tag: str, fk: list[str]):
        if len(set(fk)) != 21:
            return
        t = tuple(fk)
        if t not in seen_d1:
            seen_d1.add(t)
            cands_d1.append((tag, fk))

    # For every single ordinary initial i1 (all 18) -> top 6 targets:
    # Frees {V, h1} for 2 retroflexes; 3rd retroflex merges onto best 10 keys!
    retro_list = [idx_zh, idx_ch, idx_sh]
    for i1 in space.ordinary_indices:
        h1 = space.home_key[i1]
        for t1 in best_targets(i1, 6):
            for shared_pos, r_shared in enumerate(retro_list):
                others = [retro_list[j] for j in range(3) if j != shared_pos]
                # Top 10 least-overlapping keys for the shared retroflex
                cand_merge = best_targets(r_shared, 10, {"V", h1})
                for mk in cand_merge:
                    for p2 in (("V", h1), (h1, "V")):
                        fk = list(base_fk)
                        fk[i1] = t1
                        fk[others[0]], fk[others[1]] = p2
                        fk[r_shared] = mk
                        aeo_k = "R" if h1 != "R" else "C"
                        for ai in aeo:
                            fk[ai] = aeo_k
                        add_d1("D1_wy0", fk)

    # 3. D=1, wy=1 (M<=16/19, D=1, 3 dedicated keys {V, h1, W/Y}) & D=0 (M<=16/17..19, D=0!)
    seen_d1w1: set[tuple[str, ...]] = set()
    cands_d1w1: list[tuple[str, list[str]]] = []

    def add_d1w1(tag: str, fk: list[str]):
        if len(set(fk)) != 21:
            return
        t = tuple(fk)
        if t not in seen_d1w1:
            seen_d1w1.add(t)
            cands_d1w1.append((tag, fk))

    # 3a. D=1, wy=1 (freeing {V, h1, W/Y})
    for i1 in [space.atom_idx[c] for c in ("k", "p", "l", "n", "m", "h", "j", "f", "c", "q", "x", "r", "s")]:
        h1 = space.home_key[i1]
        for t1 in best_targets(i1, 4):
            for wy_a in (idx_w, idx_y):
                hwy = space.home_key[wy_a]
                if t1 == hwy:
                    continue
                for twy in best_targets(wy_a, 4, {h1}):
                    for perm in itertools.permutations(("V", h1, hwy)):
                        fk = list(base_fk)
                        fk[i1] = t1
                        fk[wy_a] = twy
                        fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                        aeo_k = "R" if "R" not in (h1, hwy) else "C"
                        for ai in aeo:
                            fk[ai] = aeo_k
                        add_d1w1("D1_wy1_3ded", fk)

    # 3b. D=0, wy=2 (M<=16/19, D=0, ALL 18 ordinary initials on home keys! 3 dedicated {V, W, Y})
    for tw in best_targets(idx_w, 8, {"Y"}):
        for ty in best_targets(idx_y, 8, {"W"}):
            for perm in itertools.permutations(("V", "W", "Y")):
                fk = list(base_fk)
                fk[idx_w] = tw
                fk[idx_y] = ty
                fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                for ai in aeo:
                    fk[ai] = "R"
                add_d1w1("D0_wy2_3ded", fk)

    # 3c. D=0, wy=0 (M<=16/17, ZERO initial/WY moves! {V} dedicated + 2 shared retroflexes)
    seen_d0: set[tuple[str, ...]] = set()
    cands_d0: list[tuple[str, list[str]]] = []

    def add_d0(tag: str, fk: list[str]):
        if len(set(fk)) != 21:
            return
        t = tuple(fk)
        if t not in seen_d0:
            seen_d0.add(t)
            cands_d0.append((tag, fk))

    for ded_pos, r_ded in enumerate(retro_list):
        others = [retro_list[j] for j in range(3) if j != ded_pos]
        t_a = best_targets(others[0], 10, {"V"})
        t_b = best_targets(others[1], 10, {"V"})
        for ka in t_a:
            for kb in t_b:
                if ka == kb:
                    continue
                fk = list(base_fk)
                fk[r_ded] = "V"
                fk[others[0]] = ka
                fk[others[1]] = kb
                for ai in aeo:
                    fk[ai] = "R"
                add_d0("D0_wy0", fk)

    # 3d. D=0, wy=1 (M<=16/18, {V, W/Y} dedicated + 1 shared retroflex)
    for wy_a in (idx_w, idx_y):
        hwy = space.home_key[wy_a]
        for twy in best_targets(wy_a, 8):
            for shared_pos, r_shared in enumerate(retro_list):
                others = [retro_list[j] for j in range(3) if j != shared_pos]
                for mk in best_targets(r_shared, 8, {"V", hwy}):
                    for p2 in (("V", hwy), (hwy, "V")):
                        fk = list(base_fk)
                        fk[wy_a] = twy
                        fk[others[0]], fk[others[1]] = p2
                        fk[r_shared] = mk
                        for ai in aeo:
                            fk[ai] = "R"
                        add_d0("D0_wy1", fk)

    print(
        f"Phase 6.1 generated onsets: D2={len(cands_d2):,}, D1_wy0={len(cands_d1):,}, "
        f"D1_wy1/D0_wy2={len(cands_d1w1):,}, D0_wy0/1={len(cands_d0):,}",
        flush=True,
    )

    # Evaluate each group on its matching memory-legal template!
    def eval_pool(cands, tmpl):
        sts = [{"firstKeys": fk, "groupKeys": tmpl["groupKeys"], "partition": tmpl["partition"]} for _, fk in cands]
        mets = eval_states_enriched(space, cpu, sts)
        return sts, mets

    sts_d2, mets_d2 = eval_pool(cands_d2, st_r5)
    sts_d1, mets_d1 = eval_pool(cands_d1, st_r6)
    sts_d1w1, mets_d1w1 = eval_pool(cands_d1w1, st_r5)
    sts_d0, mets_d0 = eval_pool(cands_d0, st_r6)

    print(f"Phase 6.1 initial onset screen done in {time.monotonic()-t0:.1f}s!", flush=True)

    def summarize_top(name: str, cands, sts, mets, key_fn, filt_fn=None, n: int = 8):
        idxs = [i for i in range(len(cands)) if filt_fn is None or filt_fn(mets[i], cands[i])]
        idxs.sort(key=lambda i: key_fn(mets[i]))
        print(f"  [{name}] (matches={len(idxs):,}):", flush=True)
        out = []
        for r, i in enumerate(idxs[:n]):
            m = mets[i]
            print(
                f"    #{r+1:2d} [{cands[i][0]:11s}] v52={m['cktV52']:.6f} 2x={m['doubleScoreV52']:.6f} "
                f"3x={m['tripleScoreV52']:.6f} lp={m['leftPinkyPeak']*100:.2f}% rp={m['rightPinkyPeak']*100:.2f}% "
                f"h={m['minHome']*100:.2f}% mf={m['maxFingerPeak']*100:.2f}% sfb={m['charSFB']*100:.2f}% | "
                f"{space.format_layout_summary(sts[i]).split('|')[0].strip()}",
                flush=True,
            )
            out.append((cands[i][0], sts[i], m))
        return out

    rp_lim = base_met["rightPinkyPeak"]
    t_1x = summarize_top("D2 Best 1x (M=16/19)", cands_d2, sts_d2, mets_d2, lambda m: m["cktV52"])
    t_2x3x = summarize_top("D2 Best 2x+3x (M=16/19)", cands_d2, sts_d2, mets_d2, lambda m: 0.4 * m["doubleScoreV52"] + 0.6 * m["tripleScoreV52"])
    t_rp_low = summarize_top("D2 Low-RP (rp<=5.09%)", cands_d2, sts_d2, mets_d2, lambda m: m["cktV52"], lambda m, _: m["rightPinkyPeak"] <= rp_lim + 0.0005)
    t_rp_noP = summarize_top("D2 Non-P Low-RP", cands_d2, sts_d2, mets_d2, lambda m: m["cktV52"], lambda m, c: c[0] == "D2_noP" and m["rightPinkyPeak"] <= rp_lim + 0.0005)
    t_rp_mid = summarize_top("D2 Mid-RP (5.09<rp<=6.55%)", cands_d2, sts_d2, mets_d2, lambda m: m["cktV52"], lambda m, _: rp_lim < m["rightPinkyPeak"] <= 0.0655)
    t_ergo = summarize_top(
        "D2 Ergo-Friendly (lp<=10.2, rp<=5.1, mf<=27.2)",
        cands_d2, sts_d2, mets_d2,
        lambda m: m["cktV52"] + 3.0 * max(0.0, m["leftPinkyPeak"] - base_met["leftPinkyPeak"]) + 4.0 * max(0.0, m["rightPinkyPeak"] - base_met["rightPinkyPeak"]) + 3.0 * max(0.0, base_met["minHome"] - m["minHome"]) + 2.5 * max(0.0, m["maxFingerPeak"] - base_met["maxFingerPeak"]) + 2.5 * max(0.0, m["charSFB"] - base_met["charSFB"]),
        lambda m, _: m["rightPinkyPeak"] <= rp_lim + 0.001,
    )
    t_d1 = summarize_top("D1_wy0 (M=16/18, D=1!)", cands_d1, sts_d1, mets_d1, lambda m: m["cktV52"])
    t_d1_rp = summarize_top("D1_wy0 Low-RP (M=16/18, rp<=5.09%)", cands_d1, sts_d1, mets_d1, lambda m: m["cktV52"], lambda m, _: m["rightPinkyPeak"] <= rp_lim + 0.0005)
    t_d1w1 = summarize_top("D1_wy1 / D0_wy2 (M=16/19)", cands_d1w1, sts_d1w1, mets_d1w1, lambda m: m["cktV52"])
    t_d0 = summarize_top("D0_wy0/1 (M=16/17..18, D=0!)", cands_d0, sts_d0, mets_d0, lambda m: m["cktV52"])

    # Sweep all 21 AEO carriers on top distinct onset cores across ALL categories!
    buckets = [
        ("1x", t_1x[:8]),
        ("2x3x", t_2x3x[:8]),
        ("rp_low", t_rp_low[:10]),
        ("rp_noP", t_rp_noP[:8]),
        ("rp_mid", t_rp_mid[:6]),
        ("ergo", t_ergo[:8]),
        ("d1", t_d1[:8]),
        ("d1_rp", t_d1_rp[:6]),
        ("d1w1", t_d1w1[:6]),
        ("d0", t_d0[:6]),
    ]
    aeo_states = []
    aeo_meta = []
    seen_core_fk = set()
    for bname, items in buckets:
        for tag, st, _ in items:
            fk0 = list(st["firstKeys"])
            core = tuple(fk0[i] for i in range(26) if i not in aeo)
            if (bname, core) in seen_core_fk:
                continue
            seen_core_fk.add((bname, core))
            for k in FIRST_KEYS:
                fk = list(fk0)
                for ai in aeo:
                    fk[ai] = k
                aeo_states.append({"firstKeys": fk, "groupKeys": st["groupKeys"], "partition": st["partition"]})
                aeo_meta.append((bname, tag))

    aeo_mets = eval_states_enriched(space, cpu, aeo_states)
    print(f"AEO 21-key sweep evaluated {len(aeo_states):,} states in {time.monotonic()-t0:.1f}s", flush=True)

    # Pick top distinct onset seeds per bucket and run RTX 4060 GPU Exhaustive qaz7 Relabeling!
    by_bucket: dict[str, list[tuple[dict, dict, str]]] = {}
    for (bname, tag), st, m in zip(aeo_meta, aeo_states, aeo_mets):
        by_bucket.setdefault(bname, []).append((st, m, tag))

    def bucket_key(bname: str, m: dict) -> float:
        if bname == "2x3x":
            return 0.4 * m["doubleScoreV52"] + 0.6 * m["tripleScoreV52"]
        if bname == "ergo":
            return (
                m["cktV52"]
                + 4.0 * max(0.0, m["leftPinkyPeak"] - base_met["leftPinkyPeak"])
                + 6.0 * max(0.0, m["rightPinkyPeak"] - base_met["rightPinkyPeak"])
                + 4.0 * max(0.0, base_met["minHome"] - m["minHome"])
                + 3.0 * max(0.0, m["maxFingerPeak"] - base_met["maxFingerPeak"])
                + 3.0 * max(0.0, m["charSFB"] - base_met["charSFB"])
            )
        if bname in ("rp_low", "rp_noP", "d1_rp"):
            return m["cktV52"] + 8.0 * max(0.0, m["rightPinkyPeak"] - rp_lim)
        if bname == "rp_mid":
            return m["cktV52"] + 8.0 * max(0.0, m["rightPinkyPeak"] - 0.0650)
        return m["cktV52"]

    gpu_seeds: dict[str, list[dict]] = {}
    seen_gpu_fk = set()
    print("\nRunning RTX 4060 GPU Exhaustive qaz7 Relabeling on top diverse seeds per track...", flush=True)
    for bname, lst in by_bucket.items():
        lst.sort(key=lambda x: bucket_key(bname, x[1]))
        picked_b = []
        for st, m, tag in lst:
            fk_t = tuple(st["firstKeys"])
            # Keep distinct non-AEO cores so we explore genuinely different onset families!
            core = tuple(fk_t[i] for i in range(26) if i not in aeo)
            if (bname, core) in seen_gpu_fk:
                continue
            seen_gpu_fk.add((bname, core))
            gpu_wait_friendly(80)
            # GPU exhaustive relabeling (483,840 perms in ~0.4s!)
            gpu_obj = "doubleScoreV52" if bname == "2x3x" else "cktV52"
            res = solve_samecol_gpu_relabel(space, cpu, gpu, st, FAM, top_k=96, objective=gpu_obj)
            # Pick best among original + returned GPU topK candidates under this bucket's objective
            cand_st, cand_m = st, m
            cand_list = ([res["best"]] if res.get("best") else []) + list(res.get("topK", []))
            for hit in cand_list:
                hm = enrich_metric(copy.deepcopy(hit["metrics"]), cpu)
                if bucket_key(bname, hm) < bucket_key(bname, cand_m):
                    cand_st = hit["state"]
                    cand_m = hm
            cand_mem = valid_samecol_canonical(space, cand_st, FAM)
            picked_b.append({
                "bucket": bname,
                "tag": tag,
                "state": cand_st,
                "memory": cand_mem,
                "metrics": cand_m,
                "summary": space.format_layout_summary(cand_st),
            })
            print(
                f"  GPU [{bname:6s}#{len(picked_b)}] v52={cand_m['cktV52']:.6f} 2x={cand_m['doubleScoreV52']:.6f} "
                f"3x={cand_m['tripleScoreV52']:.6f} M={cand_mem['lower']}/{cand_mem['guard']} D={cand_mem['D']} "
                f"lp={cand_m['leftPinkyPeak']*100:.2f}% rp={cand_m['rightPinkyPeak']*100:.2f}% "
                f"h={cand_m['minHome']*100:.2f}% mf={cand_m['maxFingerPeak']*100:.2f}% sfb={cand_m['charSFB']*100:.2f}% | "
                f"{space.format_layout_summary(cand_st).split('|')[0].strip()}",
                flush=True,
            )
            if len(picked_b) >= 4:
                break
        gpu_seeds[bname] = picked_b

    # Also build M<=15/19 (rules<=4) and M<=15/18 (D=1, rules<=5) seeds from top 1x and top d1!
    m15_seeds = []
    for src_item in (gpu_seeds.get("1x", [])[:2] + gpu_seeds.get("rp_low", [])[:2]):
        s4 = make_rules_template(space, cpu, src_item["state"], 4)
        gpu_wait_friendly(80)
        res = solve_samecol_gpu_relabel(space, cpu, gpu, s4, FAM, top_k=96)
        bst = res["best"]["state"] if res.get("best") else s4
        cm = eval_one_enriched(space, cpu, bst)
        cmem = valid_samecol_canonical(space, bst, FAM)
        m15_seeds.append({
            "bucket": "m15",
            "tag": "D2_r4_" + src_item["tag"],
            "state": bst,
            "memory": cmem,
            "metrics": cm,
            "summary": space.format_layout_summary(bst),
        })
        print(
            f"  GPU [m15   #{len(m15_seeds)}] v52={cm['cktV52']:.6f} 2x={cm['doubleScoreV52']:.6f} "
            f"3x={cm['tripleScoreV52']:.6f} M={cmem['lower']}/{cmem['guard']} D={cmem['D']} r={cmem['rules']} "
            f"rp={cm['rightPinkyPeak']*100:.2f}% | {space.format_layout_summary(bst).split('|')[0].strip()}",
            flush=True,
        )
    for src_item in gpu_seeds.get("d1", [])[:2]:
        s5 = make_rules_template(space, cpu, src_item["state"], 5)
        gpu_wait_friendly(80)
        res = solve_samecol_gpu_relabel(space, cpu, gpu, s5, FAM, top_k=96)
        bst = res["best"]["state"] if res.get("best") else s5
        cm = eval_one_enriched(space, cpu, bst)
        cmem = valid_samecol_canonical(space, bst, FAM)
        m15_seeds.append({
            "bucket": "m15",
            "tag": "D1_r5_" + src_item["tag"],
            "state": bst,
            "memory": cmem,
            "metrics": cm,
            "summary": space.format_layout_summary(bst),
        })
        print(
            f"  GPU [m15   #{len(m15_seeds)}] v52={cm['cktV52']:.6f} 2x={cm['doubleScoreV52']:.6f} "
            f"3x={cm['tripleScoreV52']:.6f} M={cmem['lower']}/{cmem['guard']} D={cmem['D']} r={cmem['rules']} "
            f"rp={cm['rightPinkyPeak']*100:.2f}% | {space.format_layout_summary(bst).split('|')[0].strip()}",
            flush=True,
        )
    gpu_seeds["m15"] = m15_seeds

    out = {
        "phase": "stage6_phase61",
        "elapsedSec": round(time.monotonic() - t0, 2),
        "baselineMetrics": base_met,
        "gpuSeeds": gpu_seeds,
    }
    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage6-phase61.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"\nPhase 6.1 saved to {out_path} ({out['elapsedSec']}s)", flush=True)
    return out


# ---------------------------------------------------------------------------
# Phase 6.2 Helpers: Parameterized M<=max_l/max_g/max_d Exact Operators + SA
# ---------------------------------------------------------------------------
def is_budget_ok(mem: dict, max_l: int, max_g: int, max_d: int) -> bool:
    return (
        mem["valid"]
        and mem["lower"] <= max_l
        and mem["guard"] <= max_g
        and mem["D"] <= max_d
        and mem.get("F", 0) == 0
    )


def propose_state_budget(
    space: Toned2126Space,
    cur: dict,
    rng: random.Random,
    elite_onsets: list[list[str]],
    coarse: bool,
    max_l: int,
    max_g: int,
    max_d: int,
    allow_soft: bool = False,
    lock_onset: bool = False,
) -> tuple[dict, dict] | None:
    n_steps = rng.randint(2, 3) if coarse else (2 if rng.random() < 0.25 else 1)
    lim_l = max_l + (1 if allow_soft else 0)
    lim_g = max_g + (1 if allow_soft else 0)
    orig_fk = cur["firstKeys"]
    for _ in range(60):
        cand = cur
        ok = True
        for _s in range(n_steps):
            nxt = mutate_once(space, cand, FAM, rng, elite_onsets, coarse)
            if nxt is None:
                ok = False
                break
            if lock_onset:
                nxt["firstKeys"] = list(orig_fk)
            cand = nxt
        if not ok:
            continue
        mem = valid_samecol_canonical(space, cand, FAM)
        if mem["valid"] and mem.get("F", 0) == 0 and mem["D"] <= max_d and mem["lower"] <= lim_l and mem["guard"] <= lim_g:
            return cand, mem
    return None


def exact_descent_budget(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    start_state: dict,
    obj_fn,
    max_l: int,
    max_g: int,
    max_d: int,
    allow_onset: bool = True,
    max_rounds: int = 10,
) -> tuple[dict, dict, dict, int]:
    """Exact 1-step greedy descent strictly enforcing M <= max_l/max_g and D <= max_d."""
    cur = space.reorder_columns_first(start_state, FAM)
    assert cur is not None
    cur_mem = valid_samecol_canonical(space, cur, FAM)
    assert is_budget_ok(cur_mem, max_l, max_g, max_d), f"Start infeasible: {cur_mem}"
    cur_met = eval_one_enriched(space, cpu, cur)
    cur_obj = obj_fn(cur_met)
    total_evals = 1
    rest = [7, 8, 9]

    for _rd in range(max_rounds):
        fk = cur["firstKeys"]
        gk = cur["groupKeys"]
        p = cur["partition"]
        counts = [p.count(g) for g in range(10)]
        seen = {space.state_key(cur)}
        cands: list[tuple[dict, dict]] = []

        def try_add(st: dict):
            sk = space.state_key(st)
            if sk in seen:
                return
            seen.add(sk)
            m = valid_samecol_canonical(space, st, FAM)
            if is_budget_ok(m, max_l, max_g, max_d):
                cands.append((st, m))

        # 1. Single root transfers
        for ri in range(18):
            og = p[ri]
            if counts[og] <= 1:
                continue
            for ng in range(10):
                if ng == og:
                    continue
                np_ = list(p)
                np_[ri] = ng
                try_add({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": np_})

        # 2. Root swaps
        for a in range(18):
            for b in range(a + 1, 18):
                if p[a] == p[b]:
                    continue
                np_ = list(p)
                np_[a], np_[b] = np_[b], np_[a]
                try_add({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": np_})

        # 3. Whole-group swaps (45 pairs)
        for a in range(10):
            for b in range(a + 1, 10):
                np_ = [b if g == a else (a if g == b else g) for g in p]
                try_add({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": np_})

        # 4. Non-column Row 0/1/2 key swaps & Row 1/2 merge reassignments
        for row in range(3):
            for ia in range(3):
                ga = rest[ia]
                for ib in range(ia + 1, 3):
                    gb = rest[ib]
                    if gk[row][ga] == gk[row][gb]:
                        continue
                    ngk = [list(r) for r in gk]
                    ngk[row][ga], ngk[row][gb] = ngk[row][gb], ngk[row][ga]
                    try_add({"firstKeys": list(fk), "groupKeys": ngk, "partition": list(p)})
                if row >= 1:
                    for nk in TONE_REGIONS[row]:
                        if nk == gk[row][ga]:
                            continue
                        ngk = [list(r) for r in gk]
                        ngk[row][ga] = nk
                        if len(set(ngk[row])) == len(TONE_REGIONS[row]):
                            try_add({"firstKeys": list(fk), "groupKeys": ngk, "partition": list(p)})

        # 5. Onset neighbors (unified AEO, retroflex swaps/moves, ordinary move target changes)
        if allow_onset:
            for nk in FIRST_KEYS:
                nfk = list(fk)
                for ai in space.aeo_indices:
                    nfk[ai] = nk
                try_add({"firstKeys": nfk, "groupKeys": [list(r) for r in gk], "partition": list(p)})
            for ia in range(3):
                a = space.retro_indices[ia]
                for ib in range(ia + 1, 3):
                    b = space.retro_indices[ib]
                    nfk = list(fk)
                    nfk[a], nfk[b] = nfk[b], nfk[a]
                    try_add({"firstKeys": nfk, "groupKeys": [list(r) for r in gk], "partition": list(p)})
                for nk in FIRST_KEYS:
                    if nk == fk[a]:
                        continue
                    nfk = list(fk)
                    nfk[a] = nk
                    try_add({"firstKeys": nfk, "groupKeys": [list(r) for r in gk], "partition": list(p)})
            # Target retuning for already-moved ordinary/WY atoms
            moved = [i for i in space.ordinary_indices + space.wy_indices if fk[i] != space.home_key[i]]
            for mi in moved:
                for nk in FIRST_KEYS:
                    if nk == fk[mi]:
                        continue
                    nfk = list(fk)
                    nfk[mi] = nk
                    try_add({"firstKeys": nfk, "groupKeys": [list(r) for r in gk], "partition": list(p)})

        if not cands:
            break
        mets = eval_states_enriched(space, cpu, [c[0] for c in cands])
        total_evals += len(cands)
        bi = min(range(len(mets)), key=lambda i: obj_fn(mets[i]))
        if obj_fn(mets[bi]) < cur_obj - 1e-10:
            cur, cur_mem = cands[bi]
            cur_met = mets[bi]
            cur_obj = obj_fn(cur_met)
        else:
            break

    return cur, cur_mem, cur_met, total_evals


def two_root_exact_budget(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    start_state: dict,
    obj_fn,
    max_l: int,
    max_g: int,
    max_d: int,
    max_passes: int = 4,
) -> tuple[dict, dict, dict, int]:
    """Exhaustive simultaneous 2-root reassignments + all 240 3-way group rotations
    strictly under M <= max_l/max_g/max_d."""
    cur = space.reorder_columns_first(start_state, FAM)
    assert cur is not None
    cur_mem = valid_samecol_canonical(space, cur, FAM)
    cur_met = eval_one_enriched(space, cpu, cur)
    cur_obj = obj_fn(cur_met)
    total_evals = 1

    for _p in range(max_passes):
        fk = cur["firstKeys"]
        gk = cur["groupKeys"]
        p = cur["partition"]
        common = 3 + cur_mem["zero"] + cur_mem["D"] + cur_mem["wy"] + 1 + cur_mem["regionMerges"]
        max_rules = max_l - common

        seen = {space.state_key(cur)}
        cands: list[tuple[dict, dict]] = []

        # 1. All 240 3-way group rotations
        for a, b, c in itertools.combinations(range(10), 3):
            for mp in ({a: b, b: c, c: a}, {a: c, c: b, b: a}):
                np_ = [mp.get(g, g) for g in p]
                st = {"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": np_}
                sk = space.state_key(st)
                if sk not in seen:
                    seen.add(sk)
                    m = valid_samecol_canonical(space, st, FAM)
                    if is_budget_ok(m, max_l, max_g, max_d):
                        cands.append((st, m))

        # 2. All legal simultaneous 2-root reassignments
        base_counts = [p.count(g) for g in range(10)]
        for a in range(18):
            oa = p[a]
            for b in range(a + 1, 18):
                ob = p[b]
                for ga in range(10):
                    if ga == oa:
                        continue
                    for gb in range(10):
                        if gb == ob:
                            continue
                        c_oa = base_counts[oa] - 1 - (1 if ob == oa else 0) + (1 if gb == oa else 0)
                        if c_oa <= 0:
                            continue
                        if ob != oa:
                            c_ob = base_counts[ob] - 1 + (1 if ga == ob else 0)
                            if c_ob <= 0:
                                continue
                        rules = 0
                        for g in range(10):
                            cg = base_counts[g]
                            if g == oa:
                                cg -= 1
                            if g == ob:
                                cg -= 1
                            if g == ga:
                                cg += 1
                            if g == gb:
                                cg += 1
                            if cg > 1:
                                rules += 1
                        if rules > max_rules:
                            continue
                        np_ = list(p)
                        np_[a] = ga
                        np_[b] = gb
                        st = {"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": np_}
                        sk = space.state_key(st)
                        if sk not in seen:
                            seen.add(sk)
                            m = valid_samecol_canonical(space, st, FAM)
                            if is_budget_ok(m, max_l, max_g, max_d):
                                cands.append((st, m))

        if not cands:
            break
        mets = eval_states_enriched(space, cpu, [c[0] for c in cands])
        total_evals += len(cands)
        bi = min(range(len(mets)), key=lambda i: obj_fn(mets[i]))
        if obj_fn(mets[bi]) < cur_obj - 1e-10:
            cur, cur_mem = cands[bi]
            cur_met = mets[bi]
            cur_obj = obj_fn(cur_met)
            cur, cur_mem, cur_met, ev = exact_descent_budget(
                space, cpu, cur, obj_fn, max_l, max_g, max_d, max_rounds=6
            )
            total_evals += ev
            cur_obj = obj_fn(cur_met)
        else:
            break

    return cur, cur_mem, cur_met, total_evals


def exhaustive_merge_qaz7_obj(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    start_state: dict,
    raw_obj_fn,
    met_obj_fn,
) -> tuple[dict, dict, dict, int]:
    """100% EXHAUSTIVE 48 Row-1 x 343 Row-2 = 16,464 merge topologies + all 6 Row-0 perms
    under an arbitrary custom objective!"""
    cur = space.reorder_columns_first(start_state, FAM)
    assert cur is not None
    fk = cur["firstKeys"]
    gk = cur["groupKeys"]
    p = cur["partition"]

    r1_triples = [
        (k7, k8, k9)
        for k7 in TONE_REGIONS[1]
        for k8 in TONE_REGIONS[1]
        for k9 in TONE_REGIONS[1]
        if "K" in (k7, k8, k9) and "L" in (k7, k8, k9)
    ]
    r2_triples = list(itertools.product(TONE_REGIONS[2], repeat=3))

    base_codes = space.expand_codes_int(cur).astype(np.uint8)
    tok_g = np.array(p, dtype=np.int64)[space.token_roots]
    tok_r = space.token_rows
    mask_r1_g = [(tok_r == 1) & (tok_g == g) for g in (7, 8, 9)]
    mask_r2_g = [(tok_r == 2) & (tok_g == g) for g in (7, 8, 9)]

    total = len(r1_triples) * len(r2_triples)
    top_hits: list[tuple[float, tuple[str, str, str], tuple[str, str, str]]] = []
    chunk = 1024
    buf = np.empty((chunk, space.n_tokens, 2), dtype=np.uint8)
    meta_buf = []

    def flush(n_valid: int):
        nonlocal top_hits
        raw = cpu.eval_codes_raw(buf[:n_valid])
        for i in range(n_valid):
            sc = raw_obj_fn(raw[i])
            if len(top_hits) < 32 or sc < top_hits[-1][0]:
                top_hits.append((sc, meta_buf[i][0], meta_buf[i][1]))
                if len(top_hits) > 128:
                    top_hits.sort(key=lambda x: x[0])
                    top_hits = top_hits[:32]

    idx = 0
    for r1t in r1_triples:
        r1_idx = [ord(c) - 65 for c in r1t]
        for r2t in r2_triples:
            r2_idx = [ord(c) - 65 for c in r2t]
            c = buf[idx]
            c[:] = base_codes
            for j in range(3):
                c[mask_r1_g[j], 1] = r1_idx[j]
                c[mask_r2_g[j], 1] = r2_idx[j]
            meta_buf.append((r1t, r2t))
            idx += 1
            if idx == chunk:
                flush(idx)
                meta_buf.clear()
                idx = 0
    if idx > 0:
        flush(idx)
        meta_buf.clear()

    top_hits.sort(key=lambda x: x[0])
    top_hits = top_hits[:24]

    final_cands = []
    for _, r1t, r2t in top_hits:
        for r0t in itertools.permutations(REST_R0):
            ngk = [list(gk[0][:7]) + list(r0t), list(gk[1][:7]) + list(r1t), list(gk[2][:7]) + list(r2t)]
            final_cands.append({"firstKeys": list(fk), "groupKeys": ngk, "partition": list(p)})

    fmets = eval_states_enriched(space, cpu, final_cands)
    bi = min(range(len(fmets)), key=lambda i: met_obj_fn(fmets[i]))
    best_st = final_cands[bi]
    best_mem = valid_samecol_canonical(space, best_st, FAM)
    return best_st, best_mem, fmets[bi], total + len(final_cands)


def gpu_relabel_obj(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    gpu: GpuQap2126Relabeler,
    state: dict,
    obj_fn,
    top_k: int = 128,
) -> tuple[dict, dict, dict]:
    """Run RTX 4060 GPU exhaustive qaz7 relabeling and pick the best top-k candidate under obj_fn."""
    gpu_wait_friendly(80)
    cur = space.reorder_columns_first(state, FAM)
    cur_met = eval_one_enriched(space, cpu, cur)
    cur_mem = valid_samecol_canonical(space, cur, FAM)
    cur_obj = obj_fn(cur_met)

    # Extract QAP weights and run GPU exhaustive search over all 7! x 3! x 2 x 8 = 483,840 relabelings!
    res = solve_samecol_gpu_relabel(space, cpu, gpu, cur, FAM, top_k=top_k)
    best_st, best_mem, best_met, best_obj = cur, cur_mem, cur_met, cur_obj
    cand_list = ([res["best"]] if res.get("best") else []) + list(res.get("topK", []))
    for hit in cand_list:
        hm = enrich_metric(copy.deepcopy(hit["metrics"]), cpu)
        ho = obj_fn(hm)
        if ho < best_obj - 1e-10:
            best_st = hit["state"]
            best_mem = valid_samecol_canonical(space, best_st, FAM)
            best_met = hm
            best_obj = ho
    return best_st, best_mem, best_met


def run_batched_sa_track(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    gpu: GpuQap2126Relabeler,
    track_name: str,
    seed_states: list[dict],
    elite_onsets: list[list[str]],
    obj_fn,
    raw_obj_fn,
    max_l: int,
    max_g: int,
    max_d: int,
    n_chains: int = 16,
    n_steps: int = 240,
    seed_rng: int = 20261201,
    run_exhaustive_merge: bool = True,
    lock_onset_half: bool = False,
) -> dict:
    """Batched multi-chain Coarse->Repair->Fine SA + GPU Relabel + Exact 1-step & 2-root +
    optional 100% Exhaustive 16,464 Merge Topology search strictly at M <= max_l/max_g/max_d."""
    t0 = time.monotonic()
    rng = random.Random(seed_rng)
    assert seed_states, f"No seeds for track {track_name}"

    chains = []
    for ci in range(n_chains):
        st = space.reorder_columns_first(copy.deepcopy(seed_states[ci % len(seed_states)]), FAM)
        mem = valid_samecol_canonical(space, st, FAM)
        assert is_budget_ok(mem, max_l, max_g, max_d), f"Seed for {track_name} infeasible: {mem}"
        chains.append({"st": st, "mem": mem, "lock_onset": lock_onset_half and (ci % 2 == 1)})

    init_mets = eval_states_enriched(space, cpu, [c["st"] for c in chains])
    for c, m in zip(chains, init_mets):
        c["met"] = m
        c["obj"] = obj_fn(m)

    best_st = copy.deepcopy(chains[0]["st"])
    best_mem = copy.deepcopy(chains[0]["mem"])
    best_met = copy.deepcopy(chains[0]["met"])
    best_obj = chains[0]["obj"]
    for c in chains:
        if c["obj"] < best_obj:
            best_st, best_mem, best_met, best_obj = copy.deepcopy(c["st"]), copy.deepcopy(c["mem"]), copy.deepcopy(c["met"]), c["obj"]

    total_evals = len(chains)

    for step in range(n_steps):
        frac = step / max(1, n_steps - 1)
        coarse = frac < 0.35
        allow_soft = frac < 0.30
        temp = 0.018 * ((0.00025 / 0.018) ** frac)

        props = []
        prop_idx = []
        for ci, c in enumerate(chains):
            res = propose_state_budget(
                space, c["st"], rng, elite_onsets, coarse, max_l, max_g, max_d,
                allow_soft=allow_soft, lock_onset=c["lock_onset"],
            )
            if res is not None:
                props.append(res)
                prop_idx.append(ci)

        if props:
            pmets = eval_states_enriched(space, cpu, [p[0] for p in props])
            total_evals += len(props)
            for (pst, pmem), pmet, ci in zip(props, pmets, prop_idx):
                c = chains[ci]
                # Soft penalty if over strict budget during coarse phase
                soft_pen = 0.0
                if pmem["lower"] > max_l:
                    soft_pen += 0.025 * (pmem["lower"] - max_l)
                if pmem["guard"] > max_g:
                    soft_pen += 0.025 * (pmem["guard"] - max_g)
                pobj = obj_fn(pmet) + soft_pen
                c_pen = 0.0
                if c["mem"]["lower"] > max_l:
                    c_pen += 0.025 * (c["mem"]["lower"] - max_l)
                if c["mem"]["guard"] > max_g:
                    c_pen += 0.025 * (c["mem"]["guard"] - max_g)
                cobj = c["obj"] + c_pen

                delta = pobj - cobj
                if delta <= 0.0 or rng.random() < math.exp(-delta / max(temp, 1e-9)):
                    c["st"], c["mem"], c["met"], c["obj"] = pst, pmem, pmet, obj_fn(pmet)
                    if is_budget_ok(pmem, max_l, max_g, max_d) and c["obj"] < best_obj - 1e-10:
                        best_st, best_mem, best_met, best_obj = copy.deepcopy(pst), copy.deepcopy(pmem), copy.deepcopy(pmet), c["obj"]

        # Periodic repair & GPU relabeling on best chains
        if step in (int(n_steps * 0.35), int(n_steps * 0.70)):
            # Repair any soft-budget chains back to strict best
            for c in chains:
                if not is_budget_ok(c["mem"], max_l, max_g, max_d):
                    c["st"], c["mem"], c["met"], c["obj"] = copy.deepcopy(best_st), copy.deepcopy(best_mem), copy.deepcopy(best_met), best_obj
            # GPU relabel top 4 distinct chains
            ranked = sorted(range(n_chains), key=lambda i: chains[i]["obj"])
            seen_g = set()
            done_g = 0
            for ci in ranked:
                sk = space.state_key(chains[ci]["st"])
                if sk in seen_g:
                    continue
                seen_g.add(sk)
                gst, gmem, gmet = gpu_relabel_obj(space, cpu, gpu, chains[ci]["st"], obj_fn, top_k=96)
                if is_budget_ok(gmem, max_l, max_g, max_d) and obj_fn(gmet) < chains[ci]["obj"] - 1e-10:
                    chains[ci]["st"], chains[ci]["mem"], chains[ci]["met"], chains[ci]["obj"] = gst, gmem, gmet, obj_fn(gmet)
                    if chains[ci]["obj"] < best_obj - 1e-10:
                        best_st, best_mem, best_met, best_obj = copy.deepcopy(gst), copy.deepcopy(gmem), copy.deepcopy(gmet), chains[ci]["obj"]
                done_g += 1
                if done_g >= 4:
                    break

    # Polish top 3 distinct feasible chains with Exact 1-step + Exact 2-root + GPU Relabel!
    pool = [(best_obj, best_st, best_mem, best_met)]
    seen_p = {space.state_key(best_st)}
    for c in sorted(chains, key=lambda x: x["obj"]):
        if is_budget_ok(c["mem"], max_l, max_g, max_d):
            sk = space.state_key(c["st"])
            if sk not in seen_p:
                seen_p.add(sk)
                pool.append((c["obj"], c["st"], c["mem"], c["met"]))
        if len(pool) >= 3:
            break

    for _, pst, _, _ in pool:
        st1, mem1, met1, ev1 = exact_descent_budget(space, cpu, pst, obj_fn, max_l, max_g, max_d, max_rounds=10)
        total_evals += ev1
        st1, mem1, met1, ev2 = two_root_exact_budget(space, cpu, st1, obj_fn, max_l, max_g, max_d, max_passes=3)
        total_evals += ev2
        st1, mem1, met1 = gpu_relabel_obj(space, cpu, gpu, st1, obj_fn, top_k=128)
        st1, mem1, met1, ev3 = exact_descent_budget(space, cpu, st1, obj_fn, max_l, max_g, max_d, max_rounds=8)
        total_evals += ev3
        if is_budget_ok(mem1, max_l, max_g, max_d) and obj_fn(met1) < best_obj - 1e-10:
            best_st, best_mem, best_met, best_obj = st1, mem1, met1, obj_fn(met1)

    # Optional 100% EXHAUSTIVE 16,464 Row-1 x Row-2 merge topology closure!
    if run_exhaustive_merge:
        mst, mmem, mmet, evm = exhaustive_merge_qaz7_obj(space, cpu, best_st, raw_obj_fn, obj_fn)
        total_evals += evm
        if is_budget_ok(mmem, max_l, max_g, max_d) and obj_fn(mmet) < best_obj - 1e-10:
            best_st, best_mem, best_met, best_obj = mst, mmem, mmet, obj_fn(mmet)
            best_st, best_mem, best_met, ev4 = exact_descent_budget(space, cpu, best_st, obj_fn, max_l, max_g, max_d, max_rounds=10)
            total_evals += ev4
            best_st, best_mem, best_met, ev5 = two_root_exact_budget(space, cpu, best_st, obj_fn, max_l, max_g, max_d, max_passes=3)
            total_evals += ev5
            best_obj = obj_fn(best_met)

    elapsed = time.monotonic() - t0
    print(
        f"  [DONE {track_name:22s}] ({elapsed:5.1f}s, {total_evals:,} evals) "
        f"v52={best_met['cktV52']:.6f} 2x={best_met['doubleScoreV52']:.6f} 3x={best_met['tripleScoreV52']:.6f} "
        f"v51={best_met['cktV51']:.6f} M={best_mem['lower']}/{best_mem['guard']} D={best_mem['D']} "
        f"wy={best_mem['wy']} r={best_mem['rules']} "
        f"lp={best_met['leftPinkyPeak']*100:.2f}% rp={best_met['rightPinkyPeak']*100:.2f}% "
        f"h={best_met['minHome']*100:.2f}% mf={best_met['maxFingerPeak']*100:.2f}% sfb={best_met['charSFB']*100:.2f}%",
        flush=True,
    )
    print(f"    {space.format_layout_summary(best_st)}", flush=True)
    return {
        "id": f"qaz7_s6_{track_name}",
        "track": track_name,
        "family": FAM,
        "state": best_st,
        "memory": best_mem,
        "metrics": best_met,
        "summary": space.format_layout_summary(best_st),
        "elapsedSec": round(elapsed, 2),
        "evals": total_evals,
    }


def make_raw_triple_fn(cpu: FastCpu2126Scorer):
    ref_m = cpu.ref_v52_motor
    ref_c = cpu.ref_v52_cog

    def triple_from_raw(row: np.ndarray) -> float:
        p3 = 0.0
        for i in range(4):
            m = float(row[16 + i])
            cog = float(row[12 + i]) - m
            r3 = (m + 3.0 * cog) / (float(ref_m[i]) + 3.0 * float(ref_c[i]))
            p3 += WEIGHTS[i] * (r3 ** 4)
        return 10.0 * ((p3 / 6.0) ** 0.25)

    return triple_from_raw


def run_phase62(space: Toned2126Space, cpu: FastCpu2126Scorer, gpu: GpuQap2126Relabeler) -> dict:
    t0 = time.monotonic()
    info = load_baseline_and_seeds(space, cpu)
    base = info["baseline_metrics"]
    p61 = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-stage6-phase61.json").read_text(encoding="utf8"))
    gs = p61["gpuSeeds"]
    triple_raw = make_raw_triple_fn(cpu)

    def get_seeds(keys: list[str], extra: list[dict] | None = None) -> list[dict]:
        out = []
        for k in keys:
            for item in gs.get(k, []):
                out.append(item["state"])
        if extra:
            out.extend(extra)
        return out

    # Elite onset pools separated by structural regime!
    onsets_d2 = [item["state"]["firstKeys"] for k in ("1x", "2x3x", "rp_low", "rp_noP", "rp_mid", "ergo") for item in gs.get(k, [])]
    onsets_rp_low = [item["state"]["firstKeys"] for k in ("rp_low", "rp_noP", "ergo") for item in gs.get(k, [])]
    onsets_rp_mid = [item["state"]["firstKeys"] for k in ("rp_mid", "rp_low", "1x") for item in gs.get(k, [])]
    onsets_d1 = [item["state"]["firstKeys"] for k in ("d1", "d1_rp") for item in gs.get(k, [])]
    onsets_d0 = [item["state"]["firstKeys"] for k in ("d0",) for item in gs.get(k, [])]

    lp_b = base["leftPinkyPeak"]
    rp_b = base["rightPinkyPeak"]
    h_b = base["minHome"]
    mf_b = base["maxFingerPeak"]
    sfb_b = base["charSFB"]

    results = {}
    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage6-m16-siblings.json"

    def save_progress():
        payload = {
            "version": "samecol-2126-stage6-m16-siblings-v1",
            "elapsedSec": round(time.monotonic() - t0, 2),
            "baseline": {"metrics": base},
            "siblings": list(results.values()),
        }
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf8")

    # 1. Track A: Pure 1x CKT v5.2 at strict M <= 16/19, D <= 2
    print("\n=== Track A: m16_best_1x (strict M<=16/19, D<=2) ===", flush=True)
    results["m16_best_1x"] = run_batched_sa_track(
        space, cpu, gpu, "m16_best_1x",
        seed_states=get_seeds(["1x", "2x3x"], [info["m16_seed"]]),
        elite_onsets=onsets_d2,
        obj_fn=lambda m: m["cktV52"],
        raw_obj_fn=lambda r: float(r[0]),
        max_l=16, max_g=19, max_d=2,
        n_chains=18, n_steps=280, seed_rng=6101, run_exhaustive_merge=True,
    )
    save_progress()

    # 2. Track B: Pure 2x/3x cognitive-perturbation robustness at strict M <= 16/19, D <= 2
    print("\n=== Track B: m16_best_2x3x (strict M<=16/19, D<=2) ===", flush=True)
    results["m16_best_2x3x"] = run_batched_sa_track(
        space, cpu, gpu, "m16_best_2x3x",
        seed_states=get_seeds(["2x3x", "1x"], [info["m16_seed"], results["m16_best_1x"]["state"]]),
        elite_onsets=onsets_d2,
        obj_fn=lambda m: 0.45 * m["doubleScoreV52"] + 0.55 * m["tripleScoreV52"],
        raw_obj_fn=lambda r: 0.45 * float(r[1]) + 0.55 * triple_raw(r),
        max_l=16, max_g=19, max_d=2,
        n_chains=18, n_steps=280, seed_rng=6202, run_exhaustive_merge=True,
    )
    save_progress()

    # 3. Track C: High-speed with rp <= 5.09% (ch->P / non-P, strictly beats 鹮道 right pinky!)
    print("\n=== Track C: m16_low_rp (strict M<=16/19, rp<=5.09%) ===", flush=True)
    results["m16_low_rp"] = run_batched_sa_track(
        space, cpu, gpu, "m16_low_rp",
        seed_states=get_seeds(["rp_low", "rp_noP", "ergo"], [info["m16_ergo_seed"]]),
        elite_onsets=onsets_rp_low,
        obj_fn=lambda m: m["cktV52"] + 15.0 * max(0.0, m["rightPinkyPeak"] - rp_b),
        raw_obj_fn=lambda r: float(r[0]) + 15.0 * max(0.0, float(r[4]) - rp_b),
        max_l=16, max_g=19, max_d=2,
        n_chains=18, n_steps=260, seed_rng=6303, run_exhaustive_merge=True,
        lock_onset_half=True,
    )
    save_progress()

    # 4. Track D: Balanced right pinky (rp <= 6.50%, zh->P/sh->K sweet spot!)
    print("\n=== Track D: m16_mid_rp (strict M<=16/19, rp<=6.50%) ===", flush=True)
    results["m16_mid_rp"] = run_batched_sa_track(
        space, cpu, gpu, "m16_mid_rp",
        seed_states=get_seeds(["rp_mid", "rp_low"]),
        elite_onsets=onsets_rp_mid,
        obj_fn=lambda m: m["cktV52"] + 15.0 * max(0.0, m["rightPinkyPeak"] - 0.0650),
        raw_obj_fn=lambda r: float(r[0]) + 15.0 * max(0.0, float(r[4]) - 0.0650),
        max_l=16, max_g=19, max_d=2,
        n_chains=16, n_steps=220, seed_rng=6404, run_exhaustive_merge=True,
        lock_onset_half=True,
    )
    save_progress()

    # 5. Track E: Strict ALL-5-ergonomics <= 冰雪鹮道 at strict M <= 16/19!
    print("\n=== Track E: m16_strict_all_ergo (ALL 5 ergo <= 鹮道, M<=16/19) ===", flush=True)
    def strict_ergo_obj(m: dict) -> float:
        return (
            m["cktV52"]
            + 12.0 * max(0.0, m["leftPinkyPeak"] - lp_b)
            + 15.0 * max(0.0, m["rightPinkyPeak"] - rp_b)
            + 12.0 * max(0.0, h_b - m["minHome"])
            + 10.0 * max(0.0, m["maxFingerPeak"] - mf_b)
            + 10.0 * max(0.0, m["charSFB"] - sfb_b)
        )
    def strict_ergo_raw(r: np.ndarray) -> float:
        return (
            float(r[0])
            + 12.0 * max(0.0, float(r[3]) - lp_b)
            + 15.0 * max(0.0, float(r[4]) - rp_b)
            + 12.0 * max(0.0, h_b - float(r[5]))
            + 10.0 * max(0.0, float(r[6]) - mf_b)
            + 10.0 * max(0.0, float(r[8]) - sfb_b)
        )
    results["m16_strict_all_ergo"] = run_batched_sa_track(
        space, cpu, gpu, "m16_strict_all_ergo",
        seed_states=get_seeds(["ergo", "rp_low", "rp_noP"], [info["m16_ergo_seed"], results["m16_low_rp"]["state"]]),
        elite_onsets=onsets_rp_low,
        obj_fn=strict_ergo_obj,
        raw_obj_fn=strict_ergo_raw,
        max_l=16, max_g=19, max_d=2,
        n_chains=20, n_steps=300, seed_rng=6505, run_exhaustive_merge=True,
        lock_onset_half=True,
    )
    save_progress()

    # 6. Track F: Ultra-low SFB & high-home & low-pinky ergonomic brother (still beating 鹮道 v52!)
    print("\n=== Track F: m16_ultra_ergo (low SFB / high home / low pinky, M<=16/19) ===", flush=True)
    def ultra_ergo_obj(m: dict) -> float:
        return (
            m["cktV52"]
            + 1.8 * m["charSFB"]
            + 1.2 * m["leftPinkyPeak"]
            + 1.0 * m["rightPinkyPeak"]
            - 1.2 * m["minHome"]
            + 12.0 * max(0.0, m["rightPinkyPeak"] - rp_b)
            + 10.0 * max(0.0, m["leftPinkyPeak"] - lp_b)
            + 10.0 * max(0.0, m["maxFingerPeak"] - mf_b)
            + 12.0 * max(0.0, m["cktV52"] - 8.635)
        )
    def ultra_ergo_raw(r: np.ndarray) -> float:
        return (
            float(r[0])
            + 1.8 * float(r[8])
            + 1.2 * float(r[3])
            + 1.0 * float(r[4])
            - 1.2 * float(r[5])
            + 12.0 * max(0.0, float(r[4]) - rp_b)
            + 10.0 * max(0.0, float(r[3]) - lp_b)
            + 10.0 * max(0.0, float(r[6]) - mf_b)
            + 12.0 * max(0.0, float(r[0]) - 8.635)
        )
    results["m16_ultra_ergo"] = run_batched_sa_track(
        space, cpu, gpu, "m16_ultra_ergo",
        seed_states=get_seeds(["ergo", "rp_noP", "rp_low"], [info["m16_ergo_seed"], results["m16_strict_all_ergo"]["state"]]),
        elite_onsets=onsets_rp_low,
        obj_fn=ultra_ergo_obj,
        raw_obj_fn=ultra_ergo_raw,
        max_l=16, max_g=19, max_d=2,
        n_chains=16, n_steps=220, seed_rng=6606, run_exhaustive_merge=False,
        lock_onset_half=True,
    )
    save_progress()

    # 7. Track G: D=1, M<=16/18 (STRICTLY lower D=1 AND M_guard=18!)
    print("\n=== Track G: d1_m16_g18 (strict D<=1, M<=16/18!) ===", flush=True)
    d1_seeds = get_seeds(["d1", "d1_rp"])
    if d1_seeds:
        results["d1_m16_g18"] = run_batched_sa_track(
            space, cpu, gpu, "d1_m16_g18",
            seed_states=d1_seeds,
            elite_onsets=onsets_d1,
            obj_fn=lambda m: m["cktV52"],
            raw_obj_fn=lambda r: float(r[0]),
            max_l=16, max_g=18, max_d=1,
            n_chains=16, n_steps=260, seed_rng=6707, run_exhaustive_merge=True,
        )
        save_progress()

    # 8. Track H1: Ultra-low M_lower <= 15 (M<=15/19, D<=2, >=6 single-root groups!)
    print("\n=== Track H1: m15_6single (strict M<=15/19, D<=2, >=6 single-root groups!) ===", flush=True)
    m15_d2_seeds = [item["state"] for item in gs.get("m15", []) if item["memory"]["lower"] <= 15 and item["memory"]["guard"] <= 19]
    if not m15_d2_seeds:
        m15_d2_seeds = [make_rules_template(space, cpu, results["m16_best_1x"]["state"], 4)]
    results["m15_6single"] = run_batched_sa_track(
        space, cpu, gpu, "m15_6single",
        seed_states=m15_d2_seeds,
        elite_onsets=onsets_d2,
        obj_fn=lambda m: m["cktV52"],
        raw_obj_fn=lambda r: float(r[0]),
        max_l=15, max_g=19, max_d=2,
        n_chains=18, n_steps=260, seed_rng=6808, run_exhaustive_merge=True,
    )
    save_progress()

    # 9. Track H2: D=1, M<=15/18 (ultra-low M=15 AND guard=18 AND D=1!)
    print("\n=== Track H2: d1_m15_g18 (strict D<=1, M<=15/18!) ===", flush=True)
    m15_d1_seeds = [
        item["state"] for item in gs.get("m15", [])
        if item["memory"]["lower"] <= 15 and item["memory"]["guard"] <= 18 and item["memory"]["D"] <= 1
    ]
    if not m15_d1_seeds and "d1_m16_g18" in results:
        m15_d1_seeds = [make_rules_template(space, cpu, results["d1_m16_g18"]["state"], 5)]
    if m15_d1_seeds:
        results["d1_m15_g18"] = run_batched_sa_track(
            space, cpu, gpu, "d1_m15_g18",
            seed_states=m15_d1_seeds,
            elite_onsets=onsets_d1,
            obj_fn=lambda m: m["cktV52"],
            raw_obj_fn=lambda r: float(r[0]),
            max_l=15, max_g=18, max_d=1,
            n_chains=14, n_steps=200, seed_rng=6909, run_exhaustive_merge=False,
        )
        save_progress()

    # 10. Track H3: M<=15/19 with rp<=5.09% (ultra-low memory + ultra-low right pinky!)
    print("\n=== Track H3: m15_low_rp (strict M<=15/19, rp<=5.09%!) ===", flush=True)
    m15_rp_seeds = [
        item["state"] for item in gs.get("m15", [])
        if item["memory"]["lower"] <= 15 and item["memory"]["guard"] <= 19 and item["metrics"]["rightPinkyPeak"] <= rp_b + 0.002
    ]
    if not m15_rp_seeds:
        m15_rp_seeds = [make_rules_template(space, cpu, results["m16_low_rp"]["state"], 4)]
    results["m15_low_rp"] = run_batched_sa_track(
        space, cpu, gpu, "m15_low_rp",
        seed_states=m15_rp_seeds,
        elite_onsets=onsets_rp_low,
        obj_fn=lambda m: m["cktV52"] + 15.0 * max(0.0, m["rightPinkyPeak"] - rp_b),
        raw_obj_fn=lambda r: float(r[0]) + 15.0 * max(0.0, float(r[4]) - rp_b),
        max_l=15, max_g=19, max_d=2,
        n_chains=16, n_steps=220, seed_rng=6911, run_exhaustive_merge=True,
        lock_onset_half=True,
    )
    save_progress()

    # 11. Track H4: D=0 (ZERO ordinary initial moves! M<=16/19, D=0)
    print("\n=== Track H4: d0_zero_disp (strict D=0, M<=16/19!) ===", flush=True)
    d0_seeds = [item["state"] for item in gs.get("d0", []) + gs.get("d1w1", []) if item["memory"]["D"] == 0 and item["memory"]["lower"] <= 16 and item["memory"]["guard"] <= 19]
    if d0_seeds:
        results["d0_zero_disp"] = run_batched_sa_track(
            space, cpu, gpu, "d0_zero_disp",
            seed_states=d0_seeds,
            elite_onsets=[s["firstKeys"] for s in d0_seeds] + onsets_d0,
            obj_fn=lambda m: m["cktV52"],
            raw_obj_fn=lambda r: float(r[0]),
            max_l=16, max_g=19, max_d=0,
            n_chains=14, n_steps=200, seed_rng=6910, run_exhaustive_merge=False,
        )
        save_progress()

    print(f"\nPhase 6.2 finished all {len(results)} tracks in {time.monotonic()-t0:.1f}s -> {out_path}", flush=True)
    return results


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=["61", "62", "all"], default="all")
    args = parser.parse_args()

    set_below_normal_priority()
    space = Toned2126Space()
    cpu = FastCpu2126Scorer(n_threads=10)
    gpu = GpuQap2126Relabeler(cpu)

    if args.phase in ("61", "all"):
        run_phase61(space, cpu, gpu)
    if args.phase in ("62", "all"):
        run_phase62(space, cpu, gpu)


if __name__ == "__main__":
    main()
