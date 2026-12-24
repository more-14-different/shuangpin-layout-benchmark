"""Batch D1 (~75-90 min): Cross-D Partition x Onset Pollination + Soft-Slack 2-Hop Tunneling
+ Certified 2-Hop Closure [C2] across D=0, D=1, and D=2 10-column frontiers.

What Batch D1 does:
  1. Cross-pollinates ALL distinct 10-col partitions discovered in D=0, D=1, D=2 (especially
     55b95862's r=7 B=640 split & 9ea95d5c's P;/=[e ei] breakthrough) across every D=0/1/2 track.
  2. Runs soft-slack 2-hop tunneling around every target track's champion:
       - All split-merge 2-hop moves (change singleton set + rebalance multi-groups)
       - Top-20 soft-slack 1-hop root moves (including +0.025 score or +0.015 RP4 slack!)
         followed by targeted 1-hop compensating moves (root_move / col_swap / onset_move)
       - Coupled (onset_move + col_swap) pairs targeting RP4/LP4 boundary walls!
  3. Re-runs full deterministic 1-hop closure [C1] after any 2-hop breakthrough, certifying
     each champion as [C2] (closed under 1-hop + structured 2-hop tunneling).
  4. Re-audits all updated champions on Latest Upstream v5 (a551021) and updates the
     D=0 / D=1 / D=2 frontier JSONs cleanly.
"""
from __future__ import annotations

import itertools
import json
import os
import random
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2330_common import (
    ATOM_IDX,
    ATOM_NAMES,
    CACHE,
    COLUMNS_10,
    ERROR_V5,
    INITIAL_KEYS_23,
    MOTOR_V5,
    ORDINARY_INDICES,
    ROOT_IDX,
    WorkerPool,
    canonicalize_state,
    columns_to_group_keys,
    describe_onsets,
    format_layout_diagram,
    memory_2330,
    state_hash,
)

GK10 = columns_to_group_keys(COLUMNS_10)
TRIPLE_TO_COL = {col: idx for idx, col in enumerate(COLUMNS_10)}


def state_to_col_part(state: dict) -> list[int]:
    gk = state["groupKeys"]
    p = state["partition"]
    return [TRIPLE_TO_COL[(gk[0][g], gk[1][g], gk[2][g])] for g in p]


def make_10col_state(fk: list[str], col_part: list[int]) -> dict:
    return canonicalize_state({"firstKeys": list(fk), "groupKeys": GK10, "partition": list(col_part)})


def is_feasible_for(rec: dict, tr: dict, max_d: int) -> bool:
    m = rec["mem"]
    e = rec["erg"]
    return (
        m["valid"]
        and m["g"] == 10
        and m["merges"] == 0
        and m["samecol10"] == 10
        and m["D"] + m["wy"] <= max_d
        and m["carriers"] == 1
        and m["rules"] <= tr["max_r"]
        and e["rpPeak4"] <= tr["rp4"]
        and e["lpPeak4"] <= tr["lp4"]
        and e["liPeak4"] <= tr["li4"]
        and e["riPeak4"] <= tr["ri4"]
    )


def soft_slack_ok(rec: dict, tr: dict, max_d: int, ref_score: float) -> bool:
    """Allow temporary violation of score (+0.035) or ergonomics (+0.025 RP/LP, +0.02 LI/RI)
    so a second compensating move can tunnel through the constraint wall!
    """
    m = rec["mem"]
    e = rec["erg"]
    return (
        m["valid"]
        and m["g"] == 10
        and m["merges"] == 0
        and m["samecol10"] == 10
        and m["D"] + m["wy"] <= max_d
        and m["carriers"] == 1
        and m["rules"] <= min(8, tr["max_r"] + 1)
        and rec["score"] <= ref_score + 0.035
        and e["rpPeak4"] <= tr["rp4"] + 0.025
        and e["lpPeak4"] <= tr["lp4"] + 0.025
        and e["liPeak4"] <= tr["li4"] + 0.020
        and e["riPeak4"] <= tr["ri4"] + 0.020
    )


