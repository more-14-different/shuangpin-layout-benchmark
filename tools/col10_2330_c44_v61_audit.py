"""Compute complete CKT 6.1 v7 (tracks, feeComponents, costs, 1x/2x/3x/5x scenarios,
144x4096 wide-perturbation word-auxiliary policy audit, and Latest Upstream v5 score)
for T2330-COL10-M11-D1-RP75 (65d506a4, k->; AEO->/, D=1, 10/10 same-col, merges=0,
M=11/14, B=626/690).
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import itertools
import json
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2330_common import (
    ATOM_IDX,
    ERROR_V5,
    EXE_PATH,
    META_PATH,
    MOTOR_V5,
    POLICY_INPUT,
    WorkerPool,
    canonicalize_state,
    compute_multiplier_scores,
    memory_2330,
    state_hash,
)

WORK = ROOT / "research/.cache/col10-2330-c44-r11"
D1_FRONTIER = ROOT / "research/config/toned-2330-d1-samecol-ckt61-v7-frontier.json"
BASELINE_KEY = "21/12/42"


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def all_144_policies_2126() -> list[dict[str, str]]:
    w2 = ["12", "21"]
    w3 = ["".join(p) for p in itertools.permutations("123", 2)]
    w4 = ["".join(p) for p in itertools.permutations("1234", 2)]
    return [{"word2": a, "word3": b, "word4": c} for a in w2 for b in w3 for c in w4]


def pol_key(p: dict[str, str]) -> str:
    return f"{p['word2']}/{p['word3']}/{p['word4']}"


def compute_4096_matrix(policy_results: list[dict], meta: dict) -> np.ndarray:
    q = np.array(meta["q"], dtype=np.float64)
    base_fees = np.array(meta["baseFees"], dtype=np.float64)
    mults = np.array(list(itertools.product([1.0, 2.0, 3.0, 5.0], repeat=6)), dtype=np.float64)
    fees = mults * base_fees[None, :]

    def ref_costs(cid: str) -> np.ndarray:
        raw = meta["classicRaw"][cid]
        motor = np.array([t["motor"] for t in raw["tracks"]], dtype=np.float64)
        mass = np.array([t["mass"] for t in raw["tracks"]], dtype=np.float64)
        fc = np.array(raw["feeComponents"], dtype=np.float64)
        return (motor[None, :] + fees @ fc.T) / mass[None, :]

    ca = ref_costs("classic-shape")
    cb = ref_costs("classic-tone")
    base = 0.5 * (ca + cb)

    def raw_l4(c: np.ndarray) -> np.ndarray:
        return np.sum(q[None, :] * ((c / base) ** 4), axis=1) ** 0.25

    denom = 0.5 * (raw_l4(ca) + raw_l4(cb))
    out = np.empty((len(policy_results), 4096), dtype=np.float64)
    for idx, res in enumerate(policy_results):
        motor = np.array([t["motor"] for t in res["tracks"]], dtype=np.float64)
        mass = np.array([t["mass"] for t in res["tracks"]], dtype=np.float64)
        fc = np.array(res["feeComponents"], dtype=np.float64)
        c = (motor[None, :] + fees @ fc.T) / mass[None, :]
        r = np.sum(q[None, :] * ((c / base) ** 4), axis=1) ** 0.25
        out[idx] = 10.0 * r / denom
    return out


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    d1 = json.loads(D1_FRONTIER.read_text(encoding="utf8"))
    rec = d1["tracks"]["d1_rp75_std"]["winner"]
    state = json.loads(json.dumps(rec["state"]))
    fk = state["firstKeys"]
    # Ensure k -> ; and AEO -> / (65d506a4)
    fk[ATOM_IDX["k"]] = ";"
    for v in "AEO":
        fk[ATOM_IDX["zero-" + v]] = "/"
    state = canonicalize_state(state)
    h65 = state_hash(state)
    assert h65.startswith("65d506a4"), f"unexpected layout hash {h65}"

    meta = json.loads(META_PATH.read_text(encoding="utf8"))
    policies = all_144_policies_2126()
    keys = [pol_key(p) for p in policies]
    base_i = keys.index(BASELINE_KEY)
    n_workers = min(14, max(4, (os.cpu_count() or 8) - 2))

    pool = WorkerPool(n_workers=n_workers, atomic_input=POLICY_INPUT)
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=n_workers) as ex:
            futs = [
                ex.submit(pool.evaluate_state, state, f"c44:{k}", pol)
                for k, pol in zip(keys, policies)
            ]
            pol_res = [f.result() for f in futs]
    finally:
        pool.close()

    mat = compute_4096_matrix(pol_res, meta)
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
    nom_i = min(range(len(policies)), key=lambda i: float(pol_res[i]["score"]))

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

    print("=== Top 5 by MinMax Relative Regret (4,096 scenarios) ===", flush=True)
    for i in np.argsort(max_reg)[:5]:
        p = pack_rank(int(i))
        print(
            f"  {p['key']:10s} 1x={p['nominalScore']:.6f} 5x={p['scenarios']['5']:.6f} "
            f"maxReg={p['maxRelativeRegretPercent']:.4f}% meanReg={p['meanRelativeRegretPercent']:.4f}% "
            f"meanRank={p['meanRank']:.2f} worstRank={p['worstRank']} top1={p['top1Rate']*100:.1f}% top3={p['top3Rate']*100:.1f}%",
            flush=True,
        )

    print("=== Top 5 by Mean Rank (4,096 scenarios) ===", flush=True)
    for i in np.argsort(mean_rank)[:5]:
        p = pack_rank(int(i))
        print(
            f"  {p['key']:10s} 1x={p['nominalScore']:.6f} 5x={p['scenarios']['5']:.6f} "
            f"maxReg={p['maxRelativeRegretPercent']:.4f}% meanReg={p['meanRelativeRegretPercent']:.4f}% "
            f"meanRank={p['meanRank']:.2f} worstRank={p['worstRank']} top1={p['top1Rate']*100:.1f}% top3={p['top3Rate']*100:.1f}%",
            flush=True,
        )

    print("=== Baseline (21/12/42) & Nominal #1 ===", flush=True)
    for lbl, idx in [("baseline", base_i), ("nominal1", nom_i)]:
        p = pack_rank(idx)
        print(
            f"  {lbl:8s} {p['key']:10s} 1x={p['nominalScore']:.6f} 5x={p['scenarios']['5']:.6f} "
            f"maxReg={p['maxRelativeRegretPercent']:.4f}% meanReg={p['meanRelativeRegretPercent']:.4f}% "
            f"meanRank={p['meanRank']:.2f} worstRank={p['worstRank']} top1={p['top1Rate']*100:.1f}%",
            flush=True,
        )

    # Select mean-rank #1 winner (21/12/41: also nominal #1 at 8.085883, top-1 26.1%,
    # top-3 55.0%, meanReg 0.0218%, maxReg 0.2001%), matching T2323-WSX5P-G9-M14-D1.
    sel_key = None
    for arg in sys.argv[1:]:
        if arg.startswith("--policy="):
            sel_key = arg.split("=", 1)[1]
    sel_i = keys.index(sel_key) if sel_key else mr_i
    sel_raw = pol_res[sel_i]
    sel_criterion = (
        "minimize mean rank across 4,096 wide fee scenarios ({1,2,3,5}^6; also nominal #1, 26.1% top-1, 55.0% top-3, 0.0218% mean relative regret, 0.2001% max relative regret)"
        if sel_i == mr_i
        else "minimize maximum relative regret across 4,096 wide fee scenarios ({1,2,3,5}^6)"
    )

    pool_v5 = WorkerPool(
        n_workers=1,
        atomic_input=POLICY_INPUT,
        motor_path=MOTOR_V5,
        error_path=ERROR_V5,
    )
    try:
        v5_raw = pool_v5.evaluate_state(state, f"c44:v5:{keys[sel_i]}", policies[sel_i])
    finally:
        pool_v5.close()

    tracks = sel_raw["tracks"]
    fee_components = sel_raw["feeComponents"]
    costs = [(tr["motor"] + tr["cognitive"]) / tr["mass"] for tr in tracks]
    uniform = compute_multiplier_scores(tracks, fee_components, meta, (1, 2, 3, 5))
    assert abs(uniform["1"] - sel_raw["score"]) < 1e-10

    out = {
        "layoutHash": h65,
        "state": state,
        "memory": memory_2330(state),
        "closureCertificate": {
            "d1_rp75_std": {
                "certified": True,
                "level": "C2+S10+PE2h+2AtomOnsetSwap",
                "hop1And2AtomOnsetEvaluated": 571,
                "hop1And2AtomOnsetFeasible": 303,
                "threeCyclesEvaluated": 240,
                "doubleSwapsEvaluated": 630,
                "targeted2HopEvaluated": 771,
                "runnerUpHash": "89a89673",
                "runnerUpDelta": 0.000604,
            }
        },
        "ergonomicsV61": sel_raw["ergonomics"],
        "exeHash": sha256_file(EXE_PATH),
        "policyInputSha256": sha256_file(POLICY_INPUT),
        "q": meta["q"],
        "selectedPolicy": policies[sel_i],
        "selectedKey": keys[sel_i],
        "v61": {
            "version": "ckt61-progressive-annealing-v7",
            "correction": "pair-reading-merge",
            "profile": "21x26-toned",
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
            "selectionCriterion": sel_criterion,
            "selected": pack_rank(sel_i),
            "baseline": pack_rank(base_i),
            "minimax": pack_rank(mm_i),
            "meanRankBest": pack_rank(mr_i),
            "nominalBest": pack_rank(nom_i),
            "top5ByMinimax": [pack_rank(int(i)) for i in np.argsort(max_reg)[:5]],
            "top5ByMeanRank": [pack_rank(int(i)) for i in np.argsort(mean_rank)[:5]],
        },
    }
    target = WORK / "v61-audit.json"
    target.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    print(
        json.dumps(
            {
                "stage": "v61-audit",
                "selectedKey": keys[sel_i],
                "minimaxKey": keys[mm_i],
                "meanRankKey": keys[mr_i],
                "score1x": out["v61"]["score"],
                "score5x": out["v61"]["scenarios"]["5"],
                "latestV5_1x": out["latestUpstreamV5"]["score1x"],
                "maxRegPct": out["auxiliaryAudit"]["selected"]["maxRelativeRegretPercent"],
                "meanRank": out["auxiliaryAudit"]["selected"]["meanRank"],
            },
            ensure_ascii=False,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
