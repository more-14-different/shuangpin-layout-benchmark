"""Ultra-Deep Push & Exhaustive 2-Hop Closure (`[C]`) for:
  1. `d1_wsx4pcol_rp75` (`6a8b0c20`: 8.864819, 5x=8.1360, B=493, SFBc=5.88%, D1/r4, strictly disjoint 5-col WSX/EDC/TGB/YHN/P;/)
  2. `d1_wsx4pcol_rf_rp75` (same as above + explicit R-F same-final check, matching Liandao's R-F-N!)
  3. `d1_wsx_rfc5_rp75` (`b5a51d83`: 8.870418 B=503 & `e2dd4b97`: 8.870549 5x=8.1271 B=501, D1/r4, 5-col WSX/EDC/RFC/TGB/YHN)

Includes:
  - Systematic D=1 onset sweep across top low-collision ergonomic onsets
  - Global top-25 r=4 rhyme partitions grafted across R-F-N / non-R-F / wsx_rfc5 templates
  - Deep multi-start sd_lowrule (max_alt_onset=90) + wide-beam soft-rule tunneling + multi-kick ILS
  - Exhaustive 2-hop closure (`top_k_near=44`, up to 1,500 composed pairs/round) with runner-up margin logging
  - Full frozen + latest v5 + 144x4,096 wide-perturbation optimal aux policy audit
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import random
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2323_common import (
    ATOM_NAMES,
    META_PATH,
    ORDINARY_INDICES,
    SOUND_KEYS_23,
    WorkerPool,
    canonicalize_state,
    memory_2323,
    state_hash,
)
from samecol_2323_d12_lib import (
    EvalLedger,
    audit_finalists_frozen_and_v5,
    build_first_keys,
    fast_onset_score,
    generate_onset_neighbors,
    load_syllable_stats,
    occupied_buckets,
    onset_summary,
)
from samecol_2323_lowrule_lib import (
    _compose_pair_ext,
    _gen_rhyme_ext,
    discover_globally_optimal_lowrule_partitions,
    generate_dual_merge_rewire_neighbors,
    generate_singleton_exchange_neighbors,
    load_rhyme_collision_stats,
    pen_lowrule_spec,
    perturb_lowrule,
    sat_ext_family,
    sat_lowrule_spec,
    sd_lowrule,
)
from samecol_2323_phase5_final_audit import (
    POLICY_INPUT,
    all_144_policies,
    compute_4096_scores_matrix,
    policy_label,
)

P56_JSON = ROOT / "research/config/toned-2323-5col-6col-push-frontier.json"
C5_JSON = ROOT / "research/config/toned-2323-5col-rp66-rp75-frontier.json"
OUT_CL = ROOT / "research/config/toned-2323-5col-closure-frontier.json"


def has_rf_same_final(state: dict) -> bool:
    """True if upper 'R' and home 'F' share at least one rhyme group (like Liandao's R-F-N)."""
    gk = state["groupKeys"]
    return any(gk[0][i] == "R" and gk[1][i] == "F" for i in range(len(gk[0])))


def rf_column_info(state: dict) -> dict[str, Any]:
    gk, pt = state["groupKeys"], state["partition"]
    from samecol_2323_common import ROOTS_18
    r_groups = [i for i in range(len(gk[0])) if gk[0][i] == "R"]
    f_groups = [i for i in range(len(gk[0])) if gk[1][i] == "F"]
    shared = [i for i in r_groups if i in f_groups]
    r_roots = sorted(ROOTS_18[r] for r, g in enumerate(pt) if g in r_groups)
    f_roots = sorted(ROOTS_18[r] for r, g in enumerate(pt) if g in f_groups)
    shared_roots = sorted(ROOTS_18[r] for r, g in enumerate(pt) if g in shared)
    triples = [f"{gk[0][i]}-{gk[1][i]}-{gk[2][i]}" for i in shared]
    return {
        "rfSameFinal": len(shared) > 0,
        "rfExactPure": (r_roots == f_roots and len(shared) > 0),
        "rfTriples": triples,
        "rFinals": r_roots,
        "fFinals": f_roots,
        "sharedFinals": shared_roots,
    }


SPECS_CL: list[dict[str, Any]] = [
    {"name": "d1_wsx4pcol_rp75",    "d": 1, "family": "wsx4_pcol", "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 14, "min_buckets": 0, "require_rf": False, "priority": 5},
    {"name": "d1_wsx4pcol_rf_rp75", "d": 1, "family": "wsx4_pcol", "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 14, "min_buckets": 0, "require_rf": True,  "priority": 3},
    {"name": "d1_wsx_rfc5_rp75",    "d": 1, "family": "wsx_rfc5",  "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 14, "min_buckets": 0, "require_rf": True,  "priority": 5},
]
SPEC_MAP = {s["name"]: s for s in SPECS_CL}


def sat_cl_spec(rec: dict, sp: dict, triples: list) -> bool:
    if not sat_lowrule_spec(rec, sp, triples):
        return False
    if sp.get("require_rf") and not has_rf_same_final(rec["state"]):
        return False
    return True


def pen_cl_spec(rec: dict, sp: dict, triples: list) -> float:
    val = pen_lowrule_spec(rec, sp, triples)
    if sp.get("require_rf") and not has_rf_same_final(rec["state"]):
        val += 0.03
    return val


def enumerate_top_d1_onsets(stats: dict[str, Any], top_k: int = 28) -> list[tuple[list[str], str]]:
    """Fast collision+ergonomics pre-screen of D=1 onsets where RP peak stays low."""
    cands: list[tuple[float, list[str], str]] = []
    seen: set[tuple[str, ...]] = set()
    # Candidate keys for zh, ch, sh, AEO and moved ordinary initial
    spec_keys = ["K", "E", "S", "R", ";", "/", "C", "X", "B", "Z", "P", "J", "M", "N", "W", "Y"]
    move_atoms = [ATOM_NAMES[i] for i in ORDINARY_INDICES]
    # Focused high-value onset combos: AEO on / or R or ; or C, zh/ch/sh on distinct low-collision slots
    # First: vary single ordinary move on the 6 best zh/ch/sh/AEO patterns
    base_patterns = [
        ("K", "S", "E", "/"),
        ("K", ";", "E", "/"),
        ("K", "R", "E", "/"),
        ("K", "C", "E", "/"),
        ("K", "S", "E", "R"),
        ("K", ";", "E", "R"),
        ("S", "K", "E", "/"),
        (";", "K", "E", "/"),
        ("E", "S", "K", "/"),
        ("E", ";", "K", "/"),
        ("R", "S", "E", "/"),
        ("R", ";", "E", "/"),
        ("K", "S", "R", "/"),
        ("K", ";", "R", "/"),
        ("K", "X", "E", "/"),
        ("K", "Z", "E", "/"),
        ("K", "S", "E", ";"),
        ("K", "B", "E", "/"),
    ]
    dst_keys = [";", "/", "S", "R", "C", "E", "K", "X", "Z", "B", "P", "J", "F", "D"]
    for zh, ch, sh, aeo in base_patterns:
        for a in move_atoms:
            nat = a.upper()
            for dk in dst_keys:
                if dk == nat:
                    continue
                fk = build_first_keys({a: dk}, zh, ch, sh, aeo)
                t = tuple(fk)
                if t in seen:
                    continue
                seen.add(t)
                ev = fast_onset_score(fk, stats)
                # Keep RP reasonable (first-key RP <= 0.068 leaves plenty of room for finals <= 7.5%)
                if ev["rp_init"] > 0.068 or ev["lp_init"] > 0.095:
                    continue
                score = ev["coll"] + 0.35 * ev["rp_init"] + 0.15 * max(0.0, ev["li_init"] - 0.19)
                cands.append((score, fk, f"{a}>{dk}_{zh}{ch}{sh}{aeo}"))
    cands.sort(key=lambda x: x[0])
    return [(fk, tag) for _, fk, tag in cands[:top_k]]


def map_partition_to_slots(pt: list[int], rf: list[float], slot_order: list[int]) -> list[int]:
    g_freq = [0.0] * 9
    for r, g in enumerate(pt):
        g_freq[g] += rf[r]
    ranked = sorted(range(9), key=lambda g: g_freq[g], reverse=True)
    g2s = {g: slot_order[rank] for rank, g in enumerate(ranked)}
    return [g2s[g] for g in pt]


def build_seeds(stats: dict[str, Any], rstats: dict[str, Any], smoke: bool = False) -> list[tuple[dict, str]]:
    seeds: list[tuple[dict, str]] = []
    rf = rstats["rootFreq"]
    p56 = json.loads(P56_JSON.read_text(encoding="utf8"))
    c5 = json.loads(C5_JSON.read_text(encoding="utf8"))

    by_h: dict[str, dict] = {}
    for d in (p56, c5):
        for e in d["finalists"]:
            by_h[e["hash"][:8]] = e["state"]

    # 1. Exact anchors
    anchors = ["6a8b0c20", "b5a51d83", "e2dd4b97", "369bd303", "2707301f", "67bb0520", "cd0111c7", "333a6e10", "b91bbb4f", "0c95e6a6"]
    for h8 in anchors:
        if h8 in by_h:
            seeds.append((by_h[h8], f"anc_{h8}"))

    # 2. Systematic D=1 onset sweep grafted onto our 4 best rhyme/column backbones!
    top_onsets = enumerate_top_d1_onsets(stats, top_k=6 if smoke else 28)
    backbones = [h for h in ("6a8b0c20", "b5a51d83", "e2dd4b97", "369bd303", "2707301f") if h in by_h]
    for h8 in backbones:
        st = by_h[h8]
        for fk, otag in top_onsets:
            s2 = canonicalize_state({"firstKeys": list(fk), "groupKeys": st["groupKeys"], "partition": st["partition"]})
            m2 = memory_2323(s2)
            if m2["valid"] and m2["D"] == 1 and m2["usedRows"] == [7, 9, 7] and m2["merges"] <= 4 and m2["lower"] <= 14:
                seeds.append((s2, f"osw_{h8[:4]}_{otag}"))

    # 3. Global top r=4 partitions grafted onto diverse wsx4_pcol (with & without R-F) and wsx_rfc5 templates
    glob_r4 = [pt for _, _, pt in discover_globally_optimal_lowrule_partitions(rstats, 9, 4, n_trials=4000 if smoke else 20000, top_k=4 if smoke else 24, seed=2026122399)]
    tmpls = [
        # wsx4_pcol WITH R-F-N (like 6a8b0c20 / Liandao)
        ("wp_rfn_a", [["W", "E", "T", "Y", "P", "Q", "R", "W", "P"], ["S", "D", "G", "H", ";", "L", "F", "J", "K"], ["X", "C", "B", "N", "/", "Z", "N", "/", "M"]], [2, 3, 1, 0, 6, 8, 7, 5, 4]),
        ("wp_rfn_b", [["W", "E", "T", "Y", "P", "Q", "R", "Y", "E"], ["S", "D", "G", "H", ";", "L", "F", "J", "K"], ["X", "C", "B", "N", "/", "Z", "N", "B", "M"]], [2, 3, 1, 0, 6, 8, 7, 5, 4]),
        ("wp_rfn_c", [["W", "E", "T", "Y", "P", "Q", "R", "T", "P"], ["S", "D", "G", "H", ";", "L", "F", "J", "K"], ["X", "C", "B", "N", "/", "Z", "N", "B", "M"]], [2, 3, 1, 0, 6, 8, 7, 5, 4]),
        # wsx4_pcol with R-F-B & R-F-/
        ("wp_rfb",   [["W", "E", "T", "Y", "P", "Q", "R", "W", "P"], ["S", "D", "G", "H", ";", "L", "F", "J", "K"], ["X", "C", "B", "N", "/", "Z", "B", "/", "M"]], [2, 3, 1, 0, 6, 8, 7, 5, 4]),
        # wsx4_pcol WITHOUT R-F (check if non-R-F can beat 6a8b0c20!)
        ("wp_norf",  [["W", "E", "T", "Y", "P", "Q", "W", "R", "P"], ["S", "D", "G", "H", ";", "L", "F", "J", "K"], ["X", "C", "B", "N", "/", "Z", "N", "B", "M"]], [2, 3, 1, 0, 7, 8, 6, 5, 4]),
        # wsx_rfc5 templates (matching e2dd4b97 / b5a51d83 + variants)
        ("rfc_a",    [["W", "E", "R", "T", "Y", "Q", "Y", "P", "R"], ["S", "D", "F", "G", "H", "L", "J", "K", ";"], ["X", "C", "C", "B", "N", "Z", "/", "M", "B"]], [3, 4, 2, 1, 0, 7, 6, 5, 8]),
        ("rfc_b",    [["W", "E", "R", "T", "Y", "Q", "Y", "P", "R"], ["S", "D", "F", "G", "H", "L", "J", "K", ";"], ["X", "C", "C", "B", "N", "Z", "/", "M", "N"]], [3, 4, 2, 1, 0, 7, 6, 5, 8]),
        ("rfc_c",    [["W", "E", "R", "T", "Y", "Q", "W", "P", "T"], ["S", "D", "F", "G", "H", "L", "J", "K", ";"], ["X", "C", "C", "B", "N", "Z", "/", "M", "N"]], [3, 4, 2, 1, 0, 7, 6, 5, 8]),
    ]
    key_fks = [
        (by_h["6a8b0c20"]["firstKeys"], "fk6a"),
        (by_h["b5a51d83"]["firstKeys"], "fkb5"),
    ] + top_onsets[: (1 if smoke else 4)]

    for p_idx, pt in enumerate(glob_r4):
        for tname, gk, slot_ord in tmpls:
            pt_al = map_partition_to_slots(pt, rf, slot_ord)
            use_fks = key_fks[: (2 if p_idx < 8 else 1)]
            for fk, ft in use_fks:
                s = canonicalize_state({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": pt_al})
                m = memory_2323(s)
                if m["valid"] and m["D"] == 1 and m["usedRows"] == [7, 9, 7] and m["merges"] <= 4 and m["lower"] <= 14:
                    seeds.append((s, f"g_{tname}_{ft}_{p_idx}"))

    dedup: dict[str, tuple[dict, str]] = {}
    for s, tag in seeds:
        h = state_hash(s)
        if h not in dedup:
            dedup[h] = (s, tag)
    return list(dedup.values())


def sd_cl(
    ledger: EvalLedger,
    start_rec: dict,
    sp: dict,
    stats: dict,
    deadline: float,
    max_rounds: int = 25,
    max_alt_onset: int = 90,
) -> tuple[dict, bool]:
    """Steepest descent enforcing sat_cl_spec (including optional require_rf)."""
    if not sp.get("require_rf"):
        return sd_lowrule(ledger, start_rec, sp, stats, deadline, max_rounds=max_rounds, max_alt_onset=max_alt_onset, include_singleton_exchange=True, include_dual_rewire=True)

    # Custom RF-aware steepest descent (identical to sd_lowrule + require_rf filter)
    triples = stats["sylTriples"]
    d_val = sp["d"]
    cur = start_rec
    for _ in range(max_rounds):
        if time.monotonic() >= deadline:
            return cur, False
        nbs = _gen_rhyme_ext(cur["state"], sp["family"], sp["max_merges"], max_lower=sp["max_lower"], require_797=True)
        nbs.extend(generate_onset_neighbors(cur["state"], d_val, stats, max_alt_moves=max_alt_onset))
        nbs = [st for st in nbs if has_rf_same_final(st)]
        recs = ledger.eval_batch([(st, f"sdcl1:{sp['name']}") for st in nbs])
        cur_sat = sat_cl_spec(cur, sp, triples)
        if cur_sat:
            better = [r for r in recs if sat_cl_spec(r, sp, triples) and r["score1x"] < cur["score1x"] - 1e-7]
            if better:
                cur = min(better, key=lambda r: r["score1x"])
                continue
        else:
            sat_now = [r for r in recs if sat_cl_spec(r, sp, triples)]
            if sat_now:
                cur = min(sat_now, key=lambda r: r["score1x"])
                continue
            cur_p = pen_cl_spec(cur, sp, triples)
            better_p = [r for r in recs if pen_cl_spec(r, sp, triples) < cur_p - 1e-7]
            if better_p:
                cur = min(better_p, key=lambda r: pen_cl_spec(r, sp, triples))
                continue

        # Phase B: singleton_exchange + dual_merge_rewire
        if time.monotonic() >= deadline:
            return cur, False
        nbs_b = generate_singleton_exchange_neighbors(cur["state"], sp["family"], sp["max_merges"], sp["max_lower"], d_val)
        nbs_b.extend(generate_dual_merge_rewire_neighbors(cur["state"], sp["family"], sp["max_merges"]))
        nbs_b = [st for st in nbs_b if has_rf_same_final(st)]
        recs_b = ledger.eval_batch([(st, f"sdclb:{sp['name']}") for st in nbs_b])
        if cur_sat:
            better_b = [r for r in recs_b if sat_cl_spec(r, sp, triples) and r["score1x"] < cur["score1x"] - 1e-7]
            if better_b:
                cur = min(better_b, key=lambda r: r["score1x"])
                continue
        else:
            sat_now = [r for r in recs_b if sat_cl_spec(r, sp, triples)]
            if sat_now:
                cur = min(sat_now, key=lambda r: r["score1x"])
                continue
            cur_p = pen_cl_spec(cur, sp, triples)
            better_p = [r for r in recs_b if pen_cl_spec(r, sp, triples) < cur_p - 1e-7]
            if better_p:
                cur = min(better_p, key=lambda r: pen_cl_spec(r, sp, triples))
                continue
        return cur, True
    return cur, False


def soft_tunnel_deep(ledger: EvalLedger, start_rec: dict, sp: dict, stats: dict, deadline: float, beam_w: int = 12) -> dict:
    triples = stats["sylTriples"]
    d_val = sp["d"]
    target_lower = sp["max_lower"]
    best = start_rec

    nbs1 = _gen_rhyme_ext(start_rec["state"], sp["family"], 4)
    r_up = [
        st for st in nbs1
        if (m := memory_2323(st))["valid"] and m["D"] == d_val and m["usedRows"] == [7, 9, 7] and m["lower"] <= target_lower + 1
        and (not sp.get("require_rf") or has_rf_same_final(st))
    ]
    if not r_up or time.monotonic() >= deadline:
        return best

    r1_recs = ledger.eval_batch([(st, f"cl_t1:{sp['name']}") for st in r_up])
    sp_rel = {**sp, "max_lower": target_lower + 1, "rp_cap": sp["rp_cap"] + 0.010}
    r1_recs.sort(key=lambda r: r["score1x"] if sat_cl_spec(r, sp_rel, triples) else pen_cl_spec(r, sp_rel, triples))
    stones = [r for r in r1_recs if r["hash"] != start_rec["hash"]][:beam_w]

    snap: dict[str, dict] = {}
    for st1 in stones:
        if time.monotonic() >= deadline:
            break
        nbs2 = _gen_rhyme_ext(st1["state"], sp["family"], 4, max_lower=target_lower, require_797=True)
        nbs2.extend(generate_singleton_exchange_neighbors(st1["state"], sp["family"], 4, target_lower, d_val))
        nbs2.extend(generate_dual_merge_rewire_neighbors(st1["state"], sp["family"], 4))
        for st in nbs2:
            if sp.get("require_rf") and not has_rf_same_final(st):
                continue
            h = state_hash(st)
            if h != start_rec["hash"] and h not in snap:
                snap[h] = st

    if not snap or time.monotonic() >= deadline:
        return best

    snap_recs = ledger.eval_batch([(st, f"cl_td:{sp['name']}") for st in list(snap.values())[:650]])
    snap_recs.sort(key=lambda r: r["score1x"] if sat_cl_spec(r, sp, triples) else pen_cl_spec(r, sp, triples))
    for ch in snap_recs[:3]:
        if time.monotonic() >= deadline:
            break
        res, _ = sd_cl(ledger, ch, sp, stats, deadline, max_rounds=22, max_alt_onset=90)
        if sat_cl_spec(res, sp, triples) and res["score1x"] < best["score1x"] - 1e-7:
            print(
                f"    [TUNNEL WIN!] {sp['name']}: {best['score1x']:.6f} -> {res['score1x']:.6f} "
                f"(5x={res['scenarios']['5']:.4f}, B={occupied_buckets(res['state'], triples)}, LP4={100*res['ergonomics']['lpPeak4']:.2f}%, RP4={100*res['ergonomics']['rpPeak4']:.2f}%)",
                flush=True,
            )
            best = res
    return best


def exhaustive_two_hop_closure(
    ledger: EvalLedger,
    cur: dict,
    sp: dict,
    stats: dict,
    deadline: float,
    top_k_near: int = 44,
    max_pairs: int = 1500,
) -> tuple[dict, bool, int, dict[str, Any]]:
    """Exhaustive 1-hop + singleton_exchange + dual_merge_rewire + onset + 2-hop pair closure!
    Returns (champion_rec, is_closed, n_improvements, closure_certificate_info).
    """
    triples = stats["sylTriples"]
    d_val = sp["d"]
    imp = 0
    cert: dict[str, Any] = {"hop1Evaluated": 0, "hop2Evaluated": 0, "hop1RunnerUpDelta": None, "hop2RunnerUpDelta": None}

    while time.monotonic() < deadline:
        cur2, cl1 = sd_cl(ledger, cur, sp, stats, deadline, max_rounds=25, max_alt_onset=120)
        if cur2["hash"] != cur["hash"]:
            cur = cur2
            imp += 1
        if not cl1 or time.monotonic() >= deadline:
            return cur, False, imp, cert

        # Full 1-hop + atomic operators pool (mostly cache hits from sd_cl!)
        nbs_rhyme = _gen_rhyme_ext(cur["state"], sp["family"], sp["max_merges"], max_lower=sp["max_lower"], require_797=True)
        nbs_onset = generate_onset_neighbors(cur["state"], d_val, stats, max_alt_moves=120)
        nbs_se = generate_singleton_exchange_neighbors(cur["state"], sp["family"], sp["max_merges"], sp["max_lower"], d_val)
        nbs_dm = generate_dual_merge_rewire_neighbors(cur["state"], sp["family"], sp["max_merges"])
        all_1hop = nbs_rhyme + nbs_onset + nbs_se + nbs_dm
        if sp.get("require_rf"):
            all_1hop = [st for st in all_1hop if has_rf_same_final(st)]

        recs1 = ledger.eval_batch([(st, f"cl2h1:{sp['name']}") for st in all_1hop])
        valid1 = [r for r in recs1 if r["hash"] != cur["hash"] and r["memory"]["D"] == d_val and r["memory"]["usedRows"] == [7, 9, 7]]
        feas1 = [r for r in valid1 if sat_cl_spec(r, sp, triples)]
        cert["hop1Evaluated"] = len(valid1)
        if feas1:
            best1_other = min(feas1, key=lambda r: r["score1x"])
            cert["hop1RunnerUpDelta"] = round(best1_other["score1x"] - cur["score1x"], 6)
            if best1_other["score1x"] < cur["score1x"] - 1e-7:
                cur = best1_other
                imp += 1
                continue

        # Build diverse near-miss pool for 2-hop pair composition:
        #   - top raw 1x, top penalized, top 5x, top onset neighbors, top low-rule
        by_raw = sorted(valid1, key=lambda r: r["score1x"])[: top_k_near // 2]
        by_pen = sorted(valid1, key=lambda r: pen_cl_spec(r, sp, triples))[: top_k_near // 2]
        by_5x = sorted(valid1, key=lambda r: r["scenarios"]["5"])[:8]
        onset_hashes = {state_hash(canonicalize_state(st)) for st in nbs_onset}
        by_onset = sorted([r for r in valid1 if r["hash"] in onset_hashes], key=lambda r: pen_cl_spec(r, sp, triples))[:10]
        near = list({r["hash"]: r for r in by_raw + by_pen + by_5x + by_onset}.values())

        cand2: dict[str, dict] = {}
        for i in range(len(near)):
            for j in range(i + 1, len(near)):
                c = _compose_pair_ext(cur["state"], near[i]["state"], near[j]["state"], sp["family"], sp["max_merges"], d_val)
                if c is not None:
                    if sp.get("require_rf") and not has_rf_same_final(c):
                        continue
                    m = memory_2323(c)
                    if m["usedRows"] == [7, 9, 7] and m["lower"] <= sp["max_lower"]:
                        h = state_hash(c)
                        if h not in cand2:
                            cand2[h] = c

        if not cand2:
            cert["hop2Evaluated"] = 0
            return cur, True, imp, cert
        if time.monotonic() >= deadline:
            return cur, False, imp, cert

        cand2_list = list(cand2.values())[:max_pairs]
        print(f"    [2-hop verify] {sp['name']} ({cur['hash'][:8]} {cur['score1x']:.6f}): testing {len(cand2_list)} composed 2-hop pairs (from {len(near)} near-misses)...", flush=True)
        r2s = ledger.eval_batch([(st, f"cl2h2:{sp['name']}") for st in cand2_list])
        feas2 = [r for r in r2s if r["hash"] != cur["hash"] and sat_cl_spec(r, sp, triples)]
        cert["hop2Evaluated"] = len(r2s)
        if feas2:
            best2 = min(feas2, key=lambda r: r["score1x"])
            cert["hop2RunnerUpDelta"] = round(best2["score1x"] - cur["score1x"], 6)
            if best2["score1x"] < cur["score1x"] - 1e-7:
                print(
                    f"    [2-HOP BREAKTHROUGH!] {sp['name']}: {cur['score1x']:.6f} -> {best2['score1x']:.6f} "
                    f"(5x={best2['scenarios']['5']:.4f}, B={occupied_buckets(best2['state'], triples)}, LP4={100*best2['ergonomics']['lpPeak4']:.2f}%, RP4={100*best2['ergonomics']['rpPeak4']:.2f}%)",
                    flush=True,
                )
                cur = best2
                imp += 1
                continue
        return cur, True, imp, cert
    return cur, False, imp, cert


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=32.0)
    parser.add_argument("--workers", type=int, default=14)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()

    t0 = time.monotonic()
    total_s = args.budget_minutes * 60.0
    dl_s2 = t0 + total_s * 0.28
    dl_s3 = t0 + total_s * 0.50
    dl_s4 = t0 + total_s * 0.94

    rng = random.Random(2026122399)
    stats = load_syllable_stats()
    triples = stats["sylTriples"]
    rstats = load_rhyme_collision_stats()

    seeds = build_seeds(stats, rstats, smoke=args.smoke)
    print(f"=== Ultra-Deep 5-Col Closure (d1_wsx4pcol_rp75 & d1_wsx_rfc5_rp75) | budget={args.budget_minutes:.1f}m | seeds={len(seeds)} ===", flush=True)

    pool = WorkerPool(n_workers=args.workers)
    ledger = EvalLedger(pool)
    bests: dict[str, dict] = {}
    closed: dict[str, bool] = {}
    certs: dict[str, dict] = {}

    def absorb(recs: list[dict]):
        for r in recs:
            if "buckets" not in r:
                r["buckets"] = occupied_buckets(r["state"], triples)
            for sp in SPECS_CL:
                if sat_cl_spec(r, sp, triples):
                    nm = sp["name"]
                    if nm not in bests or r["score1x"] < bests[nm]["score1x"] - 1e-7:
                        bests[nm] = r
                        closed[nm] = False

    def print_board(title: str):
        print(f"\n--- {title} (evals={ledger.new_evals}, t={time.monotonic()-t0:.1f}s) ---", flush=True)
        for sp in SPECS_CL:
            nm = sp["name"]
            if nm in bests:
                r = bests[nm]
                m, e = r["memory"], r["ergonomics"]
                rfi = rf_column_info(r["state"])
                rf_tag = "RF=PURE" if rfi["rfExactPure"] else ("RF=YES" if rfi["rfSameFinal"] else "RF=NO")
                cf = "[C]" if closed.get(nm) else "   "
                print(
                    f"  {nm:20s} {r['hash'][:8]} D{m['D']}/r{m['rules']} M={m['lower']}/{m['guard']} B={r['buckets']} {rf_tag:7s} | "
                    f"1x={r['score1x']:.6f} 5x={r['scenarios']['5']:.4f} | LP4={100*e['lpPeak4']:5.2f}% RP4={100*e['rpPeak4']:4.2f}% H5={100*e['homeQ5']:5.2f}% SFBc={100*e['sfbChar']:4.2f}% {cf} | {onset_summary(r['state']['firstKeys'])}",
                    flush=True,
                )

    try:
        recs = ledger.eval_batch(seeds)
        absorb(recs)
        print_board("After Stage 1 (Seed + D=1 Onset Sweep)")

        print(f"\n[Stage 2] Multi-start sd_cl across diverse basins...", flush=True)
        # Optimize the two primary tracks (d1_wsx4pcol_rp75 & d1_wsx_rfc5_rp75); d1_wsx4pcol_rf_rp75 piggybacks & gets its own check if different
        primary_specs = [SPEC_MAP["d1_wsx4pcol_rp75"], SPEC_MAP["d1_wsx_rfc5_rp75"]]
        for s_idx, sp in enumerate(primary_specs):
            nm = sp["name"]
            rem = dl_s2 - time.monotonic()
            if rem <= 5.0:
                break
            alloc = rem / (len(primary_specs) - s_idx)
            cands = [
                r for r in ledger.records.values()
                if r["memory"]["D"] == sp["d"] and r["memory"]["g"] == 9 and r["memory"]["usedRows"] == [7, 9, 7]
                and sat_ext_family(r["state"], sp["family"])
            ]
            cands.sort(key=lambda r: r["score1x"] if sat_cl_spec(r, sp, triples) else pen_cl_spec(r, sp, triples))
            # Pick diverse basins (distinct onset summaries or distinct partitions)
            picked: list[dict] = []
            seen_sig: set[tuple] = set()
            if nm in bests:
                picked.append(bests[nm])
                seen_sig.add((onset_summary(bests[nm]["state"]["firstKeys"]), tuple(bests[nm]["state"]["partition"])))
            ks = 2 if args.smoke else 6
            for r in cands:
                sig = (onset_summary(r["state"]["firstKeys"]), tuple(r["state"]["partition"]))
                if sig not in seen_sig:
                    picked.append(r)
                    seen_sig.add(sig)
                if len(picked) >= ks:
                    break
            per = alloc / max(1, len(picked))
            for idx, sr in enumerate(picked):
                if time.monotonic() >= dl_s2:
                    break
                res, cl = sd_cl(ledger, sr, sp, stats, min(dl_s2, time.monotonic() + per), max_rounds=24, max_alt_onset=90)
                absorb([res])
                print(f"  [S2] {nm:18s} #{idx+1}: {sr['score1x']:.6f} -> {res['score1x']:.6f} (5x={res['scenarios']['5']:.4f}, B={res.get('buckets')}, RP4={100*res['ergonomics']['rpPeak4']:.2f}%, cl1={cl})", flush=True)
        absorb(list(ledger.records.values()))
        print_board("After Stage 2 (Multi-Start Steepest Descent)")

        print(f"\n[Stage 3] Wide-beam soft-rule tunneling + multi-kick ILS...", flush=True)
        for s_idx, sp in enumerate(primary_specs):
            nm = sp["name"]
            rem = dl_s3 - time.monotonic()
            if rem <= 5.0 or nm not in bests:
                break
            alloc = rem / (len(primary_specs) - s_idx)
            tr_dl = min(dl_s3, time.monotonic() + alloc)
            rt = soft_tunnel_deep(ledger, bests[nm], sp, stats, min(tr_dl, time.monotonic() + alloc * 0.55), beam_w=2 if args.smoke else 14)
            absorb([rt])
            kicks = 0
            while time.monotonic() < tr_dl - 3.0 and kicks < (1 if args.smoke else 6):
                kicks += 1
                kicked = perturb_lowrule(bests[nm]["state"], sp["family"], 4, sp["max_lower"], sp["d"], rng, kicks=2 + (kicks % 3))
                kr = ledger.eval_batch([(kicked, f"cl_ils:{nm}")])[0]
                ri, _ = sd_cl(ledger, kr, sp, stats, tr_dl, max_rounds=18, max_alt_onset=80)
                absorb([ri])
        absorb(list(ledger.records.values()))
        print_board("After Stage 3 (Tunneling + ILS)")

        print(f"\n[Stage 4] EXHAUSTIVE 2-hop closure (`[C]`) on ALL tracks...", flush=True)
        close_list = [SPEC_MAP["d1_wsx4pcol_rp75"], SPEC_MAP["d1_wsx_rfc5_rp75"]]
        # If d1_wsx4pcol_rf_rp75 differs from d1_wsx4pcol_rp75, also close it separately!
        if bests["d1_wsx4pcol_rf_rp75"]["hash"] != bests["d1_wsx4pcol_rp75"]["hash"]:
            close_list.append(SPEC_MAP["d1_wsx4pcol_rf_rp75"])

        for s_idx, sp in enumerate(close_list):
            nm = sp["name"]
            rem = dl_s4 - time.monotonic()
            if rem <= 5.0 or nm not in bests:
                break
            alloc = rem / (len(close_list) - s_idx)
            before = bests[nm]["score1x"]
            cur, is_cl, n_imp, cinfo = exhaustive_two_hop_closure(
                ledger, bests[nm], sp, stats, min(dl_s4, time.monotonic() + alloc),
                top_k_near=14 if args.smoke else 44,
                max_pairs=120 if args.smoke else 1500,
            )
            absorb([cur])
            certs[nm] = cinfo
            if cur["hash"] == bests[nm]["hash"] and is_cl:
                closed[nm] = True
            print(f"  [S4] {nm:20s}: {before:.6f} -> {bests[nm]['score1x']:.6f} (imp={n_imp}, closed={closed.get(nm, False)}, cert={cinfo})", flush=True)

        # Propagate closure if rf track matches unconstrained wsx4pcol track
        if bests["d1_wsx4pcol_rf_rp75"]["hash"] == bests["d1_wsx4pcol_rp75"]["hash"]:
            closed["d1_wsx4pcol_rf_rp75"] = closed.get("d1_wsx4pcol_rp75", False)
            certs["d1_wsx4pcol_rf_rp75"] = certs.get("d1_wsx4pcol_rp75", {})

        absorb(list(ledger.records.values()))
        print_board("FINAL 5-COL CLOSURE BOARD")
    finally:
        pool.close()

    if args.smoke:
        print(f"\n[SMOKE TEST PASSED] totalEvaluated={ledger.new_evals}, elapsed={time.monotonic()-t0:.1f}s", flush=True)
        return

    finalist_map: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in SPECS_CL:
        nm = sp["name"]
        if nm not in bests:
            continue
        r = bests[nm]
        h = r["hash"]
        if h not in finalist_map:
            finalist_map[h] = ([nm], r, closed.get(nm, False))
        else:
            labels, rec0, cl0 = finalist_map[h]
            labels.append(nm)
            finalist_map[h] = (labels, rec0, cl0 or closed.get(nm, False))

    baseline, entries = audit_finalists_frozen_and_v5(finalist_map, triples, n_workers=min(args.workers, 10))
    for e in entries:
        e["rfColumn"] = rf_column_info(e["state"])
        e["closureCertificate"] = {t: certs.get(t, {}) for t in e["tracks"]}

    # Full 144-policy x 4,096 wide-perturbation audit
    policies = all_144_policies()
    default_idx = policies.index({"word2": "21", "word3": "231", "word4": "14"})
    meta = json.loads(META_PATH.read_text(encoding="utf8"))
    pol_audit = []
    pool_pol = WorkerPool(n_workers=args.workers, atomic_input=POLICY_INPUT)
    try:
        for e in entries:
            label = ",".join(e["tracks"])
            with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
                futs = [ex.submit(pool_pol.evaluate_state, e["state"], f"{label}:{policy_label(pol)}", pol) for pol in policies]
                pol_res = [f.result() for f in futs]
            mat = compute_4096_scores_matrix(pol_res, meta)
            best_s = mat.min(axis=0, keepdims=True)
            rel_reg = (mat - best_s) / best_s
            max_reg = rel_reg.max(axis=1)
            mean_reg = rel_reg.mean(axis=1)
            order_grid = np.argsort(mat, axis=0, kind="stable")
            ranks = np.empty_like(order_grid, dtype=np.int32)
            for col in range(mat.shape[1]):
                ranks[order_grid[:, col], col] = np.arange(1, mat.shape[0] + 1)
            mean_rank = ranks.mean(axis=1)
            top1_rate = (ranks == 1).mean(axis=1)

            mm_i = min(range(len(policies)), key=lambda i: (float(max_reg[i]), float(mean_reg[i])))
            mr_i = min(range(len(policies)), key=lambda i: (float(mean_rank[i]), -float(top1_rate[i]), float(max_reg[i])))
            pol_audit.append({
                "label": label,
                "hash": e["hash"],
                "default1x": pol_res[default_idx]["score"],
                "default5x": pol_res[default_idx]["scenarios"]["5"],
                "defaultMaxRelRegret": float(max_reg[default_idx]),
                "robustPolicy": policy_label(policies[mm_i]),
                "robust1x": pol_res[mm_i]["score"],
                "robust5x": pol_res[mm_i]["scenarios"]["5"],
                "robustMaxRelRegret": float(max_reg[mm_i]),
                "meanRankPolicy": policy_label(policies[mr_i]),
                "meanRank1x": pol_res[mr_i]["score"],
                "meanRank5x": pol_res[mr_i]["scenarios"]["5"],
                "meanRankValue": float(mean_rank[mr_i]),
                "meanRankTop1Rate": float(top1_rate[mr_i]),
            })
    finally:
        pool_pol.close()

    out = {
        "version": "toned-2323-5col-closure-ckt61-v7-v1",
        "contract": {
            "capacity": [23, 23],
            "soundKeys": "BCDEFGHJKLMNPQRSTWXYZ;/",
            "auxiliaryKeySet": "AVUIO",
            "shapeKeysByMeaning": "AVUIO",
            "toneKeysByTone": "IVUAO",
            "toneDigitsByShapeMeaning": "42310",
            "usedRows": [7, 9, 7],
            "wordAuxiliaryPolicy": {"word2": "21", "word3": "231", "word4": "14"},
        },
        "totalEvaluated": ledger.new_evals,
        "elapsedSeconds": round(time.monotonic() - t0, 1),
        "baselineLiandao": baseline,
        "policyAudit144x4096": pol_audit,
        "finalists": entries,
    }
    OUT_CL.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf8")
    print(f"\n=== Saved {OUT_CL} ({len(entries)} unique finalists, {ledger.new_evals} evals, {(time.monotonic()-t0)/60:.1f}m) ===", flush=True)
    for e in entries:
        m, eg, f, v = e["memory"], e["ergonomics"], e["frozen"], e["latestUpstreamV5"]
        cl = "C" if e["closed"] else "."
        print(
            f"  [{cl}] {','.join(e['tracks']):36s} ({e['hash'][:8]}) D{m['D']}/r{m['rules']} M={m['lower']}/{m['guard']} B={e['occupiedBuckets']} | "
            f"1x={f['score1x']:.6f} 5x={f['scenarios']['5']:.4f} v5d={v['deltaVsLiandao']:+.4f} | "
            f"LP4={100*eg['lpPeak4']:5.2f}% RP4={100*eg['rpPeak4']:4.2f}% LI4={100*eg['liPeak4']:5.2f}% RI4={100*eg['riPeak4']:5.2f}% H5={100*eg['homeQ5']:5.2f}% SFBc={100*eg['sfbChar']:4.2f}% | {e['onset']}",
            flush=True,
        )
        print(f"      RF={e['rfColumn']} | cert={e['closureCertificate']}")
        print(e["diagram"])
        print()


if __name__ == "__main__":
    main()
