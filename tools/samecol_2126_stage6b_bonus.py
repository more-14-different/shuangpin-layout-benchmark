"""Stage 6.2B: Three Targeted Bonus Tracks for M <= 16/19 `qaz7` Sibling Portfolio.

  1. m16_home_fast        : Fast M<=16/19 twin with minHome >= 35.19% & lp <= 10.08% & sfb <= 5.68%
                            (anchored on k->S, p->C which is ~8.568 with home=35.30%!)
  2. m16_strict_ergo_push : Deep push from Track C (8.6388, mf=27.88%) & Track E (8.6471, mf=26.50%)
                            to break strictly below 冰雪鹮道 8.640932 while satisfying ALL 5 ergo bounds!
  3. m16_ultra_sfb_rp     : Ultra-low right pinky (rp <= 3.2%, testing rp ~ 2.16% k->C,l->S!) +
                            ultra-low SFB (<= 4.7%) + high home (>= 35.8%) + mf <= 26.95% at M <= 16/19!
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from samecol_2126_common import Toned2126Space
from samecol_2126_engines import (
    FastCpu2126Scorer,
    GpuQap2126Relabeler,
    set_below_normal_priority,
)
from samecol_2126_stage6_m16_siblings import (
    FAM,
    eval_one_enriched,
    is_strict_all_ergo,
    load_baseline_and_seeds,
    run_batched_sa_track,
)


def main() -> None:
    t0 = time.monotonic()
    set_below_normal_priority()
    space = Toned2126Space()
    cpu = FastCpu2126Scorer(n_threads=10)
    gpu = GpuQap2126Relabeler(cpu)

    info = load_baseline_and_seeds(space, cpu)
    base = info["baseline_metrics"]
    p61 = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-stage6-phase61.json").read_text(encoding="utf8"))
    p62_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage6-m16-siblings.json"
    p62 = json.loads(p62_path.read_text(encoding="utf8"))
    by_track = {s["track"]: s for s in p62["siblings"]}
    gs = p61["gpuSeeds"]

    lp_b = base["leftPinkyPeak"]
    rp_b = base["rightPinkyPeak"]
    h_b = base["minHome"]
    mf_b = base["maxFingerPeak"]
    sfb_b = base["charSFB"]

    onsets_fast = [item["state"]["firstKeys"] for k in ("1x", "2x3x") for item in gs.get(k, [])]
    onsets_ergo = [item["state"]["firstKeys"] for k in ("rp_low", "rp_noP", "ergo") for item in gs.get(k, [])]

    bonus = {}

    # 1. High-home fast twin (home >= 35.19%, lp <= 10.08%, sfb <= 5.68%, M <= 16/19)
    print("\n=== Bonus 1: m16_home_fast (home>=35.19%, lp<=10.08%, sfb<=5.68%, M<=16/19) ===", flush=True)
    def home_fast_obj(m: dict) -> float:
        return (
            m["cktV52"]
            + 12.0 * max(0.0, h_b - m["minHome"])
            + 10.0 * max(0.0, m["leftPinkyPeak"] - lp_b)
            + 10.0 * max(0.0, m["charSFB"] - sfb_b)
        )
    def home_fast_raw(r: np.ndarray) -> float:
        return (
            float(r[0])
            + 12.0 * max(0.0, h_b - float(r[5]))
            + 10.0 * max(0.0, float(r[3]) - lp_b)
            + 10.0 * max(0.0, float(r[8]) - sfb_b)
        )
    home_seeds = [item["state"] for item in gs.get("1x", []) if item["metrics"]["minHome"] >= h_b]
    if not home_seeds:
        home_seeds = [gs["1x"][1]["state"]]
    bonus["m16_home_fast"] = run_batched_sa_track(
        space, cpu, gpu, "m16_home_fast",
        seed_states=home_seeds,
        elite_onsets=[s["firstKeys"] for s in home_seeds] + onsets_fast,
        obj_fn=home_fast_obj,
        raw_obj_fn=home_fast_raw,
        max_l=16, max_g=19, max_d=2,
        n_chains=16, n_steps=240, seed_rng=6951, run_exhaustive_merge=True,
        lock_onset_half=True,
    )

    # 2. Deep strict ALL-5-ergo push: bridge Track C (8.6388) and Track E (8.6471) to break < 8.6409!
    print("\n=== Bonus 2: m16_strict_ergo_push (ALL 5 ergo <= 鹮道, pushing < 8.6409!) ===", flush=True)
    def strict_push_obj(m: dict) -> float:
        return (
            m["cktV52"]
            + 20.0 * max(0.0, m["leftPinkyPeak"] - lp_b)
            + 25.0 * max(0.0, m["rightPinkyPeak"] - rp_b)
            + 20.0 * max(0.0, h_b - m["minHome"])
            + 20.0 * max(0.0, m["maxFingerPeak"] - mf_b)
            + 20.0 * max(0.0, m["charSFB"] - sfb_b)
        )
    def strict_push_raw(r: np.ndarray) -> float:
        return (
            float(r[0])
            + 20.0 * max(0.0, float(r[3]) - lp_b)
            + 25.0 * max(0.0, float(r[4]) - rp_b)
            + 20.0 * max(0.0, h_b - float(r[5]))
            + 20.0 * max(0.0, float(r[6]) - mf_b)
            + 20.0 * max(0.0, float(r[8]) - sfb_b)
        )
    ergo_push_seeds = [
        by_track["m16_strict_all_ergo"]["state"],
        by_track["m16_low_rp"]["state"],
        info["m16_ergo_seed"],
    ] + [item["state"] for item in gs.get("ergo", [])]
    bonus["m16_strict_ergo_push"] = run_batched_sa_track(
        space, cpu, gpu, "m16_strict_ergo_push",
        seed_states=ergo_push_seeds,
        elite_onsets=onsets_ergo,
        obj_fn=strict_push_obj,
        raw_obj_fn=strict_push_raw,
        max_l=16, max_g=19, max_d=2,
        n_chains=24, n_steps=380, seed_rng=6952, run_exhaustive_merge=True,
        lock_onset_half=True,
    )
    print("  strict_all_ergo satisfied?", is_strict_all_ergo(bonus["m16_strict_ergo_push"]["metrics"], base), flush=True)

    # 3. Ultra-low SFB & ultra-low right-pinky (rp ~ 2.1-4.1%, sfb <= 4.6%, home >= 35.8%, all-5-ergo!)
    print("\n=== Bonus 3: m16_ultra_sfb_rp (ultra-low SFB & rp, ALL 5 ergo <= 鹮道, M<=16/19) ===", flush=True)
    def ultra_sfb_obj(m: dict) -> float:
        return (
            m["cktV52"]
            + 2.5 * m["charSFB"]
            + 1.5 * m["rightPinkyPeak"]
            - 1.2 * m["minHome"]
            + 20.0 * max(0.0, m["leftPinkyPeak"] - lp_b)
            + 25.0 * max(0.0, m["rightPinkyPeak"] - rp_b)
            + 20.0 * max(0.0, h_b - m["minHome"])
            + 20.0 * max(0.0, m["maxFingerPeak"] - mf_b)
            + 20.0 * max(0.0, m["charSFB"] - sfb_b)
        )
    def ultra_sfb_raw(r: np.ndarray) -> float:
        return (
            float(r[0])
            + 2.5 * float(r[8])
            + 1.5 * float(r[4])
            - 1.2 * float(r[5])
            + 20.0 * max(0.0, float(r[3]) - lp_b)
            + 25.0 * max(0.0, float(r[4]) - rp_b)
            + 20.0 * max(0.0, h_b - float(r[5]))
            + 20.0 * max(0.0, float(r[6]) - mf_b)
            + 20.0 * max(0.0, float(r[8]) - sfb_b)
        )
    # Include k->C, l->S (rp=2.16%!) and qaz7_strict_ergo (sfb=4.73%!)
    noP_seeds = [info["m16_ergo_seed"], by_track["m16_strict_all_ergo"]["state"]] + [
        item["state"] for item in gs.get("rp_noP", [])
    ]
    bonus["m16_ultra_sfb_rp"] = run_batched_sa_track(
        space, cpu, gpu, "m16_ultra_sfb_rp",
        seed_states=noP_seeds,
        elite_onsets=[s["firstKeys"] for s in noP_seeds],
        obj_fn=ultra_sfb_obj,
        raw_obj_fn=ultra_sfb_raw,
        max_l=16, max_g=19, max_d=2,
        n_chains=18, n_steps=260, seed_rng=6953, run_exhaustive_merge=True,
        lock_onset_half=True,
    )
    print("  strict_all_ergo satisfied?", is_strict_all_ergo(bonus["m16_ultra_sfb_rp"]["metrics"], base), flush=True)

    # Merge bonus tracks into stage6-m16-siblings.json
    for k, v in bonus.items():
        by_track[k] = v
    p62["siblings"] = list(by_track.values())
    p62["bonusElapsedSec"] = round(time.monotonic() - t0, 2)
    p62_path.write_text(json.dumps(p62, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"\nStage 6.2B merged into {p62_path} ({p62['bonusElapsedSec']}s)", flush=True)


if __name__ == "__main__":
    main()
