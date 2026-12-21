"""Line B (Parallel Head-to-Head Experiment):
Reversed Upper/Lower Tone Assignment in 23x23 (7:9:7):
  - Tone 4   (row 0): LOWER row 'ZXCBNM/'   (7 keys)
  - Tone 2/3 (row 1): HOME  row 'SDFGHJKL;' (9 keys)
  - Tone 1/5 (row 2): UPPER row 'QWERTYP'   (7 keys)

Optimizes INDEPENDENTLY from scratch + full joint 1-hop & 2-hop closure across BOTH:
  - Ultra-low-M tracks (G=7 zero-merge M=10..12/16..18 & G=8 M=12..13/17..18)
  - Core G=9 tracks (D=0/1/2 rp45, rp55, rp75, ergo_all4_rp45, unr)
for a 100% fair, re-optimized head-to-head comparison against Line A (Standard T4=Upper, T15=Lower).

Outputs:
  research/config/toned-2323-reversed-tones-ckt61-v7-frontier.json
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
    ATOM_NAMES,
    CACHE,
    ORDINARY_INDICES,
    SOUND_KEYS_23,
    WorkerPool,
    build_d0_first_keys,
    canonicalize_state,
    format_layout_diagram,
    state_hash,
)
from samecol_2323_d12_lib import (
    EvalLedger,
    audit_finalists_frozen_and_v5,
    build_first_keys,
    generate_onset_neighbors,
    load_syllable_stats,
    onset_summary,
)

OUT_JSON = ROOT / "research/config/toned-2323-reversed-tones-ckt61-v7-frontier.json"

# Reversed tone regions: row 0 = Tone 4 (Lower), row 1 = Tone 2/3 (Home), row 2 = Tone 1/5 (Upper)
TONE_REGIONS_REV = ("ZXCBNM/", "SDFGHJKL;", "QWERTYP")
COLS_REV = {
    "wsx4": (("X", "S", "W"), ("C", "D", "E"), ("B", "G", "T"), ("N", "H", "Y")),
    "wsx4_pcol": (("X", "S", "W"), ("C", "D", "E"), ("B", "G", "T"), ("N", "H", "Y"), ("/", ";", "P")),
}

REV_SPECS: list[dict[str, Any]] = [
    # Ultra-low-M G=7 & G=8 head-to-head
    {"name": "d0_g7_m10_unr",  "d": 0, "family": "wsx4", "g": 7, "max_merges": 0, "rp_cap": 1.0,   "max_lower": 10},
    {"name": "d0_g8_m12_unr",  "d": 0, "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 1.0,   "max_lower": 12},
    {"name": "d1_g8_m13_rp75", "d": 1, "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 0.075, "max_lower": 13},
    # Core G=9 head-to-head across D=0, D=1, D=2
    {"name": "d0_g9_rp45",     "d": 0, "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.045},
    {"name": "d0_g9_rp55",     "d": 0, "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.055},
    {"name": "d0_g9_rp75",     "d": 0, "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.075},
    {"name": "d1_g9_rp45",     "d": 1, "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.045},
    {"name": "d1_g9_rp55",     "d": 1, "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.055},
    {"name": "d2_g9_all4_rp45","d": 2, "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.045, "lp_cap": 0.0905, "li_cap": 0.228, "ri_cap": 0.258},
    {"name": "d2_g9_unr",      "d": 2, "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 1.0},
]
REV_MAP = {s["name"]: s for s in REV_SPECS}


def memory_rev(state: dict) -> dict:
    fk, gk, p = state["firstKeys"], state["groupKeys"], state["partition"]
    if len(fk) != 26 or len(p) != 18 or len(gk) != 3:
        return {"valid": False}
    g = len(gk[0])
    if g < 1 or any(len(r) != g for r in gk) or set(p) != set(range(g)):
        return {"valid": False}
    triples = [(gk[0][i], gk[1][i], gk[2][i]) for i in range(g)]
    if len(set(triples)) != g or not (set(fk) <= set(SOUND_KEYS_23)):
        return {"valid": False}
    for r in range(3):
        if not (set(gk[r]) <= set(TONE_REGIONS_REV[r])):
            return {"valid": False}
    ordinary = sum(fk[i] != ATOM_NAMES[i].upper() for i in ORDINARY_INDICES)
    wy = int(fk[23] != "W") + int(fk[24] != "Y")
    carriers = len({fk[20], fk[21], fk[22]})
    merges = sum(g - len(set(row)) for row in gk)
    rules = sum(p.count(i) > 1 for i in range(g))
    links = 18 - g
    common = 3 + carriers + ordinary + wy + 1 + merges
    tset = set(triples)
    fam = {nm: sum(col in tset for col in cols) for nm, cols in COLS_REV.items()}
    return {
        "valid": True,
        "g": g, "D": ordinary, "wy": wy, "carriers": carriers,
        "merges": merges, "rules": rules, "links": links,
        "lower": common + rules, "guard": common + links,
        "usedRows": [len(set(r)) for r in gk],
        "familyMatches": fam,
        "usesPcol": ("/", ";", "P") in tset,
    }


def sat_fam_rev(state: dict, family: str) -> bool:
    gk = state["groupKeys"]
    tset = {(gk[0][i], gk[1][i], gk[2][i]) for i in range(len(gk[0]))}
    return all(col in tset for col in COLS_REV[family])


def sat_rev(rec: dict, spec: dict) -> bool:
    m, e = rec["memory"], rec["ergonomics"]
    if not m["valid"] or m["D"] != spec["d"] or m["wy"] != 0 or m["carriers"] != 1:
        return False
    if m["g"] != spec["g"] or m["merges"] > spec["max_merges"]:
        return False
    if "max_lower" in spec and m["lower"] > spec["max_lower"]:
        return False
    if not sat_fam_rev(rec["state"], spec["family"]):
        return False
    if e["rpPeak4"] > spec["rp_cap"]:
        return False
    if "lp_cap" in spec and e["lpPeak4"] > spec["lp_cap"]:
        return False
    if "li_cap" in spec and e["liPeak4"] > spec["li_cap"]:
        return False
    if "ri_cap" in spec and e["riPeak4"] > spec["ri_cap"]:
        return False
    return True


def pen_rev(rec: dict, spec: dict) -> float:
    e, m = rec["ergonomics"], rec["memory"]
    pen = 0.0
    if "max_lower" in spec and m["lower"] > spec["max_lower"]:
        pen += 0.04 * (m["lower"] - spec["max_lower"]) + 0.02
    if e["rpPeak4"] > spec["rp_cap"]:
        pen += 35.0 * (e["rpPeak4"] - spec["rp_cap"]) + 0.02
    if "lp_cap" in spec and e["lpPeak4"] > spec["lp_cap"]:
        pen += 35.0 * (e["lpPeak4"] - spec["lp_cap"]) + 0.02
    if "li_cap" in spec and e["liPeak4"] > spec["li_cap"]:
        pen += 20.0 * (e["liPeak4"] - spec["li_cap"]) + 0.01
    if "ri_cap" in spec and e["riPeak4"] > spec["ri_cap"]:
        pen += 20.0 * (e["riPeak4"] - spec["ri_cap"]) + 0.01
    return rec["score1x"] + pen


def gen_rhyme_neighbors_rev(state: dict, family: str, max_merges: int) -> list[dict]:
    gk, p, fk = state["groupKeys"], state["partition"], state["firstKeys"]
    g = len(gk[0])
    cols = set(COLS_REV[family])
    locked = {i for i in range(g) if (gk[0][i], gk[1][i], gk[2][i]) in cols}
    unlocked = [i for i in range(g) if i not in locked]
    out: list[dict] = []

    def try_add(st: dict):
        st = canonicalize_state(st)
        m = memory_rev(st)
        if m["valid"] and m["g"] == g and m["merges"] <= max_merges and sat_fam_rev(st, family):
            out.append(st)

    counts = [p.count(i) for i in range(g)]
    for r in range(18):
        if counts[p[r]] < 2:
            continue
        for dst in range(g):
            if dst != p[r]:
                p2 = list(p); p2[r] = dst
                try_add({"firstKeys": list(fk), "groupKeys": [list(rr) for rr in gk], "partition": p2})
    for gi in unlocked:
        for row in range(3):
            for nk in TONE_REGIONS_REV[row]:
                if nk != gk[row][gi]:
                    gk2 = [list(rr) for rr in gk]; gk2[row][gi] = nk
                    try_add({"firstKeys": list(fk), "groupKeys": gk2, "partition": list(p)})
    for row in range(3):
        for i_idx in range(len(unlocked)):
            for j_idx in range(i_idx + 1, len(unlocked)):
                g1, g2 = unlocked[i_idx], unlocked[j_idx]
                if gk[row][g1] != gk[row][g2]:
                    gk2 = [list(rr) for rr in gk]
                    gk2[row][g1], gk2[row][g2] = gk2[row][g2], gk2[row][g1]
                    try_add({"firstKeys": list(fk), "groupKeys": gk2, "partition": list(p)})
    for g1 in range(g):
        for g2 in range(g1 + 1, g):
            p2 = [g2 if x == g1 else (g1 if x == g2 else x) for x in p]
            if p2 != p:
                try_add({"firstKeys": list(fk), "groupKeys": [list(rr) for rr in gk], "partition": p2})
    for r1 in range(18):
        for r2 in range(r1 + 1, 18):
            if p[r1] != p[r2]:
                p2 = list(p); p2[r1], p2[r2] = p2[r2], p2[r1]
                try_add({"firstKeys": list(fk), "groupKeys": [list(rr) for rr in gk], "partition": p2})
    return out


class RevLedger:
    def __init__(self, pool: WorkerPool):
        self.pool = pool
        self.records: dict[str, dict] = {}
        self.new_evals = 0

    def eval_batch(self, items: list[tuple[dict, str]]) -> list[dict]:
        to_run = []
        seen = set()
        out = []
        for st, tag in items:
            st = canonicalize_state(st)
            h = state_hash(st)
            if h in self.records:
                out.append(self.records[h]); continue
            if h in seen:
                continue
            m = memory_rev(st)
            if not m["valid"]:
                continue
            seen.add(h)
            to_run.append((h, st, m, tag))
        if not to_run:
            return out
        res_list = self.pool.evaluate_batch([(h, st) for h, st, _, _ in to_run])
        for (h, st, m, tag), res in zip(to_run, res_list):
            rec = {
                "hash": h, "tag": tag, "state": st, "memory": m,
                "score1x": res["score"], "scenarios": res["scenarios"], "ergonomics": res["ergonomics"],
            }
            self.records[h] = rec
            self.new_evals += 1
            out.append(rec)
        return out


def sd_rev(ledger: RevLedger, start_rec: dict, spec: dict, stats: dict, deadline: float, max_rounds: int = 18) -> tuple[dict, bool]:
    cur = start_rec
    cur_feas = sat_rev(cur, spec)
    cur_obj = cur["score1x"] if cur_feas else pen_rev(cur, spec)
    d_val = spec["d"]
    for _ in range(max_rounds):
        if time.monotonic() >= deadline:
            return cur, False
        nbs = gen_rhyme_neighbors_rev(cur["state"], spec["family"], spec["max_merges"])
        nbs.extend(generate_onset_neighbors(cur["state"], d_val, stats, max_alt_moves=45 if d_val >= 1 else 0))
        recs = ledger.eval_batch([(st, f"rev_sd:{spec['name']}") for st in nbs])
        best, best_feas, best_obj = cur, cur_feas, cur_obj
        for r in recs:
            if r["memory"]["D"] != d_val:
                continue
            rf = sat_rev(r, spec)
            if rf and not best_feas:
                best, best_feas, best_obj = r, True, r["score1x"]
            elif rf and best_feas and r["score1x"] < best_obj - 1e-7:
                best, best_feas, best_obj = r, True, r["score1x"]
            elif (not rf) and (not best_feas):
                ob = pen_rev(r, spec)
                if ob < best_obj - 1e-7:
                    best, best_feas, best_obj = r, False, ob
        if best["hash"] == cur["hash"]:
            return cur, True
        cur, cur_feas, cur_obj = best, best_feas, best_obj
    return cur, False


def flip_state_to_rev(st: dict) -> dict:
    """Flip an existing Line A state's Upper <-> Lower rows so Tone4=Lower, Tone15=Upper."""
    gk = st["groupKeys"]
    return {
        "firstKeys": list(st["firstKeys"]),
        "groupKeys": [list(gk[2]), list(gk[1]), list(gk[0])],
        "partition": list(st["partition"]),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=18.0)
    parser.add_argument("--workers", type=int, default=7)
    args = parser.parse_args()

    t0 = time.monotonic()
    total_s = args.budget_minutes * 60.0
    dl_opt = t0 + total_s * 0.90
    stats = load_syllable_stats()

    # Build rich seeds for Line B: flipped D=0/1/2 champions + fresh G=7/8/9 reversed templates!
    seeds: list[tuple[dict, str]] = []
    for fn in (
        "research/config/toned-2323-d0-samecol-ckt61-v7-frontier.json",
        "research/config/toned-2323-d1-samecol-ckt61-v7-frontier.json",
        "research/config/toned-2323-d2-samecol-ckt61-v7-frontier.json",
    ):
        for fin in json.loads((ROOT / fn).read_text(encoding="utf8"))["finalists"]:
            if fin["memory"]["familyMatches"]["wsx4"] == 4:
                seeds.append((flip_state_to_rev(fin["state"]), "flipped_existing"))

    # Add explicit G=7 reversed seeds (Tone4=Lower ZXCBNM/, Tone23=Home SDFGHJKL;, Tone15=Upper QWERTYP)
    gk_g7_rev = [
        ["X", "C", "B", "N", "Z", "M", "/"],
        ["S", "D", "G", "H", "L", "K", "F"],
        ["W", "E", "T", "Y", "Q", "P", "R"],
    ]
    pt_g7_m10 = [0, 3, 6, 3, 1, 4, 4, 5, 1, 1, 2, 5, 5, 5, 5, 0, 0, 1]
    pt_g7_m11 = [0, 3, 6, 3, 1, 4, 4, 5, 1, 1, 2, 5, 5, 5, 5, 0, 6, 1]
    for fk in [
        build_d0_first_keys(";", "/", "E", "R"),
        build_d0_first_keys(";", "/", "E", "P"),
        build_d0_first_keys(";", "/", "E", "C"),
        build_d0_first_keys("K", ";", "E", "/"),
        build_d0_first_keys("K", "S", "E", ";"),
    ]:
        for pt in (pt_g7_m10, pt_g7_m11):
            seeds.append(({"firstKeys": fk, "groupKeys": gk_g7_rev, "partition": pt}, "rev_g7"))

    # Also G=9 fresh reversed templates with light-P (since Tone15 is on Upper P, lower frequency -> might relieve RP4?!)
    gk_g9_rev_1 = [
        ["X", "C", "B", "N", "M", "Z", "/", "N", "B"],
        ["S", "D", "G", "H", "K", "L", "J", "F", ";"],
        ["W", "E", "T", "Y", "P", "Q", "W", "R", "P"],
    ]
    gk_g9_rev_2 = [
        ["X", "C", "B", "N", "M", "Z", "B", "N", "/"],
        ["S", "D", "G", "H", "K", "L", "J", "F", ";"],
        ["W", "E", "T", "Y", "E", "Q", "W", "R", "P"],
    ]
    pt_g9_a = [0, 3, 7, 3, 1, 5, 5, 4, 1, 0, 2, 4, 6, 4, 0, 8, 6, 1]
    for fk in [
        build_d0_first_keys("K", "S", "E", ";"),
        build_d0_first_keys("K", "/", "E", ";"),
        build_d0_first_keys(";", "/", "E", "C"),
        build_first_keys({"k": ";"}, "K", "S", "E", "C"),
        build_first_keys({"k": ";"}, "K", "S", "E", "/"),
        build_first_keys({"k": "S"}, "K", ";", "E", "/"),
        build_first_keys({"k": ";", "z": "S"}, "K", "Z", "E", "C"),
        build_first_keys({"k": ";", "s": "/"}, "K", "S", "E", "C"),
        build_first_keys({"b": "K", "k": "B"}, ";", "/", "E", "C"),
    ]:
        for gk in (gk_g9_rev_1, gk_g9_rev_2):
            seeds.append(({"firstKeys": fk, "groupKeys": gk, "partition": pt_g9_a}, "rev_g9"))

    print(f"=== Line B (REVERSED: Tone4=Lower, Tone23=Home, Tone15=Upper) | budget={args.budget_minutes:.1f}m | workers={args.workers} | seeds={len(seeds)} ===", flush=True)
    pool = WorkerPool(n_workers=args.workers)
    ledger = RevLedger(pool)
    bests: dict[str, dict] = {}
    closed: dict[str, bool] = {}

    def absorb(recs: list[dict]):
        for r in recs:
            for sp in REV_SPECS:
                if sat_rev(r, sp):
                    nm = sp["name"]
                    if nm not in bests or r["score1x"] < bests[nm]["score1x"] - 1e-7:
                        bests[nm] = r
                        closed[nm] = False

    try:
        recs = ledger.eval_batch(seeds)
        absorb(recs)
        print(f"[Line B] Seed scan done: {len(bests)}/{len(REV_SPECS)} feasible ({ledger.new_evals} evals, {time.monotonic()-t0:.1f}s)", flush=True)

        per_track = max(35.0, (dl_opt - time.monotonic()) / len(REV_SPECS))
        for sp in REV_SPECS:
            nm = sp["name"]
            if time.monotonic() >= dl_opt:
                break
            if nm in bests:
                start_r = bests[nm]
            else:
                cands = [
                    r for r in ledger.records.values()
                    if r["memory"]["D"] == sp["d"] and r["memory"]["g"] == sp["g"]
                    and r["memory"]["merges"] <= sp["max_merges"]
                    and sat_fam_rev(r["state"], sp["family"])
                ]
                if not cands:
                    continue
                start_r = min(cands, key=lambda r: pen_rev(r, sp))

            before = bests[nm]["score1x"] if nm in bests else 99.0
            sub_dl = min(dl_opt, time.monotonic() + per_track * 1.15)
            end_r, is_cl = sd_rev(ledger, start_r, sp, stats, sub_dl, max_rounds=16)
            absorb([end_r])
            if nm in bests and end_r["hash"] == bests[nm]["hash"]:
                closed[nm] = is_cl
            after = bests[nm]["score1x"] if nm in bests else 99.0
            print(f"  [Line B] {nm:16s}: {before:.6f} -> {after:.6f} (closed={closed.get(nm, False)}, evals={ledger.new_evals}, t={time.monotonic()-t0:.0f}s)", flush=True)
    finally:
        pool.close()

    # Audit all Line B winners on frozen + latest upstream v5!
    fmap: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in REV_SPECS:
        nm = sp["name"]
        if nm not in bests:
            continue
        r = bests[nm]
        h = r["hash"]
        if h not in fmap:
            fmap[h] = ([nm], r, closed.get(nm, False))
        else:
            fmap[h][0].append(nm)

    baseline, entries = audit_finalists_frozen_and_v5(fmap, stats["sylTriples"], n_workers=min(7, args.workers))
    print(f"\n=== LINE B (REVERSED T4=Lower, T15=Upper) FINAL SUMMARY ({len(entries)} layouts, evals={ledger.new_evals}, t={(time.monotonic()-t0)/60:.1f}m) ===", flush=True)
    for e in entries:
        m, eg, f, v = e["memory"], e["ergonomics"], e["frozen"], e["latestUpstreamV5"]
        cl = "C" if e["closed"] else "."
        print(
            f"  [{cl}] {','.join(e['tracks']):24s} ({e['hash'][:8]}) | D{m['D']} G{m['g']} M={m['lower']:2d}/{m['guard']:2d} B={e['occupiedBuckets']} | "
            f"1x={f['score1x']:.6f}({f['deltaVsLiandao']:+.4f}) 5x={f['scenarios']['5']:.5f} v5Δ={v['deltaVsLiandao']:+.4f} | "
            f"LP4={100*eg['lpPeak4']:5.2f}% RP4={100*eg['rpPeak4']:5.2f}% LI4={100*eg['liPeak4']:5.2f}% RI4={100*eg['riPeak4']:5.2f}% H5={100*eg['homeQ5']:5.2f}% SFBc={100*eg['sfbChar']:4.2f}% | {e['onset']}",
            flush=True,
        )

    payload = {
        "version": "toned-2323-reversed-tones-ckt61-v7-v1",
        "contract": {
            "capacity": [23, 23],
            "soundKeys": "BCDEFGHJKLMNPQRSTWXYZ;/",
            "auxiliaryKeySet": "AVUIO",
            "shapeKeysByMeaning": "AVUIO",
            "toneKeysByTone": "IVUAO",
            "toneDigitsByShapeMeaning": "42310",
            "toneRegions": {"tone4_lower": "ZXCBNM/", "tone23_home": "SDFGHJKL;", "tone15_upper": "QWERTYP"},
            "wordAuxiliaryPolicy": {"word2": "21", "word3": "231", "word4": "14"},
            "ckt61Version": "ckt61-progressive-annealing-v7-pair-merge",
            "profile": "21x21-toned",
        },
        "baselineLiandao": baseline,
        "totalEvaluated": ledger.new_evals,
        "elapsedSeconds": round(time.monotonic() - t0, 1),
        "finalists": entries,
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"\nSaved Line B reversed-tones frontier -> {OUT_JSON}", flush=True)


if __name__ == "__main__":
    main()
