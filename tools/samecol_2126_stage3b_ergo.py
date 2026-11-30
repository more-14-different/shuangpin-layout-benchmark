"""Stage 3B: Strict All-Ergonomics & Double-Cost Pareto Breakthrough across 4~7 Column Families.

Target: Beat production 冰雪鹮道 (CKT v5.2 = 8.640932, double = 8.234489, v5.1 = 8.628673)
SIMULTANEOUSLY with strict M <= 18/21, D <= 2 AND ALL ergonomics <= 冰雪鹮道:
  - leftPinkyPeak  <= 10.080%
  - rightPinkyPeak <=  5.095%
  - charSFB        <=  5.680%
  - maxFingerPeak  <= 26.946%
  - minHome        >= 35.185% (bonus checked)

Key insight:
  Stage 3A's qaz7 champion (8.565553, -0.0754!) used k->R, p->S | zh->K, ch->V, sh->P,
  where high-freq `sh` on `P` raised rp to 7.46%.
  Swapping low-freq `ch -> P` (or vacating non-pinky right-hand keys L/K/H/J/N/M for zh/sh)
  drops rp to ~3.2%-4.5% (well below 冰雪鹮道's 5.095%) while retaining M <= 18/19, D=2, wy=0!
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from samecol_2126_common import (
    COLUMN_FAMILIES,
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
from samecol_2126_stage2c_sa import exact_descent_samecol, valid_samecol_canonical
from samecol_2126_stage3_breakthrough import (
    coupled_root_key_and_merge_pass,
    eval_chunked,
    is_ergo_better_or_equal,
    make_obj,
    two_root_exact_pass,
)

TARGET_FAMILIES = ("qaz7", "wsz7", "vsplit6", "wsx6", "vsplit5", "wsx4", "wsz4")


def build_low_rp_onsets(space: Toned2126Space) -> list[tuple[str, list[str]]]:
    """Low right-pinky D<=2 onsets (never placing high-freq sh or zh on pinky P)."""
    base = [""] * 26
    for i in space.ordinary_indices:
        base[i] = space.home_key[i]
    for i in space.wy_indices:
        base[i] = space.home_key[i]
    idx = space.atom_idx
    aeo = space.aeo_indices

    specs = [
        # Low-freq ch -> P (only ~2.2%!), zh/sh on {K, V} (dedicated, M<=18/19, D=2, wy=0!)
        ("kR_pS_zhK_shV_chP_C", [("k", "R"), ("p", "S")], [], "K", "P", "V", "C"),
        ("kR_pS_zhK_shV_chP_F", [("k", "R"), ("p", "S")], [], "K", "P", "V", "F"),
        ("kR_pS_zhK_shV_chP_N", [("k", "R"), ("p", "S")], [], "K", "P", "V", "N"),
        ("kR_pS_zhV_shK_chP_C", [("k", "R"), ("p", "S")], [], "V", "P", "K", "C"),
        ("kR_pS_zhV_shK_chP_F", [("k", "R"), ("p", "S")], [], "V", "P", "K", "F"),
        ("kC_pS_zhK_shV_chP_R", [("k", "C"), ("p", "S")], [], "K", "P", "V", "R"),
        ("kC_pS_zhV_shK_chP_R", [("k", "C"), ("p", "S")], [], "V", "P", "K", "R"),
        ("kN_pS_zhK_shV_chP_R", [("k", "N"), ("p", "S")], [], "K", "P", "V", "R"),
        ("kN_pS_zhV_shK_chP_R", [("k", "N"), ("p", "S")], [], "V", "P", "K", "R"),
        ("kR_pC_zhK_shV_chP_F", [("k", "R"), ("p", "C")], [], "K", "P", "V", "F"),
        ("kR_pC_zhV_shK_chP_F", [("k", "R"), ("p", "C")], [], "V", "P", "K", "F"),
        # Zero-P-retroflex families: vacate L / H / J / N / M / K (rp ~ 2.0-3.5%!)
        ("kR_lS_zhK_shL_chV_C", [("k", "R"), ("l", "S")], [], "K", "V", "L", "C"),
        ("kR_lS_zhL_shK_chV_C", [("k", "R"), ("l", "S")], [], "L", "V", "K", "C"),
        ("kR_lS_zhK_shL_chV_F", [("k", "R"), ("l", "S")], [], "K", "V", "L", "F"),
        ("kR_nS_zhK_shN_chV_C", [("k", "R"), ("n", "S")], [], "K", "V", "N", "C"),
        ("kR_nS_zhN_shK_chV_C", [("k", "R"), ("n", "S")], [], "N", "V", "K", "C"),
        ("kR_mS_zhK_shM_chV_C", [("k", "R"), ("m", "S")], [], "K", "V", "M", "C"),
        ("kR_hS_zhK_shH_chV_C", [("k", "R"), ("h", "S")], [], "K", "V", "H", "C"),
        ("kR_jS_zhK_shJ_chV_C", [("k", "R"), ("j", "S")], [], "K", "V", "J", "C"),
        ("kP_nS_zhK_shN_chV_C", [("k", "P"), ("n", "S")], [], "K", "V", "N", "C"),
        ("kP_nS_zhK_shN_chV_R", [("k", "P"), ("n", "S")], [], "K", "V", "N", "R"),
        ("kP_lS_zhK_shL_chV_R", [("k", "P"), ("l", "S")], [], "K", "V", "L", "R"),
        ("kP_mS_zhK_shM_chV_R", [("k", "P"), ("m", "S")], [], "K", "V", "M", "R"),
        # D=1, wy=0 (M<=17/18!) — even LOWER D=1!
        ("D1_kR_zhK_shV_chS_C", [("k", "R")], [], "K", "S", "V", "C"),
        ("D1_kR_zhV_shK_chS_C", [("k", "R")], [], "V", "S", "K", "C"),
        ("D1_kP_zhK_shV_chS_R", [("k", "P")], [], "K", "S", "V", "R"),
        ("D1_kP_zhV_shK_chS_R", [("k", "P")], [], "V", "S", "K", "R"),
        ("D1_pS_zhV_shK_chP_R", [("p", "S")], [], "V", "P", "K", "R"),
        # Hybrid Y->L with ch->Y (D=2, wy=1, M<=18/20)
        ("kR_lS_YL_zhK_chY_shV", [("k", "R"), ("l", "S")], [("zero-Y", "L")], "K", "Y", "V", "C"),
        ("kP_lS_YL_zhK_chY_shV", [("k", "P"), ("l", "S")], [("zero-Y", "L")], "K", "Y", "V", "R"),
        ("kN_lS_YL_zhK_chY_shV", [("k", "N"), ("l", "S")], [("zero-Y", "L")], "K", "Y", "V", "R"),
    ]
    out = []
    for name, ord_m, wy_m, zh, ch, sh, ak in specs:
        fk = list(base)
        for a, k in ord_m:
            fk[idx[a]] = k
        for a, k in wy_m:
            fk[idx[a]] = k
        fk[idx["zh"]] = zh
        fk[idx["ch"]] = ch
        fk[idx["sh"]] = sh
        for ai in aeo:
            fk[ai] = ak
        if len(set(fk)) == 21:
            out.append((name, fk))
    # Also include 冰雪鹮道 onset itself
    out.append(("huandao_onset", list(space.load_huandao_state()["firstKeys"])))
    return out


def strict_ergo_obj(met: dict, base_ergo: dict, weight: float = 12.0) -> float:
    pen = 0.0
    if met["leftPinkyPeak"] > base_ergo["leftPinkyPeak"]:
        pen += 3.0 * (met["leftPinkyPeak"] - base_ergo["leftPinkyPeak"])
    if met["rightPinkyPeak"] > base_ergo["rightPinkyPeak"]:
        pen += 6.0 * (met["rightPinkyPeak"] - base_ergo["rightPinkyPeak"])
    if met["charSFB"] > base_ergo["charSFB"]:
        pen += 3.0 * (met["charSFB"] - base_ergo["charSFB"])
    if met["maxFingerPeak"] > base_ergo["maxFingerPeak"]:
        pen += 2.0 * (met["maxFingerPeak"] - base_ergo["maxFingerPeak"])
    if met["minHome"] < base_ergo["minHome"]:
        pen += 1.5 * (base_ergo["minHome"] - met["minHome"])
    return met["cktV52"] + weight * pen


def main():
    set_below_normal_priority()
    t0 = time.monotonic()
    space = Toned2126Space()
    cpu = FastCpu2126Scorer(n_threads=10)
    gpu = GpuQap2126Relabeler(cpu)

    calib = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage0-calibration.json").read_text(encoding="utf8")
    )
    base_v52 = calib["baseline"]["cktV52"]
    base_dbl = calib["baseline"]["doubleScoreV52"]
    base_ergo = calib["baseline"]["ergoSummary"]

    s3a = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage3a-breakthrough.json").read_text(encoding="utf8")
    )
    low_rp_onsets = build_low_rp_onsets(space)
    print(f"Prepared {len(low_rp_onsets)} low-right-pinky onset candidates", flush=True)

    obj_fn = lambda met: strict_ergo_obj(met, base_ergo, weight=12.0)
    results = {}

    for fam in TARGET_FAMILIES:
        t_f = time.monotonic()
        k_cols = len(COLUMN_FAMILIES[fam])
        cc_lim = None if k_cols >= 5 else 6
        s3_st = s3a["results"][fam]["best"]["state"]

        # Screen ALL 32 low-rp onsets directly on Stage 3A's winning rhyme structure!
        cand_states = []
        for name, fk in low_rp_onsets:
            st = {
                "firstKeys": list(fk),
                "groupKeys": copy.deepcopy(s3_st["groupKeys"]),
                "partition": list(s3_st["partition"]),
            }
            if is_admissible(valid_samecol_canonical(space, st, fam)):
                cand_states.append((name, st))
        # Also include any existing bestErgoStrict / bestLowPinky from Stage 3A
        for k in ("bestErgoStrict", "bestLowPinky"):
            e = s3a["results"][fam].get(k)
            if e is not None:
                cand_states.append((f"s3a_{k}", copy.deepcopy(e["state"])))

        mets = eval_chunked(space, cpu, [c[1] for c in cand_states])
        ranked = sorted(range(len(cand_states)), key=lambda i: obj_fn(mets[i]))

        # GPU relabel top 4 distinct low-rp onsets + run exact descent + two_root + coupled_root_key!
        best_strict = None
        best_low_rp = None
        best_any_obj = None

        def record(st, mem, met, tag):
            nonlocal best_strict, best_low_rp, best_any_obj
            if not is_admissible(mem):
                return
            entry = {"tag": tag, "state": copy.deepcopy(st), "memory": dict(mem), "metrics": dict(met)}
            if best_any_obj is None or obj_fn(met) < obj_fn(best_any_obj["metrics"]):
                best_any_obj = entry
            if (
                met["leftPinkyPeak"] <= base_ergo["leftPinkyPeak"] + 1e-9
                and met["rightPinkyPeak"] <= base_ergo["rightPinkyPeak"] + 1e-9
            ):
                if best_low_rp is None or met["cktV52"] < best_low_rp["metrics"]["cktV52"]:
                    best_low_rp = entry
            if is_ergo_better_or_equal(met, base_ergo):
                if best_strict is None or met["cktV52"] < best_strict["metrics"]["cktV52"]:
                    best_strict = entry

        for i in range(len(cand_states)):
            record(cand_states[i][1], valid_samecol_canonical(space, cand_states[i][1], fam), mets[i], cand_states[i][0])

        for idx in ranked[:4]:
            name, st = cand_states[idx]
            gpu_wait_friendly(80)
            res_g = solve_samecol_gpu_relabel(space, cpu, gpu, st, fam, top_k=48, max_col_choices=cc_lim)
            if res_g["best"] is not None:
                # Pick best strict-ergo among GPU topK!
                for cand in res_g["topK"]:
                    gs = space.reorder_columns_first(cand["state"], fam)
                    if gs is not None:
                        record(gs, valid_samecol_canonical(space, gs, fam), cand["metrics"], name + "_gpu")
                best_g = min(res_g["topK"], key=lambda x: obj_fn(x["metrics"]))
                cur = space.reorder_columns_first(best_g["state"], fam) or st
            else:
                cur = st

            # Exact descent + coupled root-key + 1-pass two-root under strict_ergo_obj!
            cur, cm, cmet, _ = exact_descent_samecol(
                space, cpu, cur, fam, objective="cktV52", ergo_limits=base_ergo, ergo_weight=12.0, max_rounds=8
            )
            record(cur, cm, cmet, name + "_desc")
            cur, cm, cmet, _ = coupled_root_key_and_merge_pass(space, cpu, cur, fam, obj_fn, max_passes=1)
            record(cur, cm, cmet, name + "_rk")
            cur, cm, cmet, _ = exact_descent_samecol(
                space, cpu, cur, fam, objective="cktV52", ergo_limits=base_ergo, ergo_weight=12.0, max_rounds=6
            )
            record(cur, cm, cmet, name + "_desc2")

        # Final 2-root exact pass on the best strict-ergo (or best_any_obj) champion for this family!
        anchor = best_strict or best_low_rp or best_any_obj
        if anchor is not None:
            cur, cm, cmet, _ = two_root_exact_pass(space, cpu, anchor["state"], fam, obj_fn, max_passes=1)
            record(cur, cm, cmet, anchor["tag"] + "_2root")
            cur, cm, cmet, _ = exact_descent_samecol(
                space, cpu, cur, fam, objective="cktV52", ergo_limits=base_ergo, ergo_weight=12.0, max_rounds=6
            )
            record(cur, cm, cmet, anchor["tag"] + "_final")

        results[fam] = {
            "family": fam,
            "elapsedSeconds": time.monotonic() - t_f,
            "bestStrictErgo": best_strict,
            "bestLowPinky": best_low_rp,
            "bestObj": best_any_obj,
        }
        chosen = best_strict or best_low_rp or best_any_obj
        m = chosen["metrics"]
        mem = chosen["memory"]
        tag = "STRICT-ALL" if best_strict is not None else ("LOW-PINKY" if best_low_rp is not None else "BEST-OBJ")
        print(
            f"[{fam:7s}] ({time.monotonic()-t_f:5.1f}s) {tag:10s} v52={m['cktV52']:.6f} ({m['cktV52']-base_v52:+.5f}) "
            f"dbl={m['doubleScoreV52']:.6f} ({m['doubleScoreV52']-base_dbl:+.5f}) v51={m['cktV51']:.6f} | "
            f"M={mem['lower']}/{mem['guard']} D={mem['D']} wy={mem['wy']} | "
            f"lp={m['leftPinkyPeak']*100:.2f}% rp={m['rightPinkyPeak']*100:.2f}% "
            f"home={m['minHome']*100:.2f}% mf={m['maxFingerPeak']*100:.2f}% sfb={m['charSFB']*100:.2f}% | "
            f"{space.format_layout_summary(chosen['state']).split('|')[0].strip()}",
            flush=True,
        )

    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage3b-ergo.json"
    out_path.write_text(
        json.dumps(
            {
                "version": "samecol-2126-stage3b-ergo-v1",
                "elapsedSeconds": time.monotonic() - t0,
                "baseline": calib["baseline"],
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf8",
    )
    print(f"\nStage 3B COMPLETE in {time.monotonic()-t0:.1f}s -> {out_path.name}", flush=True)


if __name__ == "__main__":
    main()
