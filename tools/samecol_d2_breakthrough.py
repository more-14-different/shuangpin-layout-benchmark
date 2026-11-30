"""Stage 3 Breakthrough Sprint: Deep STRICT D<=2, M<=21/24 optimization from wsz4 9.135435
and cross-pollination into wsx4, center4, and 5-column vsplit5.

Combines:
  - Exhaustive simultaneous 2-root moves (all valid (a->ga, b->gb) pairs)
  - Exhaustive 2-step cross-region non-col key & root-key coupled polish
  - Targeted right-hand-home (non-pinky) D<=2 onset sweep around k->C, p->S | zh->K, sh->P, ch->E
  - 12-round Deep Iterated Local Search (ILS) + Exact D<=2 Descent + RTX 3070 GPU QAP relabeling
  - Dedicated ergonomic-strict (lp<=9.03%, rp<=5.33%, mf<=27.83%, sfb<=5.78%) breakout
"""
from __future__ import annotations

import copy
import itertools
import json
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
    format_layout_table,
    load_7e_baseline,
)
from samecol_gpu_relabel import (
    FastCpuV52Scorer,
    GpuQapRelabeler,
    gpu_wait_friendly,
    set_below_normal_priority,
    solve_state_gpu_then_exact,
)
from samecol_stage2_anneal import mutate_once, reorder_columns_first, valid_samecol_state
from samecol_d2_search import exact_descent_d2, is_admissible_d2, is_ergo_strict
from samecol_d2_exhaustive_onsets import two_step_rhyme_polish


def two_root_exact_pass(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start_state: dict,
    family: str,
    limits: dict,
    ergo_weight: float = 0.0,
) -> tuple[dict, dict, dict, int]:
    """Exhaustively test ALL valid simultaneous two-root reassignments (a->ga, b->gb)
    at M<=21, guard<=24, D<=2, wy=0, using shared_first_keys=True (~180 eval/s)."""
    cur = copy.deepcopy(start_state)
    cur_mem = space.memory(cur)
    cur_met = cpu.eval_states(space, [cur], shared_first_keys=False)[0]
    total_evals = 1

    def obj(met: dict) -> float:
        if ergo_weight <= 0.0:
            return met["cktV52"]
        pen = 0.0
        if met["pinky"] > limits["pinky"]:
            pen += 4.0 * (met["pinky"] - limits["pinky"])
        if met["rightPinky"] > limits["rightPinky"]:
            pen += 4.0 * (met["rightPinky"] - limits["rightPinky"])
        if met["maxFinger"] > limits["maxFinger"]:
            pen += 2.0 * (met["maxFinger"] - limits["maxFinger"])
        if met["sameFingerOther"] > limits["sameFingerOther"]:
            pen += 3.0 * (met["sameFingerOther"] - limits["sameFingerOther"])
        return met["cktV52"] + ergo_weight * pen

    cur_obj = obj(cur_met)
    for _pass in range(3):
        p = cur["partition"]
        g_count = len(cur["groupKeys"][0])
        seen = {space.state_key(cur)}
        cands = []
        for a, b in itertools.combinations(range(18), 2):
            oa, ob = p[a], p[b]
            for ga in range(g_count):
                if ga == oa:
                    continue
                for gb in range(g_count):
                    if gb == ob:
                        continue
                    # Quick pre-check before deepcopy: non-empty groups and rules <= 5 for G=10
                    st_p = list(p)
                    st_p[a] = ga
                    st_p[b] = gb
                    if len(set(st_p)) != g_count:
                        continue
                    rules = sum(st_p.count(g) > 1 for g in range(g_count))
                    if g_count == 10 and rules > 5:
                        continue
                    st = {
                        "firstKeys": list(cur["firstKeys"]),
                        "groupKeys": [list(r) for r in cur["groupKeys"]],
                        "partition": st_p,
                    }
                    m = valid_samecol_state(space, st, family)
                    if not is_admissible_d2(m, allow_wy=False):
                        continue
                    k = space.state_key(st)
                    if k not in seen:
                        seen.add(k)
                        cands.append((st, m))

        if not cands:
            break
        best_o = cur_obj
        best_hit = None
        for start in range(0, len(cands), 2048):
            chunk = cands[start : start + 2048]
            mets = cpu.eval_states(space, [c[0] for c in chunk], shared_first_keys=True)
            total_evals += len(chunk)
            bi = min(range(len(mets)), key=lambda i: obj(mets[i]))
            if obj(mets[bi]) < best_o - 1e-9:
                best_o = obj(mets[bi])
                best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
        if best_hit is not None:
            cur, cur_mem, cur_met = best_hit
            cur_obj = best_o
            cur, cur_mem, cur_met, n_ev = exact_descent_d2(
                space, gpu, cpu, cur, family, limits, allow_wy=False, ergo_weight=ergo_weight, max_rounds=6, include_retro_pairs=True
            )
            total_evals += n_ev
            cur_obj = obj(cur_met)
        else:
            break

    return cur, cur_mem, cur_met, total_evals


