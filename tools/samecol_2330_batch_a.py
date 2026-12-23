"""Batch A (~1.5-2h):
  Part A1: Deep D=0 23x30 10-col basin escape (motor-aware fast-column seeds, r=4..8 SA,
           split-merge tunneling, 1-hop closure [C1], and latest upstream v5 cross-audit).
  Part A2: Exhaustive D=1 (plus wy=1 comparison) onset universe screening across all 18
           ordinary consonants x key targets x (zh, ch, sh, AEO) placements on the best
           A1 motor-optimized 10-column partition, mapping the full D=1 ergonomic staircase.

Checkpoints incrementally to research/.cache/samecol-2330-v7/batch_a_*.json.
"""
from __future__ import annotations

import itertools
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
    ATOM_NAMES,
    CACHE,
    COLUMNS_10,
    ERROR_V5,
    INITIAL_KEYS_23,
    MOTOR_V5,
    ORDINARY_INDICES,
    ROOT_IDX,
    ROOTS_18,
    WorkerPool,
    build_d0_first_keys,
    build_first_keys,
    canonicalize_state,
    columns_to_group_keys,
    describe_onsets,
    format_layout_diagram,
    memory_2330,
    state_hash,
)

GK10 = columns_to_group_keys(COLUMNS_10)
TRIPLE_TO_COL = {col: idx for idx, col in enumerate(COLUMNS_10)}

# Motor-aware 10-col seeds: place heavy Tone-1/5 roots (a, e, i, u, an, en, eng, ang)
# on FAST left/center columns (QAZ..UJM), and light/low-Tone-1/5 roots on IK,, OL., P;/!
MOTOR_SEEDS_10: list[tuple[str, list[list[str]]]] = [
    (
        "fast_center_r5",  # e/ei on EDC, an on UJM, light ou/o/ng on IK,/OL./P;/
        [
            ["ao"],              # QAZ (LP)
            ["a", "ong"],        # WSX (LR)
            ["e", "ei", "eng"],  # EDC (LM) - home row D=e4, C=e1/e5!
            ["i"],               # RFV (LI)
            ["ang", "er"],       # TGB (LI)
            ["u"],               # YHN (RI)
            ["an"],              # UJM (RI)
            ["en", "n"],         # IK, (RM)
            ["ai", "o", "v"],    # OL. (RR)
            ["ng", "ou"],        # P;/ (RP)
        ],
    ),
    (
        "fast_center_r6",  # e on EDC, an on WSX, a on TGB, ultra-light ng on P;/, ou/v on IK,, o/er/ai on OL.
        [
            ["ao", "er"],        # QAZ
            ["an"],              # WSX
            ["e", "ei"],         # EDC
            ["i"],               # RFV
            ["a", "ong"],        # TGB
            ["u"],               # YHN
            ["ang", "eng"],      # UJM
            ["en", "n", "v"],    # IK,
            ["ai", "o", "ou"],   # OL.
            ["ng"],              # P;/
        ],
    ),
    (
        "fast_center_r7",  # high dispersion (r=7, M=12/13), 3 singles i/u/ng, heavy on fast cols
        [
            ["ao", "er"],        # QAZ
            ["an", "v"],         # WSX
            ["e", "ei"],         # EDC
            ["i"],               # RFV
            ["a", "ou"],         # TGB
            ["u"],               # YHN
            ["ang", "o"],        # UJM
            ["en", "n"],         # IK,
            ["ai", "eng", "ong"],# OL.
            ["ng"],              # P;/
        ],
    ),
    (
        "fast_center_r8",  # max dispersion (r=8, M=13/13), 2 singles i/u + 8 pairs
        [
            ["ao", "er"],        # QAZ
            ["an", "v"],         # WSX
            ["e", "ei"],         # EDC
            ["i"],               # RFV
            ["a", "ong"],        # TGB
            ["u"],               # YHN
            ["ang", "ou"],       # UJM
            ["en", "n"],         # IK,
            ["ai", "eng"],       # OL.
            ["ng", "o"],         # P;/
        ],
    ),
    (
        "de_on_TGB_r6",  # e/ei on TGB, a on WSX, an on EDC, light on IK,/OL./P;/
        [
            ["ao"],              # QAZ
            ["a", "v"],          # WSX
            ["an", "er"],        # EDC
            ["i"],               # RFV
            ["e", "ei", "eng"],  # TGB
            ["u"],               # YHN
            ["ang", "en"],       # UJM
            ["ai", "n"],         # IK,
            ["o", "ong", "ou"],  # OL.
            ["ng"],              # P;/
        ],
    ),
    (
        "highB_r8_lightP",  # max buckets with er/v on P;/
        [
            ["ao", "o"],         # QAZ
            ["a", "ong"],        # WSX
            ["e", "ei"],         # EDC
            ["i"],               # RFV
            ["ang", "ou"],       # TGB
            ["u"],               # YHN
            ["an", "n"],         # UJM
            ["en", "ng"],        # IK,
            ["ai", "eng"],       # OL.
            ["er", "v"],         # P;/
        ],
    ),
    (
        "highB_r7_ngP",  # ng alone on P;/, e/ei on UJM, an on WSX
        [
            ["ou", "v"],         # QAZ
            ["an"],              # WSX
            ["a", "ong"],        # EDC
            ["i"],               # RFV
            ["ao", "ai"],        # TGB
            ["u"],               # YHN
            ["e", "ei", "eng"],  # UJM
            ["en", "n", "er"],   # IK,
            ["ang", "o"],        # OL.
            ["ng"],              # P;/
        ],
    ),
    (
        "hd_lp_fast_r7",  # a on QAZ (matching Huandao LP envelope), e/ei on EDC, light on IK,/OL./P;/
        [
            ["a", "ong"],        # QAZ
            ["ao", "v"],         # WSX
            ["e", "ei"],         # EDC
            ["i"],               # RFV
            ["ang", "er"],       # TGB
            ["u"],               # YHN
            ["an", "n"],         # UJM
            ["en", "ou"],        # IK,
            ["ai", "eng", "o"],  # OL.
            ["ng"],              # P;/
        ],
    ),
]

