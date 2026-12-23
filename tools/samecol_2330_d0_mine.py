"""Stage 2: Multi-track D=0 same-column-same-rhyme CKT 6.1 v7 frontier mining for 23x30.

Mines 10 distinct tracks spanning:
  - Right-pinky tiers: RP4 <= 3.5% (Huandao-grade), <= 4.6%, <= 5.5%, <= 7.5%, unrestricted
  - Strict 4-finger ergonomic tier: RP4<=5.5%, LP4<=9.5%, LI4<=23.5%, RI4<=25.5%
  - Ultra-low-M (r<=5, M<=10/13) vs full-dispersion (r<=8, M<=13/13)
  - 10-column (G=10, QAZ..P;/, merges=0) vs 9-column ablation (G=9, no P;/ finals, merges=0)

Uses global deduplication + cross-track pollination + parallel batched hill-climbing/SA
over root moves, root swaps, column swaps/3-cycles, split-merge moves, and D=0 initial moves.
"""
from __future__ import annotations

import json
import math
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
    CACHE,
    COLUMNS_9_NOP,
    COLUMNS_10,
    INITIAL_KEYS_23,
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

# Diverse 10-group seed partitions (ordered for columns QAZ, WSX, EDC, RFV, TGB, YHN, UJM, IK,, OL., P;/)
# Notice col 0 (QAZ) and col 9 (P;/) get lighter groups by default for dual-pinky comfort!
SEED_PARTITIONS_10: list[tuple[str, list[list[str]]]] = [
    (
        "hd_ergo_r4",  # r=4 (M=9/13), Huandao's 6 single roots, light on QAZ & P;/
        [
            ["ou"],
            ["ao"],
            ["ang"],
            ["i"],
            ["a", "ong", "er"],
            ["u"],
            ["an"],
            ["en", "ng", "o", "v"],
            ["e", "ei", "eng"],
            ["ai", "n"],
        ],
    ),
    (
        "ultra_lightP_r4",  # r=4 (M=9/13), er alone on P;/!
        [
            ["ou"],
            ["ao"],
            ["ang"],
            ["i"],
            ["a", "ong", "ai"],
            ["u"],
            ["an"],
            ["en", "n", "ng", "o", "v"],
            ["e", "ei", "eng"],
            ["er"],
        ],
    ),
    (
        "balanced_r5",  # r=5 (M=10/13), 5 singles + 5 multi
        [
            ["ou", "er"],
            ["ao", "v"],
            ["ang"],
            ["i"],
            ["a", "ong"],
            ["u"],
            ["an"],
            ["en", "n", "ng"],
            ["e", "ei", "eng"],
            ["ai", "o"],
        ],
    ),
    (
        "disp_r7",  # r=7 (M=12/13), 3 singles (i, u, an) + 7 pairs/triples, er+v on P;/
        [
            ["ou", "o"],
            ["ao", "ng"],
            ["ang", "ai"],
            ["i"],
            ["a", "ong"],
            ["u"],
            ["an"],
            ["en", "n"],
            ["e", "ei", "eng"],
            ["er", "v"],
        ],
    ),
    (
        "maxdisp_r8",  # r=8 (M=13/13), 2 singles (i, u) + 8 pairs, er+v on P;/
        [
            ["ou", "o"],
            ["ao", "ng"],
            ["ang", "ai"],
            ["i"],
            ["a", "ong"],
            ["u"],
            ["an", "n"],
            ["en", "eng"],
            ["e", "ei"],
            ["er", "v"],
        ],
    ),
]

SEED_PARTITIONS_9: list[tuple[str, list[list[str]]]] = [
    (
        "g9_r6",
        [
            ["ou", "er"],
            ["ao", "v"],
            ["ang", "ai"],
            ["i"],
            ["a", "ong"],
            ["u"],
            ["an"],
            ["en", "n", "ng", "o"],
            ["e", "ei", "eng"],
        ],
    ),
    (
        "g9_r8",
        [
            ["ou", "o"],
            ["ao", "ng"],
            ["ang", "ai"],
            ["i", "er"],
            ["a", "ong"],
            ["u"],
            ["an", "n"],
            ["en", "v"],
            ["e", "ei", "eng"],
        ],
    ),
]


def groups_to_part(groups: list[list[str]]) -> list[int]:
    part = [-1] * 18
    for g, rs in enumerate(groups):
        for r in rs:
            part[ROOT_IDX[r]] = g
    assert all(x >= 0 for x in part)
    return part


