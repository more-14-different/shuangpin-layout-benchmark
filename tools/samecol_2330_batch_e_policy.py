"""Batch E: Exhaustive 144 standard word-auxiliary policies x 4,096 independent fee-multiplier
scenarios ({1,2,3,5}^6) audit across 12 curated 23x30 Pareto champions (D=0, D=1, D=2, D=2 8/10 K<->A, D=3),
plus Latest Upstream v5 (a551021) verification under each champion's optimal robust policy.

Outputs:
  research/config/toned-2330-curated-frontiers.json
"""
from __future__ import annotations

import itertools
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2330_common import (
    ERROR_V5,
    MOTOR_V5,
    POLICY_INPUT,
    WorkerPool,
    canonicalize_state,
    describe_onsets,
    memory_2330,
    state_hash,
)


def all_144_policies_2126() -> list[dict[str, str]]:
    """All 144 standard 21x26/23x30 word auxiliary policies:
    word2 (2: 12,21) x word3 (6: perm(123, 2)) x word4 (12: perm(1234, 2)) = 144!
    """
    w2 = ["12", "21"]
    w3 = ["".join(p) for p in itertools.permutations("123", 2)]
    w4 = ["".join(p) for p in itertools.permutations("1234", 2)]
    return [{"word2": a, "word3": b, "word4": c} for a in w2 for b in w3 for c in w4]


def pol_key(p: dict[str, str]) -> str:
    return f"{p['word2']}/{p['word3']}/{p['word4']}"


def compute_4096_matrix(policy_results: list[dict], meta: dict) -> np.ndarray:
    """Vectorized exact CKT 6.1 v7 scores across all 4^6 = 4,096 independent fee scenarios {1,2,3,5}^6."""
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


def make_8col_ka_variant(state: dict) -> dict:
    """Apply the single Home(4) K<->A within-row swap (10/10 -> 8/10, merges=0)."""
    fk = list(state["firstKeys"])
    gk = [list(r) for r in state["groupKeys"]]
    p = list(state["partition"])
    i_a = gk[1].index("A")
    i_k = gk[1].index("K")
    gk[1][i_a], gk[1][i_k] = gk[1][i_k], gk[1][i_a]
    return canonicalize_state({"firstKeys": fk, "groupKeys": gk, "partition": p})