def low_pinky_onset_variants(space: Toned2121Space, template: dict) -> list[tuple[str, dict]]:
    """Build targeted low-pinky D<=2 onset variants placing zh/sh on right-hand home/mid keys
    (K, L, H, J, N, M) instead of pinky P/Q."""
    base_fk = list(space.baseline_first)
    # (label, ord_moves, zh, ch, sh, aeo)
    specs = [
        ("kC_pS_KPE", [("k", "C"), ("p", "S")], "K", "E", "P", "R"),
        ("kC_pS_KNE", [("k", "C"), ("p", "S")], "K", "E", "N", "R"),
        ("kC_lS_KLE", [("k", "C"), ("l", "S")], "K", "E", "L", "R"),
        ("kC_hS_KHE", [("k", "C"), ("h", "S")], "K", "E", "H", "R"),
        ("kC_jS_KJE", [("k", "C"), ("j", "S")], "K", "E", "J", "R"),
        ("kC_mS_KME", [("k", "C"), ("m", "S")], "K", "E", "M", "R"),
        ("kC_nS_KNE", [("k", "C"), ("n", "S")], "K", "E", "N", "R"),
        ("kP_sC_KSE", [("k", "P"), ("s", "C")], "K", "S", "E", "R"),
        ("kP_sC_ESK", [("k", "P"), ("s", "C")], "E", "S", "K", "R"),
        ("kP_sC_SKE", [("k", "P"), ("s", "C")], "S", "K", "E", "R"),
        ("lP_pS_LKE", [("l", "P"), ("p", "S")], "L", "K", "E", "N"),
        ("lP_sC_LSE", [("l", "P"), ("s", "C")], "L", "S", "E", "R"),
        ("kC_sX_KSE", [("k", "C"), ("s", "X")], "K", "S", "E", "R"),
        ("kF_sC_KSE", [("k", "F"), ("s", "C")], "K", "S", "E", "R"),
        ("kR_sC_KSE", [("k", "R"), ("s", "C")], "K", "S", "E", "N"),
        ("kC_pF_KSE", [("k", "C"), ("p", "F")], "K", "S", "E", "R"),
        ("kX_pS_KPE", [("k", "X"), ("p", "S")], "K", "E", "P", "R"),
        ("kC_pR_KPE", [("k", "C"), ("p", "R")], "K", "E", "P", "N"),
        ("kB_pS_KPE", [("k", "B"), ("p", "S")], "K", "E", "P", "R"),
        ("kC_pB_KPE", [("k", "C"), ("p", "B")], "K", "E", "P", "R"),
    ]
    out = []
    for lbl, moves, zhk, chk, shk, aeo in specs:
        st = copy.deepcopy(template)
        fk = list(base_fk)
        for nm, k_ch in moves:
            fk[space.atom_idx[nm]] = k_ch
        fk[space.atom_idx["zh"]] = zhk
        fk[space.atom_idx["ch"]] = chk
        fk[space.atom_idx["sh"]] = shk
        for n in ("A", "E", "O"):
            fk[space.atom_idx["zero-" + n]] = aeo
        st["firstKeys"] = fk
        out.append((lbl, st))
    return out


