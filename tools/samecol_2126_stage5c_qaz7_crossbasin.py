"""Stage 5C: Cross-Basin Onset Co-Adaptation + Exhaustive 2-Root & 16,464 Merge Closure on
Stage 5B Cold-Start `qaz7` Valleys (targeting sub-8.565553!).

Key hypothesis:
  Stage 5B's cold-start Valley #0 discovered a completely new 5-single-root-column M=16/19
  partition (QAZ:a/ong WSX:ao/eng EDC:ang RFV:i TGB:ou YHN:u UJM:an IKN:en/ng/o/v OLM:e/ei/er PHB:ai/n)
  hitting 8.566720 (dbl=8.165647) with sub-optimal onset `k->C, p->S | AEO->R`!
  Switching Valley #0/#1/#2 to `k->R, p->S | zh->K, ch->V, sh->P, AEO->C` (and sweeping all
  21 AEO + split-AEO zero=2/3 + full onset coadapt) followed by RTX 4060 GPU exhaustive
  qaz7 relabeling, exact 2-root pass, and 100% exhaustive 16,464 merge topology closure
  tests whether this fresh global valley shatters 8.565553!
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
    FIRST_KEYS,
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
    s5b = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage5b-qaz7-coldstart.json").read_text(encoding="utf8")
    )

    old_v52 = min(s5a["best"]["metrics"]["cktV52"], s5b["best"]["metrics"]["cktV52"])
    best_st = copy.deepcopy(s5b["best"]["state"])
    best_mem = valid_samecol_canonical(space, best_st, FAM)
    best_met = cpu.eval_state(space, best_st)

    top_fks = [w["state"]["firstKeys"] for w in s5a["topOnsetBasins"][:10]]
    elite_onsets = list(top_fks)

    # Also track best doubleScore and best M_lower<=16!
    best_dbl = {"state": copy.deepcopy(best_st), "memory": dict(best_mem), "metrics": dict(best_met)}
    best_low_m = None

    def record(st, mem, met, tag):
        nonlocal best_st, best_mem, best_met, best_dbl, best_low_m
        if not (is_admissible(mem) and space.has_family(st, FAM)):
            return
        canon = space.reorder_columns_first(st, FAM) or copy.deepcopy(st)
        if met["cktV52"] < best_met["cktV52"] - 1e-10:
            best_st, best_mem, best_met = copy.deepcopy(canon), dict(mem), dict(met)
            print(
                f"  *** NEW qaz7 RECORD [{tag}] v52={met['cktV52']:.6f} "
                f"(vs old {met['cktV52']-old_v52:+.6f}, vs huandao {met['cktV52']-base_v52:+.6f}) "
                f"dbl={met['doubleScoreV52']:.6f} v51={met['cktV51']:.6f} "
                f"M={mem['lower']}/{mem['guard']} D={mem['D']} wy={mem['wy']} zero={mem['zero']} "
                f"lp={met['leftPinkyPeak']*100:.2f}% rp={met['rightPinkyPeak']*100:.2f}% sfb={met['charSFB']*100:.2f}%",
                flush=True,
            )
        if met["doubleScoreV52"] < best_dbl["metrics"]["doubleScoreV52"] - 1e-10:
            best_dbl = {"state": copy.deepcopy(canon), "memory": dict(mem), "metrics": dict(met)}
        if mem["lower"] <= 16 and mem["guard"] <= 19:
            if best_low_m is None or met["cktV52"] < best_low_m["metrics"]["cktV52"] - 1e-10:
                best_low_m = {"state": copy.deepcopy(canon), "memory": dict(mem), "metrics": dict(met)}

    total_evals = 0
    valleys = s5b["topColdValleys"]
    print(f"Cross-pollinating {len(valleys)} Stage 5B cold-start valleys against top {len(top_fks)} onsets...", flush=True)

    for vi, vitem in enumerate(valleys):
        vst = vitem["state"]
        record(vst, vitem["memory"], vitem["metrics"], f"v{vi}_raw")
        print(
            f"\n--- Valley #{vi}: start v52={vitem['metrics']['cktV52']:.6f} "
            f"M={vitem['memory']['lower']}/{vitem['memory']['guard']} ---",
            flush=True,
        )

        # 1. Cross-inject all top 10 onsets + all 21 AEO for #1 onset + GPU relabel best 3!
        cross_cands = []
        for fk in top_fks:
            st = {"firstKeys": list(fk), "groupKeys": copy.deepcopy(vst["groupKeys"]), "partition": list(vst["partition"])}
            if is_admissible(valid_samecol_canonical(space, st, FAM)):
                cross_cands.append(st)
        # All 21 AEO on top_fks[0] (k->R, p->S | zh->K, ch->V, sh->P)
        for ak in FIRST_KEYS:
            fk = list(top_fks[0])
            for ai in space.aeo_indices:
                fk[ai] = ak
            if len(set(fk)) == 21:
                st = {"firstKeys": fk, "groupKeys": copy.deepcopy(vst["groupKeys"]), "partition": list(vst["partition"])}
                if is_admissible(valid_samecol_canonical(space, st, FAM)):
                    cross_cands.append(st)

        cmets = eval_chunked(space, cpu, cross_cands)
        total_evals += len(cross_cands)
        for st, met in zip(cross_cands, cmets):
            record(st, valid_samecol_canonical(space, st, FAM), met, f"v{vi}_cross")

        # Pick best crossed state and run full closure loop:
        #   GPU relabel -> exact_descent -> two_root -> coupled_root_key -> exhaustive 16,464 merges -> onset_coadapt!
        bi = min(range(len(cmets)), key=lambda i: cmets[i]["cktV52"])
        cur = cross_cands[bi]
        print(
            f"  v{vi} immediate onset-cross best: v52={cmets[bi]['cktV52']:.6f} | "
            f"{space.format_layout_summary(cur).split('|')[0].strip()}",
            flush=True,
        )

        for loop in range(3):
            prev = cpu.eval_state(space, cur)["cktV52"]
            gpu_wait_friendly(80)
            rg = solve_samecol_gpu_relabel(space, cpu, gpu, cur, FAM, top_k=64)
            total_evals += rg["exactChecks"]
            if rg["best"] is not None:
                gs = space.reorder_columns_first(rg["best"]["state"], FAM)
                if gs is not None and rg["best"]["metrics"]["cktV52"] < prev - 1e-10:
                    cur = gs
                    record(cur, rg["best"]["memory"], rg["best"]["metrics"], f"v{vi}_gpu_l{loop}")

            cur, cm, cmet, ev = exact_descent_samecol(space, cpu, cur, FAM, max_rounds=10)
            total_evals += ev
            record(cur, cm, cmet, f"v{vi}_desc_l{loop}")

            cur, cm, cmet, ev = two_root_exact_pass(space, cpu, cur, FAM, lambda m: m["cktV52"], max_passes=2)
            total_evals += ev
            record(cur, cm, cmet, f"v{vi}_2root_l{loop}")

            cur, cm, cmet, ev = coupled_root_key_and_merge_pass(space, cpu, cur, FAM, lambda m: m["cktV52"], max_passes=1)
            total_evals += ev
            record(cur, cm, cmet, f"v{vi}_rk_l{loop}")

            mst, mmem, mmet, mev = exhaustive_merge_topology_qaz7(space, cpu, cur)
            total_evals += mev
            if mmet["cktV52"] < cmet["cktV52"] - 1e-10:
                cur, cm, cmet = mst, mmem, mmet
                record(cur, cm, cmet, f"v{vi}_merge16k_l{loop}")

            ost, omem, omet, oev, _ = onset_coadapt_pass(space, cpu, gpu, cur, FAM, elite_onsets, lambda m: m["cktV52"])
            total_evals += oev
            if omet["cktV52"] < cmet["cktV52"] - 1e-10:
                cur, cm, cmet = ost, omem, omet
                record(cur, cm, cmet, f"v{vi}_onset_l{loop}")

            print(
                f"  v{vi} loop {loop+1}: v52={cmet['cktV52']:.6f} dbl={cmet['doubleScoreV52']:.6f} "
                f"M={cm['lower']}/{cm['guard']} zero={cm['zero']} wy={cm['wy']}",
                flush=True,
            )
            if cmet["cktV52"] >= prev - 1e-10:
                break

    # Final check on best_st: also test ALL zero=2 & zero=3 A/E/O splits if M_lower<=17!
    if best_mem["lower"] <= 17:
        split_cands = []
        fk0 = best_st["firstKeys"]
        aeo_keys = ["C", "R", "N", "F", "K", "L", "H", "J", "S", "M", "G", "B", "D", "Z", "X"]
        for ka in aeo_keys:
            for ke in aeo_keys:
                for ko in aeo_keys:
                    if ka == ke == ko:
                        continue
                    nfk = list(fk0)
                    nfk[space.atom_idx["zero-A"]] = ka
                    nfk[space.atom_idx["zero-E"]] = ke
                    nfk[space.atom_idx["zero-O"]] = ko
                    if len(set(nfk)) != 21:
                        continue
                    st = {"firstKeys": nfk, "groupKeys": best_st["groupKeys"], "partition": best_st["partition"]}
                    if is_admissible(valid_samecol_canonical(space, st, FAM)):
                        split_cands.append(st)
        if split_cands:
            smets = eval_chunked(space, cpu, split_cands)
            total_evals += len(split_cands)
            for st, met in zip(split_cands, smets):
                record(st, valid_samecol_canonical(space, st, FAM), met, "final_splitAEO")

    out = {
        "version": "samecol-2126-stage5c-qaz7-crossbasin-v1",
        "elapsedSeconds": time.monotonic() - t0,
        "totalExactEvals": total_evals,
        "previousQaz7Best": old_v52,
        "huandaoBaseline": base_v52,
        "improved": best_met["cktV52"] < old_v52 - 1e-10,
        "best": {
            "state": best_st,
            "memory": best_mem,
            "metrics": best_met,
            "summary": space.format_layout_summary(best_st),
        },
        "bestDouble": best_dbl,
        "bestM16": best_low_m,
    }
    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage5c-qaz7-crossbasin.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(
        f"\nSTAGE 5C COMPLETE in {out['elapsedSeconds']:.1f}s!\n"
        f"  Prev qaz7 = {old_v52:.6f} -> New qaz7 = {best_met['cktV52']:.6f} "
        f"(gain={best_met['cktV52']-old_v52:+.6f}, vs huandao={best_met['cktV52']-base_v52:+.6f})\n"
        f"  dbl={best_met['doubleScoreV52']:.6f} v51={best_met['cktV51']:.6f} "
        f"M={best_mem['lower']}/{best_mem['guard']} D={best_mem['D']} wy={best_mem['wy']} zero={best_mem['zero']}\n"
        f"  lp={best_met['leftPinkyPeak']*100:.2f}% rp={best_met['rightPinkyPeak']*100:.2f}% "
        f"home={best_met['minHome']*100:.2f}% mf={best_met['maxFingerPeak']*100:.2f}% sfb={best_met['charSFB']*100:.2f}%\n"
        f"  {space.format_layout_summary(best_st)}",
        flush=True,
    )


if __name__ == "__main__":
    main()
