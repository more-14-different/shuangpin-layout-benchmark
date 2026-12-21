"""Phase 5 (Batch 5 — Grand Finale):
  Stage 5A (~15 min): Finish 2-hop closure on Phase 4's 4 newly-broken-through champions.
  Stage 5B (~45 min): Empirical D=3 marginal-gain & saturation probe across 5 core tracks
                      (rp45_wsx4, rp55_wsx4, ergo_all4_rp45, rp75_wsx4, unr_wsx4) so we have
                      an apples-to-apples D=0 -> D=1 -> D=2 -> D=3 saturation curve!
  Stage 5C (~25 min): Full 144 Word-Auxiliary-Policy × 4,096 Independent Fee-Scenario ({1,2,3,5}^6)
                      minimax-regret robustness audit across 16 flagship layouts (Liandao + D=0/1/2),
                      plus latest upstream v5 verification under each layout's robust policy!
  Output: Unified master JSON research/config/toned-2323-d0-d1-d2-samecol-ckt61-v7-frontier.json
          (and synchronized P_D0 / P_D1 / P_D2 files).
"""
from __future__ import annotations

import argparse
import concurrent.futures
import itertools
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2323_common import (
    CACHE,
    META_PATH,
    SOUND_KEYS_23,
    WorkerPool,
    canonicalize_state,
    format_layout_diagram,
    memory_2323,
    state_hash,
)
from samecol_2323_d12_lib import (
    ERROR_V5,
    MOTOR_V5,
    ORDINARY_NAMES,
    EvalLedger,
    audit_finalists_frozen_and_v5,
    build_first_keys,
    fast_onset_score,
    load_syllable_stats,
    onset_moves,
    onset_summary,
    penalized_objective,
    satisfies_track,
    steepest_descent_joint,
)
from samecol_2323_phase3_cross_d_ils import (
    P_D0,
    P_D1,
    P_D2,
    save_frontier_json,
    specs_for_d,
)
from samecol_2323_phase4_2hop_tunnel import (
    load_bests_from_json,
    targeted_2hop_closure,
)

POLICY_INPUT = CACHE / "policy-input.json"
OUT_MASTER = ROOT / "research/config/toned-2323-d0-d1-d2-samecol-ckt61-v7-frontier.json"


def all_144_policies() -> list[dict[str, str]]:
    w2 = ["12", "21"]
    w3 = ["".join(p) for p in itertools.permutations("123")]
    w4 = ["".join(p) for p in itertools.permutations("1234", 2)]
    return [{"word2": a, "word3": b, "word4": c} for a in w2 for b in w3 for c in w4]


def policy_label(pol: dict[str, str]) -> str:
    return f"{pol['word2']}/{pol['word3']}/{pol['word4']}"


def compute_4096_scores_matrix(
    policy_results: list[dict],
    meta: dict,
) -> np.ndarray:
    """Vectorized exact CKT 6.1 v7 scores across ALL 4^6 = 4,096 independent fee-multiplier scenarios
    {1, 2, 3, 5}^6 for a list of P policies. Returns float64 array of shape (P, 4096).
    """
    q = np.array(meta["q"], dtype=np.float64)  # (5,)
    base_fees = np.array(meta["baseFees"], dtype=np.float64)  # (6,)
    mults = np.array(list(itertools.product([1.0, 2.0, 3.0, 5.0], repeat=6)), dtype=np.float64)  # (4096, 6)
    fees = mults * base_fees[None, :]  # (4096, 6)

    def ref_costs(cid: str) -> np.ndarray:
        raw = meta["classicRaw"][cid]
        motor = np.array([t["motor"] for t in raw["tracks"]], dtype=np.float64)  # (5,)
        mass = np.array([t["mass"] for t in raw["tracks"]], dtype=np.float64)  # (5,)
        fc = np.array(raw["feeComponents"], dtype=np.float64)  # (5, 6)
        # cost[s, i] = (motor[i] + sum_j fees[s, j] * fc[i, j]) / mass[i]
        return (motor[None, :] + fees @ fc.T) / mass[None, :]  # (4096, 5)

    ca = ref_costs("classic-shape")  # (4096, 5)
    cb = ref_costs("classic-tone")   # (4096, 5)
    base = 0.5 * (ca + cb)           # (4096, 5)

    def raw_l4(c: np.ndarray) -> np.ndarray:
        return np.sum(q[None, :] * ((c / base) ** 4), axis=1) ** 0.25  # (4096,)

    ra = raw_l4(ca)
    rb = raw_l4(cb)
    denom = 0.5 * (ra + rb)  # (4096,)

    P = len(policy_results)
    out = np.empty((P, 4096), dtype=np.float64)
    for idx, res in enumerate(policy_results):
        motor = np.array([t["motor"] for t in res["tracks"]], dtype=np.float64)
        mass = np.array([t["mass"] for t in res["tracks"]], dtype=np.float64)
        fc = np.array(res["feeComponents"], dtype=np.float64)
        c = (motor[None, :] + fees @ fc.T) / mass[None, :]
        r = np.sum(q[None, :] * ((c / base) ** 4), axis=1) ** 0.25
        out[idx] = 10.0 * r / denom
    return out


