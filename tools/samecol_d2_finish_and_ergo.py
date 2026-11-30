"""Stage 3B: Finish center4 & 5-col vsplit5 breakthrough + dedicated Strict-Ergonomics
(no retroflex on P: lp<=9.03%, rp<=5.33%, mf<=27.83%, sfb<=5.78%) search across all 4 families,
preserving saved wsz4 (9.1285) and wsx4 (9.1131) champions in 2026-11-30-samecol-2121-d2-breakthrough.json.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import random
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from samecol_2121_common import (
    COLUMN_FAMILIES,
    ExactV52Evaluator,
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
from samecol_d2_breakthrough import two_root_exact_pass


def no_p_retro_onset_variants(space: Toned2121Space, template: dict) -> list[tuple[str, dict]]:
    """D<=2 onset variants with ZERO retroflex on pinky P or Q, exploring right-hand home keys
    (K, L, H, J, N, M) + classic k->P, s->C + k->R/C/F/X variants."""
    base_fk = list(space.baseline_first)
    specs = [
        # Classic 7e family (zh/sh swapped, different AEO)
        ("kP_sC_KSE_R", [("k", "P"), ("s", "C")], "K", "S", "E", "R"),
        ("kP_sC_ESK_R", [("k", "P"), ("s", "C")], "E", "S", "K", "R"),
        ("kP_sC_KSE_N", [("k", "P"), ("s", "C")], "K", "S", "E", "N"),
        ("kP_sC_SKE_R", [("k", "P"), ("s", "C")], "S", "K", "E", "R"),
        # Free K + L/H/J/N/M on right hand WITHOUT putting zh/ch/sh on P!
        ("kR_lS_KLE_C", [("k", "R"), ("l", "S")], "K", "E", "L", "C"),
        ("kR_lS_LKE_C", [("k", "R"), ("l", "S")], "L", "E", "K", "C"),
        ("kR_hS_KHE_C", [("k", "R"), ("h", "S")], "K", "E", "H", "C"),
        ("kR_jS_KJE_C", [("k", "R"), ("j", "S")], "K", "E", "J", "C"),
        ("kR_nS_KNE_C", [("k", "R"), ("n", "S")], "K", "E", "N", "C"),
        ("kR_mS_KME_C", [("k", "R"), ("m", "S")], "K", "E", "M", "C"),
        ("kC_lS_KLE_R", [("k", "C"), ("l", "S")], "K", "E", "L", "R"),
        ("kC_hS_KHE_R", [("k", "C"), ("h", "S")], "K", "E", "H", "R"),
        ("kC_jS_KJE_R", [("k", "C"), ("j", "S")], "K", "E", "J", "R"),
        ("kC_mS_KME_R", [("k", "C"), ("m", "S")], "K", "E", "M", "R"),
        ("kR_sC_KSE_N", [("k", "R"), ("s", "C")], "K", "S", "E", "N"),
        ("kC_sR_KSE_N", [("k", "C"), ("s", "R")], "K", "S", "E", "N"),
        ("kF_sC_KSE_R", [("k", "F"), ("s", "C")], "K", "S", "E", "R"),
        ("kX_sC_KSE_R", [("k", "X"), ("s", "C")], "K", "S", "E", "R"),
        ("lP_sC_LSE_R", [("l", "P"), ("s", "C")], "L", "S", "E", "R"),
        ("lP_pS_LKE_N", [("l", "P"), ("p", "S")], "L", "K", "E", "N"),
        ("lP_pF_LKE_R", [("l", "P"), ("p", "F")], "L", "K", "E", "R"),
        ("jP_sC_JSE_R", [("j", "P"), ("s", "C")], "J", "S", "E", "R"),
        ("hP_sC_HSE_R", [("h", "P"), ("s", "C")], "H", "S", "E", "R"),
        ("kP_lS_KLE_R", [("k", "P"), ("l", "S")], "K", "E", "L", "R"),
        ("kP_hS_KHE_R", [("k", "P"), ("h", "S")], "K", "E", "H", "R"),
        ("kP_jS_KJE_R", [("k", "P"), ("j", "S")], "K", "E", "J", "R"),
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


def save_report(out_path: Path, base_state: dict, base_m: dict, families: dict, total_evals: int, elapsed: float):
    out_path.write_text(
        json.dumps(
            {
                "version": "samecol-2121-d2-breakthrough-v2",
                "constraints": {"maxD": 2, "maxM": 21, "maxGuard": 24, "wy": 0},
                "totalEvals": total_evals,
                "elapsedSeconds": elapsed,
                "baseline": {
                    "id": "CR-REF-7e650f7a4c",
                    "state": base_state,
                    "metrics": {k: v for k, v in base_m.items() if k != "tracks"},
                    "tracks": base_m["tracks"],
                },
                "families": families,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf8",
    )


def main():
    set_below_normal_priority()
    space = Toned2121Space()
    ev = ExactV52Evaluator()
    gpu = GpuQapRelabeler(ev)
    cpu = FastCpuV52Scorer(ev, max_threads=6)
    rng = random.Random(202611333)
    out_path = ROOT / "research/notes/2026-11-30-samecol-2121-d2-breakthrough.json"

    try:
        base_state = load_7e_baseline()
        base_m = ev.evaluate(space, base_state)
        limits = {k: base_m[k] for k in ("pinky", "rightPinky", "maxFinger", "sameFingerOther")}
        report = json.loads(out_path.read_text(encoding="utf8"))
        families = report["families"]
        total_evals = int(report.get("totalEvals", 0))
        t0 = time.perf_counter()

        wsx_champ = families["wsx4"]["pure_d2_wy0"]["state"]
        wsz_champ = families["wsz4"]["pure_d2_wy0"]["state"]

        # Part 1: Finish center4 and 5-column vsplit5 seeded from wsx4 (9.1131) + wsz4 (9.1285)!
        seed_sources = [("wsx4_9113", wsx_champ), ("wsz4_9128", wsz_champ)]
        for fam in ("center4", "vsplit5"):
            print(f"\n================ FINISH [{fam}] {COLUMN_FAMILIES[fam]} ================", flush=True)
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

            starts = []
            for tag, st in seed_sources:
                res = solve_state_gpu_then_exact(gpu, cpu, space, st, (fam,), limits, topk_ckt=160, topk_strict=64)
                hit = res[fam].get("bestCkt")
                if hit:
                    reord = reorder_columns_first(hit["state"], fam)
                    if reord is not None and is_admissible_d2(valid_samecol_state(space, reord, fam), allow_wy=False):
                        rec(reord, space.memory(reord), hit["metrics"], f"xp:{tag}")
                        starts.append((hit["metrics"]["cktV52"], tag, reord))
            starts.sort(key=lambda x: x[0])
            print(f"  GPU start [{fam}]: {starts[0][0]:.6f} ({starts[0][1]})", flush=True)

            # Deep 1-step + 2-step + 2-root polish on top start
            p_st, p_mem, p_met, n1 = exact_descent_d2(
                space, gpu, cpu, starts[0][2], fam, limits, allow_wy=False, ergo_weight=0.0, max_rounds=10, include_retro_pairs=True
            )
            total_evals += n1
            rec(p_st, p_mem, p_met, "init_desc")
            p_st, p_mem, p_met, n2 = two_step_rhyme_polish(space, gpu, cpu, p_st, fam, limits, ergo_weight=0.0)
            total_evals += n2
            rec(p_st, p_mem, p_met, "init_2step")
            p_st, p_mem, p_met, n3 = two_root_exact_pass(space, gpu, cpu, p_st, fam, limits, ergo_weight=0.0)
            total_evals += n3
            rec(p_st, p_mem, p_met, "init_2root")
            print(
                f"  [init+2root] ckt={p_met['cktV52']:.6f} ({p_met['cktV52']-base_m['cktV52']:+.6f}) "
                f"dbl={p_met['doubledV52']:.6f} lp={p_met['pinky']*100:.2f}% rp={p_met['rightPinky']*100:.2f}% "
                f"mf={p_met['maxFinger']*100:.2f}% sfb={p_met['sameFingerOther']*100:.2f}%",
                flush=True,
            )

            # 6 ILS kicks
            for k_i in range(6):
                src = champions["pure_d2_wy0"]["state"]
                cand = copy.deepcopy(src)
                for _ in range(150):
                    tmp = copy.deepcopy(src)
                    for _s in range(rng.randint(2, 4)):
                        tmp = mutate_once(space, tmp, fam, rng, allow_g_change=False, phase="coarse")
                    if is_admissible_d2(valid_samecol_state(space, tmp, fam), allow_wy=False) and tmp != src:
                        cand = tmp
                        break
                p_st, p_mem, p_met, n_ev = exact_descent_d2(
                    space, gpu, cpu, cand, fam, limits, allow_wy=False, ergo_weight=0.0, max_rounds=8, include_retro_pairs=False
                )
                total_evals += n_ev
                prev_best = champions["pure_d2_wy0"]["metrics"]["cktV52"]
                rec(p_st, p_mem, p_met, f"ils_{k_i}")
                if p_met["cktV52"] < prev_best - 1e-9:
                    p_st, p_mem, p_met, n_2 = two_step_rhyme_polish(space, gpu, cpu, p_st, fam, limits, ergo_weight=0.0)
                    total_evals += n_2
                    rec(p_st, p_mem, p_met, f"ils2s_{k_i}")
                    print(
                        f"  [ILS NEW BEST #{k_i}] ckt={p_met['cktV52']:.6f} ({p_met['cktV52']-base_m['cktV52']:+.6f}) "
                        f"dbl={p_met['doubledV52']:.6f}",
                        flush=True,
                    )

            seed_sources.insert(0, (f"fin_{fam}", champions["pure_d2_wy0"]["state"]))

            # Save verified pure/dbl for `fam` now (ergoStrict refined in Part 2!)
            verified = {}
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
            families[fam] = verified
            save_report(out_path, base_state, base_m, families, total_evals, time.perf_counter() - t0)
            pm = verified["pure_d2_wy0"]["metrics"]
            print(
                f"  [SAVED {fam}] pure ckt={pm['cktV52']:.6f} ({pm['cktV52']-base_m['cktV52']:+.6f}) "
                f"dbl={pm['doubledV52']:.6f} lp={pm['pinky']*100:.2f}% rp={pm['rightPinky']*100:.2f}% "
                f"mf={pm['maxFinger']*100:.2f}% sfb={pm['sameFingerOther']*100:.2f}% homeS2={pm['homeS2']*100:.2f}%",
                flush=True,
            )
            print(format_layout_table(space, verified["pure_d2_wy0"]["state"]), flush=True)

        # Part 2: Dedicated No-Retroflex-on-P Strict-Ergonomics Breakout across ALL 4 families!
        print("\n================ PART 2: NO-RETROFLEX-ON-P STRICT-ERGONOMICS BREAKOUT ================", flush=True)
        for fam in ("wsx4", "wsz4", "center4", "vsplit5"):
            gpu_wait_friendly()
            tmpl = families[fam]["pure_d2_wy0"]["state"]
            variants = no_p_retro_onset_variants(space, tmpl)
            scored = []
            for lbl, vst in variants:
                res = solve_state_gpu_then_exact(gpu, cpu, space, vst, (fam,), limits, topk_ckt=96, topk_strict=64)
                for slot in ("bestStrictCkt", "bestCkt"):
                    hit = res[fam].get(slot)
                    if hit is None:
                        continue
                    reord = reorder_columns_first(hit["state"], fam)
                    if reord is None:
                        continue
                    mm = valid_samecol_state(space, reord, fam)
                    if not is_admissible_d2(mm, allow_wy=False):
                        continue
                    m = hit["metrics"]
                    pen = (
                        4.0 * max(0.0, m["pinky"] - limits["pinky"])
                        + 4.0 * max(0.0, m["rightPinky"] - limits["rightPinky"])
                        + 2.0 * max(0.0, m["maxFinger"] - limits["maxFinger"])
                        + 3.0 * max(0.0, m["sameFingerOther"] - limits["sameFingerOther"])
                    )
                    scored.append((m["cktV52"] + pen, m["cktV52"], lbl, reord, m))
            scored.sort(key=lambda x: x[0])

            best_ergo = families[fam].get("ergoStrict_d2_wy0")
            best_pinky = families[fam].get("pinkyStrict_d2_wy0")
            seen_fk = set()
            picks = []
            for _ps, _cv, lb, st, _m in scored:
                fkt = tuple(st["firstKeys"])
                if fkt not in seen_fk:
                    seen_fk.add(fkt)
                    picks.append((lb, st))
                if len(picks) >= 4:
                    break

            for idx, (lb, st) in enumerate(picks):
                st1, mem1, met1, n1 = exact_descent_d2(
                    space, gpu, cpu, st, fam, limits, allow_wy=False, ergo_weight=2.0, max_rounds=8, include_retro_pairs=False
                )
                total_evals += n1
                st2, mem2, met2, n2 = exact_descent_d2(
                    space, gpu, cpu, st1, fam, limits, allow_wy=False, ergo_weight=8.0, max_rounds=8, include_retro_pairs=True
                )
                total_evals += n2
                if is_ergo_strict(met2, limits):
                    st3, mem3, met3, n3 = two_step_rhyme_polish(space, gpu, cpu, st2, fam, limits, ergo_weight=8.0)
                    total_evals += n3
                    st2, mem2, met2 = st3, mem3, met3

                for cand_st, cand_mem, cand_met, tag in ((st1, mem1, met1, f"np1_{lb}"), (st2, mem2, met2, f"np2_{lb}")):
                    if not is_admissible_d2(cand_mem, allow_wy=False):
                        continue
                    nm = ev.evaluate(space, cand_st)
                    assert abs(nm["cktV52"] - cand_met["cktV52"]) < 1e-11
                    pack = {
                        "key": space.state_key(cand_st),
                        "tag": tag,
                        "mem": cand_mem,
                        "state": cand_st,
                        "metrics": {k: v for k, v in nm.items() if k != "tracks"},
                        "tracks": nm["tracks"],
                    }
                    if nm["pinky"] <= limits["pinky"] + 1e-12 and nm["rightPinky"] <= limits["rightPinky"] + 1e-12:
                        if best_pinky is None or nm["cktV52"] < best_pinky["metrics"]["cktV52"]:
                            best_pinky = pack
                    if is_ergo_strict(nm, limits):
                        if best_ergo is None or nm["cktV52"] < best_ergo["metrics"]["cktV52"]:
                            best_ergo = pack

            families[fam]["ergoStrict_d2_wy0"] = best_ergo
            families[fam]["pinkyStrict_d2_wy0"] = best_pinky
            save_report(out_path, base_state, base_m, families, total_evals, time.perf_counter() - t0)
            e_s = (
                f"ckt={best_ergo['metrics']['cktV52']:.6f} ({best_ergo['metrics']['cktV52']-base_m['cktV52']:+.6f}) "
                f"dbl={best_ergo['metrics']['doubledV52']:.6f} lp={best_ergo['metrics']['pinky']*100:.2f}% "
                f"rp={best_ergo['metrics']['rightPinky']*100:.2f}% mf={best_ergo['metrics']['maxFinger']*100:.2f}% "
                f"sfb={best_ergo['metrics']['sameFingerOther']*100:.2f}% home={best_ergo['metrics']['homeS2']*100:.2f}% ({best_ergo['tag']})"
                if best_ergo
                else "NONE"
            )
            p_s = (
                f"ckt={best_pinky['metrics']['cktV52']:.6f} ({best_pinky['metrics']['cktV52']-base_m['cktV52']:+.6f}) ({best_pinky['tag']})"
                if best_pinky
                else "NONE"
            )
            print(f"  [{fam:7s}] ERGO-STRICT: {e_s} | PINKY-STRICT: {p_s}", flush=True)

        print("\nALL STAGE 3B COMPLETE! Saved ->", out_path, flush=True)
    finally:
        gpu.close()
        cpu.close()


if __name__ == "__main__":
    main()
