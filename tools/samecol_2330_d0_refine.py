"""Stage 3: Deterministic 1-hop closure (column swaps + root moves + root swaps + D=0 initials)
and Latest Upstream v5 (a551021) cross-audit for the 23x30 D=0 same-column CKT 6.1 v7 frontier.

Outputs frozen frontier JSON:
  research/config/toned-2330-d0-samecol-ckt61-v7-frontier.json
"""
from __future__ import annotations

import itertools
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2330_common import (
    ATOM_IDX,
    CACHE,
    COLUMNS_10,
    ERROR_V5,
    INITIAL_KEYS_23,
    MOTOR_V5,
    ROOT_IDX,
    ROOTS_18,
    WorkerPool,
    build_d0_first_keys,
    canonicalize_state,
    columns_to_group_keys,
    format_layout_diagram,
    memory_2330,
    state_hash,
)

GK10 = columns_to_group_keys(COLUMNS_10)
TRIPLE_TO_COL = {col: idx for idx, col in enumerate(COLUMNS_10)}

REFINE_TRACKS: list[dict[str, Any]] = [
    {
        "id": "rp35_ergo",
        "label": "严苛右小指+低左小指 (RP4<=3.5%, LP4<=11.0%)",
        "max_r": 8, "rp4": 0.035, "lp4": 0.110, "li4": 0.255, "ri4": 0.260,
        "init_seeds": [("K", "V", "S", "/"), ("K", "V", "S", ";"), ("V", "K", "S", "/"), ("S", "K", "V", "/"), ("K", "V", "S", "R")],
    },
    {
        "id": "rp35_hd_lp",
        "label": "鹮道同级右/左小指 (RP4<=3.5%, LP4<=13.3%)",
        "max_r": 8, "rp4": 0.035, "lp4": 0.133, "li4": 0.255, "ri4": 0.260,
        "init_seeds": [("K", "V", "S", "/"), ("V", "K", "S", "/"), ("S", "K", "V", "/"), ("K", "V", "S", ";")],
    },
    {
        "id": "rp45_strict",
        "label": "低右小指 (RP4<=4.5%, LP4<=10.5%)",
        "max_r": 8, "rp4": 0.045, "lp4": 0.105, "li4": 0.255, "ri4": 0.260,
        "init_seeds": [("K", "V", "S", "/"), ("V", "K", "S", "/"), ("S", "K", "V", "/"), ("K", ";", "S", "C"), ("K", ";", "V", "C")],
    },
    {
        "id": "rp55_lowM",
        "label": "均衡右小指+超低M (RP4<=5.5%, M<=10/13)",
        "max_r": 5, "rp4": 0.055, "lp4": 0.105, "li4": 0.255, "ri4": 0.260,
        "init_seeds": [("V", ";", "S", "/"), ("S", ";", "V", "/"), ("K", ";", "V", "/"), ("K", ";", "S", "/")],
    },
    {
        "id": "rp55_std",
        "label": "均衡右小指全速 (RP4<=5.5%, M<=13/13)",
        "max_r": 8, "rp4": 0.055, "lp4": 0.105, "li4": 0.255, "ri4": 0.260,
        "init_seeds": [("V", ";", "S", "/"), ("S", ";", "V", "/"), ("K", ";", "V", "/"), ("K", ";", "S", "/")],
    },
    {
        "id": "rp55_all_ergo",
        "label": "全四指严苛工效 (RP4<=5.5%, LP4<=9.5%, LI4<=23%, RI4<=25.5%)",
        "max_r": 8, "rp4": 0.055, "lp4": 0.095, "li4": 0.230, "ri4": 0.255,
        "init_seeds": [("K", ";", "S", "/"), ("K", "V", "S", ";"), ("K", "V", "S", "/"), ("S", ";", "K", "/")],
    },
    {
        "id": "rp75_std",
        "label": "宽松右小指高速 (RP4<=7.5%, M<=13/13)",
        "max_r": 8, "rp4": 0.075, "lp4": 0.105, "li4": 0.255, "ri4": 0.260,
        "init_seeds": [("V", ";", "S", "/"), ("/", "V", "S", "R"), ("/", "V", "S", "C"), (";", "V", "S", "R"), ("S", ";", "V", "/")],
    },
    {
        "id": "unr_d0",
        "label": "D=0纯速天花板 (RP4无限制, 10列)",
        "max_r": 8, "rp4": 1.000, "lp4": 0.120, "li4": 0.265, "ri4": 0.265,
        "init_seeds": [(";", "V", "/", "C"), ("/", "V", ";", "C"), ("/", "V", ";", "R"), (";", "V", "/", "R")],
    },
]


