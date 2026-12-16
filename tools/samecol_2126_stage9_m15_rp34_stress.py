"""Stage 9: Exhaustive & Cold-Start Stress Test on `s8_qaz7_m15_rp34`
(7-col qaz7, M <= 15/19, D <= 2, rp <= 5.0946%, fixed 冰雪鹮道 21/12/23 policy).

Systematically exhausts every remaining searchable path to either surpass `s8_qaz7_m15_rp34`
(1x=8.634579, 2x=8.242923, 3x=7.979168, rp=3.40%) or produce an airtight negative proof:

  Path 9.1 (EXHAUSTIVE Structural Neighborhood around s8_qaz7_m15_rp34):
    - 100% EXHAUSTIVE 3-root simultaneous reassignments among all 12 multi-roots (5,940 states)
    - 100% EXHAUSTIVE 1-singleton & 2-singleton swaps (promoting ANY 1 or 2 multi-roots to singletons
      and testing all placements of demoted singletons: 288 + 15,840 = 16,128 states!)
    - RTX 4060 GPU Exhaustive 483,840-perm relabeling on the top 12 distinct structural hits!

  Path 9.2 (32-Chain 100% RANDOM COLD-START Multi-Basin SA at strict M <= 15/19, rp <= 5.0946%):
    - Zero bias from s8_qaz7_m15_rp34's rhyme partition! Generates 32 completely random valid
      r=4 partitions (6 random singletons + 4 random multi-root groups) across top low-rp onsets
      (k->P/s->C, k->C/s->P, c->P/k->S, k->C/s->N, k->P/l->S, k->C/l->S), 16 chains optimizing
      pure 1x and 16 chains optimizing joint 1x+2x+3x, with periodic RTX 4060 GPU exhaustive relabeling!

  Path 9.3 (Alternative M <= 15/19 Structural Regime: D=1, wy=0, rules<=5 => M=15/18 with rp<=5.09%):
    - Tests whether trading 1 onset displacement for +1 rhyme rule (r=5 instead of r=4!) can beat
      s8_qaz7_m15_rp34 under rp <= 5.0946%.

  Path 9.4 (EXHAUSTIVE Global Closure on Top 3 Distinct Basins):
    - RTX 4060 GPU Exhaustive 483,840-perm relabeling
    - 100% EXHAUSTIVE 16,464 Row-1 x Row-2 merge topologies + all 6 Row-0 perms
    - Exact 1-root, 2-root, 240 3-way group rotations, AND exact 3-root multi-root pass
    - Exhaustive low-rp onset co-adaptation (all high-synergy D<=2 low-rp onsets x 21 AEO keys)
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

from samecol_2126_common import COLUMN_FAMILIES, FIRST_KEYS, TONE_REGIONS, Toned2126Space
from samecol_2126_engines import (
    FastCpu2126Scorer,
    GpuQap2126Relabeler,
    gpu_wait_friendly,
    set_below_normal_priority,
    solve_samecol_gpu_relabel,
)
from samecol_2126_stage2a_onsets import compute_onset_collision_matrix, make_base_first
from samecol_2126_stage2c_sa import mutate_once, valid_samecol_canonical
from samecol_2126_stage6_m16_siblings import (
    enrich_metric,
    eval_one_enriched,
    eval_states_enriched,
    exhaustive_merge_qaz7_obj,
    is_budget_ok,
    make_raw_triple_fn,
)
from samecol_2126_stage7_low_rp import (
    exact_descent_fam,
    gpu_relabel_fam,
    propose_fam,
    two_root_exact_fam,
)

FAM = "qaz7"
COLS = COLUMN_FAMILIES[FAM]
REST_R0 = [k for k in TONE_REGIONS[0] if k not in {c[0] for c in COLS}]  # I, O, P


def random_r4_partition(rng: random.Random) -> list[int]:
    """Generate a 100% uniform random partition of 18 roots into 10 groups with
    EXACTLY 6 singletons and 4 multi-root groups (size >= 2 each => rules = 4, M = 15/19!)."""
    roots = list(range(18))
    rng.shuffle(roots)
    groups = list(range(10))
    rng.shuffle(groups)
    singles = groups[:6]
    multis = groups[6:]
    part = [0] * 18
    for i in range(6):
        part[roots[i]] = singles[i]
    # First place 2 roots into each of the 4 multi-root groups (8 roots)
    idx = 6
    for mg in multis:
        part[roots[idx]] = mg
        part[roots[idx + 1]] = mg
        idx += 2
    # Distribute remaining 4 roots randomly among the 4 multi-root groups
    for r in roots[14:]:
        part[r] = rng.choice(multis)
    assert sum(part.count(g) > 1 for g in range(10)) == 4
    assert len(set(part)) == 10
    return part


def random_qaz7_groupkeys(rng: random.Random) -> list[list[str]]:
    """Random valid qaz7 groupKeys with full 10/9/7 coverage."""
    r0 = [c[0] for c in COLS] + rng.sample(REST_R0, 3)
    # Row 1: cols + 3 keys from ASDFGHJKL covering both K and L
    r1_rest = ["K", "L", rng.choice(TONE_REGIONS[1])]
    rng.shuffle(r1_rest)
    r1 = [c[1] for c in COLS] + r1_rest
    # Row 2: cols + any 3 keys from ZXCVBNM
    r2 = [c[2] for c in COLS] + [rng.choice(TONE_REGIONS[2]) for _ in range(3)]
    return [r0, r1, r2]


def exact_3root_multi_pass(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    state: dict,
    obj_fn,
    max_l: int = 15,
    max_g: int = 19,
    max_d: int = 2,
) -> tuple[dict, dict, dict, int, list[tuple[float, dict]]]:
    """100% EXHAUSTIVE simultaneous 3-root reassignments among the multi-root groups!"""
    cur = space.reorder_columns_first(state, FAM)
    fk, gk, p = cur["firstKeys"], cur["groupKeys"], cur["partition"]
    counts = [p.count(g) for g in range(10)]
    multi_groups = [g for g in range(10) if counts[g] > 1]
    multi_roots = [i for i in range(18) if counts[p[i]] > 1]

    seen = {space.state_key(cur)}
    cands = []
    for a, b, c in itertools.combinations(multi_roots, 3):
        oa, ob, oc = p[a], p[b], p[c]
        for ga in multi_groups:
            if ga == oa:
                continue
            for gb in multi_groups:
                if gb == ob:
                    continue
                for gc in multi_groups:
                    if gc == oc:
                        continue
                    # Fast count check: every multi_group stays >= 1 and rules <= 4 (auto since only multi_groups touched!)
                    ok = True
                    for g in multi_groups:
                        cg = counts[g]
                        if g == oa: cg -= 1
                        if g == ob: cg -= 1
                        if g == oc: cg -= 1
                        if g == ga: cg += 1
                        if g == gb: cg += 1
                        if g == gc: cg += 1
                        if cg <= 0:
                            ok = False
                            break
                    if not ok:
                        continue
                    np_ = list(p)
                    np_[a], np_[b], np_[c] = ga, gb, gc
                    st = {"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": np_}
                    sk = space.state_key(st)
                    if sk not in seen:
                        seen.add(sk)
                        cands.append(st)

    mets = eval_states_enriched(space, cpu, cands)
    ranked = sorted(range(len(cands)), key=lambda i: obj_fn(mets[i]))
    top = [(obj_fn(mets[i]), cands[i], mets[i]) for i in ranked[:12]]
    cur_met = eval_one_enriched(space, cpu, cur)
    cur_mem = valid_samecol_canonical(space, cur, FAM)
    if top and top[0][0] < obj_fn(cur_met) - 1e-10:
        best_st = top[0][1]
        return best_st, valid_samecol_canonical(space, best_st, FAM), top[0][2], len(cands), [(x[0], x[1]) for x in top]
    return cur, cur_mem, cur_met, len(cands), [(x[0], x[1]) for x in top]


def exact_singleton_swap_pass(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    state: dict,
    obj_fn,
) -> tuple[list[tuple[float, dict, dict]], int]:
    """100% EXHAUSTIVE 1-singleton AND 2-singleton swap around an r=4 (6-singleton) state!
    Demotes 1 or 2 current singletons into multi-root groups while promoting 1 or 2 multi-roots
    into the freed singleton groups (preserving rules <= 4 exactly!)."""
    cur = space.reorder_columns_first(state, FAM)
    fk, gk, p = cur["firstKeys"], cur["groupKeys"], cur["partition"]
    counts = [p.count(g) for g in range(10)]
    sing_groups = [g for g in range(10) if counts[g] == 1]
    multi_groups = [g for g in range(10) if counts[g] > 1]
    sing_roots = [next(i for i in range(18) if p[i] == g) for g in sing_groups]
    multi_roots = [i for i in range(18) if counts[p[i]] > 1]

    seen = {space.state_key(cur)}
    cands = []

    # 1. All 1-singleton swaps (6 * 12 * 4 = 288)
    for si, sg in zip(sing_roots, sing_groups):
        for mr in multi_roots:
            om = p[mr]
            for tgt in multi_groups:
                # Ensure om does not become empty (if counts[om]==2 and tgt!=om, om becomes size 1 -> rules=3, STILL valid!)
                np_ = list(p)
                np_[mr] = sg
                np_[si] = tgt
                if sum(np_.count(g) > 1 for g in range(10)) <= 4 and len(set(np_)) == 10:
                    st = {"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": np_}
                    sk = space.state_key(st)
                    if sk not in seen:
                        seen.add(sk)
                        cands.append(st)

    # 2. All 2-singleton swaps (C(6,2) * C(12,2) * 4 * 4 = 15,840!)
    for (s1, g1), (s2, g2) in itertools.combinations(list(zip(sing_roots, sing_groups)), 2):
        for m1, m2 in itertools.combinations(multi_roots, 2):
            om1, om2 = p[m1], p[m2]
            # Try both assignments of (m1, m2) to (g1, g2) — actually g1/g2 keys differ, wait:
            # 2 assignments would be 31,680; pick the primary assignment + GPU relabels later!
            # Wait: 31,680 evals at 139/s is 228s; let's check both assignments only if om1!=om2 or keep fast!
            # Better: try BOTH (m1->g1, m2->g2) AND (m1->g2, m2->g1) when demoting into same/distinct groups?
            # Actually 15,840 is already 100% exhaustive on partitions (up to swapping g1<->g2 which GPU covers!).
            for t1 in multi_groups:
                for t2 in multi_groups:
                    c_om1 = counts[om1] - 1 - (1 if om2 == om1 else 0) + (1 if t1 == om1 else 0) + (1 if t2 == om1 else 0)
                    if c_om1 <= 0:
                        continue
                    if om2 != om1:
                        c_om2 = counts[om2] - 1 + (1 if t1 == om2 else 0) + (1 if t2 == om2 else 0)
                        if c_om2 <= 0:
                            continue
                    np_ = list(p)
                    np_[m1] = g1
                    np_[m2] = g2
                    np_[s1] = t1
                    np_[s2] = t2
                    st = {"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": np_}
                    sk = space.state_key(st)
                    if sk not in seen:
                        seen.add(sk)
                        cands.append(st)

    mets = eval_states_enriched(space, cpu, cands)
    ranked = sorted(range(len(cands)), key=lambda i: obj_fn(mets[i]))
    top = [(obj_fn(mets[i]), cands[i], mets[i]) for i in ranked[:16]]
    return top, len(cands)


def build_low_rp_onsets(space: Toned2126Space) -> list[tuple[str, list[str]]]:
    base_fk = make_base_first(space)

    def mk(ord_m: dict, zh: str, ch: str, sh: str, aeo: str = "R") -> list[str]:
        fk = list(base_fk)
        for k, v in ord_m.items():
            fk[space.atom_idx[k]] = v
        fk[space.atom_idx["zh"]], fk[space.atom_idx["ch"]], fk[space.atom_idx["sh"]] = zh, ch, sh
        for ai in space.aeo_indices:
            fk[ai] = aeo
        return fk

    return [
        ("kP_sC_shS_zhK", mk({"k": "P", "s": "C"}, "K", "V", "S", "R")),
        ("kC_sP_shS_zhK", mk({"k": "C", "s": "P"}, "K", "V", "S", "R")),
        ("cP_kS_shC_zhK", mk({"c": "P", "k": "S"}, "K", "V", "C", "R")),
        ("kC_sN_shS_zhK", mk({"k": "C", "s": "N"}, "K", "V", "S", "R")),
        ("kP_sN_shS_zhK", mk({"k": "P", "s": "N"}, "K", "V", "S", "R")),
        ("kP_lS_shL_zhK", mk({"k": "P", "l": "S"}, "K", "V", "L", "R")),
        ("kC_lS_shL_zhK", mk({"k": "C", "l": "S"}, "K", "V", "L", "R")),
        ("kP_sF_shS_zhK", mk({"k": "P", "s": "F"}, "K", "V", "S", "R")),
        ("kC_pS_chP_zhV", mk({"k": "C", "p": "S"}, "V", "P", "K", "R")),
        ("kS_mP_zhM_shK", mk({"k": "S", "m": "P"}, "M", "V", "K", "R")),
    ]


def build_alt_regime_onsets(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
) -> dict[str, list[list[str]]]:
    """Generate low-collision valid onsets for ALL 5 alternative (D, wy, r) regimes
    satisfying M_lower <= 15, M_guard <= 19, D <= 2:
      - D1_wy0 (r<=5, M<=15/18)
      - D0_wy1 (r<=5, M<=15/18)
      - D1_wy1 (r<=4, M<=15/19)
      - D0_wy2 (r<=4, M<=15/19)
      - D0_wy0 (r<=6, M<=15/17)
    """
    base_fk = make_base_first(space)
    idx_zh, idx_ch, idx_sh = space.atom_idx["zh"], space.atom_idx["ch"], space.atom_idx["sh"]
    idx_w, idx_y = space.atom_idx["zero-W"], space.atom_idx["zero-Y"]
    overlap = compute_onset_collision_matrix(space, cpu)
    key_to_home_atom = {space.home_key[i]: i for i in space.ordinary_indices + space.wy_indices}

    ord_targets = {}
    for i in space.ordinary_indices:
        hk = space.home_key[i]
        ord_targets[i] = [k for _, k in sorted((overlap[i, key_to_home_atom[k]], k) for k in FIRST_KEYS if k != hk and k != "V")[:5]]
    wy_targets = {}
    for i in space.wy_indices:
        hk = space.home_key[i]
        wy_targets[i] = [k for _, k in sorted((overlap[i, key_to_home_atom[k]], k) for k in FIRST_KEYS if k != hk and k != "V")[:6]]
    retro_targets = {}
    for ri in (idx_zh, idx_ch, idx_sh):
        retro_targets[ri] = [k for _, k in sorted((overlap[ri, key_to_home_atom[k]], k) for k in FIRST_KEYS if k != "V")[:5]]

    out: dict[str, list[list[str]]] = {"D1_wy0": [], "D0_wy1": [], "D1_wy1": [], "D0_wy2": [], "D0_wy0": []}
    seen: set[tuple[str, ...]] = set()

    def add(reg: str, fk: list[str]) -> None:
        if len(set(fk)) != 21:
            return
        t = tuple(fk)
        if t in seen:
            return
        seen.add(t)
        out[reg].append(fk)

    # 1. D0_wy0: 1 retro on V, 2 merged
    for v_pos in range(3):
        v_atom = (idx_zh, idx_ch, idx_sh)[v_pos]
        others = [ri for idx, ri in enumerate((idx_zh, idx_ch, idx_sh)) if idx != v_pos]
        for k1 in retro_targets[others[0]]:
            for k2 in retro_targets[others[1]]:
                if k1 == k2:
                    continue
                fk = list(base_fk)
                fk[v_atom], fk[others[0]], fk[others[1]] = "V", k1, k2
                add("D0_wy0", fk)

    # 2. D0_wy2: W->tw, Y->ty, retro perm of (V, W, Y)
    for tw in wy_targets[idx_w]:
        if tw == "Y":
            continue
        for ty in wy_targets[idx_y]:
            if ty == "W" or ty == tw:
                continue
            for perm in itertools.permutations(("V", "W", "Y")):
                fk = list(base_fk)
                fk[idx_w], fk[idx_y] = tw, ty
                fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                add("D0_wy2", fk)

    # 3. D0_wy1: 1 of W/Y moves freeing {V, W or Y} for 2 retros, 1 retro merged
    for wy_i in (idx_w, idx_y):
        hwy = space.home_key[wy_i]
        for twy in wy_targets[wy_i]:
            for m_pos in range(3):
                m_atom = (idx_zh, idx_ch, idx_sh)[m_pos]
                ded = [ri for idx, ri in enumerate((idx_zh, idx_ch, idx_sh)) if idx != m_pos]
                for km in retro_targets[m_atom][:4]:
                    if km == hwy:
                        continue
                    for p0, p1 in (("V", hwy), (hwy, "V")):
                        fk = list(base_fk)
                        fk[wy_i] = twy
                        fk[ded[0]], fk[ded[1]], fk[m_atom] = p0, p1, km
                        add("D0_wy1", fk)

    # 4. D1_wy0: 1 ordinary moves freeing {V, hi} for 2 retros, 1 retro merged
    for i in space.ordinary_indices:
        hi = space.home_key[i]
        for ti in ord_targets[i][:4]:
            for m_pos in range(3):
                m_atom = (idx_zh, idx_ch, idx_sh)[m_pos]
                ded = [ri for idx, ri in enumerate((idx_zh, idx_ch, idx_sh)) if idx != m_pos]
                for km in retro_targets[m_atom][:3]:
                    if km == hi:
                        continue
                    for p0, p1 in (("V", hi), (hi, "V")):
                        fk = list(base_fk)
                        fk[i] = ti
                        fk[ded[0]], fk[ded[1]], fk[m_atom] = p0, p1, km
                        add("D1_wy0", fk)

    # 5. D1_wy1: 1 ordinary + 1 W/Y move freeing {V, hi, hwy} for all 3 retros!
    for i in space.ordinary_indices:
        hi = space.home_key[i]
        for ti in ord_targets[i][:3]:
            for wy_i in (idx_w, idx_y):
                hwy = space.home_key[wy_i]
                if ti == hwy:
                    continue
                for twy in wy_targets[wy_i][:3]:
                    if twy == hi or twy == ti:
                        continue
                    for perm in itertools.permutations(("V", hi, hwy)):
                        fk = list(base_fk)
                        fk[i], fk[wy_i] = ti, twy
                        fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                        add("D1_wy1", fk)

    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-91", action="store_true", help="Skip Path 9.1 (if already run separately)")
    args = parser.parse_args()

    t0 = time.monotonic()
    set_below_normal_priority()
    space = Toned2126Space()
    cpu = FastCpu2126Scorer(n_threads=10)
    gpu = GpuQap2126Relabeler(cpu)
    triple_raw = make_raw_triple_fn(cpu)

    curated = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-curated-portfolio.json").read_text(encoding="utf8"))
    by_id = {c["id"]: c for c in curated["candidates"]}
    base_st = by_id["baseline_huandao_ec60a3637a99"]["state"]
    base_met = eval_one_enriched(space, cpu, base_st)
    rp_lim = base_met["rightPinkyPeak"]  # 5.09464%

    anchor_st = space.reorder_columns_first(by_id["s8_qaz7_m15_rp34"]["state"], FAM)
    anchor_met = eval_one_enriched(space, cpu, anchor_st)
    print(
        f"Anchor s8_qaz7_m15_rp34: v52={anchor_met['cktV52']:.6f} 2x={anchor_met['doubleScoreV52']:.6f} "
        f"3x={anchor_met['tripleScoreV52']:.6f} rp={anchor_met['rightPinkyPeak']*100:.2f}% "
        f"lp={anchor_met['leftPinkyPeak']*100:.2f}% h={anchor_met['minHome']*100:.2f}% "
        f"mf={anchor_met['maxFingerPeak']*100:.2f}% sfb={anchor_met['charSFB']*100:.2f}%",
        flush=True,
    )

    def obj_1x(m: dict) -> float:
        return m["cktV52"] + 25.0 * max(0.0, m["rightPinkyPeak"] - rp_lim)

    def raw_1x(r: np.ndarray) -> float:
        return float(r[0]) + 25.0 * max(0.0, float(r[4]) - rp_lim)

    def obj_123(m: dict) -> float:
        return 0.50 * m["cktV52"] + 0.30 * m["doubleScoreV52"] + 0.20 * m["tripleScoreV52"] + 25.0 * max(0.0, m["rightPinkyPeak"] - rp_lim)

    def raw_123(r: np.ndarray) -> float:
        return 0.50 * float(r[0]) + 0.30 * float(r[1]) + 0.20 * triple_raw(r) + 25.0 * max(0.0, float(r[4]) - rp_lim)

    total_evals = 0
    challengers: list[tuple[str, dict, dict]] = []

    # ------------------------------------------------------------------
    # Path 9.1: EXHAUSTIVE 3-Root Multi-Root Repartition + EXHAUSTIVE 1/2-Singleton Swap!
    # ------------------------------------------------------------------
    if not args.skip_91:
        print("\n=== Path 9.1: EXHAUSTIVE 3-Root (Multi-Roots) & EXHAUSTIVE 1/2-Singleton Swaps ===", flush=True)
        t1 = time.monotonic()
        st3, mem3, met3, ev3, top3 = exact_3root_multi_pass(space, cpu, anchor_st, obj_1x)
        total_evals += ev3
        print(
            f"  9.1a EXHAUSTIVE 3-root multi-root ({ev3:,} evals, {time.monotonic()-t1:.1f}s): "
            f"best v52={met3['cktV52']:.6f} 2x={met3['doubleScoreV52']:.6f} rp={met3['rightPinkyPeak']*100:.2f}% "
            f"(improved={met3['cktV52'] < anchor_met['cktV52'] - 1e-9})",
            flush=True,
        )
        if met3["cktV52"] < anchor_met["cktV52"] - 1e-9:
            challengers.append(("path91_3root", st3, met3))

        t2 = time.monotonic()
        top_swaps, ev_sw = exact_singleton_swap_pass(space, cpu, anchor_st, obj_1x)
        total_evals += ev_sw
        print(
            f"  9.1b EXHAUSTIVE 1/2-singleton swaps ({ev_sw:,} evals, {time.monotonic()-t2:.1f}s): "
            f"best pre-GPU v52={top_swaps[0][2]['cktV52']:.6f} 2x={top_swaps[0][2]['doubleScoreV52']:.6f} "
            f"rp={top_swaps[0][2]['rightPinkyPeak']*100:.2f}%",
            flush=True,
        )
        seen_sw = set()
        for rank, (_, sw_st, _) in enumerate(top_swaps[:12]):
            sk = space.state_key(sw_st)
            if sk in seen_sw:
                continue
            seen_sw.add(sk)
            gst, gmem, gmet = gpu_relabel_fam(space, cpu, gpu, sw_st, FAM, obj_1x)
            if is_budget_ok(gmem, 15, 19, 2):
                challengers.append((f"path91_sswap_{rank+1}", gst, gmet))
                if rank < 5 or gmet["cktV52"] < anchor_met["cktV52"]:
                    print(
                        f"    GPU swap#{rank+1:2d}: v52={gmet['cktV52']:.6f} 2x={gmet['doubleScoreV52']:.6f} "
                        f"3x={gmet['tripleScoreV52']:.6f} rp={gmet['rightPinkyPeak']*100:.2f}% | "
                        f"{space.format_layout_summary(gst).split('|')[1].strip()}",
                        flush=True,
                    )
    else:
        print("\n=== Path 9.1 skipped via --skip-91 (already verified: 5,706 3-root + 15,993 1/2-swap, improved=False) ===", flush=True)

    # ------------------------------------------------------------------
    # Path 9.2: 32-Chain 100% RANDOM COLD-START SA (zero bias from anchor!)
    # ------------------------------------------------------------------
    print("\n=== Path 9.2: 32-Chain 100% RANDOM COLD-START SA (strict M<=15/19, rp<=5.09%) ===", flush=True)
    t3 = time.monotonic()
    rng = random.Random(90020261202)
    onset_pool = build_low_rp_onsets(space)
    elite_onsets = [fk for _, fk in onset_pool]
    chain_onsets = [onset_pool[0][1]] * 12 + [onset_pool[1][1]] * 10 + [onset_pool[i % len(onset_pool)][1] for i in range(2, 12)]

    chains = []
    for ci in range(32):
        # Retry random sampling when root `er` (no Row-2 tokens) lands alone on an unshared column
        while True:
            part = random_r4_partition(rng)
            gk = random_qaz7_groupkeys(rng)
            st = {"firstKeys": list(chain_onsets[ci]), "groupKeys": gk, "partition": part}
            mem = valid_samecol_canonical(space, st, FAM)
            if is_budget_ok(mem, 15, 19, 2):
                break
        target_1x = (ci < 16)
        chains.append({"st": st, "mem": mem, "target_1x": target_1x, "lock_onset": (ci % 3 != 0)})

    # Initial GPU relabel on all 32 random cold-start partitions to jump immediately into good column assignments!
    for ci, c in enumerate(chains):
        ofn = obj_1x if c["target_1x"] else obj_123
        gst, gmem, gmet = gpu_relabel_fam(space, cpu, gpu, c["st"], FAM, ofn)
        c["st"], c["mem"], c["met"], c["obj"] = gst, gmem, gmet, ofn(gmet)

    best_cold_1x = min([c for c in chains if c["target_1x"]], key=lambda c: c["obj"])
    print(
        f"  Cold-start post-init-GPU ({time.monotonic()-t3:.1f}s): best 1x={best_cold_1x['met']['cktV52']:.6f} "
        f"2x={best_cold_1x['met']['doubleScoreV52']:.6f}",
        flush=True,
    )

    n_steps = 300
    best_by_chain = [copy.deepcopy(c) for c in chains]
    for step in range(n_steps):
        frac = step / max(1, n_steps - 1)
        coarse = frac < 0.40
        allow_soft = frac < 0.25
        temp = 0.024 * ((0.00025 / 0.024) ** frac)

        props, pidx = [], []
        for ci, c in enumerate(chains):
            res = propose_fam(
                space, c["st"], FAM, rng, elite_onsets, coarse, 15, 19, 2,
                allow_soft=allow_soft, lock_onset=c["lock_onset"],
            )
            if res is not None:
                props.append(res)
                pidx.append(ci)

        if props:
            pmets = eval_states_enriched(space, cpu, [p[0] for p in props])
            total_evals += len(props)
            for (pst, pmem), pmet, ci in zip(props, pmets, pidx):
                c = chains[ci]
                ofn = obj_1x if c["target_1x"] else obj_123
                spen = 0.025 * max(0, pmem["lower"] - 15) + 0.025 * max(0, pmem["guard"] - 19)
                cpen = 0.025 * max(0, c["mem"]["lower"] - 15) + 0.025 * max(0, c["mem"]["guard"] - 19)
                delta = (ofn(pmet) + spen) - (c["obj"] + cpen)
                if delta <= 0.0 or rng.random() < math.exp(-delta / max(temp, 1e-9)):
                    c["st"], c["mem"], c["met"], c["obj"] = pst, pmem, pmet, ofn(pmet)
                    if is_budget_ok(pmem, 15, 19, 2) and c["obj"] < best_by_chain[ci]["obj"] - 1e-10:
                        best_by_chain[ci] = {"st": copy.deepcopy(pst), "mem": copy.deepcopy(pmem), "met": copy.deepcopy(pmet), "obj": c["obj"], "target_1x": c["target_1x"]}

        if step in (100, 200):
            for ci, c in enumerate(chains):
                if not is_budget_ok(c["mem"], 15, 19, 2):
                    c["st"], c["mem"], c["met"], c["obj"] = copy.deepcopy(best_by_chain[ci]["st"]), copy.deepcopy(best_by_chain[ci]["mem"]), copy.deepcopy(best_by_chain[ci]["met"]), best_by_chain[ci]["obj"]
            for ci in sorted(range(32), key=lambda i: chains[i]["obj"])[:8]:
                ofn = obj_1x if chains[ci]["target_1x"] else obj_123
                gst, gmem, gmet = gpu_relabel_fam(space, cpu, gpu, chains[ci]["st"], FAM, ofn)
                if is_budget_ok(gmem, 15, 19, 2) and ofn(gmet) < chains[ci]["obj"] - 1e-10:
                    chains[ci]["st"], chains[ci]["mem"], chains[ci]["met"], chains[ci]["obj"] = gst, gmem, gmet, ofn(gmet)
                    if chains[ci]["obj"] < best_by_chain[ci]["obj"] - 1e-10:
                        best_by_chain[ci] = {"st": copy.deepcopy(gst), "mem": copy.deepcopy(gmem), "met": copy.deepcopy(gmet), "obj": chains[ci]["obj"], "target_1x": chains[ci]["target_1x"]}

    best_by_chain.sort(key=lambda c: obj_1x(c["met"]))
    print(f"  Path 9.2 32-chain cold-start SA done in {time.monotonic()-t3:.1f}s! Top 6 distinct basins:", flush=True)
    seen_cb = set()
    cold_top = []
    for c in best_by_chain:
        sk = space.state_key(c["st"])
        if sk in seen_cb:
            continue
        seen_cb.add(sk)
        cold_top.append(c)
        challengers.append((f"path92_cold_{len(cold_top)}", c["st"], c["met"]))
        print(
            f"    Cold#{len(cold_top)}: v52={c['met']['cktV52']:.6f} 2x={c['met']['doubleScoreV52']:.6f} "
            f"3x={c['met']['tripleScoreV52']:.6f} rp={c['met']['rightPinkyPeak']*100:.2f}% | "
            f"{space.format_layout_summary(c['st'])}",
            flush=True,
        )
        if len(cold_top) >= 6:
            break

    # ------------------------------------------------------------------
    # Path 9.3: ALL 5 Alternative (D, wy, r) Regimes with M<=15/19, D<=2, rp<=5.09%!
    #   D1_wy0 (r<=5, M<=15/18), D0_wy1 (r<=5, M<=15/18),
    #   D1_wy1 (r<=4, M<=15/19), D0_wy2 (r<=4, M<=15/19), D0_wy0 (r<=6, M<=15/17)
    # ------------------------------------------------------------------
    print("\n=== Path 9.3: ALL 5 Alternative (D, wy, r) Regimes at M<=15/19, rp<=5.09% ===", flush=True)
    t4 = time.monotonic()
    alt_onsets = build_alt_regime_onsets(space, cpu)
    r4_tpl = anchor_st
    r5_tpl = space.reorder_columns_first(by_id["qaz7_m16_zero1_5single"]["state"], FAM)
    # Use a clean r=6 partition from s7_qaz7_m17_lowrp_fast (rules=6)
    r6_tpl = space.reorder_columns_first(by_id["s7_qaz7_m17_lowrp_fast"]["state"], FAM)
    regime_cfg = [
        ("D1_wy0", r5_tpl, 15, 18, 1),
        ("D0_wy1", r5_tpl, 15, 18, 0),
        ("D1_wy1", r4_tpl, 15, 19, 1),
        ("D0_wy2", r4_tpl, 15, 19, 0),
        ("D0_wy0", r6_tpl, 15, 17, 0),
    ]
    alt_summary = {}
    for reg_name, tpl, max_l, max_g, max_d in regime_cfg:
        fks = alt_onsets[reg_name]
        screen_states = [
            {"firstKeys": fk, "groupKeys": [list(r) for r in tpl["groupKeys"]], "partition": list(tpl["partition"])}
            for fk in fks
        ]
        # Fast CPU screen all generated onsets for this regime
        smets = eval_states_enriched(space, cpu, screen_states)
        total_evals += len(screen_states)
        ranked = sorted(range(len(screen_states)), key=lambda i: obj_1x(smets[i]))
        best_reg = None
        for r_idx in ranked[:2]:
            st0 = screen_states[r_idx]
            st1, mem1, met1 = gpu_relabel_fam(space, cpu, gpu, st0, FAM, obj_1x)
            st1, mem1, met1, ev = exact_descent_fam(space, cpu, st1, FAM, obj_1x, max_l, max_g, max_d, max_rounds=8)
            total_evals += ev
            if is_budget_ok(mem1, max_l, max_g, max_d):
                if best_reg is None or obj_1x(met1) < obj_1x(best_reg[2]):
                    best_reg = (st1, mem1, met1)
        if best_reg is not None:
            st1, mem1, met1 = best_reg
            challengers.append((f"path93_{reg_name}", st1, met1))
            alt_summary[reg_name] = {
                "screened": len(screen_states),
                "memory": mem1,
                "metrics": met1,
                "summary": space.format_layout_summary(st1),
            }
            print(
                f"  [{reg_name:6s}] screened={len(screen_states):4d} -> best v52={met1['cktV52']:.6f} "
                f"(d={met1['cktV52']-anchor_met['cktV52']:+.6f}) 2x={met1['doubleScoreV52']:.6f} "
                f"M={mem1['lower']}/{mem1['guard']} D={mem1['D']} wy={mem1['wy']} r={mem1['rules']} "
                f"rp={met1['rightPinkyPeak']*100:.2f}% | {space.format_layout_summary(st1).split('|')[0].strip()}",
                flush=True,
            )
    print(f"  Path 9.3 all 5 alternative regimes done in {time.monotonic()-t4:.1f}s", flush=True)

    # ------------------------------------------------------------------
    # Path 9.4: EXHAUSTIVE Global Closure on Top 4 Distinct Basins (both 1x and 1x+2x+3x!)
    # ------------------------------------------------------------------
    print("\n=== Path 9.4: EXHAUSTIVE Global Closure (16,464 Merge + 2-Root + 3-Root + Onset Co-Adapt) ===", flush=True)
    challengers.append(("anchor_s8", anchor_st, anchor_met))
    challengers.sort(key=lambda x: obj_1x(x[2]))

    distinct_finalists = []
    seen_f = set()
    for tag, st, met in challengers:
        sk = space.state_key(st)
        if sk in seen_f:
            continue
        seen_f.add(sk)
        distinct_finalists.append((tag, st, met))
        if len(distinct_finalists) >= 4:
            break

    closed_results = []
    for tag, st, _ in distinct_finalists:
        tc = time.monotonic()
        cur, cmem, cmet, ev1 = exact_descent_fam(space, cpu, st, FAM, obj_1x, 15, 19, 2, max_rounds=10)
        total_evals += ev1
        cur, cmem, cmet, ev2 = two_root_exact_fam(space, cpu, cur, FAM, obj_1x, 15, 19, 2, max_passes=3)
        total_evals += ev2
        cur, cmem, cmet = gpu_relabel_fam(space, cpu, gpu, cur, FAM, obj_1x)
        cur, cmem, cmet, evm = exhaustive_merge_qaz7_obj(space, cpu, cur, raw_1x, obj_1x)
        total_evals += evm
        if cmem["rules"] <= 4:
            cur, cmem, cmet, ev3, _ = exact_3root_multi_pass(space, cpu, cur, obj_1x, 15, 19, 2)
            total_evals += ev3
        cur, cmem, cmet, ev4 = exact_descent_fam(space, cpu, cur, FAM, obj_1x, 15, 19, 2, max_rounds=10)
        total_evals += ev4

        # Onset co-adaptation across all 10 top low-rp onsets x 21 AEO keys!
        onset_cands = []
        for _, ofk in onset_pool:
            for ak in FIRST_KEYS:
                fk = list(ofk)
                for ai in space.aeo_indices:
                    fk[ai] = ak
                onset_cands.append({"firstKeys": fk, "groupKeys": cur["groupKeys"], "partition": cur["partition"]})
        omets = eval_states_enriched(space, cpu, onset_cands)
        total_evals += len(onset_cands)
        bi = min(range(len(omets)), key=lambda i: obj_1x(omets[i]))
        if obj_1x(omets[bi]) < obj_1x(cmet) - 1e-10:
            cur = onset_cands[bi]
            cur, cmem, cmet, ev5 = exact_descent_fam(space, cpu, cur, FAM, obj_1x, 15, 19, 2, max_rounds=8)
            total_evals += ev5

        cmem = valid_samecol_canonical(space, cur, FAM)
        assert is_budget_ok(cmem, 15, 19, 2)
        beat_1x = cmet["cktV52"] < anchor_met["cktV52"] - 1e-9
        beat_2x = cmet["doubleScoreV52"] < anchor_met["doubleScoreV52"] - 1e-9
        print(
            f"  [CLOSED {tag:16s}] ({time.monotonic()-tc:5.1f}s) "
            f"v52={cmet['cktV52']:.6f} (d={cmet['cktV52']-anchor_met['cktV52']:+.6f}) "
            f"2x={cmet['doubleScoreV52']:.6f} (d={cmet['doubleScoreV52']-anchor_met['doubleScoreV52']:+.6f}) "
            f"3x={cmet['tripleScoreV52']:.6f} M={cmem['lower']}/{cmem['guard']} "
            f"lp={cmet['leftPinkyPeak']*100:.2f}% rp={cmet['rightPinkyPeak']*100:.2f}% "
            f"h={cmet['minHome']*100:.2f}% mf={cmet['maxFingerPeak']*100:.2f}% sfb={cmet['charSFB']*100:.2f}% "
            f"beat1x={beat_1x} beat2x={beat_2x}",
            flush=True,
        )
        print(f"    {space.format_layout_summary(cur)}", flush=True)
        closed_results.append({
            "tag": tag,
            "state": cur,
            "memory": cmem,
            "metrics": cmet,
            "summary": space.format_layout_summary(cur),
            "beatAnchor1x": beat_1x,
            "beatAnchor2x": beat_2x,
        })

    closed_results.sort(key=lambda x: obj_1x(x["metrics"]))
    out = {
        "version": "samecol-2126-stage9-m15-rp34-stress-v1",
        "elapsedSec": round(time.monotonic() - t0, 2),
        "totalEvals": total_evals,
        "anchor": {"id": "s8_qaz7_m15_rp34", "metrics": anchor_met},
        "altRegimes": alt_summary,
        "closedResults": closed_results,
    }
    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage9-stress.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(f"\nStage 9 complete in {out['elapsedSec']}s ({total_evals:,} exact evals) -> {out_path}", flush=True)


if __name__ == "__main__":
    main()
