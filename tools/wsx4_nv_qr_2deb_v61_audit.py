"""Compute complete CKT 6.1 v7 (tracks, feeComponents, costs, 1x/2x/3x/5x scenarios,
144x4096 wide-perturbation audit, and latest upstream v5 score) for the 2-hop
certified 6/8 same-column champion 2debfa94 [C] (k>S, p>R | zh=K ch=P sh=E AEO=C,
WSX4 + R-F-N + Q-L-Z, policy 21/231/41).
"""
from __future__ import annotations

import concurrent.futures
import copy
import hashlib
import json
import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2323_common import (
    EXE_PATH,
    META_PATH,
    WorkerPool,
    compute_multiplier_scores,
    state_hash,
)
from samecol_2323_d12_lib import ERROR_V5, MOTOR_V5
from samecol_2323_phase5_final_audit import (
    POLICY_INPUT,
    all_144_policies,
    compute_4096_scores_matrix,
    policy_label,
)

WORK = ROOT / "research/.cache/wsx4-nv-qr-2deb-r11"
OLD_CONFIG = ROOT / "research/config/toned-2121-wsx4-nv-qr.json"
FRONTIER = ROOT / "research/config/toned-2121-472c-closure-frontier.json"
TARGET_HASH = "2debfa9400679525"
SELECTED_KEY = "21/231/41"


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    old = json.loads(OLD_CONFIG.read_text(encoding="utf8"))
    frontier = json.loads(FRONTIER.read_text(encoding="utf8"))
    rec = next(f for f in frontier["finalists"] if f["hash"] == TARGET_HASH)
    state = copy.deepcopy(rec["state"])
    lh = state_hash(state)
    assert lh == TARGET_HASH, f"unexpected state hash {lh} != {TARGET_HASH}"
    assert rec["closed"] is True

    meta = json.loads(META_PATH.read_text(encoding="utf8"))
    policies = all_144_policies()
    keys = [policy_label(p) for p in policies]
    sel_i = keys.index(SELECTED_KEY)

    pool = WorkerPool(n_workers=14, atomic_input=POLICY_INPUT)
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=14) as ex:
            futs = [
                ex.submit(pool.evaluate_state, state, f"liandao_2deb:{policy_label(pol)}", pol)
                for pol in policies
            ]
            pol_res = [f.result() for f in futs]
    finally:
        pool.close()

    mat = compute_4096_scores_matrix(pol_res, meta)
    best_s = mat.min(axis=0, keepdims=True)
    rel_reg = (mat - best_s) / best_s
    max_reg = rel_reg.max(axis=1)
    mean_reg = rel_reg.mean(axis=1)
    order_grid = np.argsort(mat, axis=0, kind="stable")
    ranks = np.empty_like(order_grid, dtype=np.int32)
    for col in range(mat.shape[1]):
        ranks[order_grid[:, col], col] = np.arange(1, mat.shape[0] + 1)
    mean_rank = ranks.mean(axis=1)
    worst_rank = ranks.max(axis=1)
    top1_rate = (ranks == 1).mean(axis=1)
    top3_rate = (ranks <= 3).mean(axis=1)

    mm_i = min(range(len(policies)), key=lambda i: (float(max_reg[i]), float(mean_reg[i])))
    mr_i = min(range(len(policies)), key=lambda i: (float(mean_rank[i]), -float(top1_rate[i]), float(max_reg[i])))
    assert mm_i == sel_i, f"expected MinMaxRegret #1 = {SELECTED_KEY}, got {keys[mm_i]}"
    assert mr_i == sel_i, f"expected MeanRank #1 = {SELECTED_KEY}, got {keys[mr_i]}"

    def pack_rank(i: int) -> dict:
        return {
            "index": i,
            "key": keys[i],
            "policy": policies[i],
            "nominalScore": float(pol_res[i]["score"]),
            "scenarios": {str(k): float(v) for k, v in pol_res[i]["scenarios"].items()},
            "maxRelativeRegretPercent": float(max_reg[i] * 100.0),
            "meanRelativeRegretPercent": float(mean_reg[i] * 100.0),
            "meanRank": float(mean_rank[i]),
            "worstRank": int(worst_rank[i]),
            "top1Rate": float(top1_rate[i]),
            "top3Rate": float(top3_rate[i]),
        }

    sel_raw = pol_res[sel_i]
    base_i = keys.index("21/231/14")
    pool_v5 = WorkerPool(
        n_workers=1,
        atomic_input=POLICY_INPUT,
        motor_path=MOTOR_V5,
        error_path=ERROR_V5,
    )
    try:
        v5_raw = pool_v5.evaluate_state(state, f"liandao_2deb:v5:{SELECTED_KEY}", policies[sel_i])
    finally:
        pool_v5.close()

    tracks = sel_raw["tracks"]
    fee_components = sel_raw["feeComponents"]
    costs = [(tr["motor"] + tr["cognitive"]) / tr["mass"] for tr in tracks]
    uniform = compute_multiplier_scores(tracks, fee_components, meta, (1, 2, 3, 5))
    assert abs(uniform["1"] - sel_raw["score"]) < 1e-10
    assert sel_raw["score"] < 9.085

    out = {
        "layoutHash": lh,
        "layoutId": f"WSX4-LOCAL-{lh[:12]}",
        "previousLayoutId": old.get("layoutId"),
        "state": state,
        "memory": old["memory"],
        "closureCertificate": rec["closureCertificate"],
        "ergonomicsV61": sel_raw["ergonomics"],
        "exeHash": sha256_file(EXE_PATH),
        "policyInputSha256": sha256_file(POLICY_INPUT),
        "q": meta["q"],
        "selectedPolicy": policies[sel_i],
        "selectedKey": SELECTED_KEY,
        "v61": {
            "version": "ckt61-progressive-annealing-v7",
            "correction": "pair-reading-merge",
            "profile": "21x21-toned",
            "score": float(sel_raw["score"]),
            "policy": policies[sel_i],
            "scenarios": uniform,
            "q": meta["q"],
            "tracks": tracks,
            "feeComponents": fee_components,
            "costs": costs,
            "exeHash": sha256_file(EXE_PATH),
            "reference": "经典键道／三拼，同口径同参数均值10；五轨四次幂",
        },
        "latestUpstreamV5": {
            "score1x": float(v5_raw["score"]),
            "scenarios": {str(k): float(v) for k, v in v5_raw["scenarios"].items()},
            "policy": policies[sel_i],
        },
        "auxiliaryAudit": {
            "policies": 144,
            "scenarioPoints": 4096,
            "multipliers": [1, 2, 3, 5],
            "selectionCriterion": "minimize maximum within-layout relative regret, then mean relative regret (also #1 by mean rank)",
            "selected": pack_rank(sel_i),
            "baseline": pack_rank(base_i),
            "top5ByMeanRank": [pack_rank(int(i)) for i in np.argsort(mean_rank)[:5]],
        },
    }
    target = WORK / "v61-audit.json"
    target.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    print(
        json.dumps(
            {
                "stage": "v61-audit",
                "layoutId": out["layoutId"],
                "selectedKey": SELECTED_KEY,
                "score1x": out["v61"]["score"],
                "score5x": out["v61"]["scenarios"]["5"],
                "latestV5_1x": out["latestUpstreamV5"]["score1x"],
                "latestV5_5x": out["latestUpstreamV5"]["scenarios"]["5"],
                "maxRegPct": out["auxiliaryAudit"]["selected"]["maxRelativeRegretPercent"],
                "meanRank": out["auxiliaryAudit"]["selected"]["meanRank"],
                "top1Rate": out["auxiliaryAudit"]["selected"]["top1Rate"],
            }
        )
    )


if __name__ == "__main__":
    main()