def extract_d0_inits(fk: list[str]) -> tuple[str, str, str, str]:
    return (fk[ATOM_IDX["zh"]], fk[ATOM_IDX["ch"]], fk[ATOM_IDX["sh"]], fk[ATOM_IDX["zero-A"]])


def state_to_col_part(state: dict) -> list[int]:
    gk = state["groupKeys"]
    p = state["partition"]
    return [TRIPLE_TO_COL[(gk[0][g], gk[1][g], gk[2][g])] for g in p]


def make_10col_state(inits: tuple[str, str, str, str], col_part: list[int]) -> dict:
    return canonicalize_state({
        "firstKeys": build_d0_first_keys(*inits),
        "groupKeys": GK10,
        "partition": col_part,
    })


def is_feasible(rec: dict, tr: dict) -> bool:
    m = rec["mem"]
    e = rec["erg"]
    return (
        m["valid"]
        and m["g"] == 10
        and m["merges"] == 0
        and m["samecol10"] == 10
        and m["D"] == 0
        and m["wy"] == 0
        and m["carriers"] == 1
        and m["rules"] <= tr["max_r"]
        and e["rpPeak4"] <= tr["rp4"]
        and e["lpPeak4"] <= tr["lp4"]
        and e["liPeak4"] <= tr["li4"]
        and e["riPeak4"] <= tr["ri4"]
    )


