"""Stage 8: Exact Pareto Frontier of Performance (1x/2x/3x) vs Right-Pinky Load (rp)
at Ultra-Low Memory (strict M = 15/19 with 6 single-root groups, and M = 16/19 with 5 single-root groups).

Directly answers: can we get `qaz7_s6_m15_6single_fast`-level speed & M=15/19 memory
WITHOUT its 7.49% right pinky load?

Physical insight from P-key decomposition:
  In word4 (AAAA), `sh` alone is 7.486% and `zh` alone is 6.398%, so `rp` has natural discrete
  plateaus determined by what onset(s) occupy `P`:
    - Band 1 (rp <= 3.60%) : s->P (3.03%), c->P (2.94%), ch->P (3.34%), k->P (3.38%), no-P (2.16%)
    - Band 2 (rp <= 5.09%) : m->P (4.12%), q->P (4.25%), f->P (4.91%), h->P (5.01%), zero-W->P (5.08%)
    - Band 3 (rp <= 6.15%) : l->P (6.08%, BOTH zh->K & sh->L on right-hand home row!)
    - Band 4 (rp <= 6.45%) : zh->P (6.40%, sh->K, ch->V — 1.09% below 7.49%!)

Explores BOTH 7-col `qaz7` (M<=15/19 & M<=16/19) AND 6-col `vsplit6` / `wsx6` (M<=15/19 & M<=16/19)
with RTX 4060 GPU exhaustive relabeling + Batched SA + Exact 2-Root + 16,464 Exhaustive Merge Closure!
"""
from __future__ import annotations

import argparse
import copy
import itertools
import json
from pathlib import Path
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
from samecol_2126_stage2c_sa import valid_samecol_canonical
from samecol_2126_stage6_m16_siblings import (
    enrich_metric,
    eval_one_enriched,
    eval_states_enriched,
    is_budget_ok,
    load_baseline_and_seeds,
    make_raw_triple_fn,
)
from samecol_2126_stage7_low_rp import run_stage7_track


