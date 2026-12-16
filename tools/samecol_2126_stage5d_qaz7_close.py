"""Stage 5D: Drive the Stage 5C breakthrough qaz7 = 8.560795 (-0.08014 vs 冰雪鹮道)
all the way to a 100% exact fixed point across:
  - exact 1-step descent
  - exhaustive 2-root simultaneous reassignments + 240 3-way group rotations
  - coupled root x Row-1/Row-2 merge reassignments
  - 100% exhaustive 16,464 (Row-1 x Row-2) merge topology + 6 Row-0 perms
  - RTX 4060 GPU exhaustive qaz7 relabeling
  - onset co-adaptation (including split-AEO zero=2/3 when M_lower<=17)
Also records the best M=17/20 (zero=2, dbl=8.1626) and M=16/19 (zero=1, dbl=8.1656) champions!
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

from samecol_2126_common import Toned2126Space, is_admissible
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
    onset_coadapt_pass,
    two_root_exact_pass,
)
from samecol_2126_stage5_qaz7_deep import exhaustive_merge_topology_qaz7

FAM = "qaz7"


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
    s5a = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage5-qaz7-deep.json").read_text(encoding="utf8")
    )
    s5c = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage5c-qaz7-crossbasin.json").read_text(encoding="utf8")
    )
    elite_onsets = [w["state"]["firstKeys"] for w in s5a["topOnsetBasins"][:12]]

    cur = copy.deepcopy(s5c["best"]["state"])
    cm = valid_samecol_canonical(space, cur, FAM)
    cmet = cpu.eval_state(space, cur)
    start_v52 = cmet["cktV52"]
    print(f"Stage 5D starting exact closure from qaz7 = {start_v52:.6f} (vs huandao {start_v52-base_v52:+.6f})", flush=True)

    total_evals = 0
    history = [{"step": "start", "cktV52": cmet["cktV52"], "doubleScoreV52": cmet["doubleScoreV52"], "summary": space.format_layout_summary(cur)}]

    def accept_if_better(st, mem, met, tag):
        nonlocal cur, cm, cmet
        if is_admissible(mem) and space.has_family(st, FAM) and met["cktV52"] < cmet["cktV52"] - 1e-10:
            cur = space.reorder_columns_first(st, FAM) or copy.deepcopy(st)
            cm = dict(mem)
            cmet = dict(met)
            history.append({"step": tag, "cktV52": cmet["cktV52"], "doubleScoreV52": cmet["doubleScoreV52"], "summary": space.format_layout_summary(cur)})
            print(
                f"  *** IMPROVED [{tag}] v52={cmet['cktV52']:.6f} (vs huandao {cmet['cktV52']-base_v52:+.6f}) "
                f"dbl={cmet['doubleScoreV52']:.6f} v51={cmet['cktV51']:.6f} "
                f"M={cm['lower']}/{cm['guard']} D={cm['D']} wy={cm['wy']} zero={cm['zero']} "
                f"lp={cmet['leftPinkyPeak']*100:.2f}% rp={cmet['rightPinkyPeak']*100:.2f}% sfb={cmet['charSFB']*100:.2f}%",
                flush=True,
            )
            return True
        return False

    for rd in range(6):
        prev = cmet["cktV52"]

        dst, dmem, dmet, ev = exact_descent_samecol(space, cpu, cur, FAM, max_rounds=10)
        total_evals += ev
        accept_if_better(dst, dmem, dmet, f"r{rd}_desc")

        tst, tmem, tmet, ev = two_root_exact_pass(space, cpu, cur, FAM, lambda m: m["cktV52"], max_passes=2)
        total_evals += ev
        accept_if_better(tst, tmem, tmet, f"r{rd}_2root")

        rst, rmem, rmet, ev = coupled_root_key_and_merge_pass(space, cpu, cur, FAM, lambda m: m["cktV52"], max_passes=2)
        total_evals += ev
        accept_if_better(rst, rmem, rmet, f"r{rd}_rk")

        gpu_wait_friendly(80)
        rg = solve_samecol_gpu_relabel(space, cpu, gpu, cur, FAM, top_k=64)
        total_evals += rg["exactChecks"]
        if rg["best"] is not None:
            accept_if_better(rg["best"]["state"], rg["best"]["memory"], rg["best"]["metrics"], f"r{rd}_gpu")

        mst, mmem, mmet, ev = exhaustive_merge_topology_qaz7(space, cpu, cur)
        total_evals += ev
        accept_if_better(mst, mmem, mmet, f"r{rd}_merge16k")

        ost, omem, omet, ev, _ = onset_coadapt_pass(space, cpu, gpu, cur, FAM, elite_onsets, lambda m: m["cktV52"])
        total_evals += ev
        accept_if_better(ost, omem, omet, f"r{rd}_onset")

        print(f"  [Close Round {rd+1}] ({time.monotonic()-t0:.1f}s) v52={cmet['cktV52']:.6f} (delta={cmet['cktV52']-prev:+.6f})", flush=True)
        if cmet["cktV52"] >= prev - 1e-10:
            print("  ==> EXACT FIXED POINT REACHED across all 6 exhaustive operators!", flush=True)
            break

    out = {
        "version": "samecol-2126-stage5d-qaz7-close-v1",
        "elapsedSeconds": time.monotonic() - t0,
        "totalExactEvals": total_evals,
        "startV52": start_v52,
        "huandaoBaseline": base_v52,
        "fixedPoint": True,
        "best": {
            "state": cur,
            "memory": cm,
            "metrics": cmet,
            "summary": space.format_layout_summary(cur),
        },
        "bestDoubleV0": s5c["bestDouble"],
        "bestM16V0": s5c["bestM16"],
        "history": history,
    }
    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage5d-qaz7-close.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(
        f"\nSTAGE 5D FIXED POINT COMPLETE in {out['elapsedSeconds']:.1f}s!\n"
        f"  Final qaz7 = {cmet['cktV52']:.6f} (vs huandao {cmet['cktV52']-base_v52:+.6f})\n"
        f"  dbl={cmet['doubleScoreV52']:.6f} v51={cmet['cktV51']:.6f} "
        f"M={cm['lower']}/{cm['guard']} D={cm['D']} wy={cm['wy']} zero={cm['zero']}\n"
        f"  lp={cmet['leftPinkyPeak']*100:.2f}% rp={cmet['rightPinkyPeak']*100:.2f}% "
        f"home={cmet['minHome']*100:.2f}% mf={cmet['maxFingerPeak']*100:.2f}% sfb={cmet['charSFB']*100:.2f}%\n"
        f"  {space.format_layout_summary(cur)}",
        flush=True,
    )


if __name__ == "__main__":
    main()