D0_TRACKS: list[dict[str, Any]] = [
    {"id": "rp35_ergo",     "max_r": 8, "rp4": 0.035, "lp4": 0.110, "li4": 0.255, "ri4": 0.260},
    {"id": "rp35_hd_lp",    "max_r": 8, "rp4": 0.035, "lp4": 0.133, "li4": 0.255, "ri4": 0.260},
    {"id": "rp45_strict",   "max_r": 8, "rp4": 0.045, "lp4": 0.105, "li4": 0.255, "ri4": 0.260},
    {"id": "rp55_lowM",     "max_r": 5, "rp4": 0.055, "lp4": 0.105, "li4": 0.255, "ri4": 0.260},
    {"id": "rp55_std",      "max_r": 8, "rp4": 0.055, "lp4": 0.105, "li4": 0.255, "ri4": 0.260},
    {"id": "rp55_all_ergo", "max_r": 8, "rp4": 0.055, "lp4": 0.095, "li4": 0.230, "ri4": 0.255},
    {"id": "rp75_std",      "max_r": 8, "rp4": 0.075, "lp4": 0.105, "li4": 0.255, "ri4": 0.260},
    {"id": "unr_d0",        "max_r": 8, "rp4": 1.000, "lp4": 0.120, "li4": 0.265, "ri4": 0.265},
]


def groups_to_part(groups: list[list[str]]) -> list[int]:
    part = [-1] * 18
    for g, rs in enumerate(groups):
        for r in rs:
            part[ROOT_IDX[r]] = g
    assert all(x >= 0 for x in part)
    return part


def state_to_col_part(state: dict) -> list[int]:
    gk = state["groupKeys"]
    p = state["partition"]
    return [TRIPLE_TO_COL[(gk[0][g], gk[1][g], gk[2][g])] for g in p]


def make_10col_state(fk: list[str], col_part: list[int]) -> dict:
    return canonicalize_state({"firstKeys": list(fk), "groupKeys": GK10, "partition": list(col_part)})


def extract_d0_inits(fk: list[str]) -> tuple[str, str, str, str]:
    return (fk[ATOM_IDX["zh"]], fk[ATOM_IDX["ch"]], fk[ATOM_IDX["sh"]], fk[ATOM_IDX["zero-A"]])