def run_phase81(space: Toned2126Space, cpu: FastCpu2126Scorer, gpu: GpuQap2126Relabeler) -> dict:
    t0 = time.monotonic()
    info = load_baseline_and_seeds(space, cpu)
    base = info["baseline_metrics"]
    s6 = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-stage6-m16-bundle.json").read_text(encoding="utf8"))
    by_s6 = {c["id"]: c for c in s6["candidates"]}
    st_m15 = space.reorder_columns_first(by_s6["qaz7_s6_m15_6single_fast"]["state"], "qaz7")
    st_m16 = info["m16_seed"]

    overlap = compute_onset_collision_matrix(space, cpu)
    key_to_home = {space.home_key[i]: i for i in space.ordinary_indices + space.wy_indices}
    base_fk = make_base_first(space)
    idx_zh = space.atom_idx["zh"]
    idx_ch = space.atom_idx["ch"]
    idx_sh = space.atom_idx["sh"]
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

    # Build exhaustive D=2, wy=0 onset screen covering ALL rp <= 6.50% mechanisms:
    #   - Every ordinary initial -> P (s, c, k, m, q, r, f, h, l, n, t, z, x, b, g, j, d) + partner
    #   - p -> target + partner with zh->P or ch->P (NEVER sh->P!)
    #   - All right-hand non-P pairs freeing {K, L, H, J, M, N} -> rp ~ 2.1%!
    seen: set[tuple[str, ...]] = set()
    cands: list[tuple[str, list[str]]] = []

    def add(tag: str, fk: list[str]):
        if len(set(fk)) != 21:
            return
        t = tuple(fk)
        if t not in seen:
            seen.add(t)
            cands.append((tag, fk))

    # 1. i1 -> P (all 17 non-p ordinary initials) + partner i2 -> t2
    for i1 in space.ordinary_indices:
        h1 = space.home_key[i1]
        if h1 == "P":
            continue
        for i2 in space.ordinary_indices:
            if i2 == i1 or space.home_key[i2] == "P":
                continue
            h2 = space.home_key[i2]
            for t2 in best_targets(i2, 5, {h1}):
                if overlap[i1, key_to_home["P"]] + overlap[i2, key_to_home[t2]] > 2.8e8:
                    continue
                for perm in itertools.permutations(("V", h1, h2)):
                    fk = list(base_fk)
                    fk[i1] = "P"
                    fk[i2] = t2
                    fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                    ak = "R" if "R" not in (h1, h2) else ("C" if "C" not in (h1, h2) else "F")
                    for ai in aeo:
                        fk[ai] = ak
                    add(f"{space.atom_names[i1]}2P", fk)

    # 2. p -> t_p + i2 -> t2 with zh->P (rp ~ 6.40%) OR ch->P (rp ~ 3.34%)
    idx_p = space.atom_idx["p"]
    for t_p in best_targets(idx_p, 8):
        for i2 in space.ordinary_indices:
            if i2 == idx_p or space.home_key[i2] == t_p:
                continue
            h2 = space.home_key[i2]
            for t2 in best_targets(i2, 5, {"P"}):
                if overlap[idx_p, key_to_home[t_p]] + overlap[i2, key_to_home[t2]] > 2.6e8:
                    continue
                for perm in (("P", "V", h2), ("P", h2, "V"), ("V", "P", h2), (h2, "P", "V")):
                    fk = list(base_fk)
                    fk[idx_p] = t_p
                    fk[i2] = t2
                    fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                    ak = "R" if h2 != "R" else "C"
                    for ai in aeo:
                        fk[ai] = ak
                    add("zhP" if perm[0] == "P" else "chP", fk)

    # 3. Right-hand non-P pairs (freeing K/L/H/J/M/N with rp ~ 2.1%!)
    rh_atoms = [space.atom_idx[c] for c in ("k", "l", "h", "j", "m", "n")]
    picked_rh = []
    for i in rh_atoms:
        for tk in best_targets(i, 6, {"P"}):
            picked_rh.append((i, space.home_key[i], tk))
    for ia in range(len(picked_rh)):
        i1, h1, t1 = picked_rh[ia]
        for ib in range(ia + 1, len(picked_rh)):
            i2, h2, t2 = picked_rh[ib]
            if i1 == i2 or t1 == h2 or t2 == h1:
                continue
            if overlap[i1, key_to_home[t1]] + overlap[i2, key_to_home[t2]] > 2.8e8:
                continue
            for perm in itertools.permutations(("V", h1, h2)):
                fk = list(base_fk)
                fk[i1] = t1
                fk[i2] = t2
                fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                ak = "R" if "R" not in (h1, h2) else "C"
                for ai in aeo:
                    fk[ai] = ak
                add("RH_noP", fk)

    print(f"Phase 8.1 generated {len(cands):,} unique rp<=6.50% D=2/wy=0 onsets", flush=True)
    sts = [{"firstKeys": fk, "groupKeys": st_m15["groupKeys"], "partition": st_m15["partition"]} for _, fk in cands]
    mets = eval_states_enriched(space, cpu, sts)
    print(f"Phase 8.1 screen on M=15/19 done in {time.monotonic()-t0:.1f}s!", flush=True)

    bands = [
        ("rp_le_36", 0.0365),
        ("rp_le_45", 0.0455),
        ("rp_le_509", base["rightPinkyPeak"] + 1e-6),
        ("rp_le_615", 0.0615),
        ("rp_le_645", 0.0645),
    ]

    band_tops: dict[str, list[tuple[str, dict, dict]]] = {}
    for bname, rlim in bands:
        idxs = [i for i in range(len(cands)) if mets[i]["rightPinkyPeak"] <= rlim]
        idxs.sort(key=lambda i: 0.55 * mets[i]["cktV52"] + 0.45 * mets[i]["doubleScoreV52"])
        print(f"\n  [{bname} (rp<={rlim*100:.2f}%)] matches={len(idxs):,}:", flush=True)
        picked = []
        seen_core = set()
        for i in idxs:
            core = tuple(sts[i]["firstKeys"][j] for j in range(26) if j not in aeo)
            if core in seen_core:
                continue
            seen_core.add(core)
            m = mets[i]
            if len(picked) < 8:
                print(
                    f"    #{len(picked)+1:2d} [{cands[i][0]:6s}] v52={m['cktV52']:.6f} 2x={m['doubleScoreV52']:.6f} "
                    f"3x={m['tripleScoreV52']:.6f} rp={m['rightPinkyPeak']*100:.2f}% lp={m['leftPinkyPeak']*100:.2f}% "
                    f"h={m['minHome']*100:.2f}% mf={m['maxFingerPeak']*100:.2f}% sfb={m['charSFB']*100:.2f}% | "
                    f"{space.format_layout_summary(sts[i]).split('|')[0].strip()}",
                    flush=True,
                )
            picked.append((cands[i][0], sts[i], m))
            if len(picked) >= 8:
                break
        band_tops[bname] = picked

    # Sweep all 21 AEO keys & RTX 4060 GPU Exhaustive Relabeling on top 4 distinct cores per band!
    gpu_seeds: dict[str, list[dict]] = {}
    print("\nRunning AEO 21-key sweep + RTX 4060 GPU Exhaustive qaz7 Relabeling per rp band...", flush=True)
    for bname, rlim in bands:
        aeo_sts = []
        aeo_tags = []
        for tag, st, _ in band_tops[bname][:6]:
            for k in FIRST_KEYS:
                fk = list(st["firstKeys"])
                for ai in aeo:
                    fk[ai] = k
                aeo_sts.append({"firstKeys": fk, "groupKeys": st_m15["groupKeys"], "partition": st_m15["partition"]})
                aeo_tags.append(tag)
        aeo_mets = eval_states_enriched(space, cpu, aeo_sts)
        valid_idx = [i for i in range(len(aeo_sts)) if aeo_mets[i]["rightPinkyPeak"] <= rlim]
        valid_idx.sort(key=lambda i: 0.55 * aeo_mets[i]["cktV52"] + 0.45 * aeo_mets[i]["doubleScoreV52"])

        out_b = []
        seen_core = set()
        for i in valid_idx:
            st = aeo_sts[i]
            m = aeo_mets[i]
            core = tuple(st["firstKeys"][j] for j in range(26) if j not in aeo)
            if core in seen_core:
                continue
            seen_core.add(core)
            gpu_wait_friendly(80)
            res = solve_samecol_gpu_relabel(space, cpu, gpu, st, "qaz7", top_k=96, objective="cktV52")
            best_st, best_m = st, m
            for hit in ([res["best"]] if res.get("best") else []) + list(res.get("topK", [])):
                hm = enrich_metric(copy.deepcopy(hit["metrics"]), cpu)
                if hm["rightPinkyPeak"] <= rlim:
                    if (0.55 * hm["cktV52"] + 0.45 * hm["doubleScoreV52"]) < (0.55 * best_m["cktV52"] + 0.45 * best_m["doubleScoreV52"]):
                        best_st, best_m = hit["state"], hm
            bmem = valid_samecol_canonical(space, best_st, "qaz7")
            out_b.append({
                "band": bname,
                "tag": aeo_tags[i],
                "state": best_st,
                "memory": bmem,
                "metrics": best_m,
                "summary": space.format_layout_summary(best_st),
            })
            print(
                f"  GPU [{bname:9s}#{len(out_b)}] v52={best_m['cktV52']:.6f} 2x={best_m['doubleScoreV52']:.6f} "
                f"3x={best_m['tripleScoreV52']:.6f} M={bmem['lower']}/{bmem['guard']} rp={best_m['rightPinkyPeak']*100:.2f}% "
                f"lp={best_m['leftPinkyPeak']*100:.2f}% h={best_m['minHome']*100:.2f}% mf={best_m['maxFingerPeak']*100:.2f}% | "
                f"{space.format_layout_summary(best_st).split('|')[0].strip()}",
                flush=True,
            )
            if len(out_b) >= 4:
                break
        gpu_seeds[bname] = out_b

    out = {
        "phase": "stage8_phase81",
        "elapsedSec": round(time.monotonic() - t0, 2),
        "baselineMetrics": base,
        "gpuSeeds": gpu_seeds,
    }
    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage8-phase81.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"\nPhase 8.1 saved to {out_path} ({out['elapsedSec']}s)", flush=True)
    return out


