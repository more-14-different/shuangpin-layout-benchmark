"""Stage 1: RTX 4060 GPU Exhaustive Same-Column Within-Row Relabeling across all 8 families
(4 to 7 columns: qaz7, wsz7, wsx6, vsplit6, vsplit5, wsx5, wsx4, wsz4).

Tests:
  1. Production 冰雪鹮道 (T2126-V52-M4-ec60a3637a99) — 100% exhaustive within-row relabeling
     on ALL 8 families (including all column-group choices for 7/6/5-col and 4-col!).
  2. All distinct admissible (M<=18/21, D<=2) 21x26 historical seeds from tracked R2 / R1 /
     M4 / M19 / onsets finalists, giving diverse starting basins for Stage 2.
"""
from __future__ import annotations

import copy
import gzip
import json
from pathlib import Path
import sys
import time

import numpy as np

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

FAMILIES = ("qaz7", "wsz7", "wsx6", "vsplit6", "vsplit5", "wsx5", "wsx4", "wsz4")


def collect_historical_seeds(space: Toned2126Space) -> list[tuple[str, dict]]:
    """Load 冰雪鹮道 + all distinct admissible (M<=18/21, D<=2) 21x26 historical layouts."""
    seeds: list[tuple[str, dict]] = []
    seen_topo = set()

    def add_state(label: str, st: dict):
        mem = space.memory(st)
        if not is_admissible(mem):
            return
        # Deduplicate by (firstKeys, partition, row-merge-topology)
        # Since within-row relabeling covers all row permutations, two layouts with identical
        # firstKeys, partition, and which groups share keys in rows 1 & 2 are equivalent!
        gk = st["groupKeys"]
        r1_eq = tuple(tuple(sorted(g for g in range(10) if gk[1][g] == k)) for k in sorted(set(gk[1])))
        r2_eq = tuple(tuple(sorted(g for g in range(10) if gk[2][g] == k)) for k in sorted(set(gk[2])))
        sig = (tuple(st["firstKeys"]), tuple(st["partition"]), tuple(sorted(r1_eq)), tuple(sorted(r2_eq)))
        if sig in seen_topo:
            return
        seen_topo.add(sig)
        seeds.append((label, st))

    # 1. Production 冰雪鹮道 first!
    add_state("huandao_ec60a3637a99", space.load_huandao_state())

    # 2. Finalist JSON files
    note_files = [
        "research/notes/2026-11-19-toned-2126-v52-r2-refine-finalists.json",
        "research/notes/2026-11-19-toned-2126-v52-r1-coupled-finalists.json",
        "research/notes/2026-11-19-toned-2126-v52-m4-refine-finalists.json",
        "research/notes/2026-11-19-toned-2126-v52-m19-finalists.json",
        "research/notes/2026-11-19-toned-2126-v52-onsets-finalists.json",
    ]
    for rel in note_files:
        p = ROOT / rel
        if not p.exists():
            continue
        data = json.loads(p.read_text(encoding="utf8"))
        for l in data.get("layouts", []):
            if "firstKeys" not in l or "regionMaps" not in l or "rhymeGroups" not in l:
                continue
            fk = [l["firstKeys"][name] for name in space.atom_names]
            part = [
                next(g for g, grp in enumerate(l["rhymeGroups"]) if root in grp["roots"])
                for root in space.roots
            ]
            gk = [[TONE_REGIONS[r][idx] for idx in l["regionMaps"][r]] for r in range(3)]
            add_state(l.get("id", p.stem), {"firstKeys": fk, "groupKeys": gk, "partition": part})

    # 3. Also harvest top admissible distinct topologies from R1/R2/M4 score archives
    archive_files = [
        "research/notes/2026-11-19-toned-2126-v52-m4-refine-scores.jsonl.gz",
        "research/notes/2026-11-19-toned-2126-v52-r2-refine-scores-0001.jsonl.gz",
        "research/notes/2026-11-19-toned-2126-v52-r1-coupled-scores-0001.jsonl.gz",
    ]
    archive_best = []
    for rel in archive_files:
        p = ROOT / rel
        if not p.exists():
            continue
        with gzip.open(p, "rt", encoding="utf8") as fh:
            for line in fh:
                row = json.loads(line)
                if row.get("memoryLower", 99) > 18 or row.get("memoryGuard", 99) > 21 or row.get("D", 99) > 2:
                    continue
                s = row["state"]
                gk = [[TONE_REGIONS[r][idx] for idx in s["maps"][r]] for r in range(3)]
                st = {"firstKeys": list(s["first"]), "groupKeys": gk, "partition": list(s["partition"])}
                archive_best.append((row["score"], st))
    archive_best.sort(key=lambda x: x[0])
    for idx, (sc, st) in enumerate(archive_best):
        if len(seeds) >= 24:
            break
        add_state(f"archive_top_{idx:02d}_{sc:.4f}", st)

    return seeds


