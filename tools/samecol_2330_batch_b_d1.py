"""Batch B (~60-75 min): Deep 9-track D=1 (10-col, merges=0, M_guard=14) CKT 6.1 v7 frontier
mining, multi-restart SA/beam exploration, exact 1-hop closure [C1] (col swaps + root moves
+ root swaps + D=1 onset moves), and Latest Upstream v5 (a551021) cross-audit.

Outputs frozen frontier JSON:
  research/config/toned-2330-d1-samecol-ckt61-v7-frontier.json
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
    WorkerPool,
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

D1_TRACKS: list[dict[str, Any]] = [
    {
        "id": "d1_rp35_ergo",
        "label": "D=1 严苛双小指 (RP4<=3.5%, LP4<=10.5%)",
        "max_r": 8, "rp4": 0.035, "lp4": 0.105, "li4": 0.250, "ri4": 0.260,
    },
    {
        "id": "d1_rp35_hd_lp",
        "label": "D=1 鹮道同级小指 (RP4<=3.5%, LP4<=13.3%)",
        "max_r": 8, "rp4": 0.035, "lp4": 0.133, "li4": 0.250, "ri4": 0.260,
    },
    {
        "id": "d1_rp45_strict",
        "label": "D=1 低右小指 (RP4<=4.5%, LP4<=10.0%)",
        "max_r": 8, "rp4": 0.045, "lp4": 0.100, "li4": 0.250, "ri4": 0.260,
    },
    {
        "id": "d1_rp46_all_ergo",
        "label": "D=1 严苛全四指 (RP4<=4.6%, LP4<=9.5%, LI4<=22.0%, RI4<=25.5%)",
        "max_r": 8, "rp4": 0.046, "lp4": 0.095, "li4": 0.220, "ri4": 0.255,
    },
    {
        "id": "d1_rp55_lowM",
        "label": "D=1 均衡右小指+超低M (RP4<=5.5%, M<=11/14)",
        "max_r": 5, "rp4": 0.055, "lp4": 0.105, "li4": 0.255, "ri4": 0.260,
    },
    {
        "id": "d1_rp55_std",
        "label": "D=1 均衡右小指全速 (RP4<=5.5%, M<=14/14)",
        "max_r": 8, "rp4": 0.055, "lp4": 0.105, "li4": 0.255, "ri4": 0.260,
    },
    {
        "id": "d1_rp55_all_ergo",
        "label": "D=1 四指工效王 (RP4<=5.5%, LP4<=9.5%, LI4<=23.0%, RI4<=25.5%)",
        "max_r": 8, "rp4": 0.055, "lp4": 0.095, "li4": 0.230, "ri4": 0.255,
    },
    {
        "id": "d1_rp75_std",
        "label": "D=1 宽松右小指高速 (RP4<=7.5%, M<=14/14)",
        "max_r": 8, "rp4": 0.075, "lp4": 0.105, "li4": 0.255, "ri4": 0.260,
    },
    {
        "id": "d1_unr",
        "label": "D=1 纯速天花板 (RP4无限制, 10列)",
        "max_r": 8, "rp4": 1.000, "lp4": 0.120, "li4": 0.265, "ri4": 0.265,
    },
]


def state_to_col_part(state: dict) -> list[int]:
    gk = state["groupKeys"]
    p = state["partition"]
    return [TRIPLE_TO_COL[(gk[0][g], gk[1][g], gk[2][g])] for g in p]


def make_10col_state(fk: list[str], col_part: list[int]) -> dict:
    return canonicalize_state({"firstKeys": list(fk), "groupKeys": GK10, "partition": list(col_part)})


def d1_penalty(rec: dict, tr: dict) -> float:
    m = rec["mem"]
    e = rec["erg"]
    if not m["valid"] or m["g"] != 10 or m["merges"] != 0 or m["samecol10"] != 10:
        return 1e6
    if m["D"] + m["wy"] > 1 or m["carriers"] != 1:
        return 1e6
    pen = 0.0
    if m["rules"] > tr["max_r"]:
        pen += 2.0 * (m["rules"] - tr["max_r"])
    for k, cap in (("rpPeak4", tr["rp4"]), ("lpPeak4", tr["lp4"]), ("liPeak4", tr["li4"]), ("riPeak4", tr["ri4"])):
        if e[k] > cap:
            pen += 15.0 * (e[k] - cap)
    return pen


def d1_feasible(rec: dict, tr: dict) -> bool:
    return d1_penalty(rec, tr) == 0.0


def mutate_d1_onsets(fk: list[str], top_fks: list[list[str]], rng: random.Random) -> list[str]:
    """Mutate a D<=1 firstKeys either by perturbing zh/ch/sh/AEO, retargeting the displaced
    consonant, or jumping to another top D=1 onset basin from Stage A2.
    """
    r = rng.random()
    if r < 0.35 and top_fks:
        return list(rng.choice(top_fks))
    nf = list(fk)
    if r < 0.70:
        # Perturb one of zh, ch, sh, AEO
        choice = rng.randrange(4)
        k = rng.choice(INITIAL_KEYS_23)
        if choice == 0:
            nf[ATOM_IDX["zh"]] = k
        elif choice == 1:
            nf[ATOM_IDX["ch"]] = k
        elif choice == 2:
            nf[ATOM_IDX["sh"]] = k
        else:
            for v in "AEO":
                nf[ATOM_IDX["zero-" + v]] = k
    elif r < 0.85:
        # Swap two of (zh, ch, sh, AEO)
        vals = [nf[ATOM_IDX["zh"]], nf[ATOM_IDX["ch"]], nf[ATOM_IDX["sh"]], nf[ATOM_IDX["zero-A"]]]
        i, j = rng.sample(range(4), 2)
        vals[i], vals[j] = vals[j], vals[i]
        nf[ATOM_IDX["zh"]], nf[ATOM_IDX["ch"]], nf[ATOM_IDX["sh"]] = vals[0], vals[1], vals[2]
        for v in "AEO":
            nf[ATOM_IDX["zero-" + v]] = vals[3]
    else:
        # Retarget currently displaced ordinary consonant (or pick one of k,s,p,c,r,z,x,q)
        disps = [i for i in ORDINARY_INDICES if nf[i] != ATOM_NAMES[i].upper()]
        if len(disps) == 1:
            di = disps[0]
            nf[di] = rng.choice(INITIAL_KEYS_23)
        elif len(disps) == 0:
            di = ATOM_IDX[rng.choice(["k", "s", "p", "c", "r", "z", "x", "q"])]
            nf[di] = rng.choice(INITIAL_KEYS_23)
    return nf


def propose_d1_neighbors(state: dict, tr: dict, top_fks: list[list[str]], rng: random.Random, n: int) -> list[dict]:
    cp = state_to_col_part(state)
    fk = list(state["firstKeys"])
    out: list[dict] = []
    tries = 0
    while len(out) < n and tries < n * 16:
        tries += 1
        np_ = list(cp)
        nf = list(fk)
        op = rng.random()
        if op < 0.28:
            counts = [np_.count(c) for c in range(10)]
            multi = [i for i in range(18) if counts[np_[i]] >= 2]
            if not multi:
                continue
            ri = rng.choice(multi)
            dst = rng.randrange(10)
            if dst == np_[ri]:
                continue
            np_[ri] = dst
        elif op < 0.48:
            # Root swap
            i, j = rng.sample(range(18), 2)
            if np_[i] == np_[j]:
                continue
            np_[i], np_[j] = np_[j], np_[i]
        elif op < 0.64:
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
        elif op < 0.76:
            # Split-merge (changes singleton set)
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
        elif op < 0.88:
            # Column swap or 3-cycle
            if rng.random() < 0.65:
                c1, c2 = rng.sample(range(10), 2)
                mp = {c1: c2, c2: c1}
            else:
                c1, c2, c3 = rng.sample(range(10), 3)
                mp = {c1: c2, c2: c3, c3: c1}
            np_ = [mp.get(x, x) for x in np_]
        else:
            nf = mutate_d1_onsets(fk, top_fks, rng)

        counts = [np_.count(c) for c in range(10)]
        if any(c == 0 for c in counts) or sum(c > 1 for c in counts) > tr["max_r"]:
            continue
        if len({nf[ATOM_IDX["zh"]], nf[ATOM_IDX["ch"]], nf[ATOM_IDX["sh"]]}) < 3:
            continue
        st = make_10col_state(nf, np_)
        m = memory_2330(st)
        if not m["valid"] or m["D"] + m["wy"] > 1 or m["carriers"] != 1:
            continue
        out.append(st)
    return out


def main():
    began = time.monotonic()
    rng = random.Random(2026122402)
    n_workers = min(10, max(4, (os.cpu_count() or 8) - 2))
    print(f"=== Batch B: Deep 9-Track D=1 Mining + [C1] Closure + v5 Audit ({n_workers} workers) ===", flush=True)

    hd_cfg = json.loads((ROOT / "research/config/toned-2126-qaz7-m15-er.json").read_text(encoding="utf8"))
    d0_fr = json.loads((ROOT / "research/config/toned-2330-d0-samecol-ckt61-v7-frontier.json").read_text(encoding="utf8"))
    a2 = json.loads((CACHE / "batch_a_d1_screen.json").read_text(encoding="utf8"))
    d1_rows = a2["d1Rows"]

    # Collect top diverse D=1 firstKeys per track from Batch A2!
    track_top_fks: dict[str, list[list[str]]] = {}
    for tr in D1_TRACKS:
        # Filter with slight slack on ergonomics (+0.005) because finals optimization will pull RP/LP/LI/RI down!
        cand_rows = [
            r for r in d1_rows
            if r["rp4"] <= tr["rp4"] + 0.004
            and r["lp4"] <= tr["lp4"] + 0.010
            and r["li4"] <= tr["li4"] + 0.015
            and r["ri4"] <= tr["ri4"] + 0.015
        ]
        # Keep top 12 distinct onset configs per track (prioritizing diverse moved consonants!)
        picked_fks: list[list[str]] = []
        seen_fk: set[tuple[str, ...]] = set()
        fam_count: dict[str, int] = {}
        for r in cand_rows:
            k = tuple(r["firstKeys"])
            fam = r["family"].split("->")[0]
            if k in seen_fk or fam_count.get(fam, 0) >= 4:
                continue
            seen_fk.add(k)
            fam_count[fam] = fam_count.get(fam, 0) + 1
            picked_fks.append(r["firstKeys"])
            if len(picked_fks) >= 12:
                break
        track_top_fks[tr["id"]] = picked_fks
        print(f"  Track {tr['id']:17s}: {len(picked_fks)} diverse D=1 onset seeds (top={cand_rows[0]['desc'] if cand_rows else 'none'})", flush=True)

    # Collect diverse strong 10-col partitions from D=0 closed frontier (distinct structures across r=4..5 + split r=6..8)
    seed_parts: list[list[int]] = []
    seen_p: set[tuple[int, ...]] = set()
    for tid in ("rp55_lowM", "rp35_ergo", "rp35_hd_lp", "rp45_strict", "rp55_all_ergo", "rp75_std", "unr_d0"):
        cp = state_to_col_part(d0_fr["tracks"][tid]["winner"]["state"])
        if tuple(cp) not in seen_p:
            seen_p.add(tuple(cp))
            seed_parts.append(cp)

    # Also build 2 high-dispersion r=7/r=8 partitions derived from abc471b2 & b0047dbb
    abc_cp = state_to_col_part(d0_fr["tracks"]["rp55_lowM"]["winner"]["state"])
    # Split [en er n ou] -> move er to QAZ(ao), move ou to WSX(a) -> r=7!
    abc_r7 = list(abc_cp)
    abc_r7[ROOT_IDX["er"]] = 0
    abc_r7[ROOT_IDX["ou"]] = 1
    if tuple(abc_r7) not in seen_p:
        seen_p.add(tuple(abc_r7))
        seed_parts.append(abc_r7)
    # Also split [e ei eng] -> move eng to YHN(u) -> r=8!
    abc_r8 = list(abc_r7)
    abc_r8[ROOT_IDX["eng"]] = 5
    if tuple(abc_r8) not in seen_p:
        seen_p.add(tuple(abc_r8))
        seed_parts.append(abc_r8)

    cache: dict[str, dict] = {}
    pool = WorkerPool(n_workers=n_workers)
    try:
        hd_res = pool.evaluate_state(hd_cfg["state"], req_id="hd_base")
        hd_score = hd_res["score"]
        hd_mem = memory_2330(hd_cfg["state"], allow_2126_only=True)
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

        # Phase B1: Cross-pollinate top D=1 onset seeds x diverse 10-col partitions (~350 unique states)
        init_states: list[dict] = []
        for tr in D1_TRACKS:
            for fk in track_top_fks[tr["id"]][:6]:
                for cp in seed_parts:
                    if sum(cp.count(c) > 1 for c in range(10)) <= tr["max_r"]:
                        init_states.append(make_10col_state(fk, cp))
        eval_states(init_states, "b1_seed")

        def best_for_track(tr: dict) -> dict | None:
            feas = [r for r in cache.values() if d1_feasible(r, tr)]
            if not feas:
                return None
            feas.sort(key=lambda r: (r["score"], r["scenarios"]["5"], r["hash"]))
            return feas[0]

        def top_k_diverse(tr: dict, k: int = 3) -> list[dict]:
            cands = sorted(cache.values(), key=lambda r: (0 if d1_feasible(r, tr) else 1, r["score"] + d1_penalty(r, tr)))
            out = []
            seen_onsets = set()
            for r in cands:
                if len(out) >= k:
                    break
                ok_key = tuple(r["state"]["firstKeys"])
                if len(out) == 0 or ok_key not in seen_onsets:
                    out.append(r)
                    seen_onsets.add(ok_key)
            return out

        print(f"\nAfter Phase B1 seeds (evals={pool.eval_count}, elapsed={time.monotonic()-began:.0f}s):", flush=True)
        for tr in D1_TRACKS:
            b = best_for_track(tr)
            if b:
                e = b["erg"]; m = b["mem"]
                print(
                    f"  {tr['id']:17s} {b['hash'][:8]} M={m['lower']:2d}/{m['guard']:2d} B={m['buckets']} "
                    f"1x={b['score']:.6f} ({b['score']-hd_score:+.4f}) RP4={100*e['rpPeak4']:.2f}% LP4={100*e['lpPeak4']:.2f}% "
                    f"LI4={100*e['liPeak4']:.2f}% RI4={100*e['riPeak4']:.2f}% | {describe_onsets(b['state']['firstKeys'])}",
                    flush=True,
                )

        # Phase B2: Deep Multi-Chain SA / Beam Search (32 rounds x ~120 proposals ≈ 3,800 evals)
        chains: dict[str, list[dict]] = {tr["id"]: top_k_diverse(tr, 3) for tr in D1_TRACKS}
        n_rounds = 32
        for rnd in range(1, n_rounds + 1):
            temp = 0.018 * (0.0005 / 0.018) ** ((rnd - 1) / max(1, n_rounds - 1))
            prop_map: list[tuple[str, int, dict]] = []
            batch_states: list[dict] = []
            for tr in D1_TRACKS:
                # Every 8 rounds, re-inject global best feasible state into chain 0 if it improved via cross-pollination
                if rnd % 8 == 1:
                    gb = best_for_track(tr)
                    if gb and gb["hash"] != chains[tr["id"]][0]["hash"]:
                        chains[tr["id"]][0] = gb
                for ci, cur in enumerate(chains[tr["id"]]):
                    cnt = 6 if ci == 0 else 4
                    cands = propose_d1_neighbors(cur["state"], tr, track_top_fks[tr["id"]], rng, cnt)
                    for st in cands:
                        prop_map.append((tr["id"], ci, st))
                        batch_states.append(st)
            recs = eval_states(batch_states, f"b2_r{rnd}")
            grouped: dict[tuple[str, int], list[dict]] = {}
            for (tid, ci, _), rec in zip(prop_map, recs):
                grouped.setdefault((tid, ci), []).append(rec)
            for tr in D1_TRACKS:
                for ci in range(len(chains[tr["id"]])):
                    cur = chains[tr["id"]][ci]
                    cur_obj = cur["score"] + d1_penalty(cur, tr)
                    cands_r = grouped.get((tr["id"], ci), [])
                    if not cands_r:
                        continue
                    best_c = min(cands_r, key=lambda r: r["score"] + d1_penalty(r, tr))
                    cand_obj = best_c["score"] + d1_penalty(best_c, tr)
                    if cand_obj < cur_obj or rng.random() < math.exp((cur_obj - cand_obj) / temp):
                        chains[tr["id"]][ci] = best_c

            if rnd % 8 == 0 or rnd == n_rounds:
                print(f"\n--- Phase B2 Round {rnd:2d}/{n_rounds} (T={temp:.4f}, evals={pool.eval_count}, elapsed={(time.monotonic()-began)/60:.1f}m) ---", flush=True)
                for tr in D1_TRACKS:
                    b = best_for_track(tr)
                    if b:
                        e = b["erg"]; m = b["mem"]
                        print(
                            f"  {tr['id']:17s} {b['hash'][:8]} M={m['lower']:2d}/{m['guard']:2d} B={m['buckets']} "
                            f"1x={b['score']:.6f} ({b['score']-hd_score:+.4f}) 5x={b['scenarios']['5']:.4f} "
                            f"RP4={100*e['rpPeak4']:.2f}% LP4={100*e['lpPeak4']:.2f}% LI4={100*e['liPeak4']:.2f}% RI4={100*e['riPeak4']:.2f}% | {describe_onsets(b['state']['firstKeys'])}",
                            flush=True,
                        )

        # Save mid-checkpoint before closure
        ckpt_path = CACHE / "batch_b_d1_preclosure.json"
        ckpt_path.write_text(
            json.dumps({tr["id"]: best_for_track(tr) for tr in D1_TRACKS}, ensure_ascii=False, indent=2),
            encoding="utf8",
        )

        # Phase B3: Exact Deterministic 1-Hop Closure [C1] across ALL 9 D=1 tracks!
        def sweep_d1_onsets(cur: dict, tr: dict) -> dict | None:
            fk = list(cur["state"]["firstKeys"])
            cp = state_to_col_part(cur["state"])
            cands: list[dict] = []
            # 1) All single-atom changes to zh, ch, sh, AEO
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
            # 2) All 6 swaps among (zh, ch, sh, AEO)
            vals = [fk[ATOM_IDX["zh"]], fk[ATOM_IDX["ch"]], fk[ATOM_IDX["sh"]], fk[ATOM_IDX["zero-A"]]]
            for i, j in itertools.combinations(range(4), 2):
                nv = list(vals); nv[i], nv[j] = nv[j], nv[i]
                nf = list(fk)
                nf[ATOM_IDX["zh"]], nf[ATOM_IDX["ch"]], nf[ATOM_IDX["sh"]] = nv[0], nv[1], nv[2]
                for v in "AEO":
                    nf[ATOM_IDX["zero-" + v]] = nv[3]
                if len({nf[ATOM_IDX["zh"]], nf[ATOM_IDX["ch"]], nf[ATOM_IDX["sh"]]}) == 3:
                    cands.append(make_10col_state(nf, cp))
            # 3) Retarget the displaced consonant across all 23 initial keys
            disps = [i for i in ORDINARY_INDICES if fk[i] != ATOM_NAMES[i].upper()]
            if len(disps) == 1:
                di = disps[0]
                for k in INITIAL_KEYS_23:
                    if k == fk[di]:
                        continue
                    nf = list(fk); nf[di] = k
                    cands.append(make_10col_state(nf, cp))
            # 4) Also test all top 12 D=1 onset basins from Stage A2 on this exact partition!
            for alt_fk in track_top_fks[tr["id"]]:
                cands.append(make_10col_state(alt_fk, cp))
            recs = eval_states(cands, f"{tr['id']}_on")
            better = [r for r in recs if d1_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
            return min(better, key=lambda r: r["score"]) if better else None

        closed_d1: dict[str, dict] = {}
        print("\n=== Phase B3: Exact 1-Hop Closure [C1] across all 9 D=1 tracks ===", flush=True)
        for tr in D1_TRACKS:
            cur = best_for_track(tr)
            assert cur is not None, f"No feasible state for {tr['id']}"
            steps = 0
            print(f"\n--- Closing {tr['id']} (start {cur['hash'][:8]} 1x={cur['score']:.6f}) ---", flush=True)
            while True:
                gb = best_for_track(tr)
                if gb and gb["score"] < cur["score"] - 1e-9:
                    cur = gb
                fk = cur["state"]["firstKeys"]
                cp = state_to_col_part(cur["state"])
                improved = False

                # 1) Col swaps (45)
                cands = [make_10col_state(fk, [c2 if x == c1 else (c1 if x == c2 else x) for x in cp])
                         for c1, c2 in itertools.combinations(range(10), 2)]
                recs = eval_states(cands, f"{tr['id']}_col")
                better = [r for r in recs if d1_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
                if better:
                    cur = min(better, key=lambda r: r["score"]); steps += 1; improved = True
                    print(f"  [{steps:2d}] col_swap  -> {cur['hash'][:8]} M={cur['mem']['lower']}/{cur['mem']['guard']} B={cur['mem']['buckets']} 1x={cur['score']:.6f} ({cur['score']-hd_score:+.4f})", flush=True)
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
                recs = eval_states(cands, f"{tr['id']}_rm")
                better = [r for r in recs if d1_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
                if better:
                    cur = min(better, key=lambda r: r["score"]); steps += 1; improved = True
                    print(f"  [{steps:2d}] root_move -> {cur['hash'][:8]} M={cur['mem']['lower']}/{cur['mem']['guard']} B={cur['mem']['buckets']} 1x={cur['score']:.6f} ({cur['score']-hd_score:+.4f})", flush=True)
                    continue

                # 3) D=1 onsets
                nxt = sweep_d1_onsets(cur, tr)
                if nxt is not None:
                    cur = nxt; steps += 1; improved = True
                    print(f"  [{steps:2d}] d1_onset  -> {cur['hash'][:8]} M={cur['mem']['lower']}/{cur['mem']['guard']} B={cur['mem']['buckets']} 1x={cur['score']:.6f} ({cur['score']-hd_score:+.4f}) | {describe_onsets(cur['state']['firstKeys'])}", flush=True)
                    continue

                # 4) Root swaps
                cands = []
                for i, j in itertools.combinations(range(18), 2):
                    if cp[i] == cp[j]:
                        continue
                    np_ = list(cp); np_[i], np_[j] = np_[j], np_[i]
                    cands.append(make_10col_state(fk, np_))
                recs = eval_states(cands, f"{tr['id']}_rs")
                better = [r for r in recs if d1_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
                if better:
                    cur = min(better, key=lambda r: r["score"]); steps += 1; improved = True
                    print(f"  [{steps:2d}] root_swap -> {cur['hash'][:8]} M={cur['mem']['lower']}/{cur['mem']['guard']} B={cur['mem']['buckets']} 1x={cur['score']:.6f} ({cur['score']-hd_score:+.4f})", flush=True)
                    continue

                if not improved:
                    e = cur["erg"]; m = cur["mem"]
                    print(
                        f"  >>> {tr['id']} CLOSED [C1] at {cur['hash'][:8]} M={m['lower']}/{m['guard']} B={m['buckets']} "
                        f"1x={cur['score']:.6f} ({cur['score']-hd_score:+.4f}) 5x={cur['scenarios']['5']:.4f} "
                        f"RP4={100*e['rpPeak4']:.2f}% LP4={100*e['lpPeak4']:.2f}% LI4={100*e['liPeak4']:.2f}% RI4={100*e['riPeak4']:.2f}% "
                        f"(steps={steps}, evals={pool.eval_count}, elapsed={(time.monotonic()-began)/60:.1f}m)",
                        flush=True,
                    )
                    closed_d1[tr["id"]] = {
                        "track": tr,
                        "winner": cur,
                        "closureSteps": steps,
                        "closed1Hop": True,
                    }
                    break
    finally:
        pool.close()

    # Phase B4: Latest Upstream v5 (a551021) Cross-Audit
    print("\n=== Phase B4: Latest Upstream v5 (a551021) Cross-Audit ===", flush=True)
    pool_v5 = WorkerPool(n_workers=min(8, n_workers), motor_path=MOTOR_V5, error_path=ERROR_V5)
    try:
        hd_v5 = pool_v5.evaluate_state(hd_cfg["state"], req_id="hd_v5")
        hd_v5_score = hd_v5["score"]
        v5_items = [(tid, data["winner"]["state"]) for tid, data in closed_d1.items()]
        v5_res = pool_v5.evaluate_batch(v5_items)
        for (tid, _), vr in zip(v5_items, v5_res):
            closed_d1[tid]["v5"] = {
                "score": vr["score"],
                "deltaVsHuandao": vr["score"] - hd_v5_score,
                "scenarios": vr["scenarios"],
            }
    finally:
        pool_v5.close()

    # Print final comparison table (Huandao vs D=0 vs D=1!)
    print("\n" + "=" * 130, flush=True)
    print("BATCH B FINAL: 23x30 D=1 10-COLUMN [C1] FRONTIER (vs Production 冰雪鹮道 & D=0)", flush=True)
    print("=" * 130, flush=True)
    for tid, data in closed_d1.items():
        w = data["winner"]; m = w["mem"]; e = w["erg"]; v5 = data["v5"]
        print(
            f"{tid:17s} | {w['hash'][:8]} | D={m['D']} M={m['lower']:2d}/{m['guard']:2d} B={m['buckets']:3d} | "
            f"1x={w['score']:.6f} ({w['score']-hd_score:+8.4f}) | 5x={w['scenarios']['5']:.4f} | "
            f"v5={v5['score']:.4f} ({v5['deltaVsHuandao']:+8.4f}) | LP4={100*e['lpPeak4']:5.2f}% RP4={100*e['rpPeak4']:5.2f}% "
            f"LI4={100*e['liPeak4']:5.2f}% RI4={100*e['riPeak4']:5.2f}% Home={100*e['homeQ5']:5.2f}% SFBc={100*e['sfbChar']:4.2f}% | {describe_onsets(w['state']['firstKeys'])}",
            flush=True,
        )

    out = {
        "schemaVersion": "samecol-2330-d1-ckt61-v7-v1",
        "date": "2026-12-24",
        "contract": d0_fr["contract"],
        "huandaoBaseline": d0_fr["huandaoBaseline"],
        "evalSummary": {
            "batchBEvals": pool.eval_count,
            "uniqueStates": len(cache),
            "batchBSeconds": time.monotonic() - began,
        },
        "tracks": closed_d1,
    }
    out_path = ROOT / "research/config/toned-2330-d1-samecol-ckt61-v7-frontier.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"\nSaved D=1 frontier JSON -> {out_path}", flush=True)

    for tid, data in closed_d1.items():
        w = data["winner"]; m = w["mem"]; e = w["erg"]
        print(f"\n[{tid}] {w['hash'][:8]} [C1] D={m['D']} M={m['lower']}/{m['guard']} (r={m['rules']}) B={m['buckets']} 1x={w['score']:.6f} ({w['score']-hd_score:+.4f}) 5x={w['scenarios']['5']:.4f} v5Δ={data['v5']['deltaVsHuandao']:+.4f}")
        print(f"  {describe_onsets(w['state']['firstKeys'])} | LP4={100*e['lpPeak4']:.2f}% RP4={100*e['rpPeak4']:.2f}% LI4={100*e['liPeak4']:.2f}% RI4={100*e['riPeak4']:.2f}% Home={100*e['homeQ5']:.2f}% SFBc={100*e['sfbChar']:.2f}%")
        print(format_layout_diagram(w["state"]))


if __name__ == "__main__":
    main()