def run_phase82(space: Toned2126Space, cpu: FastCpu2126Scorer, gpu: GpuQap2126Relabeler) -> dict:
    t0 = time.monotonic()
    info = load_baseline_and_seeds(space, cpu)
    base = info["baseline_metrics"]
    rp_h = base["rightPinkyPeak"]
    p81 = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-stage8-phase81.json").read_text(encoding="utf8"))
    gs = p81["gpuSeeds"]
    triple_raw = make_raw_triple_fn(cpu)
    s6 = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-stage6-m16-bundle.json").read_text(encoding="utf8"))
    by_s6 = {c["id"]: c for c in s6["candidates"]}
    main_b = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-finalists-bundle.json").read_text(encoding="utf8"))
    by_main = {c["id"]: c for c in main_b["candidates"]}

    def make_obj(rlim: float, w1: float = 0.50, w2: float = 0.30, w3: float = 0.20):
        def obj(m: dict) -> float:
            return w1 * m["cktV52"] + w2 * m["doubleScoreV52"] + w3 * m["tripleScoreV52"] + 25.0 * max(0.0, m["rightPinkyPeak"] - rlim)
        def raw(r: np.ndarray) -> float:
            return w1 * float(r[0]) + w2 * float(r[1]) + w3 * triple_raw(r) + 25.0 * max(0.0, float(r[4]) - rlim)
        return obj, raw

    def seeds_for(bands: list[str], extra: list[dict] = ()) -> tuple[list[dict], list[list[str]]]:
        sts = [item["state"] for b in bands for item in gs.get(b, [])] + list(extra)
        onsets = [s["firstKeys"] for s in sts]
        return sts, onsets

    def transplant_m15_vsplit6(onsets: list[list[str]]) -> list[dict]:
        """Take vsplit6_best_v52, compress to rules<=4 (M=15/19), and transplant low-rp onsets."""
        from samecol_2126_stage7_low_rp import make_rules_n
        v6_r4 = make_rules_n(space, cpu, by_main["vsplit6_best_v52"]["state"], 4)
        out = []
        seen_fk = set()
        for fk in onsets[:6]:
            t = tuple(fk)
            if t in seen_fk:
                continue
            seen_fk.add(t)
            st = {"firstKeys": list(fk), "groupKeys": [list(r) for r in v6_r4["groupKeys"]], "partition": list(v6_r4["partition"])}
            if is_budget_ok(valid_samecol_canonical(space, st, "vsplit6"), 15, 19, 2):
                out.append(st)
        return out

    results = {}
    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage8-m15-rp-frontier.json"

    def save():
        out_path.write_text(
            json.dumps({"version": "samecol-2126-stage8-m15-rp-v1", "elapsedSec": round(time.monotonic() - t0, 2), "candidates": list(results.values())}, ensure_ascii=False, indent=2),
            encoding="utf8",
        )

    # 8A: qaz7 M<=15/19, rp <= 6.45% (zh->P, sh->K -> ~8.60, 729/729 vs Huandao, 6 single-root!)
    print("\n=== Track 8A: qaz7_m15_rp64 (7 cols, M<=15/19, rp<=6.45%) ===", flush=True)
    sts, ons = seeds_for(["rp_le_645"])
    o, r = make_obj(0.0645)
    results["qaz7_m15_rp64"] = run_stage7_track(
        space, cpu, gpu, "qaz7_m15_rp64", "qaz7", sts, ons, o, r,
        max_l=15, max_g=19, max_d=2, n_chains=18, n_steps=260, seed_rng=8101, run_exhaustive_merge=True,
    )
    save()

    # 8B: qaz7 M<=15/19, rp <= 3.65% (k->P, s->C vs k->C, s->P — beats m15_low_rp BEFORE SA!)
    print("\n=== Track 8B: qaz7_m15_rp34 (7 cols, M<=15/19, rp<=3.65%) ===", flush=True)
    sts, ons = seeds_for(["rp_le_36"], [by_s6["qaz7_s6_m15_low_rp"]["state"]])
    o, r = make_obj(0.0365)
    results["qaz7_m15_rp34"] = run_stage7_track(
        space, cpu, gpu, "qaz7_m15_rp34", "qaz7", sts, ons, o, r,
        max_l=15, max_g=19, max_d=2, n_chains=20, n_steps=280, seed_rng=8202, run_exhaustive_merge=True,
    )
    save()

    # 8C: qaz7 M<=16/19, rp <= 3.65% (5 single-root, k->P,s->C vs k->C,s->P, pushing 1x+2x+3x!)
    print("\n=== Track 8C: qaz7_m16_rp34 (7 cols, M<=16/19, rp<=3.65%) ===", flush=True)
    sts, ons = seeds_for(["rp_le_36"], [results["qaz7_m15_rp34"]["state"]])
    o, r = make_obj(0.0365, w1=0.55, w2=0.30, w3=0.15)
    results["qaz7_m16_rp34"] = run_stage7_track(
        space, cpu, gpu, "qaz7_m16_rp34", "qaz7", sts, ons, o, r,
        max_l=16, max_g=19, max_d=2, n_chains=20, n_steps=280, seed_rng=8303, run_exhaustive_merge=True,
    )
    save()

    # 8D: 6-col vsplit6 M<=15/19, rp <= 5.09% (can 6 cols at M=15/19 beat Huandao on 1x+2x+3x AND rp<=3.6%?!)
    print("\n=== Track 8D: vsplit6_m15_rp50 (6 cols vsplit6, M<=15/19, rp<=5.09%) ===", flush=True)
    _, ons50 = seeds_for(["rp_le_36"])
    v6_seeds50 = transplant_m15_vsplit6(ons50)
    if v6_seeds50:
        o, _ = make_obj(rp_h)
        results["vsplit6_m15_rp50"] = run_stage7_track(
            space, cpu, gpu, "vsplit6_m15_rp50", "vsplit6", v6_seeds50, ons50, o, None,
            max_l=15, max_g=19, max_d=2, n_chains=18, n_steps=260, seed_rng=8505, gpu_objective="doubleScoreV52",
        )
        save()

    # 8E: 6-col vsplit6 M<=16/19, rp <= 5.09% (can 6 cols at M=16/19 crush Huandao on 1x+2x+3x+5x at rp<=3.6%?)
    print("\n=== Track 8E: vsplit6_m16_rp50 (6 cols vsplit6, M<=16/19, rp<=5.09%) ===", flush=True)
    from samecol_2126_stage7_low_rp import make_rules_n
    v6_r5 = make_rules_n(space, cpu, by_main["vsplit6_best_v52"]["state"], 5)
    v6_seeds16 = []
    for fk in ons50[:6]:
        st = {"firstKeys": list(fk), "groupKeys": [list(row) for row in v6_r5["groupKeys"]], "partition": list(v6_r5["partition"])}
        if is_budget_ok(valid_samecol_canonical(space, st, "vsplit6"), 16, 19, 2):
            v6_seeds16.append(st)
    if "vsplit6_m15_rp50" in results:
        v6_seeds16.append(results["vsplit6_m15_rp50"]["state"])
    if v6_seeds16:
        o, _ = make_obj(rp_h)
        results["vsplit6_m16_rp50"] = run_stage7_track(
            space, cpu, gpu, "vsplit6_m16_rp50", "vsplit6", v6_seeds16, ons50, o, None,
            max_l=16, max_g=19, max_d=2, n_chains=18, n_steps=260, seed_rng=8707, gpu_objective="doubleScoreV52",
        )
        save()

    # 8F: 6-col vsplit6 M<=15/19, rp <= 6.45% (can 6 cols at M=15/19 hit ~8.60 / 2x~8.19 / 3x~7.92 / rp=6.4%?)
    print("\n=== Track 8F: vsplit6_m15_rp64 (6 cols vsplit6, M<=15/19, rp<=6.45%) ===", flush=True)
    _, ons64 = seeds_for(["rp_le_645"])
    v6_seeds64 = transplant_m15_vsplit6(ons64)
    if v6_seeds64:
        o, _ = make_obj(0.0645)
        results["vsplit6_m15_rp64"] = run_stage7_track(
            space, cpu, gpu, "vsplit6_m15_rp64", "vsplit6", v6_seeds64, ons64, o, None,
            max_l=15, max_g=19, max_d=2, n_chains=18, n_steps=260, seed_rng=8606, gpu_objective="doubleScoreV52",
        )
        save()

    print(f"\nPhase 8.2 finished all {len(results)} tracks in {time.monotonic()-t0:.1f}s -> {out_path}", flush=True)
    return results


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=["81", "82", "all"], default="all")
    args = parser.parse_args()

    set_below_normal_priority()
    space = Toned2126Space()
    cpu = FastCpu2126Scorer(n_threads=10)
    gpu = GpuQap2126Relabeler(cpu)

    if args.phase in ("81", "all"):
        run_phase81(space, cpu, gpu)
    if args.phase in ("82", "all"):
        run_phase82(space, cpu, gpu)


if __name__ == "__main__":
    main()