def d0_penalty(rec: dict, tr: dict) -> float:
    m = rec["mem"]
    e = rec["erg"]
    if not m["valid"] or m["g"] != 10 or m["merges"] != 0 or m["samecol10"] != 10:
        return 1e6
    if m["D"] != 0 or m["wy"] != 0 or m["carriers"] != 1:
        return 1e6
    pen = 0.0
    if m["rules"] > tr["max_r"]:
        pen += 2.0 * (m["rules"] - tr["max_r"])
    for k, cap in (("rpPeak4", tr["rp4"]), ("lpPeak4", tr["lp4"]), ("liPeak4", tr["li4"]), ("riPeak4", tr["ri4"])):
        if e[k] > cap:
            pen += 15.0 * (e[k] - cap)
    return pen


def d0_feasible(rec: dict, tr: dict) -> bool:
    return d0_penalty(rec, tr) == 0.0


def sa_propose_d0(state: dict, max_r: int, rng: random.Random, n: int) -> list[dict]:
    cp = state_to_col_part(state)
    zh, ch, sh, aeo = extract_d0_inits(state["firstKeys"])
    out: list[dict] = []
    tries = 0
    while len(out) < n and tries < n * 15:
        tries += 1
        np_ = list(cp)
        nz, nc, ns, na = zh, ch, sh, aeo
        op = rng.random()
        if op < 0.25:
            # 1-root move
            counts = [np_.count(c) for c in range(10)]
            multi = [i for i in range(18) if counts[np_[i]] >= 2]
            if not multi:
                continue
            ri = rng.choice(multi)
            dst = rng.randrange(10)
            if dst == np_[ri]:
                continue
            np_[ri] = dst
        elif op < 0.45:
            # 2-root simultaneous move (escapes r=5 -> r=6..8 barriers!)
            for _ in range(2):
                counts = [np_.count(c) for c in range(10)]
                multi = [i for i in range(18) if counts[np_[i]] >= 2]
                if not multi:
                    break
                ri = rng.choice(multi)
                dst = rng.randrange(10)
                if dst != np_[ri]:
                    np_[ri] = dst
        elif op < 0.65:
            # Split-merge (changes which roots are singletons!)
            counts = [np_.count(c) for c in range(10)]
            singles = [c for c in range(10) if counts[c] == 1]
            multis = [c for c in range(10) if counts[c] >= 2]
            if not singles or not multis:
                continue
            sc = rng.choice(singles)
            mc = rng.choice(multis)
            dst = rng.choice([c for c in range(10) if c != sc])
            s_root = np_.index(sc)
            m_root = rng.choice([i for i in range(18) if np_[i] == mc])
            np_[s_root] = dst
            np_[m_root] = sc
        elif op < 0.80:
            # Root swap
            i, j = rng.sample(range(18), 2)
            if np_[i] == np_[j]:
                continue
            np_[i], np_[j] = np_[j], np_[i]
        elif op < 0.92:
            # Column swap or 3-cycle
            if rng.random() < 0.65:
                c1, c2 = rng.sample(range(10), 2)
                mp = {c1: c2, c2: c1}
            else:
                c1, c2, c3 = rng.sample(range(10), 3)
                mp = {c1: c2, c2: c3, c3: c1}
            np_ = [mp.get(x, x) for x in np_]
        else:
            # D=0 initial perturbation
            pos = rng.randrange(4)
            arr = [nz, nc, ns, na]
            arr[pos] = rng.choice(["V", ";", "/", "K", "S", "C", "R", "Q", "Z", "X", "N"])
            nz, nc, ns, na = arr
            if len({nz, nc, ns}) < 3:
                continue

        counts = [np_.count(c) for c in range(10)]
        if any(c == 0 for c in counts):
            continue
        if sum(c > 1 for c in counts) > max_r:
            continue
        out.append(make_10col_state(build_d0_first_keys(nz, nc, ns, na), np_))
    return out