def generate_d3_expansions(base_state: dict, stats: dict[str, Any], top_k: int = 160) -> list[dict]:
    """Expand a D=2 state into top D=3 candidates by adding 1 more ordinary initial move
    (and smartly allowing zh/ch/sh/AEO to utilize the newly freed home key!).
    """
    fk0 = base_state["firstKeys"]
    gk0 = base_state["groupKeys"]
    pt0 = base_state["partition"]
    cur_mv = dict(onset_moves(fk0))
    zh0, ch0, sh0, aeo0 = fk0[25], fk0[2], fk0[16], fk0[20]
    slots0 = [zh0, ch0, sh0, aeo0]

    scored: list[tuple[float, list[str]]] = []
    seen: set[tuple[str, ...]] = set()
    targets_pool = [";", "/", "S", "C", "R", "K", "F", "P", "Q", "B", "N", "M", "Z", "X", "J", "L"]

    for new_atom in ORDINARY_NAMES:
        if new_atom in cur_mv:
            continue
        nh = new_atom.upper()
        for dst in targets_pool:
            if dst == nh:
                continue
            mv3 = dict(cur_mv)
            mv3[new_atom] = dst
            # Option 1: keep zh/ch/sh/AEO unchanged
            fks_try = [build_first_keys(mv3, zh0, ch0, sh0, aeo0)]
            # Option 2: move any one of {zh, ch, sh, AEO} into the newly freed key `nh`!
            for si in range(4):
                s2 = list(slots0)
                s2[si] = nh
                if len(set(s2)) == 4:
                    fks_try.append(build_first_keys(mv3, s2[0], s2[1], s2[2], s2[3]))
            for fk3 in fks_try:
                t = tuple(fk3)
                if t in seen:
                    continue
                seen.add(t)
                sc = fast_onset_score(fk3, stats)
                scored.append((sc["coll"] + 0.002 * (23.0 - sc["used_keys"]), fk3))

    scored.sort(key=lambda x: x[0])
    # Take diverse mix: top overall + top low-RP + top low-LP
    chosen: dict[tuple[str, ...], list[str]] = {}
    for _, fk in scored[: top_k // 2]:
        chosen[tuple(fk)] = fk
    low_rp = [fk for _, fk in scored if fast_onset_score(fk, stats)["rp_init"] <= 0.030]
    for fk in low_rp[: top_k // 3]:
        chosen[tuple(fk)] = fk
    low_lp = [fk for _, fk in scored if fast_onset_score(fk, stats)["lp_init"] <= 0.045 and fast_onset_score(fk, stats)["rp_init"] <= 0.040]
    for fk in low_lp[: top_k // 4]:
        chosen[tuple(fk)] = fk

    return [
        {"firstKeys": fk, "groupKeys": [list(r) for r in gk0], "partition": list(pt0)}
        for fk in list(chosen.values())[:top_k]
    ]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=95.0)
    parser.add_argument("--workers", type=int, default=14)
    args = parser.parse_args()

    t_start = time.monotonic()
    total_s = args.budget_minutes * 60.0
    dl_5a = t_start + total_s * 0.16
    dl_5b = t_start + total_s * 0.65

    stats = load_syllable_stats()
    specs_by_d = {d: specs_for_d(d) for d in (0, 1, 2)}
    spec_map_by_d = {d: {s["name"]: s for s in specs_by_d[d]} for d in (0, 1, 2)}

    print(f"=== Phase 5 (Final 2-Hop Polish + D=3 Saturation Probe + 144-Policy×4096 Audit) | budget={args.budget_minutes:.1f}m ===", flush=True)
    pool = WorkerPool(n_workers=args.workers)
    ledger = EvalLedger(pool)

    bests_by_d: dict[int, dict[str, dict]] = {}
    closed_by_d: dict[int, dict[str, bool]] = {}
    for d_val, p in ((0, P_D0), (1, P_D1), (2, P_D2)):
        bests_by_d[d_val], closed_by_d[d_val] = load_bests_from_json(p, ledger)

    def absorb(d_val: int, rec: dict | None):
        if rec is None or rec["memory"]["D"] != d_val:
            return
        for sp in specs_by_d[d_val]:
            if satisfies_track(rec, sp, target_d=d_val):
                nm = sp["name"]
                if nm not in bests_by_d[d_val] or rec["score1x"] < bests_by_d[d_val][nm]["score1x"] - 1e-7:
                    bests_by_d[d_val][nm] = rec
                    closed_by_d[d_val][nm] = False

    d3_bests: dict[str, dict] = {}
    d3_closed: dict[str, bool] = {}

    try:
        # ── Stage 5A: Final 2-Hop Closure on Phase 4's 4 Newly-Broken-Through Champions ──
        print("\n[Stage 5A] Final 2-hop closure on Phase 4's 4 newly improved champions...", flush=True)
        polish_list = [
            (2, "ergo_all4_rp45"),
            (2, "unr_vsplit5_pcol"),
            (1, "rp75_wsx4"),
            (1, "ergo_dual_pinky"),
        ]
        for d_val, tname in polish_list:
            if time.monotonic() >= dl_5a or tname not in bests_by_d[d_val]:
                continue
            sp = spec_map_by_d[d_val][tname]
            cur = bests_by_d[d_val][tname]
            before = cur["score1x"]
            f_dl = min(dl_5a, time.monotonic() + 240.0)
            end_r, cl2, imp = targeted_2hop_closure(ledger, cur, sp, d_val, stats, f_dl, top_k_near=24)
            absorb(d_val, end_r)
            if end_r["hash"] == bests_by_d[d_val][tname]["hash"]:
                closed_by_d[d_val][tname] = cl2
            print(
                f"  [5A] D={d_val} {tname:18s}: {before:.6f} -> {bests_by_d[d_val][tname]['score1x']:.6f} (imp={imp}, 2hop_closed={cl2}, evals={ledger.new_evals})",
                flush=True,
            )

        # ── Stage 5B: Empirical D=3 Saturation Probe Across 5 Core Tracks ──
        print("\n[Stage 5B] Empirical D=3 saturation probe across 5 core tracks (rp45, rp55, all4_rp45, rp75, unr)...", flush=True)
        d3_tracks = ["rp45_wsx4", "rp55_wsx4", "ergo_all4_rp45", "rp75_wsx4", "unr_wsx4"]
        rem_5b = max(120.0, dl_5b - time.monotonic())
        per_d3 = rem_5b / len(d3_tracks)

        for tname in d3_tracks:
            if time.monotonic() >= dl_5b:
                break
            sp = spec_map_by_d[2][tname]
            base_d2 = bests_by_d[2][tname]
            t_dl = min(dl_5b, time.monotonic() + per_d3)

            # Generate top 160 D=3 expansions from this D=2 champion!
            d3_cands = generate_d3_expansions(base_d2["state"], stats, top_k=160)
            recs = ledger.eval_batch([(st, f"d3_exp:{tname}") for st in d3_cands])
            feas = [r for r in recs if satisfies_track(r, sp, target_d=3)]
            # Pick top 2 distinct moved-initial triples (or top penalized if none feasible yet)
            if feas:
                feas.sort(key=lambda r: r["score1x"])
                starts = [feas[0]]
                mv0 = tuple(onset_moves(feas[0]["state"]["firstKeys"]))
                for r in feas[1:]:
                    if tuple(onset_moves(r["state"]["firstKeys"])) != mv0:
                        starts.append(r)
                        break
            else:
                valid3 = [r for r in recs if r["memory"]["D"] == 3]
                valid3.sort(key=lambda r: penalized_objective(r, sp))
                starts = valid3[:2]

            best_r = None
            best_cl = False
            for si, st_r in enumerate(starts):
                if time.monotonic() >= t_dl:
                    break
                sub_dl = min(t_dl, time.monotonic() + (t_dl - time.monotonic()) / max(1, len(starts) - si))
                end_r, is_cl = steepest_descent_joint(
                    ledger, st_r, sp, target_d=3, stats=stats,
                    max_rounds=18, deadline=sub_dl, include_onset_every=1,
                    max_alt_onset_moves=55, include_root_swaps=True,
                )
                if satisfies_track(end_r, sp, target_d=3):
                    if best_r is None or end_r["score1x"] < best_r["score1x"] - 1e-7:
                        best_r, best_cl = end_r, is_cl
            if best_r is not None:
                d3_bests[tname] = best_r
                d3_closed[tname] = best_cl
                delta_d2 = best_r["score1x"] - base_d2["score1x"]
                e = best_r["ergonomics"]
                m = best_r["memory"]
                print(
                    f"  [5B] D=3 {tname:15s}: {best_r['score1x']:.6f} (vs D=2 {base_d2['score1x']:.6f} => {delta_d2:+.4f}, closed={best_cl}) | "
                    f"M={m['lower']}/{m['guard']} | {onset_summary(best_r['state']['firstKeys'])} | "
                    f"LP4={100*e['lpPeak4']:.2f}% RP4={100*e['rpPeak4']:.2f}% LI4={100*e['liPeak4']:.2f}% RI4={100*e['riPeak4']:.2f}%",
                    flush=True,
                )
    finally:
        pool.close()

    # Re-verify updated D=0, D=1, D=2 AND D=3 under frozen + latest upstream v5!
    print("\n[Audit 1] Re-verifying D=0, D=1, D=2, and D=3 probe under frozen + latest upstream v5...", flush=True)
    e0 = save_frontier_json(P_D0, 0, bests_by_d[0], closed_by_d[0], specs_by_d[0], stats["sylTriples"], ledger.new_evals, args.workers)
    e1 = save_frontier_json(P_D1, 1, bests_by_d[1], closed_by_d[1], specs_by_d[1], stats["sylTriples"], ledger.new_evals, args.workers)
    e2 = save_frontier_json(P_D2, 2, bests_by_d[2], closed_by_d[2], specs_by_d[2], stats["sylTriples"], ledger.new_evals, args.workers)

    d3_map = {rec["hash"]: ([tname], rec, d3_closed.get(tname, False)) for tname, rec in d3_bests.items()}
    baseline_liandao, e3 = audit_finalists_frozen_and_v5(d3_map, stats["sylTriples"], n_workers=min(10, args.workers))

    # ── Stage 5C: Full 144 Word-Auxiliary-Policy × 4,096 Fee-Scenario Minimax-Regret Audit ──
    print("\n[Stage 5C] Running FULL 144 Word-Auxiliary-Policy × 4,096 Fee-Scenario Audit on 16 flagship layouts...", flush=True)
    liandao_cfg = json.loads((ROOT / "research/config/toned-2121-wsx4-nv-qr.json").read_text(encoding="utf8"))

    # Select 16 flagship layouts spanning Liandao + D=0 + D=1 + D=2!
    flagship_targets: list[tuple[str, dict]] = [("Liandao_21x21_D2", liandao_cfg["state"])]
    pick_specs = [
        ("D0_rp45_wsx4", 0, "rp45_wsx4"),
        ("D0_rp55_wsx4", 0, "rp55_wsx4"),
        ("D0_rp75_wsx4", 0, "rp75_wsx4"),
        ("D0_unr_wsx4", 0, "unr_wsx4"),
        ("D1_rp45_wsx4_5col", 1, "rp45_wsx4"),
        ("D1_rp55_wsx4", 1, "rp55_wsx4"),
        ("D1_rp55_g8_lowM", 1, "rp55_g8_lowM"),
        ("D1_ergo_all4_strict", 1, "ergo_all4_strict"),
        ("D1_rp75_wsx4_5col", 1, "rp75_wsx4"),
        ("D1_unr_vsplit5_6col", 1, "unr_vsplit5_pcol"),
        ("D2_rp45_wsx4_5col", 2, "rp45_wsx4"),
        ("D2_ergo_all4_rp45", 2, "ergo_all4_rp45"),
        ("D2_ergo_all4_strict", 2, "ergo_all4_strict"),
        ("D2_ergo_dual_pinky", 2, "ergo_dual_pinky"),
        ("D2_rp55_wsx4_5col", 2, "rp55_wsx4"),
        ("D2_unr_wsx4_bkswap", 2, "unr_wsx4"),
    ]
    for label, dv, tr in pick_specs:
        if tr in bests_by_d[dv]:
            flagship_targets.append((label, bests_by_d[dv][tr]["state"]))

    policies = all_144_policies()
    default_pol = {"word2": "21", "word3": "231", "word4": "14"}
    default_idx = policies.index(default_pol)
    meta = json.loads(META_PATH.read_text(encoding="utf8"))

    pool_pol = WorkerPool(n_workers=args.workers, atomic_input=POLICY_INPUT)
    policy_audit_results: list[dict[str, Any]] = []
    try:
        # Sanity check bit-exact agreement on Liandao under 21/231/14
        check_res = pool_pol.evaluate_state(liandao_cfg["state"], "pol_chk", policy=default_pol)
        diff_chk = abs(check_res["score"] - baseline_liandao["frozen"]["score1x"])
        print(f"  Policy-input calibration check (Liandao 21/231/14): score={check_res['score']:.6f}, diff={diff_chk:.2e}", flush=True)
        assert diff_chk < 1e-6, f"policy-input mismatch: {diff_chk}"

        for label, st in flagship_targets:
            t_lay = time.monotonic()
            with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
                futs = [
                    ex.submit(pool_pol.evaluate_state, st, f"{label}:{policy_label(pol)}", pol)
                    for pol in policies
                ]
                pol_res = [f.result() for f in futs]

            # Exact 144 x 4096 score matrix
            mat = compute_4096_scores_matrix(pol_res, meta)  # (144, 4096)
            best_per_scen = mat.min(axis=0, keepdims=True)  # (1, 4096)
            rel_regret = (mat - best_per_scen) / best_per_scen  # (144, 4096)
            max_regret = rel_regret.max(axis=1)   # (144,)
            mean_regret = rel_regret.mean(axis=1) # (144,)

            # Minimax-robust policy (min max_regret, tie-break mean_regret)
            order = sorted(range(len(policies)), key=lambda i: (float(max_regret[i]), float(mean_regret[i])))
            rob_idx = order[0]
            rob_pol = policies[rob_idx]
            best1x_idx = int(np.argmin([r["score"] for r in pol_res]))
            best5x_idx = int(np.argmin([r["scenarios"]["5"] for r in pol_res]))

            rec = {
                "label": label,
                "hash": state_hash(st),
                "defaultPolicy": policy_label(default_pol),
                "default1x": pol_res[default_idx]["score"],
                "default5x": pol_res[default_idx]["scenarios"]["5"],
                "defaultMaxRelRegret": float(max_regret[default_idx]),
                "defaultMeanRelRegret": float(mean_regret[default_idx]),
                "robustPolicy": policy_label(rob_pol),
                "robustPolicyDict": rob_pol,
                "robust1x": pol_res[rob_idx]["score"],
                "robust5x": pol_res[rob_idx]["scenarios"]["5"],
                "robustScenarios": pol_res[rob_idx]["scenarios"],
                "robustMaxRelRegret": float(max_regret[rob_idx]),
                "robustMeanRelRegret": float(mean_regret[rob_idx]),
                "deltaRobustVsDefault1x": pol_res[rob_idx]["score"] - pol_res[default_idx]["score"],
                "deltaRobustVsDefault5x": pol_res[rob_idx]["scenarios"]["5"] - pol_res[default_idx]["scenarios"]["5"],
                "best1xPolicy": policy_label(policies[best1x_idx]),
                "best1xScore": pol_res[best1x_idx]["score"],
                "best5xPolicy": policy_label(policies[best5x_idx]),
                "best5xScore": pol_res[best5x_idx]["scenarios"]["5"],
                "top3RobustPolicies": [
                    {
                        "policy": policy_label(policies[i]),
                        "maxRelRegret": float(max_regret[i]),
                        "meanRelRegret": float(mean_regret[i]),
                        "score1x": pol_res[i]["score"],
                        "score5x": pol_res[i]["scenarios"]["5"],
                    }
                    for i in order[:3]
                ],
            }
            policy_audit_results.append(rec)
            print(
                f"  [144-POL] {label:22s} | def(21/231/14)={rec['default1x']:.6f} (maxReg={100*rec['defaultMaxRelRegret']:.3f}%) | "
                f"robust={rec['robustPolicy']:9s} 1x={rec['robust1x']:.6f} 5x={rec['robust5x']:.5f} (maxReg={100*rec['robustMaxRelRegret']:.3f}%, Δ1x={rec['deltaRobustVsDefault1x']:+.5f}) [{time.monotonic()-t_lay:.1f}s]",
                flush=True,
            )
    finally:
        pool_pol.close()

    # Also evaluate each flagship's robustPolicy on the latest upstream v5 table!
    print("\n[Audit 2] Verifying flagship layouts under their minimax-robust policy on latest upstream v5 table...", flush=True)
    pool_v5p = WorkerPool(n_workers=min(10, args.workers), motor_path=MOTOR_V5, error_path=ERROR_V5, atomic_input=POLICY_INPUT)
    try:
        li_rob_v5 = pool_v5p.evaluate_state(flagship_targets[0][1], "li_v5_rob", policy=policy_audit_results[0]["robustPolicyDict"])
        for (label, st), prec in zip(flagship_targets, policy_audit_results):
            rv5 = pool_v5p.evaluate_state(st, f"v5_rob:{label}", policy=prec["robustPolicyDict"])
            prec["robustLatestV5_1x"] = rv5["score"]
            prec["robustLatestV5_DeltaVsLiandao"] = rv5["score"] - li_rob_v5["score"]
    finally:
        pool_v5p.close()

    # Build unified D=0 -> D=1 -> D=2 -> D=3 marginal-gain comparison table
    def best_in_entries(entries: list[dict], track: str) -> dict | None:
        cands = [e for e in entries if track in e["tracks"]]
        return min(cands, key=lambda x: x["frozen"]["score1x"]) if cands else None

    sat_tracks = ["rp45_wsx4", "rp55_wsx4", "ergo_all4_rp45", "ergo_all4_strict", "ergo_dual_pinky", "rp75_wsx4", "unr_wsx4", "unr_vsplit5_pcol"]
    saturation_summary = {}
    for tr in sat_tracks:
        row = {}
        for dv, ents in ((0, e0), (1, e1), (2, e2), (3, e3)):
            b = best_in_entries(ents, tr)
            if b is not None:
                row[f"D{dv}"] = {
                    "hash": b["hash"],
                    "score1x": b["frozen"]["score1x"],
                    "score5x": b["frozen"]["scenarios"]["5"],
                    "v5Delta": b["latestUpstreamV5"]["deltaVsLiandao"],
                    "memory": f"G{b['memory']['g']} M={b['memory']['lower']}/{b['memory']['guard']}",
                    "onset": b["onset"],
                    "LP4": b["ergonomics"]["lpPeak4"],
                    "RP4": b["ergonomics"]["rpPeak4"],
                    "LI4": b["ergonomics"]["liPeak4"],
                    "RI4": b["ergonomics"]["riPeak4"],
                    "SFBc": b["ergonomics"]["sfbChar"],
                    "closed": b["closed"],
                }
        saturation_summary[tr] = row

    master = {
        "version": "toned-2323-d0-d1-d2-samecol-ckt61-v7-master-v1",
        "contract": {
            "capacity": [23, 23],
            "soundKeys": "BCDEFGHJKLMNPQRSTWXYZ;/",
            "auxiliaryKeySet": "AVUIO",
            "shapeKeysByMeaning": "AVUIO",
            "toneKeysByTone": "IVUAO",
            "toneDigitsByShapeMeaning": "42310",
            "toneRegions": {"tone4_upper": "QWERTYP", "tone23_home": "SDFGHJKL;", "tone15_lower": "ZXCBNM/"},
            "defaultWordAuxiliaryPolicy": {"word2": "21", "word3": "231", "word4": "14"},
            "ckt61Version": "ckt61-progressive-annealing-v7-pair-merge",
            "profile": "21x21-toned",
        },
        "baselineLiandao": baseline_liandao,
        "saturationD0ToD3": saturation_summary,
        "d3ProbeFinalists": e3,
        "policyAudit144x4096": policy_audit_results,
        "phase5NewEvals": ledger.new_evals + len(flagship_targets) * (len(policies) + 1),
        "elapsedSeconds": round(time.monotonic() - t_start, 1),
    }
    OUT_MASTER.write_text(json.dumps(master, ensure_ascii=False, indent=2), encoding="utf8")

    print("\n=== D=0 -> D=1 -> D=2 -> D=3 SATURATION CURVE (Frozen 1x) ===", flush=True)
    for tr, row in saturation_summary.items():
        parts = []
        prev = None
        for dv in (0, 1, 2, 3):
            k = f"D{dv}"
            if k in row:
                sc = row[k]["score1x"]
                dlt = f"({sc-prev:+.4f})" if prev is not None else ""
                parts.append(f"D{dv}={sc:.4f}{dlt}")
                prev = sc
            else:
                parts.append(f"D{dv}=n/a")
        print(f"  {tr:18s} | " + " -> ".join(parts), flush=True)

    print(f"\nSaved unified master JSON -> {OUT_MASTER} (elapsed={(time.monotonic()-t_start)/60:.1f} min)", flush=True)


if __name__ == "__main__":
    main()