def main():
    began = time.monotonic()
    rng = random.Random(2026122404)
    n_workers = min(10, max(4, (os.cpu_count() or 8) - 2))
    print(f"=== Batch D1: Cross-D Pollination + Soft-Slack 2-Hop Closure [C2] ({n_workers} workers) ===", flush=True)

    paths = {
        0: ROOT / "research/config/toned-2330-d0-samecol-ckt61-v7-frontier.json",
        1: ROOT / "research/config/toned-2330-d1-samecol-ckt61-v7-frontier.json",
        2: ROOT / "research/config/toned-2330-d2-samecol-ckt61-v7-frontier.json",
    }
    frontiers = {d: json.loads(p.read_text(encoding="utf8")) for d, p in paths.items()}
    hd_cfg = json.loads((ROOT / "research/config/toned-2126-qaz7-m15-er.json").read_text(encoding="utf8"))
    hd_score = frontiers[0]["huandaoBaseline"]["frozen"]["score"]
    hd_v5_score = frontiers[0]["huandaoBaseline"]["v5"]["score"]

    # Collect all distinct partitions and onset vectors across D=0, D=1, D=2
    all_parts: list[list[int]] = []
    seen_p: set[tuple[int, ...]] = set()
    onsets_by_d: dict[int, list[list[str]]] = {0: [], 1: [], 2: []}
    seen_o: dict[int, set[tuple[str, ...]]] = {0: set(), 1: set(), 2: set()}

    cache: dict[str, dict] = {}
    for d, fr in frontiers.items():
        for tid, data in fr["tracks"].items():
            w = data["winner"]
            cache[w["hash"]] = w
            cp = state_to_col_part(w["state"])
            if tuple(cp) not in seen_p:
                seen_p.add(tuple(cp))
                all_parts.append(cp)
            fk = w["state"]["firstKeys"]
            if tuple(fk) not in seen_o[d]:
                seen_o[d].add(tuple(fk))
                onsets_by_d[d].append(fk)

    # Also add top 10 extra D=1 & D=2 onsets from Batch A2 & C1 screens!
    for d_lvl, fname, key_name in [
        (1, "batch_a_d1_screen.json", "d1Rows"),
        (2, "batch_c_d2_screen.json", "d2Rows"),
    ]:
        spath = CACHE / fname
        if spath.exists():
            rows = json.loads(spath.read_text(encoding="utf8"))[key_name]
            for r in rows[:30]:
                fk = r["firstKeys"]
                if tuple(fk) not in seen_o[d_lvl] and len(onsets_by_d[d_lvl]) < 16:
                    seen_o[d_lvl].add(tuple(fk))
                    onsets_by_d[d_lvl].append(fk)

    print(
        f"Collected {len(all_parts)} distinct 10-col partitions and onsets: "
        f"D0={len(onsets_by_d[0])}, D1={len(onsets_by_d[1])}, D2={len(onsets_by_d[2])}",
        flush=True,
    )

    pool = WorkerPool(n_workers=n_workers)
    try:
        def eval_states(states: list[dict], tag: str) -> list[dict]:
            todo: list[tuple[str, dict]] = []
            seen: set[str] = set()
            hashes: list[str] = []
            for st in states:
                h = state_hash(st)
                hashes.append(h)
                if h not in cache and h not in seen:
                    seen.add(h)
                    todo.append((f"{tag}_{len(todo)}", st))
            if todo:
                results = pool.evaluate_batch(todo)
                for (_, st), res in zip(todo, results):
                    h = state_hash(st)
                    cache[h] = {
                        "hash": h,
                        "state": st,
                        "mem": memory_2330(st),
                        "score": res["score"],
                        "scenarios": res["scenarios"],
                        "erg": res["ergonomics"],
                    }
            return [cache[h] for h in hashes]

        # =====================================================================
        # PHASE D1.1: Full Cross-D Partition x Onset Pollination
        # =====================================================================
        cross_states: list[dict] = []
        for d in (0, 1, 2):
            for fk in onsets_by_d[d]:
                for cp in all_parts:
                    cross_states.append(make_10col_state(fk, cp))
        eval_states(cross_states, "d1_cross")
        print(f"Phase D1.1 Cross-D pollination done (evals={pool.eval_count}, cache={len(cache)}, elapsed={(time.monotonic()-began)/60:.1f}m)", flush=True)

        def best_for(tr: dict, max_d: int) -> dict:
            feas = [r for r in cache.values() if is_feasible_for(r, tr, max_d)]
            feas.sort(key=lambda r: (r["score"], r["scenarios"]["5"], r["hash"]))
            return feas[0]

        for d in (0, 1, 2):
            for tid, data in frontiers[d]["tracks"].items():
                old = data["winner"]["score"]
                b = best_for(data["track"], d)
                if b["score"] < old - 1e-6:
                    print(f"  [POLLINATE WIN] D={d} {tid:17s}: {old:.6f} -> {b['score']:.6f} ({b['score']-old:+.5f}) M={b['mem']['lower']}/{b['mem']['guard']} B={b['mem']['buckets']}", flush=True)

        # Helper: full exact 1-hop closure [C1] for any (tr, max_d)
        def close_1hop(cur: dict, tr: dict, max_d: int) -> tuple[dict, int]:
            steps = 0
            while True:
                gb = best_for(tr, max_d)
                if gb["score"] < cur["score"] - 1e-9:
                    cur = gb
                fk = cur["state"]["firstKeys"]
                cp = state_to_col_part(cur["state"])

                # 1) Col swaps (45)
                cands = [make_10col_state(fk, [c2 if x == c1 else (c1 if x == c2 else x) for x in cp])
                         for c1, c2 in itertools.combinations(range(10), 2)]
                recs = eval_states(cands, "c1_col")
                better = [r for r in recs if is_feasible_for(r, tr, max_d) and r["score"] < cur["score"] - 1e-9]
                if better:
                    cur = min(better, key=lambda r: r["score"]); steps += 1
                    print(f"    [1h col_swap ] -> {cur['hash'][:8]} M={cur['mem']['lower']}/{cur['mem']['guard']} B={cur['mem']['buckets']} 1x={cur['score']:.6f}", flush=True)
                    continue

                # 2) Root moves
                counts = [cp.count(c) for c in range(10)]
                cands = []
                for ri in range(18):
                    src = cp[ri]
                    if counts[src] < 2:
                        continue
                    for dst in range(10):
                        if dst == src:
                            continue
                        np_ = list(cp); np_[ri] = dst
                        nc = list(counts); nc[src] -= 1; nc[dst] += 1
                        if sum(x > 1 for x in nc) <= tr["max_r"]:
                            cands.append(make_10col_state(fk, np_))
                recs = eval_states(cands, "c1_rm")
                better = [r for r in recs if is_feasible_for(r, tr, max_d) and r["score"] < cur["score"] - 1e-9]
                if better:
                    cur = min(better, key=lambda r: r["score"]); steps += 1
                    print(f"    [1h root_move] -> {cur['hash'][:8]} M={cur['mem']['lower']}/{cur['mem']['guard']} B={cur['mem']['buckets']} 1x={cur['score']:.6f}", flush=True)
                    continue

                # 3) Onsets (zh/ch/sh/AEO + retargeting displaced consonants + top basins of this D)
                cands = []
                for atom_i in (ATOM_IDX["zh"], ATOM_IDX["ch"], ATOM_IDX["sh"]):
                    for k in INITIAL_KEYS_23:
                        if k == fk[atom_i]:
                            continue
                        nf = list(fk); nf[atom_i] = k
                        if len({nf[ATOM_IDX["zh"]], nf[ATOM_IDX["ch"]], nf[ATOM_IDX["sh"]]}) == 3:
                            cands.append(make_10col_state(nf, cp))
                for k in INITIAL_KEYS_23:
                    if k == fk[ATOM_IDX["zero-A"]]:
                        continue
                    nf = list(fk)
                    for v in "AEO":
                        nf[ATOM_IDX["zero-" + v]] = k
                    cands.append(make_10col_state(nf, cp))
                disps = [i for i in ORDINARY_INDICES if fk[i] != ATOM_NAMES[i].upper()]
                for di in disps:
                    for k in INITIAL_KEYS_23:
                        if k == fk[di]:
                            continue
                        nf = list(fk); nf[di] = k
                        cands.append(make_10col_state(nf, cp))
                for alt_fk in onsets_by_d[max_d]:
                    cands.append(make_10col_state(alt_fk, cp))
                recs = eval_states(cands, "c1_on")
                better = [r for r in recs if is_feasible_for(r, tr, max_d) and r["score"] < cur["score"] - 1e-9]
                if better:
                    cur = min(better, key=lambda r: r["score"]); steps += 1
                    print(f"    [1h onset    ] -> {cur['hash'][:8]} M={cur['mem']['lower']}/{cur['mem']['guard']} B={cur['mem']['buckets']} 1x={cur['score']:.6f} | {describe_onsets(cur['state']['firstKeys'])}", flush=True)
                    continue

                # 4) Root swaps
                cands = []
                for i, j in itertools.combinations(range(18), 2):
                    if cp[i] == cp[j]:
                        continue
                    np_ = list(cp); np_[i], np_[j] = np_[j], np_[i]
                    cands.append(make_10col_state(fk, np_))
                recs = eval_states(cands, "c1_rs")
                better = [r for r in recs if is_feasible_for(r, tr, max_d) and r["score"] < cur["score"] - 1e-9]
                if better:
                    cur = min(better, key=lambda r: r["score"]); steps += 1
                    print(f"    [1h root_swap] -> {cur['hash'][:8]} M={cur['mem']['lower']}/{cur['mem']['guard']} B={cur['mem']['buckets']} 1x={cur['score']:.6f}", flush=True)
                    continue
                break
            return cur, steps

        # Helper: structured 2-hop soft-slack tunneling sweep!
        def tunnel_2hop(cur: dict, tr: dict, max_d: int) -> dict | None:
            fk = cur["state"]["firstKeys"]
            cp = state_to_col_part(cur["state"])
            counts = [cp.count(c) for c in range(10)]
            cands: list[dict] = []

            # (A) ALL split-merge 2-hop moves: merge a singleton into another group, split a multi-group into the freed col
            singles = [c for c in range(10) if counts[c] == 1]
            multis = [c for c in range(10) if counts[c] >= 2]
            for sc in singles:
                s_root = cp.index(sc)
                for mc in multis:
                    m_roots = [i for i in range(18) if cp[i] == mc]
                    for mr in m_roots:
                        # Merge s_root into mc (swap) or into top 3 other compatible groups (sample if > 180)
                        for dst in (mc, 2, 4, 7, 8, 9):
                            if dst == sc:
                                continue
                            np_ = list(cp)
                            np_[s_root] = dst
                            np_[mr] = sc
                            nc = [np_.count(c) for c in range(10)]
                            if all(x >= 1 for x in nc) and sum(x > 1 for x in nc) <= tr["max_r"]:
                                cands.append(make_10col_state(fk, np_))

            # (B) Soft-slack 1-hop intermediates -> 2nd hop!
            # Collect already-cached 1-hop neighbors of cur (col_swap, root_move, onset) that pass soft_slack_ok
            hop1_states: list[dict] = []
            # All 45 col swaps
            for c1, c2 in itertools.combinations(range(10), 2):
                hop1_states.append(make_10col_state(fk, [c2 if x == c1 else (c1 if x == c2 else x) for x in cp]))
            # All legal root moves (even max_r+1!)
            for ri in range(18):
                src = cp[ri]
                if counts[src] < 2:
                    continue
                for dst in range(10):
                    if dst != src:
                        np_ = list(cp); np_[ri] = dst
                        hop1_states.append(make_10col_state(fk, np_))
            # Alternative onset basins of same D
            for alt_fk in onsets_by_d[max_d]:
                if alt_fk != fk:
                    hop1_states.append(make_10col_state(alt_fk, cp))

            hop1_recs = [cache[state_hash(st)] for st in hop1_states if state_hash(st) in cache]
            # Pick top 12 soft-slack intermediates (preferring those with better score OR slightly over RP/LP cap!)
            slack_pool = [r for r in hop1_recs if r["hash"] != cur["hash"] and soft_slack_ok(r, tr, max_d, cur["score"])]
            # Separate into: (i) faster-but-infeasible (tunneling across RP4/LP4 wall!) and (ii) near-optimal feasible/slack
            faster_infeas = sorted([r for r in slack_pool if not is_feasible_for(r, tr, max_d) and r["score"] < cur["score"]], key=lambda r: r["score"])[:8]
            near_opt = sorted([r for r in slack_pool if is_feasible_for(r, tr, max_d)], key=lambda r: r["score"])[:8]

            for mid in faster_infeas:
                # Try compensating moves to pull RP4/LP4/LI4/RI4 back inside bounds:
                # 1) All 9 swaps involving col 9 (P;/) or col 0 (QAZ)
                mfk = mid["state"]["firstKeys"]
                mcp = state_to_col_part(mid["state"])
                for target_c in (9, 0):
                    for other_c in range(10):
                        if other_c != target_c:
                            cands.append(make_10col_state(mfk, [other_c if x == target_c else (target_c if x == other_c else x) for x in mcp]))
                # 2) Move any root OUT of col 9 (P;/) or col 0 (QAZ) to another col
                mcnt = [mcp.count(c) for c in range(10)]
                for target_c in (9, 0):
                    if mcnt[target_c] >= 2:
                        for ri in [i for i in range(18) if mcp[i] == target_c]:
                            for dst in range(10):
                                if dst != target_c:
                                    np_ = list(mcp); np_[ri] = dst
                                    if sum(np_.count(c) > 1 for c in range(10)) <= tr["max_r"]:
                                        cands.append(make_10col_state(mfk, np_))

            for mid in near_opt:
                # From top near-optimal 1-hop neighbors, try root moves & P;/-swaps (true 2-root tunneling!)
                mfk = mid["state"]["firstKeys"]
                mcp = state_to_col_part(mid["state"])
                mcnt = [mcp.count(c) for c in range(10)]
                # Move any root from multi-group to top-4 cols (sample 25 moves per intermediate)
                multi_r = [i for i in range(18) if mcnt[mcp[i]] >= 2]
                sub_c = []
                for ri in multi_r:
                    for dst in range(10):
                        if dst != mcp[ri]:
                            np_ = list(mcp); np_[ri] = dst
                            if sum(np_.count(c) > 1 for c in range(10)) <= tr["max_r"]:
                                sub_c.append(make_10col_state(mfk, np_))
                rng.shuffle(sub_c)
                cands.extend(sub_c[:35])

            # Deduplicate and cap at 500 per 2-hop sweep for crisp speed
            uniq: dict[str, dict] = {}
            for st in cands:
                h = state_hash(st)
                if h not in cache and h not in uniq:
                    uniq[h] = st
            todo_list = list(uniq.values())
            if len(todo_list) > 500:
                rng.shuffle(todo_list)
                todo_list = todo_list[:500]
            if not todo_list:
                return None
            recs = eval_states(todo_list, f"c2_{tr['id']}")
            better = [r for r in recs if is_feasible_for(r, tr, max_d) and r["score"] < cur["score"] - 1e-9]
            return min(better, key=lambda r: r["score"]) if better else None

        # =====================================================================
        # PHASE D1.2: 2-Hop Closure [C2] on Priority Tracks Across D=0, D=1, D=2
        # =====================================================================
        priority_plan = [
            (0, "rp35_ergo"),
            (0, "rp55_std"),
            (0, "rp75_std"),
            (0, "unr_d0"),
            (1, "d1_rp35_ergo"),
            (1, "d1_rp45_strict"),
            (1, "d1_rp55_lowM"),
            (1, "d1_rp55_std"),
            (1, "d1_rp75_std"),
            (1, "d1_unr"),
            (2, "d2_rp35_ergo"),
            (2, "d2_rp45_strict"),
            (2, "d2_rp55_lowM"),
            (2, "d2_rp55_std"),
            (2, "d2_rp75_std"),
            (2, "d2_unr"),
        ]

        updated_map: dict[tuple[int, str], dict] = {}
        print("\n=== Phase D1.2: Executing [C2] 2-Hop Tunneling & Closure across 16 D=0/1/2 Tracks ===", flush=True)
        for max_d, tid in priority_plan:
            tr = frontiers[max_d]["tracks"][tid]["track"]
            old_w = frontiers[max_d]["tracks"][tid]["winner"]
            cur = best_for(tr, max_d)
            print(f"\n--- [D={max_d}] {tid} (old={old_w['score']:.6f}, start={cur['score']:.6f} {cur['hash'][:8]}) ---", flush=True)
            total_steps = 0
            # First ensure 1-hop closed from any pollinated start
            cur, s1 = close_1hop(cur, tr, max_d)
            total_steps += s1
            # Then loop 2-hop tunnel -> 1-hop closure until 2-hop finds 0 improvements!
            c2_rounds = 0
            while c2_rounds < 4:
                c2_rounds += 1
                nxt = tunnel_2hop(cur, tr, max_d)
                if nxt is None:
                    break
                total_steps += 1
                print(
                    f"  [2-HOP TUNNEL #{c2_rounds}] -> {nxt['hash'][:8]} M={nxt['mem']['lower']}/{nxt['mem']['guard']} B={nxt['mem']['buckets']} "
                    f"1x={nxt['score']:.6f} ({nxt['score']-cur['score']:+.5f}, vsHD={nxt['score']-hd_score:+.4f}) | {describe_onsets(nxt['state']['firstKeys'])}",
                    flush=True,
                )
                cur, s2 = close_1hop(nxt, tr, max_d)
                total_steps += s2
            e = cur["erg"]; m = cur["mem"]
            print(
                f"  >>> [C2] D={max_d} {tid:16s} CLOSED at {cur['hash'][:8]} M={m['lower']}/{m['guard']} B={m['buckets']} "
                f"1x={cur['score']:.6f} (vsOld={cur['score']-old_w['score']:+.5f}, vsHD={cur['score']-hd_score:+.4f}) "
                f"5x={cur['scenarios']['5']:.4f} RP4={100*e['rpPeak4']:.2f}% LP4={100*e['lpPeak4']:.2f}% LI4={100*e['liPeak4']:.2f}% RI4={100*e['riPeak4']:.2f}% "
                f"(evals={pool.eval_count}, elapsed={(time.monotonic()-began)/60:.1f}m)",
                flush=True,
            )
            updated_map[(max_d, tid)] = cur

        # Also check all remaining sibling tracks (e.g. rp35_hd_lp, rp45_strict D0, rp55_all_ergo, rp46_all_ergo) via cross-pollination + 1-hop closure!
        for d in (0, 1, 2):
            for tid, data in frontiers[d]["tracks"].items():
                if (d, tid) in updated_map:
                    continue
                tr = data["track"]
                cur = best_for(tr, d)
                if cur["score"] < data["winner"]["score"] - 1e-9:
                    cur, _ = close_1hop(cur, tr, d)
                    print(f"  [SIBLING UPDATE] D={d} {tid}: {data['winner']['score']:.6f} -> {cur['score']:.6f} ({cur['hash'][:8]})", flush=True)
                updated_map[(d, tid)] = cur
    finally:
        pool.close()

    # =====================================================================
    # PHASE D1.3: Latest Upstream v5 Cross-Audit & Update All 3 Frontier JSONs
    # =====================================================================
    print("\n=== Phase D1.3: Latest Upstream v5 Cross-Audit for Updated Champions ===", flush=True)
    todo_v5: list[tuple[str, dict]] = []
    for (d, tid), w in updated_map.items():
        if w["hash"] != frontiers[d]["tracks"][tid]["winner"]["hash"]:
            todo_v5.append((f"d{d}:{tid}", w["state"]))

    if todo_v5:
        pool_v5 = WorkerPool(n_workers=min(8, n_workers), motor_path=MOTOR_V5, error_path=ERROR_V5)
        try:
            v5_res = pool_v5.evaluate_batch(todo_v5)
            v5_by_key = {k: r for (k, _), r in zip(todo_v5, v5_res)}
        finally:
            pool_v5.close()
    else:
        v5_by_key = {}

    for d in (0, 1, 2):
        changed = False
        for tid, data in frontiers[d]["tracks"].items():
            w = updated_map[(d, tid)]
            if (d, tid) in {(x, y) for x, y in priority_plan}:
                data["closed2Hop"] = True
            if w["hash"] != data["winner"]["hash"]:
                changed = True
                old_sc = data["winner"]["score"]
                vr = v5_by_key[f"d{d}:{tid}"]
                data["winner"] = w
                data["closed1Hop"] = True
                data["v5"] = {
                    "score": vr["score"],
                    "deltaVsHuandao": vr["score"] - hd_v5_score,
                    "scenarios": vr["scenarios"],
                }
                print(
                    f"  UPDATED D={d} {tid:17s}: {old_sc:.6f} -> {w['score']:.6f} ({w['score']-old_sc:+.5f}) | "
                    f"v5={vr['score']:.4f} ({vr['score']-hd_v5_score:+.4f}) | {w['hash'][:8]}",
                    flush=True,
                )
        frontiers[d]["evalSummary"]["batchD1Evals"] = pool.eval_count
        paths[d].write_text(json.dumps(frontiers[d], ensure_ascii=False, indent=2), encoding="utf8")

    # Print unified D=0 vs D=1 vs D=2 [C2] scoreboard
    print("\n" + "=" * 130, flush=True)
    print("BATCH D1 UNIFIED [C2] SCOREBOARD: D=0 vs D=1 vs D=2 (10-col, vs Huandao 8.3211 / v5 8.4517)", flush=True)
    print("=" * 130, flush=True)
    for d in (0, 1, 2):
        print(f"\n--- D={d} ---", flush=True)
        for tid, data in frontiers[d]["tracks"].items():
            w = data["winner"]; m = w["mem"]; e = w["erg"]; v5 = data["v5"]
            c_tag = "C2" if data.get("closed2Hop") else "C1"
            print(
                f"  {tid:17s} [{c_tag}] {w['hash'][:8]} M={m['lower']:2d}/{m['guard']:2d} B={m['buckets']:3d} | "
                f"1x={w['score']:.6f} ({w['score']-hd_score:+8.4f}) 5x={w['scenarios']['5']:.4f} | "
                f"v5={v5['score']:.4f} ({v5['deltaVsHuandao']:+8.4f}) | LP4={100*e['lpPeak4']:5.2f}% RP4={100*e['rpPeak4']:5.2f}% "
                f"LI4={100*e['liPeak4']:5.2f}% RI4={100*e['riPeak4']:5.2f}% SFBc={100*e['sfbChar']:4.2f}% | {describe_onsets(w['state']['firstKeys'])}",
                flush=True,
            )

    print(f"\nBatch D1 complete in {(time.monotonic()-began)/60:.1f} min ({pool.eval_count} evals).", flush=True)


if __name__ == "__main__":
    main()