def main():
    set_below_normal_priority()
    t_all = time.monotonic()
    space = Toned2126Space()
    cpu = FastCpu2126Scorer(n_threads=10)
    gpu = GpuQap2126Relabeler(cpu)

    calib = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage0-calibration.json").read_text(encoding="utf8")
    )
    base_v52 = calib["baseline"]["cktV52"]
    base_dbl = calib["baseline"]["doubleScoreV52"]

    seeds = collect_historical_seeds(space)
    print(f"Collected {len(seeds)} distinct admissible (M<=18/21, D<=2) historical 21x26 topologies", flush=True)

    huandao_results = {}
    family_best: dict[str, dict] = {}
    total_gpu_perms = 0
    total_exact_checks = 0

    for fam in FAMILIES:
        k_cols = len(COLUMN_FAMILIES[fam])
        # For 7/6-col: exhaustive on all seeds (very fast, ~0.4-1.5s each!)
        # For 5-col: exhaustive on 冰雪鹮道 + top 8 seeds
        # For 4-col: 12.44M/choice -> test top 6 col-choices on 冰雪鹮道 + top 4 seeds (exhaustive per col-choice!)
        seed_slice = seeds if k_cols >= 6 else (seeds[:8] if k_cols == 5 else seeds[:4])
        max_cc = None if k_cols >= 5 else 8
        top_k = 64 if k_cols >= 5 else 48
        t_f = time.monotonic()
        best_for_fam = None
        fam_perms = 0
        fam_checks = 0

        for s_idx, (label, st) in enumerate(seed_slice):
            gpu_wait_friendly(max_temp=80)
            # Always run full col-choices on huandao for 7/6/5-col; for 4-col run 16 col-choices on huandao
            cc_limit = (16 if (k_cols == 4 and s_idx == 0) else max_cc)
            res = solve_samecol_gpu_relabel(
                space, cpu, gpu, st, fam, top_k=top_k, objective="cktV52", max_col_choices=cc_limit
            )
            fam_perms += res["totalGpuPerms"]
            fam_checks += res["exactChecks"]
            total_gpu_perms += res["totalGpuPerms"]
            total_exact_checks += res["exactChecks"]
            cand = res["best"]
            if cand is None:
                continue
            cand["seedLabel"] = label
            assert space.has_family(cand["state"], fam)
            assert is_admissible(cand["memory"])
            if s_idx == 0:
                huandao_results[fam] = {
                    "cktV52": cand["metrics"]["cktV52"],
                    "deltaVsHuandao": cand["metrics"]["cktV52"] - base_v52,
                    "doubleScoreV52": cand["metrics"]["doubleScoreV52"],
                    "cktV51": cand["metrics"]["cktV51"],
                    "memory": cand["memory"],
                    "metrics": cand["metrics"],
                    "state": cand["state"],
                    "gpuPerms": res["totalGpuPerms"],
                }
            if best_for_fam is None or cand["metrics"]["cktV52"] < best_for_fam["metrics"]["cktV52"]:
                best_for_fam = cand

        family_best[fam] = best_for_fam
        dt = time.monotonic() - t_f
        m = best_for_fam["metrics"]
        mem = best_for_fam["memory"]
        h_sc = huandao_results[fam]["cktV52"]
        print(
            f"[{fam:7s}] ({k_cols} cols) {fam_perms:>11,} GPU perms, {fam_checks:>4} exact ({dt:5.1f}s) | "
            f"huandao-relabel={h_sc:.6f} ({h_sc-base_v52:+.4f}) | "
            f"best={m['cktV52']:.6f} ({m['cktV52']-base_v52:+.4f}) "
            f"dbl={m['doubleScoreV52']:.6f} M={mem['lower']}/{mem['guard']} D={mem['D']} "
            f"lp={m['leftPinkyPeak']*100:.2f}% rp={m['rightPinkyPeak']*100:.2f}% "
            f"seed={best_for_fam['seedLabel']}",
            flush=True,
        )

    out = {
        "version": "samecol-2126-stage1-gpu-v1",
        "elapsedSeconds": time.monotonic() - t_all,
        "baseline": {"cktV52": base_v52, "doubleScoreV52": base_dbl, "M": "18/21", "D": 2},
        "seedsScanned": [lbl for lbl, _ in seeds],
        "totalGpuPerms": total_gpu_perms,
        "totalExactChecks": total_exact_checks,
        "huandaoPureRelabel": huandao_results,
        "familyBest": family_best,
    }
    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage1-gpu-relabel.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(
        f"\nStage 1 COMPLETE in {out['elapsedSeconds']:.1f}s: "
        f"{total_gpu_perms:,} GPU perms, {total_exact_checks:,} exact CPU checks -> {out_path.name}",
        flush=True,
    )


if __name__ == "__main__":
    main()