def main():
    began = time.monotonic()
    assert POLICY_INPUT.exists(), f"Missing {POLICY_INPUT}; run build_samecol_2330_v7_input.py --policy-ready first!"

    d0 = json.loads((ROOT / "research/config/toned-2330-d0-samecol-ckt61-v7-frontier.json").read_text(encoding="utf8"))
    d1 = json.loads((ROOT / "research/config/toned-2330-d1-samecol-ckt61-v7-frontier.json").read_text(encoding="utf8"))
    d2 = json.loads((ROOT / "research/config/toned-2330-d2-samecol-ckt61-v7-frontier.json").read_text(encoding="utf8"))
    d3 = json.loads((ROOT / "research/config/toned-2330-d3-saturation-and-ablations.json").read_text(encoding="utf8"))
    hd_cfg = json.loads((ROOT / "research/config/toned-2126-qaz7-m15-er.json").read_text(encoding="utf8"))

    hd_score = d0["huandaoBaseline"]["frozen"]["score"]
    hd_v5_score = d0["huandaoBaseline"]["v5"]["score"]

    st_55b9_ka = make_8col_ka_variant(d2["tracks"]["d2_rp55_std"]["winner"]["state"])
    st_118c_ka = make_8col_ka_variant(d1["tracks"]["d1_rp55_std"]["winner"]["state"])

    curated_specs: list[tuple[str, str, str, dict]] = [
        ("d0_rp35_ergo",    "D=0 严苛双小指 (RP4<=3.5%)",          "C2", d0["tracks"]["rp35_ergo"]["winner"]["state"]),
        ("d0_rp55_std",     "D=0 均衡甜点 (RP4<=5.5%, M=10/13)",    "C2", d0["tracks"]["rp55_std"]["winner"]["state"]),
        ("d1_rp35_ergo",    "D=1 严苛双小指 (RP4<=3.5%, k->C)",     "C2", d1["tracks"]["d1_rp35_ergo"]["winner"]["state"]),
        ("d1_rp45_strict",  "D=1 低右小指 (RP4<=4.5%, B=612)",      "C2", d1["tracks"]["d1_rp45_strict"]["winner"]["state"]),
        ("d1_rp55_flagship","D=1 旗舰全四指 (RP4=5.22%, B=625)",    "C2", d1["tracks"]["d1_rp55_std"]["winner"]["state"]),
        ("d1_rp55_8col_KA", "D=1 8/10同列 K<->A 伴生款",            "8/10", st_118c_ka),
        ("d2_rp35_ergo",    "D=2 严苛双小指 (RP4=3.43%, k->C s->R)","C2", d2["tracks"]["d2_rp35_ergo"]["winner"]["state"]),
        ("d2_rp45_flagship","D=2 低右小指旗舰 (RP4=4.33%, M=12/15)","C2", d2["tracks"]["d2_rp45_strict"]["winner"]["state"]),
        ("d2_rp55_lowM",    "D=2 均衡低M/低左食指 (M=12/15)",       "C2", d2["tracks"]["d2_rp55_lowM"]["winner"]["state"]),
        ("d2_rp55_flagship","D=2 均衡旗舰 (RP4=5.00%, B=640)",      "C2", d2["tracks"]["d2_rp55_std"]["winner"]["state"]),
        ("d2_rp55_8col_KA", "D=2 8/10同列 K<->A 极速伴生款",        "8/10", st_55b9_ka),
        ("d2_unr_ceiling",  "D=2 10列破8纯速天花板",                "C2", d2["tracks"]["d2_unr"]["winner"]["state"]),
        ("d3_rp55_sat_ref", "D=3 饱和度对照 (RP4=5.48%)",           "C1", d3["d3Tracks"]["d3_rp55_std"]["winner"]["state"]),
    ]

    policies = all_144_policies_2126()
    pol_keys = [pol_key(p) for p in policies]
    assert len(policies) == 144

    n_workers = min(10, max(4, (os.cpu_count() or 8) - 2))
    print(f"=== Batch E: 144 x 4,096 Policy Audit across {len(curated_specs)} Curated Champions ({n_workers} workers) ===", flush=True)

    pool = WorkerPool(n_workers=n_workers, atomic_input=POLICY_INPUT)
    curated_out: list[dict[str, Any]] = []
    try:
        meta = pool.meta
        for idx, (cid, role, cert, st) in enumerate(curated_specs, 1):
            t0 = time.monotonic()
            # Evaluate all 144 policies in parallel using pool workers!
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor(max_workers=n_workers) as ex:
                futs = [ex.submit(pool.evaluate_state, st, f"{cid}_{pk}", pol) for pk, pol in zip(pol_keys, policies)]
                pol_res = [f.result() for f in futs]

            mat = compute_4096_matrix(pol_res, meta)  # (144, 4096)
            best_per_pt = mat.min(axis=0, keepdims=True)
            rel_reg = (mat - best_per_pt) / best_per_pt * 100.0  # percent
            max_reg = rel_reg.max(axis=1)
            mean_reg = rel_reg.mean(axis=1)
            # Rank per scenario (1-based)
            order = np.argsort(mat, axis=0)
            ranks = np.empty_like(order)
            col_idx = np.arange(4096)[None, :]
            ranks[order, col_idx] = np.arange(1, 145)[:, None]
            mean_rank = ranks.mean(axis=1)
            wins = (ranks == 1).sum(axis=1)

            # Robust optimum: minimize maxRelativeRegretPercent, break ties by meanRelativeRegretPercent
            best_i = int(min(range(144), key=lambda i: (max_reg[i], mean_reg[i])))
            base_i = pol_keys.index("21/12/42")
            best_pol = policies[best_i]
            best_pk = pol_keys[best_i]
            r_best = pol_res[best_i]
            r_base = pol_res[base_i]
            mem = memory_2330(st)
            e = r_best["ergonomics"]

            top5_idx = sorted(range(144), key=lambda i: (max_reg[i], mean_reg[i]))[:5]
            top5 = [
                {
                    "policy": pol_keys[i],
                    "1x": pol_res[i]["score"],
                    "5x": pol_res[i]["scenarios"]["5"],
                    "maxRegretPct": float(max_reg[i]),
                    "meanRegretPct": float(mean_reg[i]),
                    "meanRank": float(mean_rank[i]),
                    "wins": int(wins[i]),
                }
                for i in top5_idx
            ]

            print(
                f"  [{idx:2d}/{len(curated_specs)}] {cid:17s} ({state_hash(st)[:8]}) D={mem['D']} M={mem['lower']:2d}/{mem['guard']:2d} B={mem['buckets']:3d} | "
                f"21/12/42={r_base['score']:.6f} -> robust {best_pk}={r_best['score']:.6f} ({r_best['score']-r_base['score']:+.5f}, vsHD={r_best['score']-hd_score:+.4f}) "
                f"5x={r_best['scenarios']['5']:.4f} maxReg={max_reg[best_i]:.4f}% meanRk={mean_rank[best_i]:.2f} ({time.monotonic()-t0:.1f}s)",
                flush=True,
            )
            curated_out.append({
                "id": cid,
                "role": role,
                "certification": cert,
                "hash": state_hash(st),
                "onsetDesc": describe_onsets(st["firstKeys"]),
                "memory": mem,
                "state": st,
                "policy21_12_42": {
                    "score": r_base["score"],
                    "scenarios": r_base["scenarios"],
                    "maxRegretPct": float(max_reg[base_i]),
                    "meanRegretPct": float(mean_reg[base_i]),
                    "meanRank": float(mean_rank[base_i]),
                    "wins": int(wins[base_i]),
                },
                "robustPolicy": {
                    "key": best_pk,
                    "policy": best_pol,
                    "score": r_best["score"],
                    "deltaVsHuandao": r_best["score"] - hd_score,
                    "scenarios": r_best["scenarios"],
                    "maxRegretPct": float(max_reg[best_i]),
                    "meanRegretPct": float(mean_reg[best_i]),
                    "meanRank": float(mean_rank[best_i]),
                    "wins": int(wins[best_i]),
                    "top5": top5,
                },
                "ergonomics": e,
            })
    finally:
        pool.close()

    # Cross-audit all 13 curated champions under BOTH 21/12/42 and their robustPolicy on Latest Upstream v5 (a551021)!
    print("\n=== Latest Upstream v5 Cross-Audit under Robust Policies ===", flush=True)
    pool_v5 = WorkerPool(n_workers=min(8, n_workers), motor_path=MOTOR_V5, error_path=ERROR_V5, atomic_input=POLICY_INPUT)
    try:
        hd_v5 = pool_v5.evaluate_state(hd_cfg["state"], req_id="hd_v5", policy={"word2": "21", "word3": "12", "word4": "42"})
        hd_v5_sc = hd_v5["score"]
        for item in curated_out:
            pol = item["robustPolicy"]["policy"]
            vr = pool_v5.evaluate_state(item["state"], req_id=f"v5_{item['id']}", policy=pol)
            item["v5Robust"] = {
                "score": vr["score"],
                "deltaVsHuandao": vr["score"] - hd_v5_sc,
                "scenarios": vr["scenarios"],
            }
            print(
                f"  {item['id']:17s} ({item['robustPolicy']['key']}) v5={vr['score']:.5f} (vsHD={vr['score']-hd_v5_sc:+.4f}) "
                f"5x_v5={vr['scenarios']['5']:.4f}",
                flush=True,
            )
    finally:
        pool_v5.close()

    db = {
        "schemaVersion": "samecol-2330-curated-frontiers-v1",
        "date": "2026-12-24",
        "contract": d0["contract"],
        "huandaoBaseline": d0["huandaoBaseline"],
        "policyAuditScope": "All 144 standard 21x26/23x30 word auxiliary policies (2 x 6 x 12) x 4,096 independent fee scenarios {1,2,3,5}^6",
        "evalSummary": {"batchEEvals": pool.eval_count, "seconds": time.monotonic() - began},
        "champions": curated_out,
    }
    out_path = ROOT / "research/config/toned-2330-curated-frontiers.json"
    out_path.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"\nBatch E complete in {(time.monotonic()-began)/60:.1f} min ({pool.eval_count} evals) -> {out_path}", flush=True)


if __name__ == "__main__":
    main()