def run_breakthrough():
    set_below_normal_priority()
    space = Toned2121Space()
    ev = ExactV52Evaluator()
    gpu = GpuQapRelabeler(ev)
    cpu = FastCpuV52Scorer(ev, max_threads=6)
    rng = random.Random(202611329)

    try:
        base_state = load_7e_baseline()
        base_m = ev.evaluate(space, base_state)
        limits = {k: base_m[k] for k in ("pinky", "rightPinky", "maxFinger", "sameFingerOther")}
        print(
            f"=== Stage 3 Breakthrough Sprint (STRICT D<=2, M<=21/24, wy=0) ===\n"
            f"Target 冰雪莲道 7e650f7a4c: cktV52={base_m['cktV52']:.6f}, dbl={base_m['doubledV52']:.6f}, "
            f"lp={limits['pinky']*100:.2f}%, rp={limits['rightPinky']*100:.2f}%, "
            f"mf={limits['maxFinger']*100:.2f}%, sfb={limits['sameFingerOther']*100:.2f}%, homeS2={base_m['homeS2']*100:.2f}%",
            flush=True,
        )

        prev = json.loads(
            (ROOT / "research/notes/2026-11-30-samecol-2121-d2-exhaustive-finalists.json").read_text(encoding="utf8")
        )
        wsz_9135 = prev["families"]["wsz4"]["pure"]["state"]
        wsx_9165 = prev["families"]["wsx4"]["pure"]["state"]
        ctr_9173 = prev["families"]["center4"]["pure"]["state"]
        vs5_9176 = prev["families"]["vsplit5"]["pure"]["state"]

        t0 = time.perf_counter()
        total_evals = 0
        final_by_fam = {}

        # Run wsz4 FIRST (starting from 9.135435!), then transplant wsz4's final champion into wsx4, center4, vsplit5!
        global_best_states = [("prev_wsz4", wsz_9135), ("prev_wsx4", wsx_9165), ("prev_center4", ctr_9173), ("prev_vsplit5", vs5_9176)]

        for fam in ("wsz4", "wsx4", "center4", "vsplit5"):
            print(f"\n================ BREAKTHROUGH [{fam}] {COLUMN_FAMILIES[fam]} ================", flush=True)
            gpu_wait_friendly()

            champions = {
                "pure_d2_wy0": None,
                "bestDbl_d2_wy0": None,
                "ergoStrict_d2_wy0": None,
                "pinkyStrict_d2_wy0": None,
            }

            def rec(st, mem, met, tag):
                if not is_admissible_d2(mem, allow_wy=False):
                    return
                ent = {"key": space.state_key(st), "tag": tag, "mem": mem, "metrics": met, "state": copy.deepcopy(st)}
                if champions["pure_d2_wy0"] is None or met["cktV52"] < champions["pure_d2_wy0"]["metrics"]["cktV52"]:
                    champions["pure_d2_wy0"] = ent
                if champions["bestDbl_d2_wy0"] is None or met["doubledV52"] < champions["bestDbl_d2_wy0"]["metrics"]["doubledV52"]:
                    champions["bestDbl_d2_wy0"] = ent
                if met["pinky"] <= limits["pinky"] + 1e-12 and met["rightPinky"] <= limits["rightPinky"] + 1e-12:
                    if champions["pinkyStrict_d2_wy0"] is None or met["cktV52"] < champions["pinkyStrict_d2_wy0"]["metrics"]["cktV52"]:
                        champions["pinkyStrict_d2_wy0"] = ent
                if is_ergo_strict(met, limits):
                    if champions["ergoStrict_d2_wy0"] is None or met["cktV52"] < champions["ergoStrict_d2_wy0"]["metrics"]["cktV52"]:
                        champions["ergoStrict_d2_wy0"] = ent

            # 1. Cross-pollinate all global best states into `fam` via GPU QAP!
            starts = []
            seen_s = set()
            for tag, st in global_best_states:
                res = solve_state_gpu_then_exact(gpu, cpu, space, st, (fam,), limits, topk_ckt=160, topk_strict=64)
                for slot in ("bestCkt", "bestStrictCkt"):
                    hit = res[fam].get(slot)
                    if hit is None:
                        continue
                    reord = reorder_columns_first(hit["state"], fam)
                    if reord is None:
                        continue
                    mm = valid_samecol_state(space, reord, fam)
                    if is_admissible_d2(mm, allow_wy=False):
                        rec(reord, mm, hit["metrics"], f"xp:{tag}:{slot}")
                        k = space.state_key(reord)
                        if k not in seen_s:
                            seen_s.add(k)
                            starts.append((hit["metrics"]["cktV52"], f"{tag}:{slot}", reord))
            starts.sort(key=lambda x: x[0])
            print(f"  Cross-pollinated start [{fam}]: best={starts[0][0]:.6f} ({starts[0][1]})", flush=True)

            # 2. Polish top 2 starting states with 1-step + 2-step + EXACT TWO-ROOT moves!
            for si, (_cv, lb, st) in enumerate(starts[:2]):
                p_st, p_mem, p_met, n1 = exact_descent_d2(
                    space, gpu, cpu, st, fam, limits, allow_wy=False, ergo_weight=0.0, max_rounds=10, include_retro_pairs=True
                )
                total_evals += n1
                rec(p_st, p_mem, p_met, f"init_desc_{si}")
                p_st, p_mem, p_met, n2 = two_step_rhyme_polish(space, gpu, cpu, p_st, fam, limits, ergo_weight=0.0)
                total_evals += n2
                rec(p_st, p_mem, p_met, f"init_2step_{si}")
                p_st, p_mem, p_met, n3 = two_root_exact_pass(space, gpu, cpu, p_st, fam, limits, ergo_weight=0.0)
                total_evals += n3
                rec(p_st, p_mem, p_met, f"init_2root_{si}")
                print(
                    f"  [init+2root #{si}] ckt={p_met['cktV52']:.6f} ({p_met['cktV52']-base_m['cktV52']:+.6f}) "
                    f"dbl={p_met['doubledV52']:.6f} M={p_mem['m']}/{p_mem['guard']} D={p_mem['d']} "
                    f"lp={p_met['pinky']*100:.2f}% rp={p_met['rightPinky']*100:.2f}% mf={p_met['maxFinger']*100:.2f}% "
                    f"sfb={p_met['sameFingerOther']*100:.2f}%",
                    flush=True,
                )

            # 3. Deep ILS: 12 kicks on wsz4/wsx4, 6 kicks on center4/vsplit5!
            n_kicks = 12 if fam in ("wsz4", "wsx4") else 6
            for k_i in range(n_kicks):
                src = champions["pure_d2_wy0"]["state"]
                cand = copy.deepcopy(src)
                for _ in range(150):
                    tmp = copy.deepcopy(src)
                    n_m = rng.randint(2, 4)
                    for _s in range(n_m):
                        tmp = mutate_once(space, tmp, fam, rng, allow_g_change=False, phase="coarse")
                    mm = valid_samecol_state(space, tmp, fam)
                    if is_admissible_d2(mm, allow_wy=False) and tmp != src:
                        cand = tmp
                        break
                p_st, p_mem, p_met, n1 = exact_descent_d2(
                    space, gpu, cpu, cand, fam, limits, allow_wy=False, ergo_weight=0.0, max_rounds=8, include_retro_pairs=False
                )
                total_evals += n1
                prev_best = champions["pure_d2_wy0"]["metrics"]["cktV52"]
                rec(p_st, p_mem, p_met, f"ils_{k_i}")
                if p_met["cktV52"] < prev_best + 0.008:
                    p_st, p_mem, p_met, n2 = two_step_rhyme_polish(space, gpu, cpu, p_st, fam, limits, ergo_weight=0.0)
                    total_evals += n2
                    rec(p_st, p_mem, p_met, f"ils2s_{k_i}")
                if p_met["cktV52"] < prev_best - 1e-9:
                    p_st, p_mem, p_met, n3 = two_root_exact_pass(space, gpu, cpu, p_st, fam, limits, ergo_weight=0.0)
                    total_evals += n3
                    rec(p_st, p_mem, p_met, f"ils2r_{k_i}")
                    print(
                        f"  [ILS BREAKTHROUGH #{k_i:02d}] ckt={p_met['cktV52']:.6f} ({p_met['cktV52']-base_m['cktV52']:+.6f}) "
                        f"dbl={p_met['doubledV52']:.6f} lp={p_met['pinky']*100:.2f}% rp={p_met['rightPinky']*100:.2f}% "
                        f"mf={p_met['maxFinger']*100:.2f}% sfb={p_met['sameFingerOther']*100:.2f}%",
                        flush=True,
                    )
                    (ROOT / f"research/.cache/samecol-2121/breakthrough-{fam}-live.json").write_text(
                        json.dumps({"fam": fam, "kick": k_i, "champions": champions}, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf8",
                    )

            # Final exhaustive 2-root + 2-step + paired-retroflex pass on pure champion!
            p_st, p_mem, p_met, n_f = two_root_exact_pass(
                space, gpu, cpu, champions["pure_d2_wy0"]["state"], fam, limits, ergo_weight=0.0
            )
            total_evals += n_f
            rec(p_st, p_mem, p_met, "final_2root")
            p_st, p_mem, p_met, n_f2 = two_step_rhyme_polish(
                space, gpu, cpu, champions["pure_d2_wy0"]["state"], fam, limits, ergo_weight=0.0
            )
            total_evals += n_f2
            rec(p_st, p_mem, p_met, "final_2step")

            # Feed this family's pure champion into global_best_states for subsequent families!
            global_best_states.insert(0, (f"brk_{fam}", champions["pure_d2_wy0"]["state"]))

            # 4. Targeted Low-Pinky + Ergonomic-Strict Breakout (STRICT D<=2, M<=21/24, wy=0)!
            lp_vars = low_pinky_onset_variants(space, champions["pure_d2_wy0"]["state"])
            lp_hits = []
            for lbl, vst in lp_vars:
                res = solve_state_gpu_then_exact(gpu, cpu, space, vst, (fam,), limits, topk_ckt=96, topk_strict=64)
                for slot in ("bestStrictCkt", "bestCkt"):
                    hit = res[fam].get(slot)
                    if hit is None:
                        continue
                    reord = reorder_columns_first(hit["state"], fam)
                    if reord is None:
                        continue
                    mm = valid_samecol_state(space, reord, fam)
                    if is_admissible_d2(mm, allow_wy=False):
                        rec(reord, mm, hit["metrics"], f"lpvar:{lbl}:{slot}")
                        pen_sc = hit["metrics"]["cktV52"] + (
                            0.0
                            if is_ergo_strict(hit["metrics"], limits)
                            else 4.0 * max(0.0, hit["metrics"]["pinky"] - limits["pinky"])
                            + 4.0 * max(0.0, hit["metrics"]["rightPinky"] - limits["rightPinky"])
                            + 2.0 * max(0.0, hit["metrics"]["maxFinger"] - limits["maxFinger"])
                            + 3.0 * max(0.0, hit["metrics"]["sameFingerOther"] - limits["sameFingerOther"])
                        )
                        lp_hits.append((pen_sc, lbl, reord))
            lp_hits.sort(key=lambda x: x[0])
            seen_lp = set()
            ergo_starts = []
            for _ps, lb, st in lp_hits:
                fkt = tuple(st["firstKeys"])
                if fkt not in seen_lp:
                    seen_lp.add(fkt)
                    ergo_starts.append((lb, st))
                if len(ergo_starts) >= 4:
                    break
            for ei, (lb, st) in enumerate(ergo_starts):
                st1, mem1, met1, n1 = exact_descent_d2(
                    space, gpu, cpu, st, fam, limits, allow_wy=False, ergo_weight=2.5, max_rounds=8, include_retro_pairs=False
                )
                total_evals += n1
                rec(st1, mem1, met1, f"ergo1_{ei}:{lb}")
                st2, mem2, met2, n2 = exact_descent_d2(
                    space, gpu, cpu, st1, fam, limits, allow_wy=False, ergo_weight=8.0, max_rounds=8, include_retro_pairs=True
                )
                total_evals += n2
                rec(st2, mem2, met2, f"ergo2_{ei}:{lb}")
                if is_ergo_strict(met2, limits):
                    st3, mem3, met3, n3 = two_step_rhyme_polish(space, gpu, cpu, st2, fam, limits, ergo_weight=8.0)
                    total_evals += n3
                    rec(st3, mem3, met3, f"ergo3_{ei}:{lb}")
                    print(
                        f"  [ERGO STRICT #{ei} ({lb})] ckt={met3['cktV52']:.6f} ({met3['cktV52']-base_m['cktV52']:+.6f}) "
                        f"dbl={met3['doubledV52']:.6f} lp={met3['pinky']*100:.2f}% rp={met3['rightPinky']*100:.2f}% "
                        f"mf={met3['maxFinger']*100:.2f}% sfb={met3['sameFingerOther']*100:.2f}% homeS2={met3['homeS2']*100:.2f}%",
                        flush=True,
                    )

            # Numba independent verification
            verified = {}
            print(f"\n  === VERIFIED BREAKTHROUGH CHAMPIONS [{fam}] ===", flush=True)
            for cname, ent in champions.items():
                if ent is None:
                    verified[cname] = None
                    continue
                nm = ev.evaluate(space, ent["state"])
                assert abs(nm["cktV52"] - ent["metrics"]["cktV52"]) < 1e-11
                assert nm["d"] <= 2 and nm["m"] <= 21 and nm["guard"] <= 24 and nm["wy"] == 0
                assert space.satisfies_family(ent["state"], fam)
                verified[cname] = {
                    "key": ent["key"],
                    "tag": ent["tag"],
                    "mem": ent["mem"],
                    "state": ent["state"],
                    "metrics": {k: v for k, v in nm.items() if k != "tracks"},
                    "tracks": nm["tracks"],
                }
                print(
                    f"  [{cname:18s}] ckt={nm['cktV52']:.6f} ({nm['cktV52']-base_m['cktV52']:+.6f}) "
                    f"dbl={nm['doubledV52']:.6f} ({nm['doubledV52']-base_m['doubledV52']:+.6f}) "
                    f"G={nm['g']} M={nm['m']}/{nm['guard']} D={nm['d']} "
                    f"lp={nm['pinky']*100:.2f}% rp={nm['rightPinky']*100:.2f}% mf={nm['maxFinger']*100:.2f}% "
                    f"sfb={nm['sameFingerOther']*100:.2f}% homeS2={nm['homeS2']*100:.2f}% buckets={nm['occupiedBuckets']}",
                    flush=True,
                )
                if cname in ("pure_d2_wy0", "ergoStrict_d2_wy0", "pinkyStrict_d2_wy0"):
                    print(format_layout_table(space, ent["state"]), flush=True)
            final_by_fam[fam] = verified
            out_path = ROOT / "research/notes/2026-11-30-samecol-2121-d2-breakthrough.json"
            out_path.write_text(
                json.dumps(
                    {
                        "version": "samecol-2121-d2-breakthrough-v1",
                        "constraints": {"maxD": 2, "maxM": 21, "maxGuard": 24, "wy": 0},
                        "totalEvals": total_evals,
                        "elapsedSeconds": time.perf_counter() - t0,
                        "baseline": {
                            "id": "CR-REF-7e650f7a4c",
                            "state": base_state,
                            "metrics": {k: v for k, v in base_m.items() if k != "tracks"},
                            "tracks": base_m["tracks"],
                        },
                        "families": final_by_fam,
                    },
                    indent=2,
                    ensure_ascii=False,
                )
                + "\n",
                encoding="utf8",
            )
            print(f"Saved incremental breakthrough checkpoint after [{fam}] -> {out_path}", flush=True)

        print("\nALL 4 FAMILIES FINISHED!", flush=True)
    finally:
        gpu.close()
        cpu.close()


if __name__ == "__main__":
    run_breakthrough()
