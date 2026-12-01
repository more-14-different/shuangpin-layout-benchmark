"""Stage 7: Deep Strike on Low-Right-Pinky (rp <= 5.0946%, strictly better than 冰雪鹮道)
Same-Column 21x26 Layouts beating `qaz7_s6_m15_low_rp` (1x=8.6388, 2x=8.2463, 3x=7.9817, rp=3.16%)
and targeting 1x + 2x + 3x + 5x + 6D full victory over production 冰雪鹮道 (8.6409 / 8.2345 / 7.9611 / rp=5.09%).

Covers:
  - Phase 7.1: Broad rp <= 5.0946% onset screen across D=2/wy=0 (r=5 & r=7), split-AEO zero=2 (M<=18/20),
               and D=2/wy=1 (M<=18/20), evaluating 1x AND 2x+3x + RTX 4060 GPU relabeling.
  - Phase 7.2: 7 dedicated strike tracks:
      7A. qaz7_m16_lowrp_1x2x3x    (7 cols, strict M<=16/19, joint 1x+2x+3x, rp<=5.09%)
      7B. qaz7_m18_lowrp_1x        (7 cols, M<=18/21, pure 1x speed, rp<=5.09%)
      7C. qaz7_m18_lowrp_2x3x      (7 cols, M<=18/21, joint 1x+2x+3x full perturbation win, rp<=5.09%)
      7D. qaz7_m18_lowrp_all_ergo  (7 cols, M<=18/21, ALL 5 ergo <= 鹮道 + push 1x/2x < 鹮道!)
      7E. vsplit6_m18_lowrp_all    (6 cols vsplit6, M<=18/21, joint 1x+2x+3x, rp<=5.09%)
      7F. wsz7_m18_lowrp_all       (7 cols wsz7, M<=18/21, joint 1x+2x+3x, rp<=5.09%)
      7G. wsz4_m18_lowrp_all       (4 cols wsz4, M<=18/21, joint 1x+2x+3x + strong ergo, rp<=5.09%)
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
from samecol_2126_stage6_m16_siblings import (
    WEIGHTS,
    enrich_metric,
    eval_one_enriched,
    eval_states_enriched,
    exhaustive_merge_qaz7_obj,
    is_budget_ok,
    is_strict_all_ergo,
    load_baseline_and_seeds,
    make_raw_triple_fn,
)


def make_rules_n(space: Toned2126Space, cpu: FastCpu2126Scorer, st: dict, target_rules: int) -> dict:
    cur = copy.deepcopy(st)
    for _ in range(4):
        p = cur["partition"]
        r = sum(p.count(g) > 1 for g in range(10))
        if r <= target_rules:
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
                    if sum(np_.count(x) > 1 for x in range(10)) < r:
                        cands.append({"firstKeys": list(cur["firstKeys"]), "groupKeys": [list(row) for row in cur["groupKeys"]], "partition": np_})
        if not cands:
            break
        mets = eval_states_enriched(space, cpu, cands)
        bi = min(range(len(mets)), key=lambda i: mets[i]["cktV52"])
        cur = cands[bi]
    return cur


# ---------------------------------------------------------------------------
# Phase 7.1: Comprehensive rp <= 5.0946% Onset Screen (1x AND 2x+3x)
# ---------------------------------------------------------------------------
def run_phase71(space: Toned2126Space, cpu: FastCpu2126Scorer, gpu: GpuQap2126Relabeler) -> dict:
    t0 = time.monotonic()
    info = load_baseline_and_seeds(space, cpu)
    base = info["baseline_metrics"]
    rp_lim = base["rightPinkyPeak"]
    st_r7 = info["best_r7_seed"]
    st_r6 = make_rules_n(space, cpu, st_r7, 6)
    st_r5 = info["m16_seed"]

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

    # 1. Broad D=2, wy=0 onsets specifically targeting rp <= 5.09% (non-P retroflexes + ch->P + s/c/f/q/r/z/b/g/l/n/m->P!)
    seen_r7: set[tuple[str, ...]] = set()
    cands_r7: list[tuple[str, list[str]]] = []

    def add_r7(tag: str, fk: list[str]):
        if len(set(fk)) != 21:
            return
        t = tuple(fk)
        if t not in seen_r7:
            seen_r7.add(t)
            cands_r7.append((tag, fk))

    # 1a. Exhaustive around s->P, l->S, k->C/R/S/P (all partners i2->t2!)
    # Every pair (i1->P, i2->t2) where i1 != p (puts a lower-freq initial onto P, freeing h1 for sh/zh!)
    low_freq_to_p = [space.atom_idx[c] for c in ("s", "c", "f", "q", "r", "k", "x", "z", "m", "n", "l", "b", "g", "t")]
    for i1 in low_freq_to_p:
        h1 = space.home_key[i1]
        for i2 in space.ordinary_indices:
            if i2 == i1 or space.home_key[i2] == "P":
                continue
            h2 = space.home_key[i2]
            for t2 in best_targets(i2, 5, {h1}):
                if overlap[i1, key_to_home["P"]] + overlap[i2, key_to_home[t2]] > 2.6e8:
                    continue
                for perm in itertools.permutations(("V", h1, h2)):
                    fk = list(base_fk)
                    fk[i1] = "P"
                    fk[i2] = t2
                    fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                    ak = "R" if "R" not in (h1, h2) else ("C" if "C" not in (h1, h2) else "F")
                    for ai in aeo:
                        fk[ai] = ak
                    add_r7("D2_toP", fk)

    # 1b. Non-P pairs (neither h1 nor h2 is P, neither t1 nor t2 is P -> ultra-low rp ~ 2.1%!)
    picked_noP = []
    for i in space.ordinary_indices:
        if space.home_key[i] == "P":
            continue
        for tk in best_targets(i, 4, {"P"}):
            picked_noP.append((i, space.home_key[i], tk))
    golden = set("KLHJNMFDSRGC")
    for ia in range(len(picked_noP)):
        i1, h1, t1 = picked_noP[ia]
        for ib in range(ia + 1, len(picked_noP)):
            i2, h2, t2 = picked_noP[ib]
            if i1 == i2 or t1 == h2 or t2 == h1:
                continue
            if h1 not in golden and h2 not in golden:
                continue
            if overlap[i1, key_to_home[t1]] + overlap[i2, key_to_home[t2]] > 2.1e8:
                continue
            for perm in itertools.permutations(("V", h1, h2)):
                fk = list(base_fk)
                fk[i1] = t1
                fk[i2] = t2
                fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                ak = "R" if "R" not in (h1, h2) else ("C" if "C" not in (h1, h2) else "F")
                for ai in aeo:
                    fk[ai] = ak
                add_r7("D2_noP", fk)

    # 1c. ch->P with p->t1 (frees P for low-frequency ch -> rp ~ 3.3%!)
    idx_p = space.atom_idx["p"]
    for t_p in best_targets(idx_p, 8):
        for i2 in space.ordinary_indices:
            if i2 == idx_p or space.home_key[i2] == t_p:
                continue
            h2 = space.home_key[i2]
            for t2 in best_targets(i2, 4, {"P"}):
                for zh_k, sh_k in (("V", h2), (h2, "V")):
                    fk = list(base_fk)
                    fk[idx_p] = t_p
                    fk[i2] = t2
                    fk[idx_zh], fk[idx_ch], fk[idx_sh] = zh_k, "P", sh_k
                    ak = "R" if "R" != h2 else "C"
                    for ai in aeo:
                        fk[ai] = ak
                    add_r7("D2_chP", fk)

    # 2. Rules<=6 onsets: split-AEO (zero=2, M<=18/20) & D=2, wy=1 (zero-W->P / zero-Y->P, M<=18/20)
    seen_r6: set[tuple[str, ...]] = set()
    cands_r6: list[tuple[str, list[str]]] = []

    def add_r6(tag: str, fk: list[str]):
        if len(set(fk)) != 21:
            return
        t = tuple(fk)
        if t not in seen_r6:
            seen_r6.add(t)
            cands_r6.append((tag, fk))

    # 2a. D=2, wy=1 with zero-W->P (frees W for sh/zh, like Huandao!)
    for i1 in [space.atom_idx[c] for c in ("k", "l", "s", "c", "f", "q", "n", "m", "r", "x", "p")]:
        h1 = space.home_key[i1]
        if h1 == "P":
            continue
        for t1 in best_targets(i1, 3, {"W"}):
            for i2 in [space.atom_idx[c] for c in ("k", "l", "s", "c", "f", "q", "n", "m", "p")]:
                if i2 == i1:
                    continue
                h2 = space.home_key[i2]
                if h2 == "P" or t1 == h2:
                    continue
                for t2 in best_targets(i2, 2, {"W", h1}):
                    for perm in itertools.permutations(("V", h1, h2, "W")):
                        fk = list(base_fk)
                        fk[i1] = t1
                        fk[i2] = t2
                        fk[idx_w] = "P"
                        fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm[0], perm[1], perm[2]
                        for ai in aeo:
                            fk[ai] = perm[3]
                        add_r6("D2_wy1_wP", fk)

    # 2b. Split-AEO (zero=2) directly around k->C/R/S, s->P | zh->K, ch->V, sh->S!
    for k_tgt in ("C", "R", "F", "N", "Q"):
        for split_i in aeo:
            for k1 in FIRST_KEYS:
                for k2 in ("R", "C", "F", "N", "Q", "S", "H", "W", "Y", "B", "G", "M", "P"):
                    if k1 == k2:
                        continue
                    fk = list(base_fk)
                    fk[space.atom_idx["k"]] = k_tgt
                    fk[space.atom_idx["s"]] = "P"
                    fk[idx_zh], fk[idx_ch], fk[idx_sh] = "K", "V", "S"
                    for ai in aeo:
                        fk[ai] = k2
                    fk[split_i] = k1
                    add_r6("zero2_k_sP", fk)

    print(f"Phase 7.1 generated {len(cands_r7):,} (r7) + {len(cands_r6):,} (r6) low-rp onsets", flush=True)

    sts_r7 = [{"firstKeys": fk, "groupKeys": st_r7["groupKeys"], "partition": st_r7["partition"]} for _, fk in cands_r7]
    mets_r7 = eval_states_enriched(space, cpu, sts_r7)
    sts_r6 = [{"firstKeys": fk, "groupKeys": st_r6["groupKeys"], "partition": st_r6["partition"]} for _, fk in cands_r6]
    mets_r6 = eval_states_enriched(space, cpu, sts_r6)

    print(f"Phase 7.1 initial screen done in {time.monotonic()-t0:.1f}s!", flush=True)

    def show_top(title: str, cands, sts, mets, key_fn, n: int = 10):
        idxs = [i for i in range(len(cands)) if mets[i]["rightPinkyPeak"] <= rp_lim + 1e-6]
        idxs.sort(key=lambda i: key_fn(mets[i]))
        print(f"  [{title}] (rp<=5.09% matches={len(idxs):,}):", flush=True)
        out = []
        for r, i in enumerate(idxs[:n]):
            m = mets[i]
            print(
                f"    #{r+1:2d} [{cands[i][0]:10s}] v52={m['cktV52']:.6f} 2x={m['doubleScoreV52']:.6f} "
                f"3x={m['tripleScoreV52']:.6f} rp={m['rightPinkyPeak']*100:.2f}% lp={m['leftPinkyPeak']*100:.2f}% "
                f"h={m['minHome']*100:.2f}% mf={m['maxFingerPeak']*100:.2f}% sfb={m['charSFB']*100:.2f}% | "
                f"{space.format_layout_summary(sts[i]).split('|')[0].strip()}",
                flush=True,
            )
            out.append((cands[i][0], sts[i], m))
        return out

    top_r7_1x = show_top("r7 Low-RP Best 1x", cands_r7, sts_r7, mets_r7, lambda m: m["cktV52"])
    top_r7_23 = show_top("r7 Low-RP Best 2x+3x", cands_r7, sts_r7, mets_r7, lambda m: 0.45 * m["doubleScoreV52"] + 0.55 * m["tripleScoreV52"])
    top_r6_1x = show_top("r6 (zero2/wy1) Low-RP Best 1x", cands_r6, sts_r6, mets_r6, lambda m: m["cktV52"])
    top_r6_23 = show_top("r6 (zero2/wy1) Low-RP Best 2x+3x", cands_r6, sts_r6, mets_r6, lambda m: 0.45 * m["doubleScoreV52"] + 0.55 * m["tripleScoreV52"])

    # Sweep all 21 AEO keys on top 12 distinct r7 cores!
    aeo_sts = []
    aeo_tags = []
    seen_c = set()
    for tag, st, _ in (top_r7_1x[:10] + top_r7_23[:10]):
        fk0 = list(st["firstKeys"])
        core = tuple(fk0[i] for i in range(26) if i not in aeo)
        if core in seen_c:
            continue
        seen_c.add(core)
        for k in FIRST_KEYS:
            fk = list(fk0)
            for ai in aeo:
                fk[ai] = k
            aeo_sts.append({"firstKeys": fk, "groupKeys": st_r7["groupKeys"], "partition": st_r7["partition"]})
            aeo_tags.append(tag)
    aeo_mets = eval_states_enriched(space, cpu, aeo_sts)

    # Pick top 8 distinct cores across (r7_1x, r7_23, r6_1x, r6_23) and GPU-relabel on qaz7!
    pool = []
    for st, m, tag in zip(aeo_sts, aeo_mets, aeo_tags):
        if m["rightPinkyPeak"] <= rp_lim + 1e-6:
            pool.append(("r7", tag, st, m))
    for tag, st, m in (top_r6_1x[:6] + top_r6_23[:6]):
        pool.append(("r6", tag, st, m))

    pool_1x = sorted(pool, key=lambda x: x[3]["cktV52"])
    pool_23 = sorted(pool, key=lambda x: 0.45 * x[3]["doubleScoreV52"] + 0.55 * x[3]["tripleScoreV52"])

    gpu_seeds = []
    seen_fk = set()
    print("\nRunning RTX 4060 GPU Exhaustive qaz7 Relabeling on top low-rp seeds...", flush=True)
    for bucket, lst, gpu_obj in (("1x", pool_1x, "cktV52"), ("2x3x", pool_23, "doubleScoreV52")):
        cnt = 0
        for kind, tag, st, m in lst:
            core = tuple(st["firstKeys"][i] for i in range(26) if i not in aeo)
            key = (bucket, kind, core)
            if key in seen_fk:
                continue
            seen_fk.add(key)
            gpu_wait_friendly(80)
            res = solve_samecol_gpu_relabel(space, cpu, gpu, st, "qaz7", top_k=96, objective=gpu_obj)
            best_st, best_m = st, m
            c_list = ([res["best"]] if res.get("best") else []) + list(res.get("topK", []))
            for hit in c_list:
                hm = enrich_metric(copy.deepcopy(hit["metrics"]), cpu)
                if hm["rightPinkyPeak"] <= rp_lim + 1e-6:
                    sc_h = hm["cktV52"] if bucket == "1x" else (0.45 * hm["doubleScoreV52"] + 0.55 * hm["tripleScoreV52"])
                    sc_b = best_m["cktV52"] if bucket == "1x" else (0.45 * best_m["doubleScoreV52"] + 0.55 * best_m["tripleScoreV52"])
                    if sc_h < sc_b:
                        best_st, best_m = hit["state"], hm
            bmem = valid_samecol_canonical(space, best_st, "qaz7")
            gpu_seeds.append({
                "bucket": bucket,
                "kind": kind,
                "tag": tag,
                "state": best_st,
                "memory": bmem,
                "metrics": best_m,
                "summary": space.format_layout_summary(best_st),
            })
            print(
                f"  GPU [{bucket:4s}/{kind}#{cnt+1}] v52={best_m['cktV52']:.6f} 2x={best_m['doubleScoreV52']:.6f} "
                f"3x={best_m['tripleScoreV52']:.6f} M={bmem['lower']}/{bmem['guard']} rp={best_m['rightPinkyPeak']*100:.2f}% "
                f"lp={best_m['leftPinkyPeak']*100:.2f}% h={best_m['minHome']*100:.2f}% mf={best_m['maxFingerPeak']*100:.2f}% | "
                f"{space.format_layout_summary(best_st).split('|')[0].strip()}",
                flush=True,
            )
            cnt += 1
            if cnt >= 6:
                break

    out = {
        "phase": "stage7_phase71",
        "elapsedSec": round(time.monotonic() - t0, 2),
        "baselineMetrics": base,
        "gpuSeeds": gpu_seeds,
    }
    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage7-phase71.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"\nPhase 7.1 saved to {out_path} ({out['elapsedSec']}s)", flush=True)
    return out


# ---------------------------------------------------------------------------
# Phase 7.2: Multi-Family Parameterized SA + GPU Relabel + Exact Descent + 2-Root
# ---------------------------------------------------------------------------
def propose_fam(
    space: Toned2126Space,
    cur: dict,
    family: str,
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
            nxt = mutate_once(space, cand, family, rng, elite_onsets, coarse)
            if nxt is None:
                ok = False
                break
            if lock_onset:
                nxt["firstKeys"] = list(orig_fk)
            cand = nxt
        if not ok:
            continue
        mem = valid_samecol_canonical(space, cand, family)
        if mem["valid"] and mem.get("F", 0) == 0 and mem["D"] <= max_d and mem["lower"] <= lim_l and mem["guard"] <= lim_g:
            return cand, mem
    return None


def exact_descent_fam(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    start_state: dict,
    family: str,
    obj_fn,
    max_l: int,
    max_g: int,
    max_d: int,
    max_rounds: int = 10,
) -> tuple[dict, dict, dict, int]:
    cur = space.reorder_columns_first(start_state, family)
    assert cur is not None
    cur_mem = valid_samecol_canonical(space, cur, family)
    cur_met = eval_one_enriched(space, cpu, cur)
    cur_obj = obj_fn(cur_met)
    total_evals = 1
    k_cols = len(COLUMN_FAMILIES[family])
    rest = list(range(k_cols, 10))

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
            m = valid_samecol_canonical(space, st, family)
            if is_budget_ok(m, max_l, max_g, max_d):
                cands.append((st, m))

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

        for a in range(18):
            for b in range(a + 1, 18):
                if p[a] == p[b]:
                    continue
                np_ = list(p)
                np_[a], np_[b] = np_[b], np_[a]
                try_add({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": np_})

        for a in range(10):
            for b in range(a + 1, 10):
                np_ = [b if g == a else (a if g == b else g) for g in p]
                try_add({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": np_})

        for row in range(3):
            for ia in range(len(rest)):
                ga = rest[ia]
                for ib in range(ia + 1, len(rest)):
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

        # Unified & split AEO neighbors + retroflex swaps + retuning moved ord/wy atoms
        for nk in FIRST_KEYS:
            nfk = list(fk)
            for ai in space.aeo_indices:
                nfk[ai] = nk
            try_add({"firstKeys": nfk, "groupKeys": [list(r) for r in gk], "partition": list(p)})
        for ai in space.aeo_indices:
            for nk in FIRST_KEYS:
                if nk == fk[ai]:
                    continue
                nfk = list(fk)
                nfk[ai] = nk
                try_add({"firstKeys": nfk, "groupKeys": [list(r) for r in gk], "partition": list(p)})
        for ia in range(3):
            a = space.retro_indices[ia]
            for ib in range(ia + 1, 3):
                b = space.retro_indices[ib]
                nfk = list(fk)
                nfk[a], nfk[b] = nfk[b], nfk[a]
                try_add({"firstKeys": nfk, "groupKeys": [list(r) for r in gk], "partition": list(p)})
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


def two_root_exact_fam(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    start_state: dict,
    family: str,
    obj_fn,
    max_l: int,
    max_g: int,
    max_d: int,
    max_passes: int = 3,
) -> tuple[dict, dict, dict, int]:
    cur = space.reorder_columns_first(start_state, family)
    assert cur is not None
    cur_mem = valid_samecol_canonical(space, cur, family)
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

        for a, b, c in itertools.combinations(range(10), 3):
            for mp in ({a: b, b: c, c: a}, {a: c, c: b, b: a}):
                np_ = [mp.get(g, g) for g in p]
                st = {"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": np_}
                sk = space.state_key(st)
                if sk not in seen:
                    seen.add(sk)
                    m = valid_samecol_canonical(space, st, family)
                    if is_budget_ok(m, max_l, max_g, max_d):
                        cands.append((st, m))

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
                            m = valid_samecol_canonical(space, st, family)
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
            cur, cur_mem, cur_met, ev = exact_descent_fam(
                space, cpu, cur, family, obj_fn, max_l, max_g, max_d, max_rounds=6
            )
            total_evals += ev
            cur_obj = obj_fn(cur_met)
        else:
            break

    return cur, cur_mem, cur_met, total_evals


def gpu_relabel_fam(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    gpu: GpuQap2126Relabeler,
    state: dict,
    family: str,
    obj_fn,
    gpu_objective: str = "cktV52",
) -> tuple[dict, dict, dict]:
    gpu_wait_friendly(80)
    cur = space.reorder_columns_first(state, family)
    cur_met = eval_one_enriched(space, cpu, cur)
    cur_mem = valid_samecol_canonical(space, cur, family)
    cur_obj = obj_fn(cur_met)
    max_cc = 2 if len(COLUMN_FAMILIES[family]) == 4 else None
    res = solve_samecol_gpu_relabel(
        space, cpu, gpu, cur, family, top_k=96, objective=gpu_objective, max_col_choices=max_cc
    )
    best_st, best_mem, best_met, best_obj = cur, cur_mem, cur_met, cur_obj
    cand_list = ([res["best"]] if res.get("best") else []) + list(res.get("topK", []))
    for hit in cand_list:
        hm = enrich_metric(copy.deepcopy(hit["metrics"]), cpu)
        ho = obj_fn(hm)
        if ho < best_obj - 1e-10:
            best_st = hit["state"]
            best_mem = valid_samecol_canonical(space, best_st, family)
            best_met = hm
            best_obj = ho
    return best_st, best_mem, best_met


def run_stage7_track(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    gpu: GpuQap2126Relabeler,
    track_name: str,
    family: str,
    seed_states: list[dict],
    elite_onsets: list[list[str]],
    obj_fn,
    raw_obj_fn,
    max_l: int,
    max_g: int,
    max_d: int,
    n_chains: int = 18,
    n_steps: int = 260,
    seed_rng: int = 7101,
    gpu_objective: str = "cktV52",
    run_exhaustive_merge: bool = False,
) -> dict:
    t0 = time.monotonic()
    rng = random.Random(seed_rng)
    chains = []
    for ci in range(n_chains):
        st = space.reorder_columns_first(copy.deepcopy(seed_states[ci % len(seed_states)]), family)
        mem = valid_samecol_canonical(space, st, family)
        assert is_budget_ok(mem, max_l, max_g, max_d), f"{track_name} seed infeasible: {mem}"
        chains.append({"st": st, "mem": mem, "lock_onset": (ci % 2 == 1)})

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
        allow_soft = frac < 0.25
        temp = 0.016 * ((0.00025 / 0.016) ** frac)

        props = []
        prop_idx = []
        for ci, c in enumerate(chains):
            res = propose_fam(
                space, c["st"], family, rng, elite_onsets, coarse, max_l, max_g, max_d,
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
                spen = 0.025 * max(0, pmem["lower"] - max_l) + 0.025 * max(0, pmem["guard"] - max_g)
                cpen = 0.025 * max(0, c["mem"]["lower"] - max_l) + 0.025 * max(0, c["mem"]["guard"] - max_g)
                delta = (obj_fn(pmet) + spen) - (c["obj"] + cpen)
                if delta <= 0.0 or rng.random() < math.exp(-delta / max(temp, 1e-9)):
                    c["st"], c["mem"], c["met"], c["obj"] = pst, pmem, pmet, obj_fn(pmet)
                    if is_budget_ok(pmem, max_l, max_g, max_d) and c["obj"] < best_obj - 1e-10:
                        best_st, best_mem, best_met, best_obj = copy.deepcopy(pst), copy.deepcopy(pmem), copy.deepcopy(pmet), c["obj"]

        if step in (int(n_steps * 0.35), int(n_steps * 0.70)):
            for c in chains:
                if not is_budget_ok(c["mem"], max_l, max_g, max_d):
                    c["st"], c["mem"], c["met"], c["obj"] = copy.deepcopy(best_st), copy.deepcopy(best_mem), copy.deepcopy(best_met), best_obj
            ranked = sorted(range(n_chains), key=lambda i: chains[i]["obj"])
            seen_g = set()
            done_g = 0
            for ci in ranked:
                sk = space.state_key(chains[ci]["st"])
                if sk in seen_g:
                    continue
                seen_g.add(sk)
                gst, gmem, gmet = gpu_relabel_fam(space, cpu, gpu, chains[ci]["st"], family, obj_fn, gpu_objective=gpu_objective)
                if is_budget_ok(gmem, max_l, max_g, max_d) and obj_fn(gmet) < chains[ci]["obj"] - 1e-10:
                    chains[ci]["st"], chains[ci]["mem"], chains[ci]["met"], chains[ci]["obj"] = gst, gmem, gmet, obj_fn(gmet)
                    if chains[ci]["obj"] < best_obj - 1e-10:
                        best_st, best_mem, best_met, best_obj = copy.deepcopy(gst), copy.deepcopy(gmem), copy.deepcopy(gmet), chains[ci]["obj"]
                done_g += 1
                if done_g >= 3:
                    break

    # Polish top 2 distinct chains with Exact 1-step + Exact 2-root + GPU Relabel
    pool = [(best_obj, best_st, best_mem, best_met)]
    seen_p = {space.state_key(best_st)}
    for c in sorted(chains, key=lambda x: x["obj"]):
        if is_budget_ok(c["mem"], max_l, max_g, max_d):
            sk = space.state_key(c["st"])
            if sk not in seen_p:
                seen_p.add(sk)
                pool.append((c["obj"], c["st"], c["mem"], c["met"]))
        if len(pool) >= 2:
            break

    for _, pst, _, _ in pool:
        st1, mem1, met1, ev1 = exact_descent_fam(space, cpu, pst, family, obj_fn, max_l, max_g, max_d, max_rounds=10)
        total_evals += ev1
        st1, mem1, met1, ev2 = two_root_exact_fam(space, cpu, st1, family, obj_fn, max_l, max_g, max_d, max_passes=2)
        total_evals += ev2
        st1, mem1, met1 = gpu_relabel_fam(space, cpu, gpu, st1, family, obj_fn, gpu_objective=gpu_objective)
        st1, mem1, met1, ev3 = exact_descent_fam(space, cpu, st1, family, obj_fn, max_l, max_g, max_d, max_rounds=8)
        total_evals += ev3
        if is_budget_ok(mem1, max_l, max_g, max_d) and obj_fn(met1) < best_obj - 1e-10:
            best_st, best_mem, best_met, best_obj = st1, mem1, met1, obj_fn(met1)

    if run_exhaustive_merge and family == "qaz7" and raw_obj_fn is not None:
        mst, mmem, mmet, evm = exhaustive_merge_qaz7_obj(space, cpu, best_st, raw_obj_fn, obj_fn)
        total_evals += evm
        if is_budget_ok(mmem, max_l, max_g, max_d) and obj_fn(mmet) < best_obj - 1e-10:
            best_st, best_mem, best_met, best_obj = mst, mmem, mmet, obj_fn(mmet)
            best_st, best_mem, best_met, ev4 = exact_descent_fam(space, cpu, best_st, family, obj_fn, max_l, max_g, max_d, max_rounds=10)
            total_evals += ev4
            best_obj = obj_fn(best_met)

    elapsed = time.monotonic() - t0
    print(
        f"  [DONE {track_name:24s}] ({elapsed:5.1f}s, {total_evals:,} evals) "
        f"v52={best_met['cktV52']:.6f} 2x={best_met['doubleScoreV52']:.6f} 3x={best_met['tripleScoreV52']:.6f} "
        f"v51={best_met['cktV51']:.6f} M={best_mem['lower']}/{best_mem['guard']} D={best_mem['D']} "
        f"wy={best_mem['wy']} z={best_mem['zero']} r={best_mem['rules']} "
        f"lp={best_met['leftPinkyPeak']*100:.2f}% rp={best_met['rightPinkyPeak']*100:.2f}% "
        f"h={best_met['minHome']*100:.2f}% mf={best_met['maxFingerPeak']*100:.2f}% sfb={best_met['charSFB']*100:.2f}%",
        flush=True,
    )
    print(f"    {space.format_layout_summary(best_st)}", flush=True)
    return {
        "id": f"s7_{track_name}",
        "track": track_name,
        "family": family,
        "state": best_st,
        "memory": best_mem,
        "metrics": best_met,
        "summary": space.format_layout_summary(best_st),
        "elapsedSec": round(elapsed, 2),
        "evals": total_evals,
    }


def run_phase72(space: Toned2126Space, cpu: FastCpu2126Scorer, gpu: GpuQap2126Relabeler) -> dict:
    t0 = time.monotonic()
    info = load_baseline_and_seeds(space, cpu)
    base = info["baseline_metrics"]
    p71 = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-stage7-phase71.json").read_text(encoding="utf8"))
    main_b = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-finalists-bundle.json").read_text(encoding="utf8"))
    by_main = {c["id"]: c for c in main_b["candidates"]}
    s6_b = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-stage6-m16-bundle.json").read_text(encoding="utf8"))
    by_s6 = {c["id"]: c for c in s6_b["candidates"]}
    triple_raw = make_raw_triple_fn(cpu)

    lp_b = base["leftPinkyPeak"]
    rp_b = base["rightPinkyPeak"]
    h_b = base["minHome"]
    mf_b = base["maxFingerPeak"]
    sfb_b = base["charSFB"]

    # Seed onsets from Phase 7.1 (all verified rp <= 5.09%!)
    p71_states = [item["state"] for item in p71["gpuSeeds"]]
    p71_onsets = [item["state"]["firstKeys"] for item in p71["gpuSeeds"]]
    m16_onsets = [item["state"]["firstKeys"] for item in p71["gpuSeeds"] if item["memory"]["guard"] <= 19]
    if not m16_onsets:
        m16_onsets = [by_s6["qaz7_s6_m15_low_rp"]["state"]["firstKeys"]]

    # Helper to transplant best low-rp onsets onto any family's champion rhyme layout
    def make_fam_seeds(fam_champ_id: str, fam: str, extra_ids: list[str] = ()) -> list[dict]:
        out = []
        base_st = by_main[fam_champ_id]["state"]
        seen_f = set()
        for fk in p71_onsets[:6]:
            t = tuple(fk)
            if t in seen_f:
                continue
            seen_f.add(t)
            st = {"firstKeys": list(fk), "groupKeys": [list(r) for r in base_st["groupKeys"]], "partition": list(base_st["partition"])}
            mem = valid_samecol_canonical(space, st, fam)
            if is_budget_ok(mem, 18, 21, 2):
                out.append(st)
        for eid in extra_ids:
            if eid in by_main:
                out.append(by_main[eid]["state"])
        return out

    # Objectives strictly enforcing rp <= rp_b (5.0946%)!
    def obj_1x(m: dict) -> float:
        return m["cktV52"] + 25.0 * max(0.0, m["rightPinkyPeak"] - rp_b)
    def raw_1x(r: np.ndarray) -> float:
        return float(r[0]) + 25.0 * max(0.0, float(r[4]) - rp_b)

    def obj_123(m: dict) -> float:
        return 0.40 * m["cktV52"] + 0.35 * m["doubleScoreV52"] + 0.25 * m["tripleScoreV52"] + 25.0 * max(0.0, m["rightPinkyPeak"] - rp_b)
    def raw_123(r: np.ndarray) -> float:
        return 0.40 * float(r[0]) + 0.35 * float(r[1]) + 0.25 * triple_raw(r) + 25.0 * max(0.0, float(r[4]) - rp_b)

    def obj_all_ergo_12(m: dict) -> float:
        return (
            0.60 * m["cktV52"] + 0.40 * m["doubleScoreV52"]
            + 20.0 * max(0.0, m["leftPinkyPeak"] - lp_b)
            + 25.0 * max(0.0, m["rightPinkyPeak"] - rp_b)
            + 20.0 * max(0.0, h_b - m["minHome"])
            + 20.0 * max(0.0, m["maxFingerPeak"] - mf_b)
            + 20.0 * max(0.0, m["charSFB"] - sfb_b)
        )
    def raw_all_ergo_12(r: np.ndarray) -> float:
        return (
            0.60 * float(r[0]) + 0.40 * float(r[1])
            + 20.0 * max(0.0, float(r[3]) - lp_b)
            + 25.0 * max(0.0, float(r[4]) - rp_b)
            + 20.0 * max(0.0, h_b - float(r[5]))
            + 20.0 * max(0.0, float(r[6]) - mf_b)
            + 20.0 * max(0.0, float(r[8]) - sfb_b)
        )

    results = {}
    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage7-low-rp.json"

    def save():
        payload = {
            "version": "samecol-2126-stage7-low-rp-v1",
            "elapsedSec": round(time.monotonic() - t0, 2),
            "baseline": {"metrics": base},
            "candidates": list(results.values()),
        }
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf8")

    # 7A: 7-col qaz7, strict M <= 16/19, joint 1x+2x+3x, rp <= 5.09%
    print("\n=== Track 7A: qaz7_m16_lowrp_1x2x3x (7 cols, M<=16/19, rp<=5.09%) ===", flush=True)
    m16_seeds = [
        by_s6["qaz7_s6_m15_low_rp"]["state"],
        by_s6["qaz7_s6_m16_strict_all_ergo"]["state"],
    ]
    for fk in m16_onsets[:4]:
        st = {"firstKeys": list(fk), "groupKeys": [list(r) for r in info["m16_seed"]["groupKeys"]], "partition": list(info["m16_seed"]["partition"])}
        if is_budget_ok(valid_samecol_canonical(space, st, "qaz7"), 16, 19, 2):
            m16_seeds.append(st)
    results["qaz7_m16_lowrp_1x2x3x"] = run_stage7_track(
        space, cpu, gpu, "qaz7_m16_lowrp_1x2x3x", "qaz7",
        seed_states=m16_seeds, elite_onsets=m16_onsets,
        obj_fn=obj_123, raw_obj_fn=raw_123,
        max_l=16, max_g=19, max_d=2,
        n_chains=18, n_steps=260, seed_rng=7101, gpu_objective="doubleScoreV52", run_exhaustive_merge=True,
    )
    save()

    # 7B: 7-col qaz7, M <= 18/21, pure 1x speed, rp <= 5.09%
    print("\n=== Track 7B: qaz7_m18_lowrp_1x (7 cols, M<=18/21, rp<=5.09%) ===", flush=True)
    results["qaz7_m18_lowrp_1x"] = run_stage7_track(
        space, cpu, gpu, "qaz7_m18_lowrp_1x", "qaz7",
        seed_states=p71_states + [results["qaz7_m16_lowrp_1x2x3x"]["state"]],
        elite_onsets=p71_onsets,
        obj_fn=obj_1x, raw_obj_fn=raw_1x,
        max_l=18, max_g=21, max_d=2,
        n_chains=20, n_steps=280, seed_rng=7202, gpu_objective="cktV52", run_exhaustive_merge=True,
    )
    save()

    # 7C: 7-col qaz7, M <= 18/21, joint 1x+2x+3x (aiming 729/729 vs 鹮道!), rp <= 5.09%
    print("\n=== Track 7C: qaz7_m18_lowrp_2x3x (7 cols, M<=18/21, 1x+2x+3x, rp<=5.09%) ===", flush=True)
    results["qaz7_m18_lowrp_2x3x"] = run_stage7_track(
        space, cpu, gpu, "qaz7_m18_lowrp_2x3x", "qaz7",
        seed_states=p71_states + [results["qaz7_m18_lowrp_1x"]["state"], results["qaz7_m16_lowrp_1x2x3x"]["state"]],
        elite_onsets=p71_onsets,
        obj_fn=obj_123, raw_obj_fn=raw_123,
        max_l=18, max_g=21, max_d=2,
        n_chains=20, n_steps=280, seed_rng=7303, gpu_objective="doubleScoreV52", run_exhaustive_merge=True,
    )
    save()

    # 7D: 7-col qaz7, M <= 18/21, ALL 5 ergonomics <= 鹮道 + beating 鹮道 on 1x & 2x!
    print("\n=== Track 7D: qaz7_m18_lowrp_all_ergo (7 cols, M<=18/21, ALL 5 ergo <= 鹮道!) ===", flush=True)
    results["qaz7_m18_lowrp_all_ergo"] = run_stage7_track(
        space, cpu, gpu, "qaz7_m18_lowrp_all_ergo", "qaz7",
        seed_states=[by_s6["qaz7_s6_m16_strict_all_ergo"]["state"], results["qaz7_m18_lowrp_2x3x"]["state"]] + p71_states[:4],
        elite_onsets=p71_onsets,
        obj_fn=obj_all_ergo_12, raw_obj_fn=raw_all_ergo_12,
        max_l=18, max_g=21, max_d=2,
        n_chains=20, n_steps=300, seed_rng=7404, gpu_objective="cktV52", run_exhaustive_merge=True,
    )
    print("  strict_all_ergo satisfied?", is_strict_all_ergo(results["qaz7_m18_lowrp_all_ergo"]["metrics"], base), flush=True)
    save()

    # 7E: 6-col vsplit6, M <= 18/21, joint 1x+2x+3x, rp <= 5.09%
    print("\n=== Track 7E: vsplit6_m18_lowrp_all (6 cols vsplit6, M<=18/21, rp<=5.09%) ===", flush=True)
    results["vsplit6_m18_lowrp_all"] = run_stage7_track(
        space, cpu, gpu, "vsplit6_m18_lowrp_all", "vsplit6",
        seed_states=make_fam_seeds("vsplit6_best_v52", "vsplit6", ["vsplit6_strict_ergo"]),
        elite_onsets=p71_onsets,
        obj_fn=obj_123, raw_obj_fn=None,
        max_l=18, max_g=21, max_d=2,
        n_chains=18, n_steps=260, seed_rng=7505, gpu_objective="doubleScoreV52", run_exhaustive_merge=False,
    )
    save()

    # 7F: 7-col wsz7, M <= 18/21, joint 1x+2x+3x, rp <= 5.09%
    print("\n=== Track 7F: wsz7_m18_lowrp_all (7 cols wsz7, M<=18/21, rp<=5.09%) ===", flush=True)
    results["wsz7_m18_lowrp_all"] = run_stage7_track(
        space, cpu, gpu, "wsz7_m18_lowrp_all", "wsz7",
        seed_states=make_fam_seeds("wsz7_best_v52", "wsz7", ["wsz7_strict_ergo"]),
        elite_onsets=p71_onsets,
        obj_fn=obj_123, raw_obj_fn=None,
        max_l=18, max_g=21, max_d=2,
        n_chains=18, n_steps=260, seed_rng=7606, gpu_objective="doubleScoreV52", run_exhaustive_merge=False,
    )
    save()

    # 7G: 4-col wsz4, M <= 18/21, ALL 5 ergo <= 鹮道 + 1x+2x+3x!
    print("\n=== Track 7G: wsz4_m18_lowrp_all (4 cols wsz4, M<=18/21, ALL 5 ergo + 1x/2x/3x!) ===", flush=True)
    results["wsz4_m18_lowrp_all"] = run_stage7_track(
        space, cpu, gpu, "wsz4_m18_lowrp_all", "wsz4",
        seed_states=make_fam_seeds("wsz4_best_v52", "wsz4", ["wsz4_strict_ergo"]),
        elite_onsets=p71_onsets,
        obj_fn=obj_all_ergo_12, raw_obj_fn=None,
        max_l=18, max_g=21, max_d=2,
        n_chains=18, n_steps=280, seed_rng=7707, gpu_objective="doubleScoreV52", run_exhaustive_merge=False,
    )
    print("  strict_all_ergo satisfied?", is_strict_all_ergo(results["wsz4_m18_lowrp_all"]["metrics"], base), flush=True)
    save()

    print(f"\nPhase 7.2 finished all {len(results)} low-rp tracks in {time.monotonic()-t0:.1f}s -> {out_path}", flush=True)
    return results


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=["71", "72", "all"], default="all")
    args = parser.parse_args()

    set_below_normal_priority()
    space = Toned2126Space()
    cpu = FastCpu2126Scorer(n_threads=10)
    gpu = GpuQap2126Relabeler(cpu)

    if args.phase in ("71", "all"):
        run_phase71(space, cpu, gpu)
    if args.phase in ("72", "all"):
        run_phase72(space, cpu, gpu)


if __name__ == "__main__":
    main()
