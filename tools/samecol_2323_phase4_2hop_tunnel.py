"""Phase 4 (Batch 4): 100% 1-Hop Completion + Targeted 2-Hop Pair-Composition Closure
+ Soft-Slack Multi-Step Ergonomic Tunneling across D=0, D=1, and D=2!

Three surgical stages (~135 min budget, ~35,000 exact CKT 6.1 v7 evals):
  Stage 4A (~25 min): Finish closing EVERY remaining unclosed [.] track across D=0, D=1, D=2.
  Stage 4B (~55 min): Soft-Slack Multi-Step Tunneling (2..4-step simultaneous Q/P/Z/R + onset moves
                      with temporary +0.4% pinky slack) attacking ergo_all4_rp45 (D=0/1/2) and
                      ergo_dual_pinky (D=1/2), plus low-M M<=15/16 tracks!
  Stage 4C (~55 min): Targeted 2-Hop Pair-Composition Closure on ALL 16 flagship champions across
                      D=0, D=1, D=2 (composing top-24 1-hop near-misses with each other + simultaneous
                      onset×rhyme moves; whenever ANY 2-hop move improves a champion, re-close 1-hop!).
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2323_common import (
    CACHE,
    TONE_REGIONS_23,
    WorkerPool,
    canonicalize_state,
    memory_2323,
    state_hash,
)
from samecol_2323_d12_lib import (
    EvalLedger,
    audit_finalists_frozen_and_v5,
    generate_onset_neighbors,
    generate_rhyme_neighbors,
    load_syllable_stats,
    onset_summary,
    penalized_objective,
    perturb_state,
    satisfies_family,
    satisfies_track,
    steepest_descent_joint,
)
from samecol_2323_phase3_cross_d_ils import (
    P_D0,
    P_D1,
    P_D2,
    print_summary,
    save_frontier_json,
    specs_for_d,
)


def load_bests_from_json(path: Path, ledger: EvalLedger) -> tuple[dict[str, dict], dict[str, bool]]:
    data = json.loads(path.read_text(encoding="utf8"))
    bests: dict[str, dict] = {}
    closed: dict[str, bool] = {}
    for fin in data["finalists"]:
        rec = {
            "hash": fin["hash"],
            "tag": "loaded",
            "state": fin["state"],
            "memory": fin["memory"],
            "score1x": fin["frozen"]["score1x"],
            "scenarios": fin["frozen"]["scenarios"],
            "ergonomics": fin["ergonomics"],
        }
        ledger.records[rec["hash"]] = rec
        for tr in fin["tracks"]:
            if tr not in bests or rec["score1x"] < bests[tr]["score1x"]:
                bests[tr] = rec
                closed[tr] = bool(fin.get("closed", False))
    return bests, closed


def apply_delta_pair(base_state: dict, s1: dict, s2: dict, family: str, max_merges: int, target_d: int) -> dict | None:
    """Compose two 1-hop neighbor states (s1 and s2) relative to base_state into a true 2-hop candidate!"""
    g = len(base_state["groupKeys"][0])
    # FirstKeys delta
    fk = list(base_state["firstKeys"])
    fk1, fk2 = s1["firstKeys"], s2["firstKeys"]
    if fk1 != base_state["firstKeys"] and fk2 == base_state["firstKeys"]:
        fk = list(fk1)
    elif fk2 != base_state["firstKeys"] and fk1 == base_state["firstKeys"]:
        fk = list(fk2)
    elif fk1 != base_state["firstKeys"] and fk2 != base_state["firstKeys"]:
        # Combine non-conflicting atom diffs
        for i in range(26):
            if fk1[i] != base_state["firstKeys"][i]:
                fk[i] = fk1[i]
            elif fk2[i] != base_state["firstKeys"][i]:
                fk[i] = fk2[i]

    # GroupKeys delta
    gk = [list(r) for r in base_state["groupKeys"]]
    if len(s1["groupKeys"][0]) == g and len(s2["groupKeys"][0]) == g:
        for r in range(3):
            for c in range(g):
                b = base_state["groupKeys"][r][c]
                if s1["groupKeys"][r][c] != b:
                    gk[r][c] = s1["groupKeys"][r][c]
                elif s2["groupKeys"][r][c] != b:
                    gk[r][c] = s2["groupKeys"][r][c]

    # Partition delta
    pt = list(base_state["partition"])
    for i in range(18):
        b = base_state["partition"][i]
        if s1["partition"][i] != b:
            pt[i] = s1["partition"][i]
        elif s2["partition"][i] != b:
            pt[i] = s2["partition"][i]

    cand = canonicalize_state({"firstKeys": fk, "groupKeys": gk, "partition": pt})
    h_c = state_hash(cand)
    if h_c in (state_hash(base_state), state_hash(s1), state_hash(s2)):
        return None
    m = memory_2323(cand)
    if (
        m["valid"]
        and m["D"] == target_d
        and m["wy"] == 0
        and m["carriers"] == 1
        and m["g"] == g
        and m["merges"] <= max_merges
        and satisfies_family(cand, family)
    ):
        return cand
    return None


def targeted_2hop_closure(
    ledger: EvalLedger,
    cur: dict,
    spec: dict,
    target_d: int,
    stats: dict[str, Any],
    deadline: float,
    top_k_near: int = 24,
) -> tuple[dict, bool, int]:
    """Targeted 2-hop pair-composition closure:
    1. Evaluate full 1-hop neighborhood (rhyme + onset).
    2. Take top `top_k_near` near-miss 1-hop neighbors (ranked by softly-penalized score so
       ergonomic-boundary near-misses are INCLUDED!).
    3. Compose all C(top_k_near, 2) pairs into genuine 2-hop candidates (simultaneous root+key,
       root+root, key+key, AND onset+rhyme moves!).
    4. If ANY feasible 2-hop candidate strictly improves cur, immediately run full 1-hop closure
       from the winner and repeat!
    Returns (best_rec, is_2hop_closed, improvements_count).
    """
    improvements = 0
    while time.monotonic() < deadline:
        nbs = generate_rhyme_neighbors(
            cur["state"],
            spec["family"],
            spec["max_merges"],
            include_root_swaps=True,
            include_group_triple_swaps=True,
            include_row_swaps=True,
        )
        if target_d >= 1:
            nbs.extend(generate_onset_neighbors(cur["state"], target_d, stats, max_alt_moves=55))
        else:
            # For D=0, also include zh/ch/sh/AEO 1-hop onset neighbors!
            nbs.extend(generate_onset_neighbors(cur["state"], 0, stats, max_alt_moves=0))

        recs = ledger.eval_batch([(st, f"2hop_1:{spec['name']}") for st in nbs])
        # First check if any 1-hop already improves
        better_1 = [
            r for r in recs
            if satisfies_track(r, spec, target_d) and r["score1x"] < cur["score1x"] - 1e-7
        ]
        if better_1:
            best1 = min(better_1, key=lambda r: r["score1x"])
            cur, _ = steepest_descent_joint(
                ledger, best1, spec, target_d, stats, max_rounds=15, deadline=deadline,
                include_onset_every=1, max_alt_onset_moves=70 if target_d >= 1 else 0, include_root_swaps=True,
            )
            improvements += 1
            continue

        # Select top_k_near diverse near-misses:
        # Half ranked by pure score1x (even if slightly over ergonomic cap by <=0.5%!),
        # Half ranked by penalized_objective (ergonomic-reducing moves!)
        valid_recs = [r for r in recs if r["hash"] != cur["hash"] and r["memory"]["D"] == target_d]
        by_raw = sorted(valid_recs, key=lambda r: r["score1x"])[: top_k_near // 2]
        by_pen = sorted(valid_recs, key=lambda r: penalized_objective(r, spec))[: top_k_near // 2]
        # Also include top 6 ergonomic-relieving moves (lowest lpPeak4 + rpPeak4)!
        by_erg = sorted(valid_recs, key=lambda r: r["ergonomics"]["lpPeak4"] + r["ergonomics"]["rpPeak4"])[:6]
        pool_near: dict[str, dict] = {}
        for r in by_raw + by_pen + by_erg:
            pool_near[r["hash"]] = r
        near_list = list(pool_near.values())

        # Compose pairs -> true 2-hop states!
        cand_2hop: dict[str, dict] = {}
        for i in range(len(near_list)):
            for j in range(i + 1, len(near_list)):
                c = apply_delta_pair(
                    cur["state"], near_list[i]["state"], near_list[j]["state"],
                    spec["family"], spec["max_merges"], target_d,
                )
                if c is not None:
                    h = state_hash(c)
                    if h not in cand_2hop:
                        cand_2hop[h] = c

        if not cand_2hop or time.monotonic() >= deadline:
            return cur, True, improvements

        # Cap batch to 360 composed pairs per pass
        c_list = list(cand_2hop.values())[:360]
        r2s = ledger.eval_batch([(st, f"2hop_2:{spec['name']}") for st in c_list])
        better_2 = [
            r for r in r2s
            if satisfies_track(r, spec, target_d) and r["score1x"] < cur["score1x"] - 1e-7
        ]
        if not better_2:
            return cur, True, improvements

        best2 = min(better_2, key=lambda r: r["score1x"])
        print(
            f"    [2-HOP BREAKTHROUGH!] D={target_d} {spec['name']}: {cur['score1x']:.6f} -> {best2['score1x']:.6f} ({best2['score1x']-cur['score1x']:+.5f})",
            flush=True,
        )
        cur, _ = steepest_descent_joint(
            ledger, best2, spec, target_d, stats, max_rounds=15, deadline=deadline,
            include_onset_every=1, max_alt_onset_moves=70 if target_d >= 1 else 0, include_root_swaps=True,
        )
        improvements += 1
    return cur, False, improvements


def soft_slack_tunnel(
    ledger: EvalLedger,
    seed_states: list[dict],
    spec: dict,
    target_d: int,
    stats: dict[str, Any],
    rng: random.Random,
    deadline: float,
) -> dict | None:
    """Multi-step soft-slack tunneling specifically built to break 2-hop ergonomic barriers
    (ergo_all4_rp45 & ergo_dual_pinky):
    - Phase A: descend using relaxed ergonomic caps (+0.45% on LP4/RP4, +0.4% on LI4/RI4)
               starting from fast boundary champions + light-LP/0-P perturbations
    - Phase B: tighten caps smoothly into exact spec via joint steepest descent!
    """
    relaxed = dict(spec)
    relaxed["rp_cap"] = spec["rp_cap"] + 0.0045
    if "lp_cap" in spec:
        relaxed["lp_cap"] = spec["lp_cap"] + 0.0055
    if "li_cap" in spec:
        relaxed["li_cap"] = spec["li_cap"] + 0.005
    if "ri_cap" in spec:
        relaxed["ri_cap"] = spec["ri_cap"] + 0.005

    best_feas: dict | None = None
    # Check existing ledger records first
    for r in ledger.records.values():
        if satisfies_track(r, spec, target_d):
            if best_feas is None or r["score1x"] < best_feas["score1x"]:
                best_feas = r

    # Evaluate seeds & perturbed variants
    evaled_seeds = ledger.eval_batch([(st, f"tun_seed:{spec['name']}") for st in seed_states])
    for r in evaled_seeds:
        if satisfies_track(r, spec, target_d):
            if best_feas is None or r["score1x"] < best_feas["score1x"]:
                best_feas = r

    # Sort seeds by penalized distance to strict spec
    pool_starts = sorted(
        [r for r in evaled_seeds if r["memory"]["D"] == target_d and r["memory"]["g"] == spec["g"] and r["memory"]["merges"] <= spec["max_merges"] and satisfies_family(r["state"], spec["family"])],
        key=lambda r: penalized_objective(r, spec),
    )

    attempt = 0
    while time.monotonic() < deadline and pool_starts:
        attempt += 1
        base = pool_starts[(attempt - 1) % min(6, len(pool_starts))]
        # Kick 2-3 steps to escape local barrier
        if attempt > 2:
            kicked_st = perturb_state(base["state"], spec["family"], spec["max_merges"], target_d, rng, kicks=rng.choice([2, 3]), stats=stats)
            ev = ledger.eval_batch([(kicked_st, f"tun_kick:{spec['name']}:{attempt}")])
            if not ev:
                continue
            start_r = ev[0]
        else:
            start_r = base

        # Step 1: Descend inside relaxed box (tunneling across barrier!)
        mid_dl = min(deadline, time.monotonic() + 45.0)
        mid_r, _ = steepest_descent_joint(
            ledger, start_r, relaxed, target_d, stats,
            max_rounds=5, deadline=mid_dl, include_onset_every=2,
            max_alt_onset_moves=40 if target_d >= 1 else 0, include_root_swaps=False,
        )
        # Step 2: Snap into STRICT ergonomic box with full joint descent!
        snap_dl = min(deadline, time.monotonic() + 75.0)
        end_r, _ = steepest_descent_joint(
            ledger, mid_r, spec, target_d, stats,
            max_rounds=12, deadline=snap_dl, include_onset_every=1,
            max_alt_onset_moves=65 if target_d >= 1 else 0, include_root_swaps=True,
        )
        if satisfies_track(end_r, spec, target_d):
            if best_feas is None or end_r["score1x"] < best_feas["score1x"] - 1e-7:
                print(
                    f"    [TUNNEL HIT!] D={target_d} {spec['name']}: {end_r['score1x']:.6f} | {onset_summary(end_r['state']['firstKeys'])} | "
                    f"LP4={100*end_r['ergonomics']['lpPeak4']:.2f}% RP4={100*end_r['ergonomics']['rpPeak4']:.2f}% LI4={100*end_r['ergonomics']['liPeak4']:.2f}% RI4={100*end_r['ergonomics']['riPeak4']:.2f}%",
                    flush=True,
                )
                best_feas = end_r
                pool_starts.insert(0, end_r)
        elif penalized_objective(end_r, spec) < penalized_objective(base, spec):
            pool_starts.append(end_r)
    return best_feas


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=135.0)
    parser.add_argument("--workers", type=int, default=14)
    parser.add_argument("--seed", type=int, default=20261224)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    t_start = time.monotonic()
    total_s = args.budget_minutes * 60.0
    dl_4a = t_start + total_s * 0.22
    dl_4b = t_start + total_s * 0.58
    dl_4c = t_start + total_s * 0.96

    stats = load_syllable_stats()
    specs_by_d = {d: specs_for_d(d) for d in (0, 1, 2)}
    spec_map_by_d = {d: {s["name"]: s for s in specs_by_d[d]} for d in (0, 1, 2)}

    print(f"=== Phase 4 (100% 1-Hop Completion + Soft-Slack Tunneling + 2-Hop Closure) | budget={args.budget_minutes:.1f}m | workers={args.workers} ===", flush=True)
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

    try:
        # ── Stage 4A: Close ALL Remaining Unclosed [.] Tracks Across D=0, D=1, D=2 ──
        print(f"\n[Stage 4A] Completing 1-hop closure on ALL remaining unclosed tracks across D=0/1/2...", flush=True)
        for d_val in (2, 1, 0):
            for sp in specs_by_d[d_val]:
                nm = sp["name"]
                if nm not in bests_by_d[d_val] or closed_by_d[d_val].get(nm, False):
                    continue
                if time.monotonic() >= dl_4a:
                    break
                cur = bests_by_d[d_val][nm]
                before = cur["score1x"]
                tr_dl = min(dl_4a, time.monotonic() + 180.0)
                end_r, is_cl = steepest_descent_joint(
                    ledger, cur, sp, d_val, stats, max_rounds=20, deadline=tr_dl,
                    include_onset_every=1, max_alt_onset_moves=75 if d_val >= 1 else 0, include_root_swaps=True,
                )
                absorb(d_val, end_r)
                if end_r["hash"] == bests_by_d[d_val][nm]["hash"]:
                    closed_by_d[d_val][nm] = is_cl
                print(
                    f"  [4A] D={d_val} {nm:18s}: {before:.6f} -> {bests_by_d[d_val][nm]['score1x']:.6f} (closed={closed_by_d[d_val].get(nm, False)}, evals={ledger.new_evals})",
                    flush=True,
                )

        # ── Stage 4B: Soft-Slack Ergonomic Tunneling (ergo_all4_rp45 & ergo_dual_pinky!) ──
        print(f"\n[Stage 4B] Soft-Slack Tunneling on ergo_all4_rp45 (D=2/1/0) & ergo_dual_pinky (D=1/2)...", flush=True)
        tunnel_targets = [
            (2, "ergo_all4_rp45", 0.28),
            (1, "ergo_all4_rp45", 0.24),
            (1, "ergo_dual_pinky", 0.22),
            (2, "ergo_dual_pinky", 0.16),
            (0, "ergo_all4_rp45", 0.10),
        ]
        rem_4b = max(60.0, dl_4b - time.monotonic())
        for d_val, tname, share in tunnel_targets:
            if time.monotonic() >= dl_4b:
                break
            sp = spec_map_by_d[d_val][tname]
            # Gather best boundary seeds for this D (rp45, ergo_all4_strict, ergo_dual_pinky, rp55)
            seed_sts = []
            for src_tr in ("ergo_all4_rp45", "ergo_all4_strict", "ergo_dual_pinky", "rp45_wsx4", "rp45_wsx4_pcol", "rp55_wsx4"):
                if src_tr in bests_by_d[d_val]:
                    seed_sts.append(bests_by_d[d_val][src_tr]["state"])
            # For D=1 dual_pinky, also graft D=2 dual_pinky's light-LP rhyme onto D=1 onsets (z>S, k>;, k>S)!
            if d_val == 1 and "ergo_dual_pinky" in bests_by_d[2]:
                lp_st = bests_by_d[2]["ergo_dual_pinky"]["state"]
                for src_tr in ("ergo_all4_strict", "rp45_wsx4", "rp55_wsx4"):
                    if src_tr in bests_by_d[1]:
                        seed_sts.append({
                            "firstKeys": list(bests_by_d[1][src_tr]["state"]["firstKeys"]),
                            "groupKeys": [list(r) for r in lp_st["groupKeys"]],
                            "partition": list(lp_st["partition"]),
                        })
                # Also explicit z>S single-move onset with light-LP rhyme!
                from samecol_2323_d12_lib import build_first_keys
                for fk in (
                    build_first_keys({"z": "S"}, "K", "Z", "E", "R"),
                    build_first_keys({"z": "S"}, "K", ";", "E", "R"),
                    build_first_keys({"z": "S"}, "K", "Z", "E", "C"),
                    build_first_keys({"q": "F"}, "K", ";", "E", "R"),
                ):
                    seed_sts.append({
                        "firstKeys": fk,
                        "groupKeys": [list(r) for r in lp_st["groupKeys"]],
                        "partition": list(lp_st["partition"]),
                    })

            t_dl = min(dl_4b, time.monotonic() + rem_4b * share)
            print(f"  [4B] Tunneling D={d_val} {tname} (budget={rem_4b*share/60:.1f}m, seeds={len(seed_sts)})...", flush=True)
            hit = soft_slack_tunnel(ledger, seed_sts, sp, d_val, stats, rng, t_dl)
            if hit is not None:
                before = bests_by_d[d_val][tname]["score1x"] if tname in bests_by_d[d_val] else 99.0
                absorb(d_val, hit)
                print(f"    -> D={d_val} {tname}: {before:.6f} -> {bests_by_d[d_val][tname]['score1x']:.6f}", flush=True)

        # ── Stage 4C: Targeted 2-Hop Pair-Composition Closure on Flagship Champions ──
        print(f"\n[Stage 4C] Targeted 2-Hop Pair-Composition Closure on 16 flagship D=0/1/2 champions...", flush=True)
        flagships = [
            (2, "rp45_wsx4"), (2, "rp55_wsx4"), (2, "ergo_all4_strict"), (2, "ergo_all4_rp45"),
            (2, "ergo_dual_pinky"), (2, "rp75_wsx4"), (2, "unr_wsx4"), (2, "unr_vsplit5_pcol"),
            (1, "rp45_wsx4"), (1, "rp55_wsx4"), (1, "rp55_wsx4_pcol"), (1, "ergo_all4_strict"),
            (1, "rp75_wsx4"), (1, "unr_wsx4"), (1, "unr_vsplit5_pcol"),
            (0, "rp45_wsx4"), (0, "rp55_wsx4"), (0, "rp75_wsx4"), (0, "unr_wsx4"),
        ]
        rem_4c = max(60.0, dl_4c - time.monotonic())
        per_flag = rem_4c / len(flagships)
        for d_val, tname in flagships:
            if time.monotonic() >= dl_4c or tname not in bests_by_d[d_val]:
                continue
            sp = spec_map_by_d[d_val][tname]
            cur = bests_by_d[d_val][tname]
            before = cur["score1x"]
            f_dl = min(dl_4c, time.monotonic() + max(120.0, per_flag * 1.15))
            end_r, cl2, imp = targeted_2hop_closure(ledger, cur, sp, d_val, stats, f_dl, top_k_near=24)
            absorb(d_val, end_r)
            if end_r["hash"] == bests_by_d[d_val][tname]["hash"]:
                closed_by_d[d_val][tname] = cl2
            print(
                f"  [4C] 2-Hop D={d_val} {tname:18s}: {before:.6f} -> {bests_by_d[d_val][tname]['score1x']:.6f} (imp={imp}, 2hop_closed={cl2}, evals={ledger.new_evals}, t={time.monotonic()-t_start:.0f}s)",
                flush=True,
            )

        # Final dominance propagation within each D
        for d_val in (0, 1, 2):
            for rec in list(bests_by_d[d_val].values()):
                absorb(d_val, rec)

    finally:
        pool.close()

    # Fresh frozen + latest upstream v5 verification across all 3 frontiers!
    print("\n[Phase 4 Final Audit] Re-verifying updated D=0, D=1, D=2 frontiers under frozen + latest v5 tables...", flush=True)
    e0 = save_frontier_json(P_D0, 0, bests_by_d[0], closed_by_d[0], specs_by_d[0], stats["sylTriples"], ledger.new_evals, args.workers)
    e1 = save_frontier_json(P_D1, 1, bests_by_d[1], closed_by_d[1], specs_by_d[1], stats["sylTriples"], ledger.new_evals, args.workers)
    e2 = save_frontier_json(P_D2, 2, bests_by_d[2], closed_by_d[2], specs_by_d[2], stats["sylTriples"], ledger.new_evals, args.workers)

    print_summary(0, e0)
    print_summary(1, e1)
    print_summary(2, e2)
    print(f"\nPhase 4 completed! total_new_evals={ledger.new_evals}, elapsed={(time.monotonic()-t_start)/60:.1f} min", flush=True)


if __name__ == "__main__":
    main()
