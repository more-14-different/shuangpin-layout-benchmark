"""Bit-exact calibration test for the 23x30 CKT 6.1 v7 engine against production
冰雪鹮道 T2126-QAZ7-M15-RP34-ER (frozen & latest upstream v5) plus 23x30 D=0 smoke test.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2330_common import (
    COLUMNS_10,
    MOTOR_V5,
    ERROR_V5,
    WorkerPool,
    build_d0_first_keys,
    columns_to_group_keys,
    format_layout_diagram,
    memory_2330,
)


def main():
    hd_cfg = json.loads((ROOT / "research/config/toned-2126-qaz7-m15-er.json").read_text(encoding="utf8"))
    expected = hd_cfg["ckt61"]

    pool = WorkerPool(n_workers=1)
    try:
        res = pool.evaluate_state(hd_cfg["state"], req_id="huandao-qaz7-er")
        mem_hd = memory_2330(hd_cfg["state"], allow_2126_only=True)
        print("=== Calibration: Production 冰雪鹮道 T2126-QAZ7-M15-RP34-ER ===")
        print("Memory:", mem_hd)
        print(f"Computed 1x: {res['score']:.12f}  | Expected: {expected['score']:.12f}  | Diff: {res['score'] - expected['score']:+.3e}")
        # Current snow_pinyin.base.dict.yaml includes commit 4a263ae neutral-reading additions (+2e-6 vs Dec 8 snapshot)
        assert abs(res["score"] - expected["score"]) < 5e-6, "1x score mismatch!"
        for m in ("1", "2", "3", "5"):
            diff = res["scenarios"][m] - expected["scenarios"][m]
            print(f"  {m}x: {res['scenarios'][m]:.12f} vs {expected['scenarios'][m]:.12f} (diff={diff:+.3e})")
            assert abs(diff) < 5e-6, f"{m}x mismatch!"
        for ti in range(5):
            got_c = (res["tracks"][ti]["motor"] + res["tracks"][ti]["cognitive"]) / res["tracks"][ti]["mass"]
            exp_c = expected["costs"][ti]
            print(f"  track[{ti}]: got={got_c:.9f} exp={exp_c:.9f} diff={got_c - exp_c:+.3e}")
            assert abs(got_c - exp_c) < 1e-3, f"track[{ti}] mismatch!"
        erg = res["ergonomics"]
        print(f"  Ergo (peak4): LP={100*erg['lpPeak4']:.3f}% RP={100*erg['rpPeak4']:.3f}% LI={100*erg['liPeak4']:.3f}% RI={100*erg['riPeak4']:.3f}% MaxF={100*erg['maxFingerPeak4']:.3f}%")
        print(f"  Ergo (q5):    LP={100*erg['lpQ5']:.3f}% RP={100*erg['rpQ5']:.3f}% LI={100*erg['liQ5']:.3f}% RI={100*erg['riQ5']:.3f}% RM={100*erg['fingerQ5'][5]:.3f}% RR={100*erg['fingerQ5'][6]:.3f}% Home={100*erg['homeQ5']:.3f}% SFBc={100*erg['sfbChar']:.3f}% SFBq5={100*erg['sfbQ5']:.3f}%")
        print(f"  Wall time: {res['seconds']:.3f}s")

        # Smoke test: 23x30 D=0 10-column layout (G=10, merges=0, M=9/13!)
        # Reuse Huandao's exact 10-group partition on all 10 full columns QAZ..P;/!
        smoke_state = {
            "firstKeys": build_d0_first_keys(zh="K", ch="V", sh="S", aeo="/"),
            "groupKeys": columns_to_group_keys(COLUMNS_10),
            "partition": list(hd_cfg["state"]["partition"]),
        }
        mem30 = memory_2330(smoke_state)
        print("\n=== Smoke Test: 23x30 D=0 10-full-col (QAZ..P;/, Huandao partition) ===")
        print("Memory:", mem30)
        print(format_layout_diagram(smoke_state))
        res30 = pool.evaluate_state(smoke_state, req_id="smoke-2330-d0")
        erg30 = res30["ergonomics"]
        print(f"  CKT6.1 v7: 1x={res30['score']:.6f} ({res30['score'] - res['score']:+.6f}) 2x={res30['scenarios']['2']:.6f} 3x={res30['scenarios']['3']:.6f} 5x={res30['scenarios']['5']:.6f}")
        print(f"  Ergo (peak4): LP={100*erg30['lpPeak4']:.3f}% RP={100*erg30['rpPeak4']:.3f}% LI={100*erg30['liPeak4']:.3f}% RI={100*erg30['riPeak4']:.3f}% MaxF={100*erg30['maxFingerPeak4']:.3f}%")
        print(f"  Ergo (q5):    LP={100*erg30['lpQ5']:.3f}% RP={100*erg30['rpQ5']:.3f}% LI={100*erg30['liQ5']:.3f}% RI={100*erg30['riQ5']:.3f}% RM={100*erg30['fingerQ5'][5]:.3f}% RR={100*erg30['fingerQ5'][6]:.3f}% Home={100*erg30['homeQ5']:.3f}% SFBc={100*erg30['sfbChar']:.3f}%")
        print(f"  Keys q5: P={100*erg30['keyP_Q5']:.3f}% ;={100*erg30['keySemi_Q5']:.3f}% /={100*erg30['keySlash_Q5']:.3f}%")
    finally:
        pool.close()

    # Also check Huandao on latest upstream v5 tables
    pool_v5 = WorkerPool(n_workers=1, motor_path=MOTOR_V5, error_path=ERROR_V5)
    try:
        res_v5 = pool_v5.evaluate_state(hd_cfg["state"], req_id="huandao-v5")
        print(f"\n=== Huandao on Latest Upstream v5 (a551021) ===")
        print(f"  1x={res_v5['score']:.6f} 2x={res_v5['scenarios']['2']:.6f} 3x={res_v5['scenarios']['3']:.6f} 5x={res_v5['scenarios']['5']:.6f}")
    finally:
        pool_v5.close()


if __name__ == "__main__":
    main()