def main():
    began = time.monotonic()
    n_workers = min(10, max(4, (os.cpu_count() or 8) - 2))
    print(f"Starting Stage 3 1-hop closure & v5 cross-audit with {n_workers} workers...", flush=True)

    hd_cfg = json.loads((ROOT / "research/config/toned-2126-qaz7-m15-er.json").read_text(encoding="utf8"))
    s2 = json.loads((CACHE / "stage2_d0_mine.json").read_text(encoding="utf8"))

    # Global memoized cache of evaluated states
    cache: dict[str, dict] = {}

    def load_stage2_into_cache():
        for tid, tdata in s2["tracks"].items():
            for rec in tdata["top"]:
                cache[rec["hash"]] = rec

    load_stage2_into_cache()

    pool = WorkerPool(n_workers=n_workers)
    try:
        hd_res = pool.evaluate_state(hd_cfg["state"], req_id="huandao_base")
        hd_score = hd_res["score"]
        hd_mem = memory_2330(hd_cfg["state"], allow_2126_only=True)
        print(f"Huandao baseline: 1x={hd_score:.6f} 5x={hd_res['scenarios']['5']:.6f} B={hd_mem['buckets']}", flush=True)

        def eval_states(states: list[dict], tag: str) -> list[dict]:
            todo: list[tuple[str, dict]] = []
            seen_todo: set[str] = set()
            hashes: list[str] = []
            for st in states:
                h = state_hash(st)
                hashes.append(h)
                if h not in cache and h not in seen_todo:
                    seen_todo.add(h)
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

        # Build high-quality seed pool: Huandao's 10-group partition + Stage 2 best 10-col partitions
        hd_part = list(hd_cfg["state"]["partition"])  # Huandao's exact 10-group partition on COLUMNS_10!
        # Also create an ultra-light-P;/ variant of Huandao's partition (er alone on P;/, ai+n on QAZ/TGB)
        hd_part_erP = list(hd_part)
        # In hd_part, group 9 is [ai, n], group 0 is [a, er, ong]
        # Swap er into col 9, and put ai/n with ou (group 4) or swap col 9 <-> col 0/4
        hd_part_erP_split = list(hd_part)
        hd_part_erP_split[ROOT_IDX["ai"]] = 4  # ai joins ou on TGB
        hd_part_erP_split[ROOT_IDX["n"]] = 7   # n joins en/ng/o/v on IK,
        hd_part_erP_split[ROOT_IDX["er"]] = 9  # er alone on P;/!

        # Collect distinct Stage 2 top partitions
        s2_parts: list[list[int]] = [hd_part, hd_part_erP_split]
        seen_p = {tuple(p) for p in s2_parts}
        for tid in ("t1_rp35_lowM", "t4_rp46_strict", "t5_rp55_lowM", "t7_rp55_all_ergo", "t8_rp75_lowM", "t10_unr_d0"):
            st = s2["tracks"][tid]["top"][0]["state"]
            cp = state_to_col_part(st)
            if tuple(cp) not in seen_p:
                seen_p.add(tuple(cp))
                s2_parts.append(cp)

        # Cross all seed partitions x track initial seeds
        seed_list: list[dict] = []
        for tr in REFINE_TRACKS:
            for inits in tr["init_seeds"]:
                for cp in s2_parts:
                    counts = [cp.count(c) for c in range(10)]
                    if sum(c > 1 for c in counts) > tr["max_r"]:
                        continue
                    seed_list.append(make_10col_state(inits, cp))
        eval_states(seed_list, "s3seed")
        print(f"Evaluated cross-pollinated seeds (cache={len(cache)}, evals={pool.eval_count}, elapsed={time.monotonic()-began:.1f}s)", flush=True)

        def best_for_track(tr: dict) -> dict | None:
            feas = [r for r in cache.values() if is_feasible(r, tr)]
            if not feas:
                return None
            feas.sort(key=lambda r: (r["score"], r["scenarios"]["5"], r["hash"]))
            return feas[0]

        def sweep_col_swaps(cur: dict, tr: dict) -> dict | None:
            inits = extract_d0_inits(cur["state"]["firstKeys"])
            cp = state_to_col_part(cur["state"])
            cands = []
            for c1, c2 in itertools.combinations(range(10), 2):
                np_ = [c2 if x == c1 else (c1 if x == c2 else x) for x in cp]
                cands.append(make_10col_state(inits, np_))
            recs = eval_states(cands, f"{tr['id']}_col")
            better = [r for r in recs if is_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
            return min(better, key=lambda r: r["score"]) if better else None

        def sweep_root_moves(cur: dict, tr: dict) -> dict | None:
            inits = extract_d0_inits(cur["state"]["firstKeys"])
            cp = state_to_col_part(cur["state"])
            counts = [cp.count(c) for c in range(10)]
            cands = []
            for ri in range(18):
                src = cp[ri]
                if counts[src] < 2:
                    continue
                for dst in range(10):
                    if dst == src:
                        continue
                    np_ = list(cp)
                    np_[ri] = dst
                    nc = list(counts)
                    nc[src] -= 1
                    nc[dst] += 1
                    if sum(x > 1 for x in nc) > tr["max_r"]:
                        continue
                    cands.append(make_10col_state(inits, np_))
            recs = eval_states(cands, f"{tr['id']}_rmov")
            better = [r for r in recs if is_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
            return min(better, key=lambda r: r["score"]) if better else None

        def sweep_root_swaps(cur: dict, tr: dict) -> dict | None:
            inits = extract_d0_inits(cur["state"]["firstKeys"])
            cp = state_to_col_part(cur["state"])
            cands = []
            for i, j in itertools.combinations(range(18), 2):
                if cp[i] == cp[j]:
                    continue
                np_ = list(cp)
                np_[i], np_[j] = np_[j], np_[i]
                cands.append(make_10col_state(inits, np_))
            recs = eval_states(cands, f"{tr['id']}_rswp")
            better = [r for r in recs if is_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
            return min(better, key=lambda r: r["score"]) if better else None

        def sweep_d0_inits(cur: dict, tr: dict) -> dict | None:
            inits = list(extract_d0_inits(cur["state"]["firstKeys"]))
            cp = state_to_col_part(cur["state"])
            cands = []
            # All single-atom changes across all 23 initial keys
            for pos in range(4):
                for k in INITIAL_KEYS_23:
                    if k == inits[pos]:
                        continue
                    ni = list(inits)
                    ni[pos] = k
                    if len({ni[0], ni[1], ni[2]}) < 3:
                        continue
                    cands.append(make_10col_state(tuple(ni), cp))
            # All 6 pairwise swaps among (zh, ch, sh, aeo)
            for i, j in itertools.combinations(range(4), 2):
                ni = list(inits)
                ni[i], ni[j] = ni[j], ni[i]
                if len({ni[0], ni[1], ni[2]}) < 3:
                    continue
                cands.append(make_10col_state(tuple(ni), cp))
            recs = eval_states(cands, f"{tr['id']}_init")
            better = [r for r in recs if is_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
            return min(better, key=lambda r: r["score"]) if better else None

        # Exact deterministic 1-hop closure per track!
        closed_winners: dict[str, dict] = {}
        for tr in REFINE_TRACKS:
            cur = best_for_track(tr)
            assert cur is not None, f"No feasible seed for {tr['id']}"
            steps = 0
            print(f"\n=== Closing track {tr['id']} (start {cur['hash'][:8]} 1x={cur['score']:.6f}) ===", flush=True)
            while True:
                # Pull any better cross-pollinated state first
                glob = best_for_track(tr)
                if glob and glob["score"] < cur["score"] - 1e-9:
                    cur = glob
                improved = False
                for name, fn in (
                    ("col_swap", sweep_col_swaps),
                    ("root_move", sweep_root_moves),
                    ("d0_init", sweep_d0_inits),
                    ("root_swap", sweep_root_swaps),
                ):
                    nxt = fn(cur, tr)
                    if nxt is not None:
                        steps += 1
                        z, c, s, a = extract_d0_inits(nxt["state"]["firstKeys"])
                        e = nxt["erg"]
                        m = nxt["mem"]
                        print(
                            f"  [{steps:2d}] {name:9s} -> {nxt['hash'][:8]} ({z},{c},{s},{a}) M={m['lower']:2d}/{m['guard']:2d} B={m['buckets']} "
                            f"1x={nxt['score']:.6f} ({nxt['score']-cur['score']:+.5f}, vsHD={nxt['score']-hd_score:+.4f}) "
                            f"RP4={100*e['rpPeak4']:.2f}% LP4={100*e['lpPeak4']:.2f}% LI4={100*e['liPeak4']:.2f}% RI4={100*e['riPeak4']:.2f}%",
                            flush=True,
                        )
                        cur = nxt
                        improved = True
                        break  # Restart from fast sweeps after any improvement!
                if not improved:
                    print(f"  >>> {tr['id']} 1-HOP CLOSED [C1] at {cur['hash'][:8]} 1x={cur['score']:.6f} (steps={steps}, total_evals={pool.eval_count}, elapsed={time.monotonic()-began:.1f}s)", flush=True)
                    closed_winners[tr["id"]] = {
                        "track": tr,
                        "winner": cur,
                        "closureSteps": steps,
                        "closed1Hop": True,
                    }
                    break
    finally:
        pool.close()

    # Phase 3B: Cross-audit Huandao + all 8 certified winners + G=9 ablation on Latest Upstream v5 (a551021)
    print("\n=== Phase 3B: Latest Upstream v5 (a551021) Cross-Audit ===", flush=True)
    g9_winner = s2["tracks"]["t3_rp35_g9_noP"]["top"][0]
    pool_v5 = WorkerPool(n_workers=min(8, n_workers), motor_path=MOTOR_V5, error_path=ERROR_V5)
    try:
        hd_v5 = pool_v5.evaluate_state(hd_cfg["state"], req_id="hd_v5")
        hd_v5_score = hd_v5["score"]
        print(f"Huandao v5: 1x={hd_v5_score:.6f} 5x={hd_v5['scenarios']['5']:.6f}", flush=True)

        v5_items = [(tid, data["winner"]["state"]) for tid, data in closed_winners.items()]
        v5_items.append(("g9_ablation_rp35", g9_winner["state"]))
        v5_results = pool_v5.evaluate_batch(v5_items)
        v5_map = {cid: r for (cid, _), r in zip(v5_items, v5_results)}

        for tid, data in closed_winners.items():
            vr = v5_map[tid]
            data["v5"] = {
                "score": vr["score"],
                "deltaVsHuandao": vr["score"] - hd_v5_score,
                "scenarios": vr["scenarios"],
            }
        g9_v5 = v5_map["g9_ablation_rp35"]
    finally:
        pool_v5.close()

    # Print final summary table
    print("\n" + "=" * 120, flush=True)
    print("FINAL 23x30 D=0 10-COLUMN [C1] PARETO FRONTIER (vs Production 冰雪鹮道 T2126-QAZ7-M15-RP34-ER)", flush=True)
    print("=" * 120, flush=True)
    hd_e = hd_res["ergonomics"]
    print(
        f"{'Huandao 21x26':16s} | {'D=2':3s} | M=15/19 | B=515 | 1x={hd_score:.6f} (  +0.0000) | 5x={hd_res['scenarios']['5']:.4f} | "
        f"v5={hd_v5_score:.4f} ( +0.0000) | LP4={100*hd_e['lpPeak4']:5.2f}% RP4={100*hd_e['rpPeak4']:5.2f}% "
        f"LI4={100*hd_e['liPeak4']:5.2f}% RI4={100*hd_e['riPeak4']:5.2f}% Home={100*hd_e['homeQ5']:5.2f}% SFBc={100*hd_e['sfbChar']:4.2f}%",
        flush=True,
    )
    for tid, data in closed_winners.items():
        w = data["winner"]
        m = w["mem"]
        e = w["erg"]
        v5 = data["v5"]
        z, c, s, a = extract_d0_inits(w["state"]["firstKeys"])
        print(
            f"{tid:16s} | {w['hash'][:8]} | M={m['lower']:2d}/{m['guard']:2d} | B={m['buckets']:3d} | "
            f"1x={w['score']:.6f} ({w['score']-hd_score:+8.4f}) | 5x={w['scenarios']['5']:.4f} | "
            f"v5={v5['score']:.4f} ({v5['deltaVsHuandao']:+8.4f}) | LP4={100*e['lpPeak4']:5.2f}% RP4={100*e['rpPeak4']:5.2f}% "
            f"LI4={100*e['liPeak4']:5.2f}% RI4={100*e['riPeak4']:5.2f}% Home={100*e['homeQ5']:5.2f}% SFBc={100*e['sfbChar']:4.2f}% | ({z},{c},{s},{a})",
            flush=True,
        )

    # Save frozen frontier JSON
    frontier_json = {
        "schemaVersion": "samecol-2330-d0-ckt61-v7-v1",
        "date": "2026-12-24",
        "contract": {
            "keyDomain": "23x30",
            "initialKeys": "BCDFGHJKLMNPQRSTVWXYZ;/",
            "finalKeys": "ABCDEFGHIJKLMNOPQRSTUVWXYZ;,./",
            "auxiliaryKeySet": "AEUIO",
            "shapeKeysByMeaning": "AEUIO",
            "toneKeysByTone": "IEUAO",
            "toneDigitsByShapeMeaning": "42310",
            "toneRowsByTone": {"1": 2, "2": 0, "3": 0, "4": 1, "5": 2},
            "wordAuxiliaryPolicy": {"word2": "21", "word3": "12", "word4": "42"},
            "profile": "21x26-toned",
            "frozenMotorCommit": "e37cbcfe454f872f05df7b37c686be0b6974cf19",
            "latestV5Commit": "local-upstream-v5-a551021",
        },
        "huandaoBaseline": {
            "id": "T2126-QAZ7-M15-RP34-ER",
            "memory": hd_mem,
            "frozen": {"score": hd_score, "scenarios": hd_res["scenarios"]},
            "v5": {"score": hd_v5_score, "scenarios": hd_v5["scenarios"]},
            "ergonomics": hd_res["ergonomics"],
        },
        "evalSummary": {
            "stage3Evals": pool.eval_count,
            "totalUniqueCache": len(cache),
            "stage3Seconds": time.monotonic() - began,
        },
        "g9NoPcolAblation": {
            "winner": g9_winner,
            "v5": {"score": g9_v5["score"], "deltaVsHuandao": g9_v5["score"] - hd_v5_score, "scenarios": g9_v5["scenarios"]},
        },
        "tracks": closed_winners,
    }
    out_path = ROOT / "research/config/toned-2330-d0-samecol-ckt61-v7-frontier.json"
    out_path.write_text(json.dumps(frontier_json, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"\nSaved frozen frontier JSON -> {out_path}", flush=True)

    # Also print keyboard diagrams for key representatives
    print("\n=== Keyboard Diagrams of Closed Representatives ===", flush=True)
    for tid, data in closed_winners.items():
        w = data["winner"]
        m = w["mem"]
        e = w["erg"]
        print(f"\n[{tid}] {w['hash'][:8]} [C1] M={m['lower']}/{m['guard']} (r={m['rules']}) B={m['buckets']} 1x={w['score']:.6f} ({w['score']-hd_score:+.4f}) 5x={w['scenarios']['5']:.4f} v5Δ={data['v5']['deltaVsHuandao']:+.4f}")
        print(f"  LP4={100*e['lpPeak4']:.2f}% RP4={100*e['rpPeak4']:.2f}% (P={100*e['keyP_Q5']:.2f}% ;={100*e['keySemi_Q5']:.2f}% /={100*e['keySlash_Q5']:.2f}%) LI4={100*e['liPeak4']:.2f}% RI4={100*e['riPeak4']:.2f}% RM_q5={100*e['fingerQ5'][5]:.2f}% RR_q5={100*e['fingerQ5'][6]:.2f}% Home={100*e['homeQ5']:.2f}% SFBc={100*e['sfbChar']:.2f}%")
        print(format_layout_diagram(w["state"]))


if __name__ == "__main__":
    main()