TRACKS: list[dict[str, Any]] = [
    {
        "id": "t1_rp35_lowM",
        "g": 10, "max_r": 5,
        "rp4": 0.035, "lp4": 0.110, "li4": 0.255, "ri4": 0.265,
        "init_seeds": [("K", "V", "S", "/"), ("K", "V", "S", ";"), ("V", "K", "S", "/"), ("S", "K", "V", "/"), ("K", "V", "S", "R")],
    },
    {
        "id": "t2_rp35_std",
        "g": 10, "max_r": 8,
        "rp4": 0.035, "lp4": 0.110, "li4": 0.255, "ri4": 0.265,
        "init_seeds": [("K", "V", "S", "/"), ("V", "K", "S", "/"), ("S", "K", "V", "/"), ("K", "V", "S", ";"), ("K", "V", "S", "C")],
    },
    {
        "id": "t3_rp35_g9_noP",
        "g": 9, "max_r": 8,
        "rp4": 0.035, "lp4": 0.110, "li4": 0.255, "ri4": 0.265,
        "init_seeds": [("K", "V", "S", "/"), ("V", "K", "S", "/"), ("S", "K", "V", "/"), ("K", "V", "S", ";")],
    },
    {
        "id": "t4_rp46_strict",
        "g": 10, "max_r": 8,
        "rp4": 0.046, "lp4": 0.105, "li4": 0.260, "ri4": 0.260,
        "init_seeds": [("K", ";", "V", "C"), ("S", ";", "V", "C"), ("K", ";", "V", "R"), ("V", ";", "S", "C"), ("K", ";", "S", "R")],
    },
    {
        "id": "t5_rp55_lowM",
        "g": 10, "max_r": 5,
        "rp4": 0.055, "lp4": 0.105, "li4": 0.260, "ri4": 0.260,
        "init_seeds": [("S", ";", "V", "/"), ("K", ";", "V", "/"), ("V", ";", "S", "/"), ("K", ";", "S", "/")],
    },
    {
        "id": "t6_rp55_std",
        "g": 10, "max_r": 8,
        "rp4": 0.055, "lp4": 0.105, "li4": 0.260, "ri4": 0.260,
        "init_seeds": [("S", ";", "V", "/"), ("K", ";", "V", "/"), ("V", ";", "S", "/"), ("K", ";", "S", "/")],
    },
    {
        "id": "t7_rp55_all_ergo",
        "g": 10, "max_r": 8,
        "rp4": 0.055, "lp4": 0.095, "li4": 0.235, "ri4": 0.255,
        "init_seeds": [("K", ";", "S", "/"), ("K", "V", "S", "/"), ("K", ";", "S", "C"), ("S", ";", "K", "/")],
    },
    {
        "id": "t8_rp75_lowM",
        "g": 10, "max_r": 5,
        "rp4": 0.075, "lp4": 0.105, "li4": 0.260, "ri4": 0.260,
        "init_seeds": [("/", "V", "S", "R"), ("/", "V", "S", "C"), (";", "V", "S", "R"), (";", "K", "S", "V")],
    },
    {
        "id": "t9_rp75_std",
        "g": 10, "max_r": 8,
        "rp4": 0.075, "lp4": 0.105, "li4": 0.260, "ri4": 0.260,
        "init_seeds": [("/", "V", "S", "R"), ("/", "V", "S", "C"), (";", "V", "S", "R"), (";", "K", "S", "V")],
    },
    {
        "id": "t10_unr_d0",
        "g": 10, "max_r": 8,
        "rp4": 1.000, "lp4": 0.120, "li4": 0.270, "ri4": 0.270,
        "init_seeds": [("/", "V", ";", "R"), ("/", "V", ";", "C"), (";", "V", "/", "R"), (";", "V", "/", "C")],
    },
]


def extract_d0_inits(fk: list[str]) -> tuple[str, str, str, str]:
    return (fk[ATOM_IDX["zh"]], fk[ATOM_IDX["ch"]], fk[ATOM_IDX["sh"]], fk[ATOM_IDX["zero-A"]])


def track_penalty(rec: dict, tr: dict) -> float:
    m = rec["mem"]
    e = rec["erg"]
    pen = 0.0
    if m["g"] != tr["g"] or m["merges"] != 0 or m["D"] != 0 or m["wy"] != 0 or m["carriers"] != 1:
        return 1e6
    if m["samecol10"] != tr["g"]:
        return 1e6
    if tr["g"] == 9 and m["usesPcol"]:
        return 1e6
    if m["rules"] > tr["max_r"]:
        pen += 2.0 * (m["rules"] - tr["max_r"])
    for key, cap in (("rpPeak4", tr["rp4"]), ("lpPeak4", tr["lp4"]), ("liPeak4", tr["li4"]), ("riPeak4", tr["ri4"])):
        if e[key] > cap:
            pen += 15.0 * (e[key] - cap)
    return pen


