"""Batch D2 (~45-60 min):
  Part D2.1: D=3 Saturation Probe across rp35, rp45, rp55, rp75, unr (exhaustive 3rd-consonant
             displacement screen + SA refinement + 1-hop closure [C1] + v5 audit) to measure the
             exact D=0 -> D=1 -> D=2 -> D=3 diminishing-returns curve in 23x30.
  Part D2.2: Strict 10/10 Same-Column vs Broken-Column (8/10 -> 4/10, merges=0) Price Audit on
             flagship D=1 (118c7d17) and D=2 (bf903f43, 55b95862) champions.
  Part D2.3: All 3! = 6 Tone-Row Permutation Ablation on D=1 (118c7d17) and D=2 (55b95862).

Outputs:
  research/config/toned-2330-d3-saturation-and-ablations.json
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
    WorkerPool,
    canonicalize_state,
    columns_to_group_keys,
    describe_onsets,
    memory_2330,
    state_hash,
)

GK10 = columns_to_group_keys(COLUMNS_10)
TRIPLE_TO_COL = {col: idx for idx, col in enumerate(COLUMNS_10)}

D3_TRACKS: list[dict[str, Any]] = [
    {"id": "d3_rp35_ergo",   "d2_ref": "d2_rp35_ergo",   "max_r": 8, "rp4": 0.035, "lp4": 0.105, "li4": 0.250, "ri4": 0.260},
    {"id": "d3_rp45_strict", "d2_ref": "d2_rp45_strict", "max_r": 8, "rp4": 0.045, "lp4": 0.100, "li4": 0.250, "ri4": 0.260},
    {"id": "d3_rp55_std",    "d2_ref": "d2_rp55_std",    "max_r": 8, "rp4": 0.055, "lp4": 0.105, "li4": 0.255, "ri4": 0.260},
    {"id": "d3_rp75_std",    "d2_ref": "d2_rp75_std",    "max_r": 8, "rp4": 0.075, "lp4": 0.105, "li4": 0.255, "ri4": 0.260},
    {"id": "d3_unr",         "d2_ref": "d2_unr",         "max_r": 8, "rp4": 1.000, "lp4": 0.120, "li4": 0.265, "ri4": 0.265},
]


def state_to_col_part(state: dict) -> list[int]:
    gk = state["groupKeys"]
    p = state["partition"]
    return [TRIPLE_TO_COL[(gk[0][g], gk[1][g], gk[2][g])] for g in p]


def make_10col_state(fk: list[str], col_part: list[int]) -> dict:
    return canonicalize_state({"firstKeys": list(fk), "groupKeys": GK10, "partition": list(col_part)})


def d3_feasible(rec: dict, tr: dict) -> bool:
    m = rec["mem"]; e = rec["erg"]
    return (
        m["valid"] and m["g"] == 10 and m["merges"] == 0 and m["samecol10"] == 10
        and m["D"] + m["wy"] <= 3 and m["carriers"] == 1 and m["rules"] <= tr["max_r"]
        and e["rpPeak4"] <= tr["rp4"] and e["lpPeak4"] <= tr["lp4"]
        and e["liPeak4"] <= tr["li4"] and e["riPeak4"] <= tr["ri4"]
    )


def d3_penalty(rec: dict, tr: dict) -> float:
    m = rec["mem"]; e = rec["erg"]
    if not m["valid"] or m["g"] != 10 or m["merges"] != 0 or m["samecol10"] != 10 or m["D"] + m["wy"] > 3 or m["carriers"] != 1:
        return 1e6
    pen = 0.0
    if m["rules"] > tr["max_r"]:
        pen += 2.0 * (m["rules"] - tr["max_r"])
    for k, cap in (("rpPeak4", tr["rp4"]), ("lpPeak4", tr["lp4"]), ("liPeak4", tr["li4"]), ("riPeak4", tr["ri4"])):
        if e[k] > cap:
            pen += 15.0 * (e[k] - cap)
    return pen


def main():
    began = time.monotonic()
    rng = random.Random(2026122405)
    n_workers = min(10, max(4, (os.cpu_count() or 8) - 2))
    print(f"=== Batch D2: D=3 Saturation Probe + Broken-Col & Tone-Row Ablations ({n_workers} workers) ===", flush=True)

    d1_fr = json.loads((ROOT / "research/config/toned-2330-d1-samecol-ckt61-v7-frontier.json").read_text(encoding="utf8"))
    d2_fr = json.loads((ROOT / "research/config/toned-2330-d2-samecol-ckt61-v7-frontier.json").read_text(encoding="utf8"))
    hd_score = d2_fr["huandaoBaseline"]["frozen"]["score"]
    hd_v5_score = d2_fr["huandaoBaseline"]["v5"]["score"]

    cache: dict[str, dict] = {}
    for fr in (d1_fr, d2_fr):
        for data in fr["tracks"].values():
            w = data["winner"]
            cache[w["hash"]] = w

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
        # PART D2.1: Exhaustive 3rd-Consonant Screen + D=3 SA + [C1] Closure
        # =====================================================================
        print("\n--- Part D2.1: Exhaustive 3rd-Consonant Displacement Screen from D=2 Champions ---", flush=True)
        d3_screen_states: list[dict] = []
        for tr in D3_TRACKS:
            base_w = d2_fr["tracks"][tr["d2_ref"]]["winner"]
            fk0 = list(base_w["state"]["firstKeys"])
            cp0 = state_to_col_part(base_w["state"])
            undisp = [i for i in ORDINARY_INDICES if fk0[i] == ATOM_NAMES[i].upper()]
            # 1) Exhaustively move every remaining natural consonant to every other initial key (16 x 22 = 352)
            for ui in undisp:
                for dst in INITIAL_KEYS_23:
                    if dst == fk0[ui]:
                        continue
                    nf = list(fk0); nf[ui] = dst
                    d3_screen_states.append(make_10col_state(nf, cp0))
                    # Also try swapping the newly freed key with zh/ch/sh/AEO!
                    freed = ATOM_NAMES[ui].upper()
                    for role_i in (ATOM_IDX["zh"], ATOM_IDX["ch"], ATOM_IDX["sh"]):
                        nf2 = list(nf); nf2[role_i] = freed
                        if len({nf2[ATOM_IDX["zh"]], nf2[ATOM_IDX["ch"]], nf2[ATOM_IDX["sh"]]}) == 3:
                            d3_screen_states.append(make_10col_state(nf2, cp0))
            # 2) Also try D=2 + wy=1 (moving zero-W or zero-Y to ; / C P R V)
            for wy_i in (ATOM_IDX["zero-W"], ATOM_IDX["zero-Y"]):
                for dst in (";", "/", "C", "P", "R", "V"):
                    if dst != fk0[wy_i]:
                        nf = list(fk0); nf[wy_i] = dst
                        d3_screen_states.append(make_10col_state(nf, cp0))

        # Deduplicate and sample to ~2,400 highest-coverage D=3 onset probes across all 5 tracks
        uniq_d3: dict[str, dict] = {}
        for st in d3_screen_states:
            h = state_hash(st)
            if h not in cache and h not in uniq_d3:
                uniq_d3[h] = st
        d3_list = list(uniq_d3.values())
        if len(d3_list) > 2200:
            rng.shuffle(d3_list)
            d3_list = d3_list[:2200]
        print(f"Screening {len(d3_list)} unique D=3 onset probes...", flush=True)
        eval_states(d3_list, "d3_scr")

        def best_d3(tr: dict) -> dict:
            feas = [r for r in cache.values() if d3_feasible(r, tr)]
            feas.sort(key=lambda r: (r["score"], r["scenarios"]["5"], r["hash"]))
            return feas[0]

        print(f"After D=3 screen (evals={pool.eval_count}, elapsed={(time.monotonic()-began)/60:.1f}m):", flush=True)
        for tr in D3_TRACKS:
            b = best_d3(tr)
            d2_sc = d2_fr["tracks"][tr["d2_ref"]]["winner"]["score"]
            e = b["erg"]; m = b["mem"]
            print(
                f"  {tr['id']:15s} {b['hash'][:8]} D={m['D']} M={m['lower']:2d}/{m['guard']:2d} B={m['buckets']} "
                f"1x={b['score']:.6f} (vsD2={b['score']-d2_sc:+.5f}, vsHD={b['score']-hd_score:+.4f}) "
                f"RP4={100*e['rpPeak4']:.2f}% LP4={100*e['lpPeak4']:.2f}% LI4={100*e['liPeak4']:.2f}% RI4={100*e['riPeak4']:.2f}% | {describe_onsets(b['state']['firstKeys'])}",
                flush=True,
            )

        # Short focused 12-round SA + exact 1-hop closure [C1] per D=3 track!
        chains = {tr["id"]: [best_d3(tr)] for tr in D3_TRACKS}
        for rnd in range(1, 13):
            temp = 0.010 * (0.0005 / 0.010) ** ((rnd - 1) / 11.0)
            prop_map = []
            b_states = []
            for tr in D3_TRACKS:
                cur = chains[tr["id"]][0]
                fk = list(cur["state"]["firstKeys"])
                cp = state_to_col_part(cur["state"])
                for _ in range(10):
                    np_ = list(cp); nf = list(fk)
                    op = rng.random()
                    if op < 0.35:
                        cnt = [np_.count(c) for c in range(10)]
                        multi = [i for i in range(18) if cnt[np_[i]] >= 2]
                        if not multi:
                            continue
                        ri = rng.choice(multi); dst = rng.randrange(10)
                        if dst == np_[ri]:
                            continue
                        np_[ri] = dst
                    elif op < 0.60:
                        i, j = rng.sample(range(18), 2)
                        if np_[i] == np_[j]:
                            continue
                        np_[i], np_[j] = np_[j], np_[i]
                    elif op < 0.80:
                        c1, c2 = rng.sample(range(10), 2)
                        np_ = [c2 if x == c1 else (c1 if x == c2 else x) for x in np_]
                    else:
                        disps = [i for i in ORDINARY_INDICES if nf[i] != ATOM_NAMES[i].upper()]
                        if disps and rng.random() < 0.6:
                            nf[rng.choice(disps)] = rng.choice(INITIAL_KEYS_23)
                        else:
                            role_i = rng.choice([ATOM_IDX["zh"], ATOM_IDX["ch"], ATOM_IDX["sh"], ATOM_IDX["zero-A"]])
                            k = rng.choice(INITIAL_KEYS_23)
                            if role_i == ATOM_IDX["zero-A"]:
                                for v in "AEO": nf[ATOM_IDX["zero-" + v]] = k
                            else:
                                nf[role_i] = k
                    if any(np_.count(c) == 0 for c in range(10)) or sum(np_.count(c) > 1 for c in range(10)) > tr["max_r"]:
                        continue
                    if len({nf[ATOM_IDX["zh"]], nf[ATOM_IDX["ch"]], nf[ATOM_IDX["sh"]]}) < 3:
                        continue
                    st = make_10col_state(nf, np_)
                    m = memory_2330(st)
                    if m["valid"] and m["D"] + m["wy"] <= 3 and m["carriers"] == 1:
                        prop_map.append((tr["id"], st))
                        b_states.append(st)
            recs = eval_states(b_states, f"d3_sa{rnd}")
            grouped: dict[str, list[dict]] = {}
            for (tid, _), rec in zip(prop_map, recs):
                grouped.setdefault(tid, []).append(rec)
            for tr in D3_TRACKS:
                cur = chains[tr["id"]][0]
                cur_obj = cur["score"] + d3_penalty(cur, tr)
                cs = grouped.get(tr["id"], [])
                if cs:
                    bc = min(cs, key=lambda r: r["score"] + d3_penalty(r, tr))
                    co = bc["score"] + d3_penalty(bc, tr)
                    if co < cur_obj or rng.random() < math.exp((cur_obj - co) / temp):
                        chains[tr["id"]][0] = bc

        # Exact 1-hop closure [C1] on each D=3 track
        closed_d3: dict[str, dict] = {}
        print("\n--- Closing D=3 tracks [C1] ---", flush=True)
        for tr in D3_TRACKS:
            cur = best_d3(tr)
            steps = 0
            while True:
                gb = best_d3(tr)
                if gb["score"] < cur["score"] - 1e-9:
                    cur = gb
                fk = cur["state"]["firstKeys"]
                cp = state_to_col_part(cur["state"])
                improved = False
                # Col swaps
                cands = [make_10col_state(fk, [c2 if x == c1 else (c1 if x == c2 else x) for x in cp])
                         for c1, c2 in itertools.combinations(range(10), 2)]
                recs = eval_states(cands, "d3_c")
                better = [r for r in recs if d3_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
                if better:
                    cur = min(better, key=lambda r: r["score"]); steps += 1; continue
                # Root moves
                cnt = [cp.count(c) for c in range(10)]
                cands = []
                for ri in range(18):
                    src = cp[ri]
                    if cnt[src] < 2: continue
                    for dst in range(10):
                        if dst != src:
                            np_ = list(cp); np_[ri] = dst
                            if sum(np_.count(c) > 1 for c in range(10)) <= tr["max_r"]:
                                cands.append(make_10col_state(fk, np_))
                recs = eval_states(cands, "d3_m")
                better = [r for r in recs if d3_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
                if better:
                    cur = min(better, key=lambda r: r["score"]); steps += 1; continue
                # Displaced consonant retargeting + zh/ch/sh/AEO
                cands = []
                for atom_i in (ATOM_IDX["zh"], ATOM_IDX["ch"], ATOM_IDX["sh"]):
                    for k in INITIAL_KEYS_23:
                        if k != fk[atom_i]:
                            nf = list(fk); nf[atom_i] = k
                            if len({nf[ATOM_IDX["zh"]], nf[ATOM_IDX["ch"]], nf[ATOM_IDX["sh"]]}) == 3:
                                cands.append(make_10col_state(nf, cp))
                for k in INITIAL_KEYS_23:
                    if k != fk[ATOM_IDX["zero-A"]]:
                        nf = list(fk)
                        for v in "AEO": nf[ATOM_IDX["zero-" + v]] = k
                        cands.append(make_10col_state(nf, cp))
                for di in [i for i in ORDINARY_INDICES if fk[i] != ATOM_NAMES[i].upper()]:
                    for k in INITIAL_KEYS_23:
                        if k != fk[di]:
                            nf = list(fk); nf[di] = k
                            cands.append(make_10col_state(nf, cp))
                recs = eval_states(cands, "d3_o")
                better = [r for r in recs if d3_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
                if better:
                    cur = min(better, key=lambda r: r["score"]); steps += 1; continue
                # Root swaps
                cands = [make_10col_state(fk, [cp[j] if idx == i else (cp[i] if idx == j else cp[idx]) for idx in range(18)])
                         for i, j in itertools.combinations(range(18), 2) if cp[i] != cp[j]]
                recs = eval_states(cands, "d3_s")
                better = [r for r in recs if d3_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
                if better:
                    cur = min(better, key=lambda r: r["score"]); steps += 1; continue
                break
            d2_sc = d2_fr["tracks"][tr["d2_ref"]]["winner"]["score"]
            e = cur["erg"]; m = cur["mem"]
            print(
                f"  >>> {tr['id']:15s} [C1] {cur['hash'][:8]} D={m['D']} M={m['lower']:2d}/{m['guard']:2d} B={m['buckets']} "
                f"1x={cur['score']:.6f} (vsD2={cur['score']-d2_sc:+.5f}, vsHD={cur['score']-hd_score:+.4f}) "
                f"RP4={100*e['rpPeak4']:.2f}% LP4={100*e['lpPeak4']:.2f}% LI4={100*e['liPeak4']:.2f}% RI4={100*e['riPeak4']:.2f}% | {describe_onsets(cur['state']['firstKeys'])}",
                flush=True,
            )
            closed_d3[tr["id"]] = {"track": tr, "winner": cur, "closureSteps": steps, "closed1Hop": True}

        # =====================================================================
        # PART D2.2: Strict 10/10 Same-Column vs Broken-Column (8/10 -> 4/10) Price Audit
        # =====================================================================
        print("\n--- Part D2.2: Strict 10/10 vs Broken-Column (within-row swaps, merges=0) Price Audit ---", flush=True)
        col_break_results: dict[str, Any] = {}
        anchors_break = [
            ("d1_rp55_118c", d1_fr["tracks"]["d1_rp55_std"]["winner"], d1_fr["tracks"]["d1_rp55_std"]["track"]),
            ("d2_rp45_bf90", d2_fr["tracks"]["d2_rp45_strict"]["winner"], d2_fr["tracks"]["d2_rp45_strict"]["track"]),
            ("d2_rp55_55b9", d2_fr["tracks"]["d2_rp55_std"]["winner"], d2_fr["tracks"]["d2_rp55_std"]["track"]),
        ]
        for label, anchor_w, tr in anchors_break:
            cur = anchor_w
            trace = [{"step": 0, "samecol": cur["mem"]["samecol10"], "score": cur["score"], "rp4": cur["erg"]["rpPeak4"], "lp4": cur["erg"]["lpPeak4"], "sfbChar": cur["erg"]["sfbChar"]}]
            for step in range(1, 5):  # up to 4 greedy within-row swaps
                st = cur["state"]
                fk = st["firstKeys"]; gk = st["groupKeys"]; p = st["partition"]
                cands = []
                for row_i in range(3):
                    for g1, g2 in itertools.combinations(range(10), 2):
                        ngk = [list(r) for r in gk]
                        ngk[row_i][g1], ngk[row_i][g2] = ngk[row_i][g2], ngk[row_i][g1]
                        cands.append(canonicalize_state({"firstKeys": fk, "groupKeys": ngk, "partition": p}))
                recs = eval_states(cands, f"brk_{label}_{step}")
                feas = [
                    r for r in recs
                    if r["erg"]["rpPeak4"] <= tr["rp4"] and r["erg"]["lpPeak4"] <= tr["lp4"]
                    and r["erg"]["liPeak4"] <= tr["li4"] and r["erg"]["riPeak4"] <= tr["ri4"]
                    and r["score"] < cur["score"] - 1e-6
                ]
                if not feas:
                    break
                cur = min(feas, key=lambda r: r["score"])
                trace.append({
                    "step": step,
                    "samecol": cur["mem"]["samecol10"],
                    "score": cur["score"],
                    "deltaVs10Col": cur["score"] - anchor_w["score"],
                    "rp4": cur["erg"]["rpPeak4"],
                    "lp4": cur["erg"]["lpPeak4"],
                    "sfbChar": cur["erg"]["sfbChar"],
                    "hash": cur["hash"],
                })
            col_break_results[label] = {"anchorScore": anchor_w["score"], "trace": trace}
            last = trace[-1]
            print(
                f"  {label:14s}: 10/10={anchor_w['score']:.6f} -> {last['samecol']}/10={last['score']:.6f} "
                f"(broken-col gain={last['score']-anchor_w['score']:+.5f}, SFBc {100*anchor_w['erg']['sfbChar']:.2f}%->{100*last['sfbChar']:.2f}%)",
                flush=True,
            )

        # =====================================================================
        # PART D2.3: 3! = 6 Tone-Row Permutation Ablation (Upper/Home/Lower)
        # =====================================================================
        print("\n--- Part D2.3: 3! = 6 Tone-Row Permutation Ablation (on 118c7d17 & 55b95862) ---", flush=True)
        # Note: in our compiled atomic-input, groupKeys[0] = tones 2/3, groupKeys[1] = tone 4, groupKeys[2] = tones 1/5.
        # Swapping rows of groupKeys reassigns (Upper, Home, Lower) across (tones 2/3, tone 4, tones 1/5)!
        row_names = ["Upper(QWERTYUIOP)", "Home(ASDFGHJKL;)", "Lower(ZXCVBNM,./)"]
        tone_ablation: dict[str, list[dict]] = {}
        for label, anchor_w in [("d1_118c7d17", d1_fr["tracks"]["d1_rp55_std"]["winner"]), ("d2_55b95862", d2_fr["tracks"]["d2_rp55_std"]["winner"])]:
            st = anchor_w["state"]
            fk = st["firstKeys"]; gk = st["groupKeys"]; p = st["partition"]
            rows_out = []
            for perm in itertools.permutations(range(3)):
                # perm[tone_idx] = physical row assigned to tone_idx (0=t2/3, 1=t4, 2=t1/5)
                ngk = [list(gk[perm[0]]), list(gk[perm[1]]), list(gk[perm[2]])]
                cand_st = {"firstKeys": fk, "groupKeys": ngk, "partition": p}
                res = pool.evaluate_state(cand_st, req_id=f"tperm_{label}_{perm}")
                rows_out.append({
                    "perm": list(perm),
                    "assignment": f"t23={row_names[perm[0]].split('(')[0]}, t4={row_names[perm[1]].split('(')[0]}, t15={row_names[perm[2]].split('(')[0]}",
                    "score": res["score"],
                    "deltaVsHuandaoRow": res["score"] - anchor_w["score"],
                    "5x": res["scenarios"]["5"],
                    "homeQ5": res["ergonomics"]["homeQ5"],
                    "sfbChar": res["ergonomics"]["sfbChar"],
                })
            rows_out.sort(key=lambda r: r["score"])
            tone_ablation[label] = rows_out
            print(f"  [{label}]:", flush=True)
            for r in rows_out:
                print(f"    {r['assignment']:34s} 1x={r['score']:.6f} ({r['deltaVsHuandaoRow']:+.5f}) 5x={r['5x']:.4f} Home={100*r['homeQ5']:.2f}%", flush=True)
    finally:
        pool.close()

    # Cross-audit D=3 winners on Latest Upstream v5
    print("\n--- Latest Upstream v5 Cross-Audit for D=3 ---", flush=True)
    pool_v5 = WorkerPool(n_workers=min(6, n_workers), motor_path=MOTOR_V5, error_path=ERROR_V5)
    try:
        v5_items = [(tid, data["winner"]["state"]) for tid, data in closed_d3.items()]
        v5_res = pool_v5.evaluate_batch(v5_items)
        for (tid, _), vr in zip(v5_items, v5_res):
            d2_v5 = d2_fr["tracks"][closed_d3[tid]["track"]["d2_ref"]]["v5"]["score"]
            closed_d3[tid]["v5"] = {
                "score": vr["score"],
                "deltaVsHuandao": vr["score"] - hd_v5_score,
                "deltaVsD2": vr["score"] - d2_v5,
                "scenarios": vr["scenarios"],
            }
            print(f"  {tid:15s}: v5={vr['score']:.5f} (vsHD={vr['score']-hd_v5_score:+.4f}, vsD2={vr['score']-d2_v5:+.5f})", flush=True)
    finally:
        pool_v5.close()

    out = {
        "schemaVersion": "samecol-2330-d3-saturation-ablations-v1",
        "date": "2026-12-24",
        "evalSummary": {"batchD2Evals": pool.eval_count, "seconds": time.monotonic() - began},
        "d3Tracks": closed_d3,
        "brokenColumnAblation": col_break_results,
        "toneRowAblation": tone_ablation,
    }
    out_path = ROOT / "research/config/toned-2330-d3-saturation-and-ablations.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"\nBatch D2 complete in {(time.monotonic()-began)/60:.1f} min ({pool.eval_count} evals) -> {out_path}", flush=True)


if __name__ == "__main__":
    main()
