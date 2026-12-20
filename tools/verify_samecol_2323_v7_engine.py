"""Bit-exact calibration test for the 30-key CKT 6.1 v7 engine against production
T2121-WSX4-G8-M15-NV-QR and smoke test for 23x23 (; and /) layouts.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2323_common import (
    WorkerPool,
    build_d0_first_keys,
    format_layout_diagram,
    memory_2323,
)


def main():
    liandao_cfg = json.loads((ROOT / "research/config/toned-2121-wsx4-nv-qr.json").read_text(encoding="utf8"))
    expected = liandao_cfg["ckt61"]

    pool = WorkerPool(n_workers=1)
    try:
        res = pool.evaluate_state(liandao_cfg["state"], req_id="liandao-nv-qr")
        print("=== Calibration: T2121-WSX4-G8-M15-NV-QR ===")
        print(f"Computed 1x: {res['score']:.12f}  | Expected: {expected['score']:.12f}  | Diff: {res['score'] - expected['score']:+.3e}")
        for m in ("1", "2", "3", "5"):
            diff = res["scenarios"][m] - expected["scenarios"][m]
            print(f"  {m}x: {res['scenarios'][m]:.12f} vs {expected['scenarios'][m]:.12f} (diff={diff:+.3e})")
        for ti in range(5):
            got_c = (res["tracks"][ti]["motor"] + res["tracks"][ti]["cognitive"]) / res["tracks"][ti]["mass"]
            exp_c = expected["costs"][ti]
            print(f"  track[{ti}]: got={got_c:.9f} exp={exp_c:.9f} diff={got_c - exp_c:+.3e} mass={res['tracks'][ti]['mass']:.0f}/{expected['tracks'][ti]['mass']:.0f}")
        erg = res["ergonomics"]
        print(f"  Ergo (peak4): LP={100*erg['lpPeak4']:.3f}% RP={100*erg['rpPeak4']:.3f}% LI={100*erg['liPeak4']:.3f}% RI={100*erg['riPeak4']:.3f}% MaxF={100*erg['maxFingerPeak4']:.3f}%")
        print(f"  Ergo (q5):    LP={100*erg['lpQ5']:.3f}% RP={100*erg['rpQ5']:.3f}% LI={100*erg['liQ5']:.3f}% RI={100*erg['riQ5']:.3f}% Home={100*erg['homeQ5']:.3f}% SFB_char={100*erg['sfbChar']:.3f}% SFB_q5={100*erg['sfbQ5']:.3f}%")
        print(f"  Wall time: {res['seconds']:.3f}s")

        # Smoke test: 23x23 D=0 layout using ; and / as BOTH initials and finals (including P;/ column!)
        smoke_state = {
            "firstKeys": build_d0_first_keys(zh="K", ch=";", sh="E", aeo="/"),
            "groupKeys": [
                ["W", "E", "T", "Y", "P", "Q", "W", "R"],
                ["S", "D", "G", "H", ";", "K", "J", "F"],
                ["X", "C", "B", "N", "/", "M", "Z", "B"],
            ],
            "partition": list(liandao_cfg["state"]["partition"]),
        }
        mem = memory_2323(smoke_state)
        print("\n=== Smoke Test: 23x23 D=0 with ; and / (initial + P;/ final column) ===")
        print("Memory:", mem)
        print(format_layout_diagram(smoke_state))
        res23 = pool.evaluate_state(smoke_state, req_id="smoke-2323-d0")
        erg23 = res23["ergonomics"]
        print(f"  CKT6.1 v7: 1x={res23['score']:.6f} 2x={res23['scenarios']['2']:.6f} 3x={res23['scenarios']['3']:.6f} 5x={res23['scenarios']['5']:.6f}")
        print(f"  Ergo (peak4): LP={100*erg23['lpPeak4']:.3f}% RP={100*erg23['rpPeak4']:.3f}% LI={100*erg23['liPeak4']:.3f}% RI={100*erg23['riPeak4']:.3f}% MaxF={100*erg23['maxFingerPeak4']:.3f}%")
        print(f"  Ergo (q5):    LP={100*erg23['lpQ5']:.3f}% RP={100*erg23['rpQ5']:.3f}% LI={100*erg23['liQ5']:.3f}% RI={100*erg23['riQ5']:.3f}% Home={100*erg23['homeQ5']:.3f}% SFB_char={100*erg23['sfbChar']:.3f}%")
        print(f"  Keys q5: P={100*erg23['keyP_Q5']:.3f}% ;={100*erg23['keySemi_Q5']:.3f}% /={100*erg23['keySlash_Q5']:.3f}%")
        print(f"  Wall time: {res23['seconds']:.3f}s")
    finally:
        pool.close()


if __name__ == "__main__":
    main()