def is_feasible(rec: dict, tr: dict) -> bool:
    return track_penalty(rec, tr) == 0.0


def objective(rec: dict, tr: dict) -> float:
    return rec["score"] + track_penalty(rec, tr)


def generate_neighbors(state: dict, tr: dict, rng: random.Random, n_proposals: int) -> list[dict]:
    """Generate diverse valid same-column D=0 neighbor states."""
    g = tr["g"]
    cols = COLUMNS_10 if g == 10 else COLUMNS_9_NOP
    gk_fixed = columns_to_group_keys(cols)
    # Normalize partition onto fixed column order cols
    cur_gk = state["groupKeys"]
    cur_p = state["partition"]
    triple_to_col = {col: idx for idx, col in enumerate(cols)}
    col_part = [triple_to_col[(cur_gk[0][grp], cur_gk[1][grp], cur_gk[2][grp])] for grp in cur_p]
    zh, ch, sh, aeo = extract_d0_inits(state["firstKeys"])

    # Candidate initial pools per track RP budget
    if tr["rp4"] <= 0.036:
        zh_cands = ["K", "V", "S", "C", "R", "Z"]
        ch_cands = ["V", "K", "C", "R", "Q", "X", "Z"]
        sh_cands = ["S", "V", "K", "C", "R", "X"]
        aeo_cands = ["/", ";", "R", "C", "V", "Q", "K"]
    elif tr["rp4"] <= 0.047:
        zh_cands = ["K", "S", "V", "C", "R", "Z"]
        ch_cands = [";", "/", "V", "K", "C", "R"]
        sh_cands = ["V", "S", "K", "C", "R"]
        aeo_cands = ["C", "R", "Q", "K", "V", "X", "/", ";"]
    elif tr["rp4"] <= 0.056:
        zh_cands = ["S", "K", "V", "C", "R", "Z"]
        ch_cands = [";", "/", "V", "K", "C", "R"]
        sh_cands = ["V", "S", "K", "C", "R"]
        aeo_cands = ["/", ";", "C", "R", "V", "Q", "K"]
    elif tr["rp4"] <= 0.076:
        zh_cands = ["/", ";", "V", "K", "S", "C", "R"]
        ch_cands = ["V", "K", "R", "C", ";", "/"]
        sh_cands = ["S", "V", "K", "C", "R", ";", "/"]
        aeo_cands = ["R", "C", "V", "Q", "K", "X", "/", ";"]
    else:
        zh_cands = ["/", ";", "V", "K", "S", "C", "R"]
        ch_cands = ["V", ";", "/", "K", "C", "R"]
        sh_cands = [";", "/", "V", "S", "K", "C"]
        aeo_cands = ["R", "C", "Q", "K", "V", "X", "/", ";"]

    proposals: list[dict] = []
    attempts = 0
    while len(proposals) < n_proposals and attempts < n_proposals * 12:
        attempts += 1
        op = rng.random()
        new_part = list(col_part)
        nz, nc, ns, na = zh, ch, sh, aeo

        if op < 0.34:
            # Move 1 root from a group of size >= 2 to another group
            counts = [new_part.count(c) for c in range(g)]
            multi = [i for i in range(18) if counts[new_part[i]] >= 2]
            if not multi:
                continue
            ri = rng.choice(multi)
            dst = rng.randrange(g)
            if dst == new_part[ri]:
                continue
            new_part[ri] = dst
        elif op < 0.60:
            # Swap 2 roots in different groups
            i, j = rng.sample(range(18), 2)
            if new_part[i] == new_part[j]:
                continue
            new_part[i], new_part[j] = new_part[j], new_part[i]
        elif op < 0.80:
            # Column swap (or 3-cycle with 30% prob)
            if rng.random() < 0.7:
                c1, c2 = rng.sample(range(g), 2)
                mp = {c1: c2, c2: c1}
            else:
                c1, c2, c3 = rng.sample(range(g), 3)
                mp = {c1: c2, c2: c3, c3: c1}
            new_part = [mp.get(x, x) for x in new_part]
        elif op < 0.90:
            # Split-merge: pick a single-root group and merge it into another, while splitting a >=2 group into the freed col
            counts = [new_part.count(c) for c in range(g)]
            singles = [c for c in range(g) if counts[c] == 1]
            multis = [c for c in range(g) if counts[c] >= 2]
            if not singles or not multis:
                continue
            sc = rng.choice(singles)
            mc = rng.choice(multis)
            dst = rng.choice([c for c in range(g) if c != sc])
            s_root = new_part.index(sc)
            m_roots = [i for i in range(18) if new_part[i] == mc]
            moved_root = rng.choice(m_roots)
            new_part[s_root] = dst
            new_part[moved_root] = sc
        else:
            # D=0 initial perturbation (single atom or swap two of zh/ch/sh/aeo)
            sub = rng.random()
            if sub < 0.25:
                nz = rng.choice(zh_cands)
            elif sub < 0.50:
                nc = rng.choice(ch_cands)
            elif sub < 0.75:
                ns = rng.choice(sh_cands)
            elif sub < 0.90:
                na = rng.choice(aeo_cands)
            else:
                # swap two of (zh, ch, sh, aeo)
                arr = [nz, nc, ns, na]
                i, j = rng.sample(range(4), 2)
                arr[i], arr[j] = arr[j], arr[i]
                nz, nc, ns, na = arr

        # Quick validity check: all g groups non-empty and rules <= max_r + 1 (allow +1 slack only if needed)
        counts = [new_part.count(c) for c in range(g)]
        if any(c == 0 for c in counts):
            continue
        rules = sum(c > 1 for c in counts)
        if rules > tr["max_r"]:
            continue
        # Don't let zh/ch/sh collide with each other
        if len({nz, nc, ns}) < 3:
            continue

        st = canonicalize_state({
            "firstKeys": build_d0_first_keys(nz, nc, ns, na),
            "groupKeys": gk_fixed,
            "partition": new_part,
        })
        proposals.append(st)
    return proposals