def main():
    began = time.monotonic()
    rng = random.Random(2026122401)
    n_workers = min(10, max(4, (os.cpu_count() or 8) - 2))
    print(f"=== Batch A: Deep D=0 Basin Escape + D=1 Onset Universe Screen ({n_workers} workers) ===", flush=True)

    hd_cfg = json.loads((ROOT / "research/config/toned-2126-qaz7-m15-er.json").read_text(encoding="utf8"))
    fr_path = ROOT / "research/config/toned-2330-d0-samecol-ckt61-v7-frontier.json"
    d0_fr = json.loads(fr_path.read_text(encoding="utf8"))

    cache: dict[str, dict] = {}
    for tid, data in d0_fr["tracks"].items():
        w = data["winner"]
        cache[w["hash"]] = w

    pool = WorkerPool(n_workers=n_workers)
    try:
        hd_res = pool.evaluate_state(hd_cfg["state"], req_id="hd_base")
        hd_score = hd_res["score"]
        print(f"Huandao baseline: 1x={hd_score:.6f} 5x={hd_res['scenarios']['5']:.6f}", flush=True)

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
        # PART A1: Deep D=0 Motor-Aware Basin Escape + SA + 1-Hop Closure
        # =====================================================================
        print("\n--- Part A1: Motor-aware D=0 seeding & SA basin escape ---", flush=True)
        d0_inits_pool = [
            ("K", "V", "S", ";"),
            ("K", "V", "S", "/"),
            ("V", "K", "S", "R"),
            ("V", ";", "S", "/"),
            ("S", ";", "V", "/"),
            ("S", "V", "K", ";"),
            ("K", ";", "S", "/"),
            ("/", "V", "S", "R"),
            (";", "V", "/", "R"),
            (";", "V", "/", "C"),
        ]
        seed_states = []
        for _name, groups in MOTOR_SEEDS_10:
            cp = groups_to_part(groups)
            for inits in d0_inits_pool:
                seed_states.append(make_10col_state(build_d0_first_keys(*inits), cp))
        eval_states(seed_states, "a1_seed")

        def best_d0(tr: dict) -> dict:
            feas = [r for r in cache.values() if d0_feasible(r, tr)]
            feas.sort(key=lambda r: (r["score"], r["scenarios"]["5"], r["hash"]))
            return feas[0]

        print("After motor-aware seeds:", flush=True)
        for tr in D0_TRACKS:
            b = best_d0(tr)
            old = d0_fr["tracks"][tr["id"]]["winner"]["score"]
            e = b["erg"]
            m = b["mem"]
            print(
                f"  {tr['id']:14s} {b['hash'][:8]} M={m['lower']:2d}/{m['guard']:2d} B={m['buckets']} "
                f"1x={b['score']:.6f} (vsOld={b['score']-old:+.5f}, vsHD={b['score']-hd_score:+.4f}) "
                f"RP4={100*e['rpPeak4']:.2f}% LP4={100*e['lpPeak4']:.2f}% LI4={100*e['liPeak4']:.2f}% RI4={100*e['riPeak4']:.2f}%",
                flush=True,
            )

        # Multi-track SA escape (14 rounds x ~80 proposals = ~1,100 evals) with Metropolis acceptance
        # Keep a live chain per track starting from best_d0 + best motor-seed!
        chains: dict[str, list[dict]] = {}
        for tr in D0_TRACKS:
            feas = sorted([r for r in cache.values() if d0_feasible(r, tr)], key=lambda r: r["score"])
            # Pick #1 and a diverse high-r (r>=6) chain if available
            hi_r = [r for r in feas if r["mem"]["rules"] >= 6]
            c_list = [feas[0]]
            if hi_r and hi_r[0]["hash"] != feas[0]["hash"]:
                c_list.append(hi_r[0])
            elif len(feas) > 1:
                c_list.append(feas[1])
            chains[tr["id"]] = c_list

        n_sa_rounds = 14
        for rnd in range(1, n_sa_rounds + 1):
            temp = 0.015 * (0.0008 / 0.015) ** ((rnd - 1) / max(1, n_sa_rounds - 1))
            prop_map: list[tuple[str, int, dict]] = []
            batch_states: list[dict] = []
            for tr in D0_TRACKS:
                for ci, cur in enumerate(chains[tr["id"]]):
                    cands = sa_propose_d0(cur["state"], tr["max_r"], rng, 5)
                    for st in cands:
                        prop_map.append((tr["id"], ci, st))
                        batch_states.append(st)
            recs = eval_states(batch_states, f"a1_sa{rnd}")
            # Group results by (tid, ci) and do Metropolis step
            grouped: dict[tuple[str, int], list[dict]] = {}
            for (tid, ci, _), rec in zip(prop_map, recs):
                grouped.setdefault((tid, ci), []).append(rec)
            for tr in D0_TRACKS:
                for ci in range(len(chains[tr["id"]])):
                    cur = chains[tr["id"]][ci]
                    cur_obj = cur["score"] + d0_penalty(cur, tr)
                    cands_r = grouped.get((tr["id"], ci), [])
                    if not cands_r:
                        continue
                    best_c = min(cands_r, key=lambda r: r["score"] + d0_penalty(r, tr))
                    cand_obj = best_c["score"] + d0_penalty(best_c, tr)
                    if cand_obj < cur_obj or rng.random() < math.exp((cur_obj - cand_obj) / temp):
                        chains[tr["id"]][ci] = best_c
            if rnd % 5 == 0 or rnd == n_sa_rounds:
                print(f"  [SA rnd {rnd:2d}/{n_sa_rounds}, T={temp:.4f}, evals={pool.eval_count}, elapsed={time.monotonic()-began:.0f}s]", flush=True)
                for tr in D0_TRACKS:
                    b = best_d0(tr)
                    old = d0_fr["tracks"][tr["id"]]["winner"]["score"]
                    print(f"    {tr['id']:14s} {b['hash'][:8]} M={b['mem']['lower']:2d}/{b['mem']['guard']:2d} B={b['mem']['buckets']} 1x={b['score']:.6f} (vsOld={b['score']-old:+.5f}, vsHD={b['score']-hd_score:+.4f})", flush=True)

        # Exact 1-hop closure for any D=0 track that improved over baseline!
        def close_d0_track(tr: dict) -> tuple[dict, int]:
            cur = best_d0(tr)
            old_h = d0_fr["tracks"][tr["id"]]["winner"]["hash"]
            if cur["hash"] == old_h:
                return cur, 0
            steps = 0
            while True:
                glob = best_d0(tr)
                if glob["score"] < cur["score"] - 1e-9:
                    cur = glob
                improved = False
                cp = state_to_col_part(cur["state"])
                inits = extract_d0_inits(cur["state"]["firstKeys"])
                fk = cur["state"]["firstKeys"]

                # 1) Col swaps (45)
                cands = [make_10col_state(fk, [c2 if x == c1 else (c1 if x == c2 else x) for x in cp])
                         for c1, c2 in itertools.combinations(range(10), 2)]
                recs = eval_states(cands, f"{tr['id']}_c")
                better = [r for r in recs if d0_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
                if better:
                    cur = min(better, key=lambda r: r["score"])
                    steps += 1
                    print(f"    [{tr['id']}] col_swap -> {cur['hash'][:8]} M={cur['mem']['lower']}/{cur['mem']['guard']} 1x={cur['score']:.6f}", flush=True)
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
                recs = eval_states(cands, f"{tr['id']}_m")
                better = [r for r in recs if d0_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
                if better:
                    cur = min(better, key=lambda r: r["score"])
                    steps += 1
                    print(f"    [{tr['id']}] root_move -> {cur['hash'][:8]} M={cur['mem']['lower']}/{cur['mem']['guard']} 1x={cur['score']:.6f}", flush=True)
                    continue

                # 3) D=0 inits
                cands = []
                for pos in range(4):
                    for k in INITIAL_KEYS_23:
                        if k == inits[pos]:
                            continue
                        ni = list(inits); ni[pos] = k
                        if len({ni[0], ni[1], ni[2]}) == 3:
                            cands.append(make_10col_state(build_d0_first_keys(*ni), cp))
                for i, j in itertools.combinations(range(4), 2):
                    ni = list(inits); ni[i], ni[j] = ni[j], ni[i]
                    if len({ni[0], ni[1], ni[2]}) == 3:
                        cands.append(make_10col_state(build_d0_first_keys(*ni), cp))
                recs = eval_states(cands, f"{tr['id']}_i")
                better = [r for r in recs if d0_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
                if better:
                    cur = min(better, key=lambda r: r["score"])
                    steps += 1
                    print(f"    [{tr['id']}] d0_init -> {cur['hash'][:8]} M={cur['mem']['lower']}/{cur['mem']['guard']} 1x={cur['score']:.6f}", flush=True)
                    continue

                # 4) Root swaps
                cands = []
                for i, j in itertools.combinations(range(18), 2):
                    if cp[i] == cp[j]:
                        continue
                    np_ = list(cp); np_[i], np_[j] = np_[j], np_[i]
                    cands.append(make_10col_state(fk, np_))
                recs = eval_states(cands, f"{tr['id']}_s")
                better = [r for r in recs if d0_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
                if better:
                    cur = min(better, key=lambda r: r["score"])
                    steps += 1
                    print(f"    [{tr['id']}] root_swap -> {cur['hash'][:8]} M={cur['mem']['lower']}/{cur['mem']['guard']} 1x={cur['score']:.6f}", flush=True)
                    continue
                break
            return cur, steps

        print("\n--- Closing improved D=0 tracks ---", flush=True)
        d0_updated: dict[str, dict] = {}
        for tr in D0_TRACKS:
            w, stp = close_d0_track(tr)
            d0_updated[tr["id"]] = {"winner": w, "steps": stp}
            old = d0_fr["tracks"][tr["id"]]["winner"]["score"]
            e = w["erg"]; m = w["mem"]
            print(
                f"  [C1] {tr['id']:14s} {w['hash'][:8]} M={m['lower']:2d}/{m['guard']:2d} B={m['buckets']} "
                f"1x={w['score']:.6f} (vsOld={w['score']-old:+.5f}, vsHD={w['score']-hd_score:+.4f}) "
                f"5x={w['scenarios']['5']:.4f} RP4={100*e['rpPeak4']:.2f}% LP4={100*e['lpPeak4']:.2f}% LI4={100*e['liPeak4']:.2f}% RI4={100*e['riPeak4']:.2f}% | {describe_onsets(w['state']['firstKeys'])}",
                flush=True,
            )

        # =====================================================================
        # PART A2: Exhaustive D=1 (+ wy=1 comparison) Onset Universe Screen
        # =====================================================================
        # Pick the best balanced motor-optimized 10-col partition from Part A1 (rp55_std winner)
        anchor_part = state_to_col_part(d0_updated["rp55_std"]["winner"]["state"])
        print(f"\n--- Part A2: Exhaustive D=1 Onset Universe Screen on anchor {d0_updated['rp55_std']['winner']['hash'][:8]} ---", flush=True)

        # Build comprehensive D=1 onset candidates covering ALL 18 ordinary consonants!
        # When consonant `c` moves to `dst` (freeing key `C = c.upper()`), we now have FOUR free keys: {V, ;, /, C}!
        # We test intelligent assignments of (zh, ch, sh, AEO) across {V, ;, /, C, K, S, R, ...}
        d1_specs: dict[tuple[str, ...], dict] = {}

        def add_d1(zh: str, ch: str, sh: str, aeo: str, atom: str, dst: str, family: str):
            if len({zh, ch, sh}) < 3:
                return
            fk = build_first_keys(zh, ch, sh, aeo, {atom: dst})
            key = tuple(fk)
            if key not in d1_specs:
                d1_specs[key] = {"fk": fk, "family": family, "desc": describe_onsets(fk)}

        # 1) High-value consonant moves: k, s, p, c, q, r, z, x, b, f, g, n, m, h, j, l, t, d
        #    Especially freeing K (for zh/sh), S (for sh/zh), P (RP relief!), C, R, F, G, H, J, L, N, M, B, D, T
        priority_atoms = ["k", "s", "p", "c", "r", "q", "z", "x", "f", "g", "b", "n", "m", "h", "j", "l", "d", "t"]
        for atom in priority_atoms:
            freed = atom.upper()
            # Target keys for the displaced consonant: low-freq / compatible keys + ; / V P C S R Q X Z B F K
            if atom == "k":
                dsts = [";", "/", "P", "C", "S", "Q", "R", "X", "Z", "V", "G", "H"]
            elif atom == "s":
                dsts = ["C", ";", "/", "P", "Z", "X", "Q", "R", "V", "K"]
            elif atom == "p":
                dsts = ["C", "B", "F", "K", "S", "V", "Q", "W", "X", "Z", "R", "M"]
            elif atom in ("c", "q", "r", "z", "x"):
                dsts = [";", "/", "P", "S", "K", "C", "R", "Q", "Z", "X", "V"]
            else:
                dsts = [";", "/", "P", "C", "Q", "X", "Z", "K", "S", "V"]

            for dst in dsts:
                if dst == freed:
                    continue
                # Generate best ergonomic & high-speed (zh, ch, sh, AEO) using the newly freed key + {V, ;, /}
                # (a) Ultra-low / low RP: put zh/sh on freed + natural/V, ch on V/;/natural, AEO on //;/R/C
                combos = [
                    # Free all 3 of zh, ch, sh (or zh, sh, AEO) across {freed, V, ;, /}
                    (freed, "V", "S", "/"),
                    (freed, "V", "S", ";"),
                    (freed, "V", "S", "R"),
                    (freed, "V", "S", "C"),
                    ("K", "V", freed, "/"),
                    ("K", "V", freed, ";"),
                    ("K", "V", freed, "R"),
                    (freed, ";", "S", "/"),
                    (freed, ";", "V", "/"),
                    (freed, ";", "V", "R"),
                    (freed, ";", "V", "C"),
                    ("V", ";", freed, "/"),
                    ("V", ";", freed, "R"),
                    ("V", ";", freed, "C"),
                    ("K", ";", freed, "/"),
                    ("K", ";", freed, "R"),
                    ("V", freed, "S", "/"),
                    ("V", freed, "S", ";"),
                    (freed, "V", ";", "/"),
                    (";", "V", freed, "/"),
                    ("/", "V", freed, ";"),
                    (freed, "V", "/", ";"),
                    (";", freed, "/", "V"),
                ]
                if atom == "p":
                    # Special RP-relief: P is now empty! Put ch or AEO or zh or sh on P, or leave P empty!
                    combos.extend([
                        ("K", "P", "S", "/"),
                        ("K", "V", "S", "P"),
                        ("V", "P", "S", "/"),
                        ("V", ";", "S", "P"),
                        ("S", "P", "V", "/"),
                        ("P", "V", "S", "/"),
                        ("K", "V", "P", "/"),
                        ("P", ";", "S", "/"),
                        (";", "V", "P", "/"),
                    ])
                for zh, ch, sh, aeo in combos:
                    # Skip if zh/ch/sh collides with dst unless it's a deliberate natural share
                    if dst in (zh, sh) and dst not in ("K", "S", "C", "R"):
                        continue
                    add_d1(zh, ch, sh, aeo, atom, dst, f"d1_{atom}->{dst}")

        # 2) Also probe wy=1 (zero-W or zero-Y displaced, D=0, same M cost as D=1!)
        for wy_atom in ("zero-W", "zero-Y"):
            freed = wy_atom[-1]
            for dst in [";", "/", "P", "C", "R", "Q", "X", "V", "K", "S"]:
                if dst == freed:
                    continue
                for zh, ch, sh, aeo in [
                    (freed, "V", "S", "/"),
                    ("K", "V", freed, "/"),
                    (freed, ";", "V", "/"),
                    ("V", ";", freed, "/"),
                    (freed, "V", "S", "R"),
                    ("K", "V", freed, "R"),
                    (";", "V", freed, "/"),
                    (freed, "V", "/", ";"),
                ]:
                    add_d1(zh, ch, sh, aeo, wy_atom, dst, f"wy1_{wy_atom}->{dst}")

        print(f"Generated {len(d1_specs)} unique D=1 / wy=1 onset candidates. Pruning to top ~1,400 diverse specs...", flush=True)
        # Prioritize by family diversity + avoiding double-collision of zh/sh on the same key as dst
        all_specs = list(d1_specs.values())
        if len(all_specs) > 1400:
            # Group by moved atom so every consonant gets fair coverage, with extra quota for k, s, p, c, r, q, z, x
            by_atom: dict[str, list[dict]] = {}
            for sp in all_specs:
                fam = sp["family"]
                key_a = fam.split("->")[0]
                by_atom.setdefault(key_a, []).append(sp)
            picked = []
            for key_a, arr in by_atom.items():
                quota = 130 if key_a in ("d1_k", "d1_s", "d1_p") else (85 if key_a in ("d1_c", "d1_r", "d1_q", "d1_z", "d1_x", "wy1_zero-W", "wy1_zero-Y") else 55)
                rng.shuffle(arr)
                picked.extend(arr[:quota])
            all_specs = picked
            print(f"  Selected {len(all_specs)} balanced D=1 / wy=1 onset candidates.", flush=True)

        d1_states = [make_10col_state(sp["fk"], anchor_part) for sp in all_specs]
        d1_recs = eval_states(d1_states, "a2_d1")

        # Annotate & sort by ergonomic tiers
        d1_rows = []
        for sp, rec in zip(all_specs, d1_recs):
            e = rec["erg"]; m = rec["mem"]
            d1_rows.append({
                "hash": rec["hash"],
                "family": sp["family"],
                "desc": sp["desc"],
                "D": m["D"], "wy": m["wy"],
                "M_lower": m["lower"], "M_guard": m["guard"],
                "buckets": m["buckets"],
                "score": rec["score"],
                "scenarios": rec["scenarios"],
                "rp4": e["rpPeak4"], "lp4": e["lpPeak4"],
                "li4": e["liPeak4"], "ri4": e["riPeak4"],
                "homeQ5": e["homeQ5"], "sfbChar": e["sfbChar"],
                "firstKeys": sp["fk"],
            })
        d1_rows.sort(key=lambda r: r["score"])

        print(f"\n=== Part A2: Top D=1 / wy=1 Onsets by Tier (total evals={pool.eval_count}, elapsed={time.monotonic()-began:.0f}s) ===", flush=True)
        for label, pred in [
            ("D1 rp35 (RP4<=3.5%)", lambda r: r["rp4"] <= 0.035),
            ("D1 rp45 (RP4<=4.5%)", lambda r: r["rp4"] <= 0.045),
            ("D1 rp55 (RP4<=5.5%)", lambda r: r["rp4"] <= 0.055),
            ("D1 rp55_all_ergo (RP<=5.5, LP<=9.5, LI<=23, RI<=25.5)", lambda r: r["rp4"] <= 0.055 and r["lp4"] <= 0.095 and r["li4"] <= 0.230 and r["ri4"] <= 0.255),
            ("D1 rp75 (RP4<=7.5%)", lambda r: r["rp4"] <= 0.075),
            ("D1 unrestricted", lambda r: True),
        ]:
            sub = [r for r in d1_rows if pred(r)]
            print(f"\n--- {label} (count={len(sub)}) ---", flush=True)
            for r in sub[:10]:
                print(
                    f"  {r['desc']:36s} B={r['buckets']} 1x={r['score']:.6f} ({r['score']-hd_score:+.4f}) "
                    f"5x={r['scenarios']['5']:.4f} RP4={100*r['rp4']:.2f}% LP4={100*r['lp4']:.2f}% LI4={100*r['li4']:.2f}% RI4={100*r['ri4']:.2f}%",
                    flush=True,
                )
    finally:
        pool.close()

    # Phase A3: Cross-audit any newly improved D=0 winners on Latest Upstream v5 (a551021)
    print("\n--- Part A3: Latest Upstream v5 cross-audit of updated D=0 frontier ---", flush=True)
    pool_v5 = WorkerPool(n_workers=min(8, n_workers), motor_path=MOTOR_V5, error_path=ERROR_V5)
    try:
        hd_v5_score = d0_fr["huandaoBaseline"]["v5"]["score"]
        todo_v5 = []
        for tr in D0_TRACKS:
            tid = tr["id"]
            w = d0_updated[tid]["winner"]
            if w["hash"] != d0_fr["tracks"][tid]["winner"]["hash"]:
                todo_v5.append((tid, w["state"]))
        if todo_v5:
            v5_res = pool_v5.evaluate_batch(todo_v5)
            for (tid, _), vr in zip(todo_v5, v5_res):
                w = d0_updated[tid]["winner"]
                d0_fr["tracks"][tid]["winner"] = w
                d0_fr["tracks"][tid]["closureSteps"] += d0_updated[tid]["steps"]
                d0_fr["tracks"][tid]["closed1Hop"] = True
                d0_fr["tracks"][tid]["v5"] = {
                    "score": vr["score"],
                    "deltaVsHuandao": vr["score"] - hd_v5_score,
                    "scenarios": vr["scenarios"],
                }
                print(f"  Updated {tid}: {w['hash'][:8]} 1x={w['score']:.6f} v5={vr['score']:.6f} (v5Δ={vr['score']-hd_v5_score:+.4f})", flush=True)
            d0_fr["evalSummary"]["batchAEvals"] = pool.eval_count
            fr_path.write_text(json.dumps(d0_fr, ensure_ascii=False, indent=2), encoding="utf8")
            print(f"Updated D=0 frontier JSON -> {fr_path}", flush=True)
        else:
            print("  No D=0 tracks improved over existing [C1] winners.", flush=True)
    finally:
        pool_v5.close()

    # Save full D=1 onset screen for Batch B
    d1_out = CACHE / "batch_a_d1_screen.json"
    d1_out.write_text(
        json.dumps(
            {
                "anchorPartition": anchor_part,
                "anchorHash": d0_updated["rp55_std"]["winner"]["hash"],
                "huandaoScore": hd_score,
                "evalCount": pool.eval_count,
                "seconds": time.monotonic() - began,
                "d1Rows": d1_rows,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf8",
    )
    print(f"\nBatch A complete in {(time.monotonic()-began)/60:.1f} min ({pool.eval_count} evals) -> {d1_out}", flush=True)


if __name__ == "__main__":
    main()
