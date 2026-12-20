"""Export local conditional-keystroke-timing v5 (pa/pb geo + 9-feat error) tables
into the exact JSON format consumed by ckt61-stream.exe for sensitivity verification.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

import numpy as np

BENCH = Path(__file__).resolve().parents[1]
UPSTREAM = BENCH.parent / "conditional-keystroke-timing"
OUT = BENCH / "research/.cache/samecol-2323-v7"
OUT.mkdir(parents=True, exist_ok=True)

KEYS_LOWER = "abcdefghijklmnopqrstuvwxyz;,./"
KEYS_UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ;,./"
ROLE_NAMES = ["L2i1", "L3i1", "L3i2", "L4i1", "L4i2", "L4i3"]
COLS = ["err_p0n0s1", "err_p0n1s1", "err_p1n0s2", "err_p1n1s2", "err_p1n0s3"]


def b64_f32(arr: np.ndarray) -> dict:
    a = np.ascontiguousarray(arr, dtype="<f4")
    return {
        "shape": list(a.shape),
        "dtype": "float32",
        "base64": base64.b64encode(a.tobytes()).decode("ascii"),
    }


def main():
    npz = np.load(UPSTREAM / "产物/段当量表.npz", allow_pickle=False)
    assert "".join(npz["letters"]) == KEYS_LOWER
    cost_ms = float(npz["cost_ms"])

    motor_tables = {r: b64_f32(npz[f"seg_{r}"]) for r in ROLE_NAMES}
    motor_json = {
        "commit": "local-upstream-v5-a551021",
        "keys": KEYS_UPPER,
        "roles": ROLE_NAMES,
        "tables": motor_tables,
    }
    (OUT / "motor_latest_v5.json").write_text(json.dumps(motor_json), encoding="utf8")

    # Build 5-class error matrix P5[cls, a, b]
    p5 = np.zeros((5, 30, 30), dtype=np.float32)
    idx = {ch: i for i, ch in enumerate(KEYS_LOWER)}
    lines = (UPSTREAM / "产物/键对错误率表.txt").read_text(encoding="utf8").splitlines()
    head = lines[0].split("\t")
    ci = [head.index(c) for c in COLS]
    for line in lines[1:]:
        if not line:
            continue
        parts = line.split("\t")
        ia, ib = idx[parts[0][0]], idx[parts[0][1]]
        for c in range(5):
            p5[c, ia, ib] = float(parts[ci[c]])

    # Broadcast to exact 6 role shapes
    err_arrays = {
        "L2i1": p5[0],
        "L3i1": np.broadcast_to(p5[1][:, :, None], (30, 30, 30)),
        "L3i2": np.broadcast_to(p5[2][None, :, :], (30, 30, 30)),
        "L4i1": np.broadcast_to(p5[1][:, :, None], (30, 30, 30)),
        "L4i2": np.broadcast_to(p5[3][None, :, :, None], (30, 30, 30, 30)),
        "L4i3": np.broadcast_to(p5[4][None, :, :], (30, 30, 30)),
    }
    err_json = {
        "sourceCommit": "local-upstream-v5-a551021",
        "keys": KEYS_UPPER,
        "errorRecoveryMs": cost_ms,
        "errorTables": {r: b64_f32(err_arrays[r]) for r in ROLE_NAMES},
    }
    (OUT / "error_latest_v5.json").write_text(json.dumps(err_json), encoding="utf8")
    print(f"Exported latest upstream v5 tables (cost_ms={cost_ms}) -> {OUT}")


if __name__ == "__main__":
    main()