def main():
    began = time.monotonic()
    rng = random.Random(20261224)
    n_workers = min(10, max(4, (os.cpu_count() or 8) - 2))
    print(f"Starting Stage 2 10-track 23x30 D=0 mining with {n_workers} workers...", flush=True)

    hd_cfg = json.loads((ROOT / "research/config/toned-2126-qaz7-m15-er.json").read_text(encoding="utf8"))

    # Global deduplication store: hash -> full record
    evaluated: dict[str, dict] = {}
    # Per-track top-K beam (K=4 diverse states)
    track_best: dict[str, list[dict]] = {t["id"]: [] for t in TRACKS}

    def register(st: dict, res: dict) -> dict:
        h = state_hash(st)
        if h in evaluated:
            return evaluated[h]
        rec = {
            "hash": h,
            "state": st,
            "mem": memory_2330(st),
            "score": res["score"],
            "scenarios": res["scenarios"],
            "erg": res["ergonomics"],
        }
        evaluated[h] = rec
        # Cross-pollinate to ALL tracks!
        for tr in TRACKS:
            if rec["mem"]["g"] != tr["g"] or rec["mem"]["merges"] != 0 or rec["mem"]["samecol10"] != tr["g"]:
                continue
            if tr["g"] == 9 and rec["mem"]["usesPcol"]:
                continue
            if rec["mem"]["rules"] > tr["max_r"]:
                continue
            beam = track_best[tr["id"]]
            beam.append(rec)
            beam.sort(key=lambda r: (0 if is_feasible(r, tr) else 1, objective(r, tr), r["score"]))
            # Deduplicate by hash & keep top 6
            seen_h = set()
            dedup = []
            for item in beam:
                if item["hash"] not in seen_h:
                    seen_h.add(item["hash"])
                    dedup.append(item)
                if len(dedup) >= 6:
                    break
            track_best[tr["id"]] = dedup
        return rec

    pool = WorkerPool(n_workers=n_workers)
    try:
        hd_res = pool.evaluate_state(hd_cfg["state"], req_id="huandao_base")
        hd_score = hd_res["score"]
        print(f"Huandao baseline: 1x={hd_score:.6f} 5x={hd_res['scenarios']['5']:.6f}", flush=True)

        # Phase 2A: Evaluate all initial seeds across all 10 tracks
        seed_states: dict[str, dict] = {}
        for tr in TRACKS:
            cols = COLUMNS_10 if tr["g"] == 10 else COLUMNS_9_NOP
            gk = columns_to_group_keys(cols)
            parts = SEED_PARTITIONS_10 if tr["g"] == 10 else SEED_PARTITIONS_9
            for zh, ch, sh, aeo in tr["init_seeds"]:
                fk = build_d0_first_keys(zh, ch, sh, aeo)
                for _pname, groups in parts:
                    part = groups_to_part(groups)
                    counts = [part.count(c) for c in range(tr["g"])]
                    if sum(c > 1 for c in counts) > tr["max_r"]:
                        continue
                    st = canonicalize_state({"firstKeys": fk, "groupKeys": gk, "partition": part})
                    h = state_hash(st)
                    seed_states[h] = st

        print(f"Phase 2A: Evaluating {len(seed_states)} unique multi-track seeds...", flush=True)
        batch_items = [(f"seed_{i}", st) for i, st in enumerate(seed_states.values())]
        batch_res = pool.evaluate_batch(batch_items)
        for (_, st), res in zip(batch_items, batch_res):
            register(st, res)

        print("After Phase 2A seeds:", flush=True)
        for tr in TRACKS:
            b = track_best[tr["id"]][0]
            e = b["erg"]
            feas = "OK" if is_feasible(b, tr) else "PEN"
            print(
                f"  {tr['id']:17s} [{feas}] {b['hash'][:8]} M={b['mem']['lower']:2d}/{b['mem']['guard']:2d} B={b['mem']['buckets']} "
                f"1x={b['score']:.5f} ({b['score']-hd_score:+.4f}) RP4={100*e['rpPeak4']:.2f}% LP4={100*e['lpPeak4']:.2f}% LI4={100*e['liPeak4']:.2f}% RI4={100*e['riPeak4']:.2f}%",
                flush=True,
            )

        # Phase 2B: Iterative parallel batched optimization (18 rounds x ~100 proposals/round ≈ 1,800 evals)
        n_rounds = 18
        for rnd in range(1, n_rounds + 1):
            round_props: dict[str, dict] = {}
            for tr in TRACKS:
                beam = track_best[tr["id"]]
                # Pick parents: #1 gets 7 proposals, #2 gets 3, random #3..#4 gets 2
                parent_plan = [(0, 7), (1, 3), (min(2, len(beam) - 1), 2)]
                for p_idx, cnt in parent_plan:
                    if p_idx >= len(beam):
                        continue
                    cands = generate_neighbors(beam[p_idx]["state"], tr, rng, cnt * 2)
                    added = 0
                    for st in cands:
                        h = state_hash(st)
                        if h not in evaluated and h not in round_props:
                            round_props[h] = st
                            added += 1
                            if added >= cnt:
                                break
            if not round_props:
                break
            items = [(f"r{rnd}_{i}", st) for i, st in enumerate(round_props.values())]
            results = pool.evaluate_batch(items)
            for (_, st), res in zip(items, results):
                register(st, res)

            if rnd % 3 == 0 or rnd == n_rounds:
                elapsed = time.monotonic() - began
                print(f"\n--- Round {rnd}/{n_rounds} (total evals={pool.eval_count}, elapsed={elapsed:.1f}s) ---", flush=True)
                for tr in TRACKS:
                    b = track_best[tr["id"]][0]
                    e = b["erg"]
                    feas = "OK" if is_feasible(b, tr) else "PEN"
                    z, c, s, a = extract_d0_inits(b["state"]["firstKeys"])
                    print(
                        f"  {tr['id']:17s} [{feas}] {b['hash'][:8]} ({z},{c},{s},{a}) M={b['mem']['lower']:2d}/{b['mem']['guard']:2d} B={b['mem']['buckets']} "
                        f"1x={b['score']:.5f} ({b['score']-hd_score:+.4f}) 5x={b['scenarios']['5']:.4f} "
                        f"RP4={100*e['rpPeak4']:.2f}% LP4={100*e['lpPeak4']:.2f}% LI4={100*e['liPeak4']:.2f}% RI4={100*e['riPeak4']:.2f}% SFBc={100*e['sfbChar']:.2f}%",
                        flush=True,
                    )

        # Save Stage 2 results
        out_tracks = {}
        for tr in TRACKS:
            feas_list = [r for r in track_best[tr["id"]] if is_feasible(r, tr)]
            best_list = feas_list if feas_list else track_best[tr["id"]]
            out_tracks[tr["id"]] = {
                "config": tr,
                "feasibleCount": len(feas_list),
                "top": best_list[:4],
            }
        out = {
            "huandaoBaseline": {
                "score": hd_score,
                "scenarios": hd_res["scenarios"],
                "ergonomics": hd_res["ergonomics"],
            },
            "evalCount": pool.eval_count,
            "uniqueStates": len(evaluated),
            "seconds": time.monotonic() - began,
            "tracks": out_tracks,
        }
        out_path = CACHE / "stage2_d0_mine.json"
        out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf8")
        print(f"\nStage 2 complete: {pool.eval_count} evals ({len(evaluated)} unique) in {time.monotonic()-began:.1f}s -> {out_path}", flush=True)
    finally:
        pool.close()


if __name__ == "__main__":
    main()
