"""Stage 5B: 32-Chain Completely Random Cold-Start Global Exploration on 7-Column `qaz7`.

Purpose:
  Stage 5A proved that around `qaz7_best_v52` (8.565553), neither 20,274 D<=2 onsets,
  nor all 16,464 Row-1 x Row-2 merge topologies, nor 2-root exact moves, nor 4-cycle warm SA
  improved upon 8.565553.
  To test whether a COMPLETELY DIFFERENT 18-root rhyme partition basin exists below 8.565553
  (without warm-starting near 8.565553), this script launches 32 fully random cold-start
  partitions + random merge topologies under top onsets, runs deep Coarse->Repair->Fine SA
  with periodic RTX 4060 GPU exhaustive qaz7 relabeling (60,480 perms/state in ~0.1s!),
  and finishes top distinct cold-start basins with exact descent + 2-root + 16,464 merge closure!
"""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path
import random
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from samecol_2126_common import (
    COLUMN_FAMILIES,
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
from samecol_2126_stage2c_sa import exact_descent_samecol, propose_state, valid_samecol_canonical
from samecol_2126_stage3_breakthrough import (
    coupled_root_key_and_merge_pass,
    eval_chunked,
    two_root_exact_pass,
)
from samecol_2126_stage5_qaz7_deep import exhaustive_merge_topology_qaz7

FAM = "qaz7"
COLS = COLUMN_FAMILIES[FAM]
REST_R0 = [k for k in TONE_REGIONS[0] if k not in {c[0] for c in COLS}]  # I, O, P
REST_R1 = [k for k in TONE_REGIONS[1] if k not in {c[1] for c in COLS}]  # K, L


def random_cold_qaz7_state(space: Toned2126Space, fk: list[str], rng: random.Random) -> dict:
    """Build a 100% random legal M<=18/21 qaz7 state (random 18-root partition + random merges)."""
    wy = sum(1 for i in space.wy_indices if fk[i] != space.home_key[i])
    d = sum(1 for i in space.ordinary_indices if fk[i] != space.home_key[i])
    zero = len({fk[i] for i in space.aeo_indices})
    max_rules = 18 - (8 + zero + d + wy)

    for _ in range(500):
        # Random partition of 18 roots into 10 non-empty groups with rules <= max_rules
        order = list(range(18))
        rng.shuffle(order)
        p = [0] * 18
        for g in range(10):
            p[order[g]] = g
        # Pick up to max_rules multi-root groups to receive the remaining 8 roots
        n_multi = rng.randint(2, min(max_rules, 8))
        multi_g = rng.sample(range(10), n_multi)
        for ri in order[10:]:
            p[ri] = rng.choice(multi_g)
        if sum(p.count(g) > 1 for g in range(10)) > max_rules:
            continue

        # Random legal qaz7 groupKeys
        r0_rest = list(REST_R0)
        rng.shuffle(r0_rest)
        r1_rest = list(REST_R1) + [rng.choice(TONE_REGIONS[1])]
        rng.shuffle(r1_rest)
        r2_rest = [rng.choice(TONE_REGIONS[2]) for _ in range(3)]
        gk = [
            [c[0] for c in COLS] + r0_rest,
            [c[1] for c in COLS] + r1_rest,
            [c[2] for c in COLS] + r2_rest,
        ]
        st = {"firstKeys": list(fk), "groupKeys": gk, "partition": p}
        mem = valid_samecol_canonical(space, st, FAM)
        if is_admissible(mem):
            return st
    raise RuntimeError("Failed to generate random cold qaz7 state")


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
    s5 = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage5-qaz7-deep.json").read_text(encoding="utf8")
    )
    anchor_st = s5["best"]["state"]
    anchor_v52 = s5["best"]["metrics"]["cktV52"]
    anchor_key = space.state_key(anchor_st)

    # Top diverse onsets from Stage 5A (80% chains use #1 k->R, p->S | zh->K, ch->V, sh->P, AEO->C;
    # 20% explore #2 k->C, p->S, #3 k->S, p->R, #4 zh->P, sh->K, #5 k->R, l->S low-rp!)
    top_fks = [w["state"]["firstKeys"] for w in s5["topOnsetBasins"][:6]]
    elite_onsets = list(top_fks)

    rng = random.Random(2026120199)
    n_chains = 32
    chains = []
    for c in range(n_chains):
        fk = top_fks[0] if c < 22 else top_fks[c % len(top_fks)]
        st = random_cold_qaz7_state(space, fk, rng)
        chains.append({"state": st, "mem": valid_samecol_canonical(space, st, FAM), "origin": c})

    # Immediately GPU-relabel all 32 cold random states (32 * 0.4s = ~13s!) to drop straight into good valleys!
    print(f"Launching 32 100%-random cold-start qaz7 chains (target to beat: {anchor_v52:.6f})...", flush=True)
    for ch in chains:
        gpu_wait_friendly(80)
        rg = solve_samecol_gpu_relabel(space, cpu, gpu, ch["state"], FAM, top_k=24)
        if rg["best"] is not None:
            gs = space.reorder_columns_first(rg["best"]["state"], FAM)
            if gs is not None:
                ch["state"] = gs
                ch["mem"] = rg["best"]["memory"]
                ch["met"] = rg["best"]["metrics"]
                ch["e"] = ch["met"]["cktV52"]
                continue
        ch["met"] = cpu.eval_state(space, ch["state"])
        ch["e"] = ch["met"]["cktV52"]

    best_st = copy.deepcopy(anchor_st)
    best_mem = valid_samecol_canonical(space, best_st, FAM)
    best_met = cpu.eval_state(space, best_st)
    best_cold = min(chains, key=lambda x: x["met"]["cktV52"])
    print(
        f"  Cold-start after initial GPU relabel ({time.monotonic()-t0:.1f}s): "
        f"best cold={best_cold['met']['cktV52']:.6f} (median={sorted(c['met']['cktV52'] for c in chains)[16]:.6f})",
        flush=True,
    )

    total_evals = 0
    distinct_elites: dict[str, dict] = {}

    def record(st, mem, met, tag):
        nonlocal best_st, best_mem, best_met
        if not (is_admissible(mem) and space.has_family(st, FAM)):
            return
        sk = space.state_key(st)
        if sk not in distinct_elites or met["cktV52"] < distinct_elites[sk]["metrics"]["cktV52"]:
            distinct_elites[sk] = {"state": copy.deepcopy(st), "memory": dict(mem), "metrics": dict(met), "tag": tag}
        if met["cktV52"] < best_met["cktV52"] - 1e-10:
            best_st = space.reorder_columns_first(st, FAM) or copy.deepcopy(st)
            best_mem = dict(mem)
            best_met = dict(met)
            print(
                f"  *** NEW GLOBAL qaz7 RECORD [{tag}] v52={met['cktV52']:.6f} "
                f"(vs old qaz7 {met['cktV52']-anchor_v52:+.6f}, vs huandao {met['cktV52']-base_v52:+.6f}) "
                f"dbl={met['doubleScoreV52']:.6f} v51={met['cktV51']:.6f} "
                f"M={mem['lower']}/{mem['guard']} D={mem['D']} wy={mem['wy']} zero={mem['zero']} "
                f"lp={met['leftPinkyPeak']*100:.2f}% rp={met['rightPinkyPeak']*100:.2f}% sfb={met['charSFB']*100:.2f}%",
                flush=True,
            )

    # 3 deep independent cold-start SA rounds (32 chains x 240 steps = 7,680 evals/round -> 23k evals total!)
    # IMPORTANT: NEVER overwrite chains with anchor_st so cold-start basins remain 100% independent!
    for rd in range(3):
        t_r = time.monotonic()
        steps = 240
        for step in range(steps):
            if step < 90:
                temp = 0.055 * (0.008 / 0.055) ** (step / 89)
                coarse = True
            elif step < 175:
                temp = 0.008 * (0.0008 / 0.008) ** ((step - 90) / 84)
                coarse = False
            else:
                temp = 0.0008 * (0.00004 / 0.0008) ** ((step - 175) / 64)
                coarse = False

            props, p_idx = [], []
            for idx, ch in enumerate(chains):
                pr = propose_state(space, ch["state"], FAM, rng, elite_onsets, coarse=coarse, allow_soft_m=False)
                if pr is not None:
                    props.append(pr)
                    p_idx.append(idx)
            if not props:
                continue
            pmets = cpu.eval_states(space, [pr[0] for pr in props])
            total_evals += len(props)
            for idx, (pst, pmem), pmet in zip(p_idx, props, pmets):
                record(pst, pmem, pmet, f"cold_sa_r{rd+1}")
                delta = pmet["cktV52"] - chains[idx]["e"]
                if delta <= 0.0 or rng.random() < math.exp(-delta / max(temp, 1e-9)):
                    chains[idx]["state"] = pst
                    chains[idx]["mem"] = pmem
                    chains[idx]["met"] = pmet
                    chains[idx]["e"] = pmet["cktV52"]

        # End of round: RTX 4060 GPU exhaustive qaz7 relabeling on top 8 distinct cold chains + exact descent on top 4!
        gpu_wait_friendly(80)
        ranked = sorted(chains, key=lambda x: x["met"]["cktV52"])
        seen_r = set()
        gpu_done = 0
        for ch in ranked:
            sk = space.state_key(ch["state"])
            if sk in seen_r:
                continue
            seen_r.add(sk)
            rg = solve_samecol_gpu_relabel(space, cpu, gpu, ch["state"], FAM, top_k=48)
            total_evals += rg["exactChecks"]
            if rg["best"] is not None:
                gs = space.reorder_columns_first(rg["best"]["state"], FAM)
                if gs is not None and rg["best"]["metrics"]["cktV52"] < ch["met"]["cktV52"]:
                    ch["state"] = gs
                    ch["mem"] = rg["best"]["memory"]
                    ch["met"] = rg["best"]["metrics"]
                    ch["e"] = ch["met"]["cktV52"]
                    record(gs, ch["mem"], ch["met"], f"cold_gpu_r{rd+1}")
            gpu_done += 1
            if gpu_done >= 8:
                break

        ranked = sorted(chains, key=lambda x: x["met"]["cktV52"])
        for ch in ranked[:4]:
            dst, dmem, dmet, dev = exact_descent_samecol(space, cpu, ch["state"], FAM, max_rounds=8)
            total_evals += dev
            ch["state"], ch["mem"], ch["met"], ch["e"] = dst, dmem, dmet, dmet["cktV52"]
            record(dst, dmem, dmet, f"cold_desc_r{rd+1}")

        top5 = [c["met"]["cktV52"] for c in sorted(chains, key=lambda x: x["met"]["cktV52"])[:5]]
        print(
            f"  [Cold Round {rd+1}/3] ({time.monotonic()-t_r:.1f}s) top5 cold = {[round(x, 6) for x in top5]} | "
            f"global best = {best_met['cktV52']:.6f}",
            flush=True,
        )

    # Full exact closure (2-root + coupled root-key + 16,464 merges) on top 3 DISTINCT cold-start valleys!
    print("\n=== Full Exact Closure on Top 3 Distinct Cold-Start Basins ===", flush=True)
    cold_elites = sorted(distinct_elites.values(), key=lambda x: x["metrics"]["cktV52"])
    top_valleys = []
    seen_part = set()
    for item in cold_elites:
        part_sig = (tuple(item["state"]["firstKeys"]), tuple(sorted(
            tuple(sorted(ri for ri in range(18) if item["state"]["partition"][ri] == g))
            for g in range(10)
        )))
        if part_sig in seen_part:
            continue
        seen_part.add(part_sig)
        top_valleys.append(item)
        if len(top_valleys) >= 3:
            break

    valley_summaries = []
    for vi, item in enumerate(top_valleys):
        cur = item["state"]
        for _loop in range(2):
            prev = cpu.eval_state(space, cur)["cktV52"]
            cur, cm, cmet, ev = exact_descent_samecol(space, cpu, cur, FAM, max_rounds=8)
            total_evals += ev
            record(cur, cm, cmet, f"valley{vi}_desc")
            cur, cm, cmet, ev = two_root_exact_pass(space, cpu, cur, FAM, lambda m: m["cktV52"], max_passes=1)
            total_evals += ev
            record(cur, cm, cmet, f"valley{vi}_2root")
            cur, cm, cmet, ev = coupled_root_key_and_merge_pass(space, cpu, cur, FAM, lambda m: m["cktV52"], max_passes=1)
            total_evals += ev
            record(cur, cm, cmet, f"valley{vi}_rk")
            rg = solve_samecol_gpu_relabel(space, cpu, gpu, cur, FAM, top_k=64)
            total_evals += rg["exactChecks"]
            if rg["best"] is not None:
                gs = space.reorder_columns_first(rg["best"]["state"], FAM)
                if gs is not None and rg["best"]["metrics"]["cktV52"] < cmet["cktV52"] - 1e-10:
                    cur, cm, cmet = gs, rg["best"]["memory"], rg["best"]["metrics"]
                    record(cur, cm, cmet, f"valley{vi}_gpu")
            if cmet["cktV52"] >= prev - 1e-10:
                break
        # 16,464 exhaustive merge check on the converged valley!
        mst, mmem, mmet, mev = exhaustive_merge_topology_qaz7(space, cpu, cur)
        total_evals += mev
        record(mst, mmem, mmet, f"valley{vi}_merge16k")
        if mmet["cktV52"] < cmet["cktV52"] - 1e-10:
            cur, cm, cmet = mst, mmem, mmet
            cur, cm, cmet, ev = exact_descent_samecol(space, cpu, cur, FAM, max_rounds=8)
            total_evals += ev
            record(cur, cm, cmet, f"valley{vi}_final")

        same_as_old = (space.state_key(cur) == anchor_key)
        valley_summaries.append(
            {
                "valley": vi,
                "sameAsPreviousBest": same_as_old,
                "state": cur,
                "memory": cm,
                "metrics": cmet,
                "summary": space.format_layout_summary(cur),
            }
        )
        print(
            f"  Valley #{vi} (sameAsOld={same_as_old}): v52={cmet['cktV52']:.6f} "
            f"(vs old {cmet['cktV52']-anchor_v52:+.6f}) dbl={cmet['doubleScoreV52']:.6f} "
            f"v51={cmet['cktV51']:.6f} M={cm['lower']}/{cm['guard']} "
            f"lp={cmet['leftPinkyPeak']*100:.2f}% rp={cmet['rightPinkyPeak']*100:.2f}% sfb={cmet['charSFB']*100:.2f}%\n"
            f"    {space.format_layout_summary(cur)}",
            flush=True,
        )

    out = {
        "version": "samecol-2126-stage5b-qaz7-coldstart-v1",
        "elapsedSeconds": time.monotonic() - t0,
        "totalExactEvals": total_evals,
        "previousQaz7Best": anchor_v52,
        "huandaoBaseline": base_v52,
        "improved": best_met["cktV52"] < anchor_v52 - 1e-10,
        "best": {
            "state": best_st,
            "memory": best_mem,
            "metrics": best_met,
            "summary": space.format_layout_summary(best_st),
        },
        "topColdValleys": valley_summaries,
    }
    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage5b-qaz7-coldstart.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(
        f"\nSTAGE 5B COLD-START COMPLETE in {out['elapsedSeconds']:.1f}s! "
        f"improved={out['improved']} | global qaz7 = {best_met['cktV52']:.6f} "
        f"(vs huandao {best_met['cktV52']-base_v52:+.6f})",
        flush=True,
    )


if __name__ == "__main__":
    main()
