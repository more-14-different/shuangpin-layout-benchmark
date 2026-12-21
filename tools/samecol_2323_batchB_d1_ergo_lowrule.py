"""Batch B (12h Adaptive Campaign): Adaptive Pivot #1 -> D=1 G=9 full-saturation (usedRows=[7,9,7])
low-rule (r=3 M=13/19 & r=4 M=14/19) ERGONOMICS-FIRST mining!

Core strategic principle (per inspection #1 & user guidance):
  - At D=0, zh/ch inevitably occupy ; and / (RP4 ~ 11-13%), and forcing RP4<=7.5% at D=0 costs +0.10-0.12!
  - At D=1, relocating 1 low-frequency single initial (k, p, r, s, c, z, f, b...) onto ; or /
    evacuates zh (and optionally ch too, putting low-freq AEO on /!) OFF the right pinky,
    slashing RP4 from 13% down to <=7.5% / <=5.5% / <=4.5% and balancing all 4 fingers (LP4, RP4, LI4, RI4)
    while retaining G=9 full saturation (usedRows=[7,9,7]) and M=13..14/19 (STILL below Liandao M=15/21!).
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
    SOUND_KEYS_23,
    WorkerPool,
    canonicalize_state,
    memory_2323,
    state_hash,
)
from samecol_2323_d12_lib import (
    ATOM_IDX,
    ATOM_NAMES,
    EvalLedger,
    ORDINARY_INDICES,
    audit_finalists_frozen_and_v5,
    build_first_keys,
    fast_onset_score,
    load_syllable_stats,
    occupied_buckets,
)
from samecol_2323_lowrule_lib import (
    discover_globally_optimal_lowrule_partitions,
    generate_singleton_exchange_neighbors,
    load_rhyme_collision_stats,
    pen_lowrule_spec,
    perturb_lowrule,
    sat_ext_family,
    sat_lowrule_spec,
    sd_lowrule,
    two_hop_lowrule,
    _gen_rhyme_ext,
)

BATCH_A_JSON = ROOT / "research/config/toned-2323-g9-lowrule-d0-frontier.json"
SAT_JSON = ROOT / "research/config/toned-2323-g9-saturated-lowm-ckt61-v7-frontier.json"
D1_ORIG_JSON = ROOT / "research/config/toned-2323-d1-samecol-ckt61-v7-frontier.json"
OUT_BATCH_B = ROOT / "research/config/toned-2323-g9-lowrule-d1-frontier.json"
CKPT_B = CACHE / "batchB_d1_lowrule_ckpt.json"

SPECS_B: list[dict[str, Any]] = [
    # --- Line 1: D=1 G=9 r=3 (M=13/19) Ergonomics-First ---
    {"name": "d1_m13_rp45",       "d": 1, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 0.0450, "max_lower": 13, "min_buckets": 0,   "priority": 3},
    {"name": "d1_m13_rp55",       "d": 1, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 0.0550, "max_lower": 13, "min_buckets": 0,   "priority": 3},
    {"name": "d1_m13_rp75",       "d": 1, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 13, "min_buckets": 0,   "priority": 3},
    {"name": "d1_m13_all4_rp55",  "d": 1, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 0.0550, "lp_cap": 0.0905, "li_cap": 0.2295, "ri_cap": 0.2625, "max_lower": 13, "min_buckets": 0, "priority": 2},
    {"name": "d1_m13_dual_rp75",  "d": 1, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 0.0750, "lp_cap": 0.0905, "max_lower": 13, "min_buckets": 0, "priority": 2},
    {"name": "d1_m13_5col_rp55",  "d": 1, "family": "wsx4_pcol",    "g": 9, "max_merges": 4, "rp_cap": 0.0550, "max_lower": 13, "min_buckets": 0,   "priority": 2},
    {"name": "d1_m13_unr",        "d": 1, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 1.0,    "max_lower": 13, "min_buckets": 0,   "priority": 1},
    # --- Line 2: D=1 G=9 r=4 (M=14/19) Ergonomics-First ---
    {"name": "d1_m14_rp45",       "d": 1, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 0.0450, "max_lower": 14, "min_buckets": 0,   "priority": 3},
    {"name": "d1_m14_rp55",       "d": 1, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 0.0550, "max_lower": 14, "min_buckets": 0,   "priority": 3},
    {"name": "d1_m14_rp75",       "d": 1, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 14, "min_buckets": 0,   "priority": 3},
    {"name": "d1_m14_b500_rp75",  "d": 1, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 14, "min_buckets": 500, "priority": 2},
    {"name": "d1_m14_all4_rp55",  "d": 1, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 0.0550, "lp_cap": 0.0905, "li_cap": 0.2295, "ri_cap": 0.2625, "max_lower": 14, "min_buckets": 0, "priority": 3},
    {"name": "d1_m14_5col_rp55",  "d": 1, "family": "wsx4_pcol",    "g": 9, "max_merges": 4, "rp_cap": 0.0550, "max_lower": 14, "min_buckets": 0,   "priority": 2},
    {"name": "d1_m14_6col_rp75",  "d": 1, "family": "vsplit5_pcol", "g": 9, "max_merges": 4, "rp_cap": 0.0750, "max_lower": 14, "min_buckets": 0,   "priority": 2},
    {"name": "d1_m14_unr",        "d": 1, "family": "wsx4",         "g": 9, "max_merges": 4, "rp_cap": 1.0,    "max_lower": 14, "min_buckets": 0,   "priority": 1},
]
SPEC_MAP = {s["name"]: s for s in SPECS_B}

# Low-RP G=9 usedRows=[7,9,7] merges=4 templates:
# CRUCIAL: In low-RP templates, P is NEVER merged (appears only ONCE on Upper!),
# and ; / P / / are assigned to the LOWEST-frequency rhyme groups!
GK_ERGO_TEMPLATES: list[tuple[str, list[list[str]], list[int]]] = [
    # 1. wsx4_lowrp_a: Upper merges W & R (NOT P!), Lower merges B & M!
    #    Slot 8 = (P, ;, /) carries ALL 3 right-pinky final keys on the SINGLE lowest-frequency group!
    #    Slot 4 = (Q, L, Z) carries left-pinky keys on the 2nd lowest-frequency group!
    #    WAIT: wsx4_lowrp_a ALSO satisfies wsx4_pcol (5 full cols)!! Double win!
    (
        "wsx4_pcol_lowrp",
        [
            ["W", "E", "T", "Y", "Q", "R", "W", "R", "P"],
            ["S", "D", "G", "H", "L", "F", "J", "K", ";"],
            ["X", "C", "B", "N", "Z", "B", "M", "M", "/"],
        ],
        # Best -> worst slots: 5(RFB), 2(TGB), 3(YHN), 7(RKM), 6(WJM), 1(EDC), 0(WSX), 4(QLZ), 8(P;/)!
        [5, 2, 3, 7, 6, 1, 0, 4, 8],
    ),
    # 2. wsx4_lowrp_b: Upper merges R & T (index!), Lower merges B & N (index!), P;/ completely isolated on slot 8!
    (
        "wsx4_lowrp_idx",
        [
            ["W", "E", "T", "Y", "Q", "R", "R", "T", "P"],
            ["S", "D", "G", "H", "L", "F", "J", "K", ";"],
            ["X", "C", "B", "N", "Z", "B", "M", "N", "/"],
        ],
        [5, 6, 2, 3, 7, 1, 0, 4, 8],
    ),
    # 3. wsx4_split_rp: Upper merges R & W, Lower merges B & N, P is with K/M, ; is with R/B -> spreads right-pinky slightly
    (
        "wsx4_lowrp_split",
        [
            ["W", "E", "T", "Y", "Q", "R", "W", "R", "P"],
            ["S", "D", "G", "H", "L", "F", "J", ";", "K"],
            ["X", "C", "B", "N", "Z", "B", "M", "N", "/"],
        ],
        [5, 2, 3, 6, 1, 0, 7, 4, 8],
    ),
    # 4. vsplit5_pcol_lowrp (6 full cols: WSZ, EDX, RFC, TGB, YHN, P;/), Upper merges W & R (NOT P!), Lower merges B & N!
    (
        "vsplit5_pcol_lowrp",
        [
            ["W", "E", "R", "T", "Y", "P", "Q", "W", "R"],
            ["S", "D", "F", "G", "H", ";", "L", "J", "K"],
            ["Z", "X", "C", "B", "N", "/", "M", "B", "N"],
        ],
        # Best -> worst: 2(RFC), 3(TGB), 4(YHN), 8(RKN), 7(WJB), 1(EDX), 0(WSZ), 6(QLM), 5(P;/)!
        [2, 3, 4, 8, 7, 1, 0, 6, 5],
    ),
    # 5. wsx4_fast (for unr reference)
    (
        "wsx4_fast",
        [
            ["W", "E", "T", "Y", "Q", "R", "P", "R", "P"],
            ["S", "D", "G", "H", "L", "F", "K", "J", ";"],
            ["X", "C", "B", "N", "Z", "M", "/", "B", "N"],
        ],
        [7, 5, 2, 3, 1, 0, 8, 6, 4],
    ),
]


def singleton_sig(st: dict) -> tuple[int, ...]:
    pt = st["partition"]
    return tuple(sorted(i for i in range(18) if pt.count(pt[i]) == 1))


def map_partition_to_template(pt: list[int], rf: list[float], slot_order: list[int]) -> list[int]:
    g_freq = [0.0] * 9
    for r, g in enumerate(pt):
        g_freq[g] += rf[r]
    ranked = sorted(range(9), key=lambda g: g_freq[g], reverse=True)
    g2s = {g: slot_order[rank] for rank, g in enumerate(ranked)}
    return [g2s[g] for g in pt]


def discover_ergonomic_d1_onsets(stats: dict[str, Any]) -> dict[str, list[list[str]]]:
    """Systematically screen D=1 single-initial moves (moving 1 low-freq initial onto ; / or
    complementary key so zh — and for rp45/rp55 BOTH zh & ch — vacate the right pinky!).
    Returns curated diverse top onset pools per ergonomic tier.
    """
    t0 = time.monotonic()
    # All 18 ordinary movable single-letter initials (b, c, d, f, g, h, j, k, l, m, n, p, q, r, s, t, x, z)
    move_atoms = [ATOM_NAMES[i] for i in ORDINARY_INDICES]
    # Candidate destinations for moved initial (especially ; / and complementary keys)
    dst_keys_rp = [";", "/", "E", "K", "P", "S", "C", "R", "Z", "Q", "W", "F"]
    aeo_keys = ["/", ";", "C", "R", "S", "K", "P", "E", "B", "M", "N", "F", "Z", "W", "Q", "G", "D", "L"]
    sh_keys = ["E", "C", "S", "K", "R", "P", "F", "Z", "W", "Q"]

    all_scored: list[tuple[dict[str, float], list[str], str]] = []
    seen: set[tuple[str, ...]] = set()

    for atom in move_atoms:
        orig_k = atom.upper()
        for dst in dst_keys_rp:
            if dst == orig_k:
                continue
            # Pattern A: zh takes vacated orig_k (evacuating zh off right pinky!)
            for ch in ("/", ";", "E", "C", "K", "S", "R", "P", "Q", "W", "Z", "F"):
                for sh in ("E", "/", ";", orig_k) if ch != "E" else ("/", ";", "S", "C", "K", "R", "F", "W"):
                    if sh == orig_k and sh != "E":
                        continue
                    for aeo in ("/", ";", "C", "R", "S", "K", "P", "Z", "W", "M", "B", "F"):
                        fk = build_first_keys({atom: dst}, zh=orig_k, ch=ch, sh=sh, aeo=aeo)
                        t = tuple(fk)
                        if t in seen:
                            continue
                        seen.add(t)
                        sc = fast_onset_score(fk, stats)
                        all_scored.append((sc, fk, f"{atom}>{dst}|zh={orig_k}"))

            # Pattern B: ch takes vacated orig_k, zh takes E or another non-pinky key!
            for zh in ("E", "C", "K", "S", "R", "P", "F", "Z", ";", "/"):
                if zh == orig_k:
                    continue
                sh = "E" if zh != "E" else "S"
                for aeo in ("/", ";", "C", "R", "S", "K", "P"):
                    fk = build_first_keys({atom: dst}, zh=zh, ch=orig_k, sh=sh, aeo=aeo)
                    t = tuple(fk)
                    if t in seen:
                        continue
                    seen.add(t)
                    sc = fast_onset_score(fk, stats)
                    all_scored.append((sc, fk, f"{atom}>{dst}|ch={orig_k}"))

            # Pattern C: unrestricted speed moves (e.g. b>K, k>;, s>/, etc. where zh/ch can sit on ; /)
            if dst not in (";", "/"):
                for zh, ch in ((";", "/"), ("/", ";")):
                    for aeo in ("C", "R", "P", "K", "S", orig_k):
                        fk = build_first_keys({atom: dst}, zh=zh, ch=ch, sh="E", aeo=aeo)
                        t = tuple(fk)
                        if t in seen:
                            continue
                        seen.add(t)
                        sc = fast_onset_score(fk, stats)
                        all_scored.append((sc, fk, f"{atom}>{dst}|unr"))

    def pick_diverse(filter_fn, score_fn, k: int) -> list[list[str]]:
        cand = [(score_fn(sc), fk, tag) for sc, fk, tag in all_scored if filter_fn(sc, fk)]
        cand.sort(key=lambda x: x[0])
        out: list[list[str]] = []
        by_mv: dict[str, int] = {}
        for _, fk, tag in cand:
            mv = tag.split("|")[0]
            if by_mv.get(mv, 0) >= 2:
                continue
            by_mv[mv] = by_mv.get(mv, 0) + 1
            out.append(fk)
            if len(out) >= k:
                break
        return out

    # Note: rp_init is ONLY initial-key share (~50% of 2-keystroke base); final-key RP adds ~1.5%-2.5%
    # So for total RP4 <= 4.5%, we want rp_init <= 0.038 (zh & ch BOTH off ; / !!)
    # For total RP4 <= 5.5%, we want rp_init <= 0.055
    # For total RP4 <= 7.5%, we want rp_init <= 0.088 (zh off ; /, ch can stay on / or ;!)
    pools = {
        "rp45": pick_diverse(
            lambda sc, fk: sc["rp_init"] <= 0.042 and fk[25] not in (";", "/", "P") and fk[2] not in (";", "/", "P"),
            lambda sc: sc["coll"] + 0.015 * (23.0 - sc["used_keys"]) + 0.25 * max(0.0, sc["lp_init"] - 0.085) + 0.25 * max(0.0, sc["li_init"] - 0.215) + 0.25 * max(0.0, sc["ri_init"] - 0.245),
            k=22,
        ),
        "rp55": pick_diverse(
            lambda sc, fk: sc["rp_init"] <= 0.058 and fk[25] not in (";", "/", "P"),
            lambda sc: sc["coll"] + 0.012 * (23.0 - sc["used_keys"]) + 0.20 * max(0.0, sc["lp_init"] - 0.085) + 0.20 * max(0.0, sc["li_init"] - 0.215) + 0.20 * max(0.0, sc["ri_init"] - 0.245),
            k=22,
        ),
        "rp75": pick_diverse(
            lambda sc, fk: sc["rp_init"] <= 0.090 and fk[25] not in (";", "/", "P"),
            lambda sc: sc["coll"] + 0.012 * (23.0 - sc["used_keys"]) + 0.15 * max(0.0, sc["lp_init"] - 0.085) + 0.15 * max(0.0, sc["li_init"] - 0.220),
            k=24,
        ),
        "unr": pick_diverse(
            lambda sc, fk: sc["used_keys"] >= 22.0,
            lambda sc: sc["coll"] + 0.010 * (23.0 - sc["used_keys"]),
            k=12,
        ),
    }

    # ALSO inject ALL battle-tested D=1 onsets from prior D=1 frontier (even if their original rhyme was G=8!)
    if D1_ORIG_JSON.exists():
        d1_data = json.loads(D1_ORIG_JSON.read_text(encoding="utf8"))
        for fin in d1_data.get("finalists", []):
            fk = fin["state"]["firstKeys"]
            trs = " ".join(fin.get("tracks", []))
            if "rp45" in trs or "dual" in trs or "all4" in trs:
                if fk not in pools["rp45"]:
                    pools["rp45"].insert(0, fk)
            if "rp55" in trs or "all4" in trs or "rp45" in trs:
                if fk not in pools["rp55"]:
                    pools["rp55"].insert(0, fk)
            if "rp75" in trs or "rp55" in trs:
                if fk not in pools["rp75"]:
                    pools["rp75"].insert(0, fk)
            if "unr" in trs:
                if fk not in pools["unr"]:
                    pools["unr"].insert(0, fk)
    print(
        f"Screened {len(all_scored)} D=1 onsets in {time.monotonic()-t0:.2f}s -> pools: "
        + ", ".join(f"{k}:{len(v)}" for k, v in pools.items()),
        flush=True,
    )
    return pools


def build_batchB_seeds(stats: dict[str, Any], rstats: dict[str, Any], rng: random.Random, smoke: bool = False) -> list[tuple[dict, str]]:
    seeds: list[tuple[dict, str]] = []
    rf = rstats["rootFreq"]
    onset_pools = discover_ergonomic_d1_onsets(stats)

    # 1. Load existing D=1 G=9 low-rule finalists from SAT_JSON & D1_ORIG_JSON (if G=9)
    for fn, tag in ((SAT_JSON, "prior_sat"), (D1_ORIG_JSON, "prior_d1")):
        if fn.exists():
            data = json.loads(fn.read_text(encoding="utf8"))
            for fin in data.get("finalists", []):
                m = fin["memory"]
                if m["D"] == 1 and m["g"] == 9 and m["usedRows"] == [7, 9, 7]:
                    seeds.append((fin["state"], f"{tag}:{fin['hash']}"))

    # 2. Extract top r=3 and r=4 partitions from Batch A champions + global pre-screener!
    r3_parts: list[list[int]] = []
    r4_parts: list[list[int]] = []
    if BATCH_A_JSON.exists():
        da = json.loads(BATCH_A_JSON.read_text(encoding="utf8"))
        for fin in da.get("finalists", []):
            m = fin["memory"]
            pt = fin["state"]["partition"]
            if m["rules"] <= 3 and pt not in r3_parts:
                r3_parts.append(pt)
            elif m["rules"] == 4 and pt not in r4_parts:
                r4_parts.append(pt)
            # Also graft D=1 ergonomic onsets DIRECTLY onto Batch A's optimized groupKeys!
            tier_list = [("rp45", 4), ("rp55", 4), ("rp75", 5), ("unr", 2)] if not smoke else [("rp45", 1), ("rp55", 1), ("rp75", 1), ("unr", 1)]
            for tname, cnt in tier_list:
                for fk in onset_pools[tname][:cnt]:
                    st = canonicalize_state({"firstKeys": list(fk), "groupKeys": [list(r) for r in fin["state"]["groupKeys"]], "partition": list(pt)})
                    if memory_2323(st)["D"] == 1 and memory_2323(st)["usedRows"] == [7, 9, 7]:
                        seeds.append((st, f"xferA_{tname}_{fin['hash'][:6]}"))

    # Add globally optimal low-collision r=3 & r=4 partitions mapped to LOW-RP templates!
    n_trials = 3000 if smoke else 16000
    top_k = 4 if smoke else 24
    glob_r3 = [pt for _, _, pt in discover_globally_optimal_lowrule_partitions(rstats, 9, 3, n_trials=n_trials, top_k=top_k, seed=2026122221)]
    glob_r4 = [pt for _, _, pt in discover_globally_optimal_lowrule_partitions(rstats, 9, 4, n_trials=n_trials, top_k=top_k, seed=2026122222)]

    all_r3 = (r3_parts[:6] + glob_r3)[: (4 if smoke else 24)]
    all_r4 = (r4_parts[:6] + glob_r4)[: (4 if smoke else 24)]

    # Pair low-RP templates x ergonomic D=1 onsets x r=3 / r=4 partitions
    for label, parts in (("r3", all_r3), ("r4", all_r4)):
        for p_idx, pt in enumerate(parts):
            # Low-RP templates (wsx4_pcol_lowrp, wsx4_lowrp_idx, wsx4_lowrp_split, vsplit5_pcol_lowrp)
            tmpls = GK_ERGO_TEMPLATES[:4] if p_idx < (2 if smoke else 10) else GK_ERGO_TEMPLATES[:2]
            for tname, gk, slot_ord in tmpls:
                pt_al = map_partition_to_template(pt, rf, slot_ord)
                if tname == "vsplit5_pcol_lowrp":
                    tier_cnts = [("rp75", 1 if smoke else 4), ("rp55", 1 if smoke else 2)]
                else:
                    tier_cnts = [
                        ("rp45", 1 if smoke else (5 if p_idx < 6 else 2)),
                        ("rp55", 1 if smoke else (5 if p_idx < 6 else 2)),
                        ("rp75", 1 if smoke else (5 if p_idx < 6 else 2)),
                    ]
                for tier, cnt in tier_cnts:
                    for fk in onset_pools[tier][:cnt]:
                        st = canonicalize_state({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": pt_al})
                        m = memory_2323(st)
                        if m["valid"] and m["D"] == 1 and m["usedRows"] == [7, 9, 7]:
                            seeds.append((st, f"ergo_{label}_{tname}_{tier}_{p_idx}"))

            # Unrestricted template for top-6 partitions
            if p_idx < (2 if smoke else 6):
                tname, gk, slot_ord = GK_ERGO_TEMPLATES[4]
                pt_al = map_partition_to_template(pt, rf, slot_ord)
                for fk in onset_pools["unr"][: (1 if smoke else 3)]:
                    st = canonicalize_state({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": pt_al})
                    m = memory_2323(st)
                    if m["valid"] and m["D"] == 1 and m["usedRows"] == [7, 9, 7]:
                        seeds.append((st, f"unr_{label}_{p_idx}"))

    # Deduplicate
    dedup: dict[str, tuple[dict, str]] = {}
    for st, tag in seeds:
        st_c = canonicalize_state(st)
        h = state_hash(st_c)
        if h not in dedup:
            dedup[h] = (st_c, tag)
    return list(dedup.values())


def soft_rule_tunnel_d1(ledger: EvalLedger, start_rec: dict, sp: dict, stats: dict, deadline: float, beam_width: int = 7) -> dict:
    triples = stats["sylTriples"]
    target_lower = sp["max_lower"]
    best = start_rec

    nbs1 = _gen_rhyme_ext(start_rec["state"], sp["family"], sp["max_merges"])
    r_plus1 = [
        st for st in nbs1
        if (m := memory_2323(st))["valid"] and m["D"] == 1 and m["usedRows"] == [7, 9, 7] and m["lower"] == target_lower + 1
    ]
    if not r_plus1 or time.monotonic() >= deadline:
        return best

    r1_recs = ledger.eval_batch([(st, f"b_tun_up:{sp['name']}") for st in r_plus1])
    sp_relax = {**sp, "max_lower": target_lower + 1}
    r1_recs.sort(key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp_relax, triples) else pen_lowrule_spec(r, sp_relax, triples))
    stones = r1_recs[:beam_width]

    snap_cands: dict[str, dict] = {}
    for stone in stones:
        if time.monotonic() >= deadline:
            break
        nbs2 = _gen_rhyme_ext(stone["state"], sp["family"], sp["max_merges"], max_lower=target_lower, require_797=True)
        nbs2.extend(generate_singleton_exchange_neighbors(stone["state"], sp["family"], sp["max_merges"], target_lower, 1))
        for st in nbs2:
            h = state_hash(st)
            if h != start_rec["hash"] and h not in snap_cands:
                snap_cands[h] = st

    if not snap_cands or time.monotonic() >= deadline:
        return best

    snap_recs = ledger.eval_batch([(st, f"b_tun_dn:{sp['name']}") for st in list(snap_cands.values())[:420]])
    snap_recs.sort(key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp, triples) else pen_lowrule_spec(r, sp, triples))
    chosen: list[dict] = []
    seen_sig = {singleton_sig(start_rec["state"])}
    for r in snap_recs:
        sig = singleton_sig(r["state"])
        if sig not in seen_sig or len(chosen) == 0:
            chosen.append(r)
            seen_sig.add(sig)
        if len(chosen) >= 2:
            break

    for ch in chosen:
        if time.monotonic() >= deadline:
            break
        res, _ = sd_lowrule(ledger, ch, sp, stats, deadline, max_rounds=14, max_alt_onset=45)
        if sat_lowrule_spec(res, sp, triples) and res["score1x"] < best["score1x"] - 1e-7:
            print(
                f"    [SOFT-RULE TUNNEL WIN!] {sp['name']}: {best['score1x']:.6f} -> {res['score1x']:.6f} (B={occupied_buckets(res['state'], triples)}, RP4={100*res['ergonomics']['rpPeak4']:.2f}%)",
                flush=True,
            )
            best = res
    return best


def save_ckpt(bests: dict[str, dict], closed: dict[str, bool], ledger: EvalLedger, stage: str, elapsed: float):
    payload = {
        "stage": stage,
        "elapsedSeconds": round(elapsed, 1),
        "totalEvaluated": ledger.new_evals,
        "tracks": {
            nm: {
                "hash": r["hash"],
                "score1x": r["score1x"],
                "buckets": r.get("buckets"),
                "memory": r["memory"],
                "ergonomics": r["ergonomics"],
                "closed": closed.get(nm, False),
                "state": r["state"],
            }
            for nm, r in bests.items()
        },
    }
    CKPT_B.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=135.0)
    parser.add_argument("--workers", type=int, default=14)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()

    t0 = time.monotonic()
    total_s = args.budget_minutes * 60.0
    dl_mstart = t0 + total_s * 0.56
    dl_tunnel = t0 + total_s * 0.78
    dl_2hop = t0 + total_s * 0.94

    rng = random.Random(2026122220)
    stats = load_syllable_stats()
    triples = stats["sylTriples"]
    rstats = load_rhyme_collision_stats()

    seeds = build_batchB_seeds(stats, rstats, rng, smoke=args.smoke)
    print(
        f"=== Batch B: D=1 G=9 Low-Rule (M=13/19 & M=14/19) ERGONOMICS-FIRST Push | budget={args.budget_minutes:.1f}m | workers={args.workers} | seeds={len(seeds)} ===",
        flush=True,
    )

    pool = WorkerPool(n_workers=args.workers)
    ledger = EvalLedger(pool)
    bests: dict[str, dict] = {}
    closed: dict[str, bool] = {}

    def absorb(recs: list[dict]):
        for r in recs:
            if "buckets" not in r:
                r["buckets"] = occupied_buckets(r["state"], triples)
            for sp in SPECS_B:
                if sat_lowrule_spec(r, sp, triples):
                    nm = sp["name"]
                    if nm not in bests or r["score1x"] < bests[nm]["score1x"] - 1e-7:
                        bests[nm] = r
                        closed[nm] = False

    def print_board(title: str):
        print(f"\n--- {title} (evals={ledger.new_evals}, t={time.monotonic()-t0:.1f}s) ---", flush=True)
        for sp in SPECS_B:
            nm = sp["name"]
            if nm in bests:
                r = bests[nm]
                m, e = r["memory"], r["ergonomics"]
                cflag = "[C]" if closed.get(nm) else "   "
                print(
                    f"  {nm:16s} {r['hash'][:8]} M={m['lower']:2d}/{m['guard']:2d} B={r['buckets']:3d}/529 1x={r['score1x']:.6f} LP4={100*e['lpPeak4']:4.2f}% RP4={100*e['rpPeak4']:4.2f}% LI4={100*e['liPeak4']:4.2f}% RI4={100*e['riPeak4']:4.2f}% {cflag}",
                    flush=True,
                )
            else:
                print(f"  {nm:16s} (none yet)", flush=True)

    try:
        # ===== Stage B1: Broad Ergonomic D=1 Onset x Low-RP Template x Low-Rule Basin Scan =====
        recs = ledger.eval_batch(seeds)
        absorb(recs)
        print_board("After Stage B1 (Ergonomic D=1 Scan)")
        save_ckpt(bests, closed, ledger, "B1", time.monotonic() - t0)

        # ===== Stage B2: Multi-start sd_lowrule across diverse ONSET + SINGLETON basins =====
        print(f"\n[Stage B2] Multi-start sd_lowrule across ergonomic D=1 tracks...", flush=True)
        mstart_counts = {
            "d1_m14_rp55": 1 if args.smoke else 4,
            "d1_m14_rp75": 1 if args.smoke else 4,
            "d1_m14_rp45": 1 if args.smoke else 4,
            "d1_m14_all4_rp55": 1 if args.smoke else 3,
            "d1_m13_rp55": 1 if args.smoke else 4,
            "d1_m13_rp75": 1 if args.smoke else 4,
            "d1_m13_rp45": 1 if args.smoke else 4,
            "d1_m13_all4_rp55": 1 if args.smoke else 3,
            "d1_m14_b500_rp75": 1 if args.smoke else 2,
            "d1_m13_dual_rp75": 1 if args.smoke else 2,
            "d1_m14_5col_rp55": 1 if args.smoke else 2,
            "d1_m13_5col_rp55": 1 if args.smoke else 2,
            "d1_m14_6col_rp75": 1 if args.smoke else 2,
            "d1_m14_unr": 1 if args.smoke else 2,
            "d1_m13_unr": 1 if args.smoke else 2,
        }
        rem_w = sum(mstart_counts.values())
        for nm, k_starts in mstart_counts.items():
            sp = SPEC_MAP[nm]
            rem_s = dl_mstart - time.monotonic()
            if rem_s <= 5.0:
                break
            alloc_s = rem_s * (k_starts / max(1, rem_w))
            rem_w -= k_starts

            cands = [
                r for r in ledger.records.values()
                if r["memory"]["D"] == 1 and r["memory"]["g"] == 9 and r["memory"]["usedRows"] == [7, 9, 7]
                and sat_ext_family(r["state"], sp["family"])
            ]
            cands.sort(key=lambda r: r["score1x"] if sat_lowrule_spec(r, sp, triples) else pen_lowrule_spec(r, sp, triples))
            picked: list[dict] = []
            seen_key: set[tuple[Any, ...]] = set()
            for r in cands:
                # Diversify across moved-initial + zh/ch placement AND singleton basin!
                fk = r["state"]["firstKeys"]
                key = (tuple(fk[i] for i in ORDINARY_INDICES if fk[i] != ATOM_NAMES[i].upper()), fk[25], fk[2], singleton_sig(r["state"])[:3])
                if key not in seen_key:
                    picked.append(r)
                    seen_key.add(key)
                if len(picked) >= k_starts:
                    break
            if nm in bests and all(p["hash"] != bests[nm]["hash"] for p in picked):
                picked.insert(0, bests[nm])
                picked = picked[:k_starts]

            per_start = alloc_s / max(1, len(picked))
            for idx, st_rec in enumerate(picked):
                if time.monotonic() >= dl_mstart:
                    break
                res, cl = sd_lowrule(ledger, st_rec, sp, stats, min(dl_mstart, time.monotonic() + per_start), max_rounds=22, max_alt_onset=45)
                absorb([res])
                print(
                    f"  [B2] {nm:16s} #{idx+1}: {st_rec['score1x']:.6f} -> {res['score1x']:.6f} (B={res.get('buckets')}, M={res['memory']['lower']}/{res['memory']['guard']}, LP4={100*res['ergonomics']['lpPeak4']:.2f}%, RP4={100*res['ergonomics']['rpPeak4']:.2f}%, cl1={cl})",
                    flush=True,
                )

        absorb(list(ledger.records.values()))
        print_board("After Stage B2 (Multi-Start sd_lowrule)")
        save_ckpt(bests, closed, ledger, "B2", time.monotonic() - t0)

        # ===== Stage B3: Soft-Rule Tunneling + Multi-Kick ILS on Ergonomic Flagships =====
        print(f"\n[Stage B3] Soft-rule tunneling + ILS on D=1 ergonomic flagships...", flush=True)
        ordered = sorted(SPECS_B, key=lambda s: s["priority"], reverse=True)
        rem_p = sum(s["priority"] for s in ordered)
        for sp in ordered:
            nm = sp["name"]
            if nm not in bests:
                rem_p -= sp["priority"]
                continue
            rem_s = dl_tunnel - time.monotonic()
            if rem_s <= 5.0:
                break
            alloc_s = rem_s * (sp["priority"] / max(1, rem_p))
            rem_p -= sp["priority"]
            tr_dl = min(dl_tunnel, time.monotonic() + alloc_s)

            res_t = soft_rule_tunnel_d1(ledger, bests[nm], sp, stats, min(tr_dl, time.monotonic() + alloc_s * 0.55), beam_width=2 if args.smoke else 7)
            absorb([res_t])

            kicks = 0
            while time.monotonic() < tr_dl - 2.0 and kicks < (1 if args.smoke else 3):
                kicks += 1
                kicked = perturb_lowrule(bests[nm]["state"], sp["family"], sp["max_merges"], sp["max_lower"], 1, rng, kicks=2 + (kicks % 2))
                kr = ledger.eval_batch([(kicked, f"b_ils:{nm}")])[0]
                ri, _ = sd_lowrule(ledger, kr, sp, stats, tr_dl, max_rounds=12, max_alt_onset=35)
                absorb([ri])
            r = bests[nm]
            print(f"  [B3] {nm:16s}: best={r['score1x']:.6f} B={r['buckets']} LP4={100*r['ergonomics']['lpPeak4']:.2f}% RP4={100*r['ergonomics']['rpPeak4']:.2f}% ({kicks} kicks)", flush=True)

        absorb(list(ledger.records.values()))
        print_board("After Stage B3 (Tunneling + ILS)")
        save_ckpt(bests, closed, ledger, "B3", time.monotonic() - t0)

        # ===== Stage B4: Exhaustive 2-hop + singleton_exchange + dual_rewire closure =====
        print(f"\n[Stage B4] Exhaustive two_hop_lowrule closure on D=1 champions...", flush=True)
        rem_p = sum(s["priority"] for s in ordered if s["name"] in bests)
        for sp in ordered:
            nm = sp["name"]
            if nm not in bests:
                continue
            rem_s = dl_2hop - time.monotonic()
            if rem_s <= 4.0:
                break
            alloc_s = rem_s * (sp["priority"] / max(1, rem_p))
            rem_p -= sp["priority"]
            before = bests[nm]["score1x"]
            cur, is_cl, n_imp = two_hop_lowrule(ledger, bests[nm], sp, stats, min(dl_2hop, time.monotonic() + alloc_s), top_k_near=12 if args.smoke else 24)
            absorb([cur])
            if cur["hash"] == bests[nm]["hash"] and is_cl:
                closed[nm] = True
            print(f"  [B4] {nm:16s}: {before:.6f} -> {bests[nm]['score1x']:.6f} (imp={n_imp}, closed={closed.get(nm, False)}, B={bests[nm]['buckets']})", flush=True)

        absorb(list(ledger.records.values()))
        print_board("FINAL Batch B Board (before frozen+v5 audit)")
    finally:
        pool.close()

    if args.smoke:
        print(f"\n[SMOKE TEST PASSED] totalEvaluated={ledger.new_evals}, elapsed={time.monotonic()-t0:.1f}s", flush=True)
        return

    print("\n[Audit] Verifying ALL Batch B finalists on frozen (e37cbcfe) + latest local upstream v5...", flush=True)
    finalist_map: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in SPECS_B:
        nm = sp["name"]
        if nm not in bests:
            continue
        r = bests[nm]
        h = r["hash"]
        if h not in finalist_map:
            finalist_map[h] = ([], r, False)
        labels, rec0, cl0 = finalist_map[h]
        labels.append(nm)
        finalist_map[h] = (labels, rec0, cl0 or closed.get(nm, False))

    liandao, audited_entries = audit_finalists_frozen_and_v5(finalist_map, triples, n_workers=min(args.workers, 10))
    out = {
        "version": "toned-2323-g9-lowrule-d1-batchB-ckt61-v7-v1",
        "contract": {
            "capacity": [23, 23],
            "soundKeys": "BCDEFGHJKLMNPQRSTWXYZ;/",
            "auxiliaryKeySet": "AVUIO",
            "shapeKeysByMeaning": "AVUIO",
            "toneKeysByTone": "IVUAO",
            "toneDigitsByShapeMeaning": "42310",
            "toneRegions": {"tone4_upper": "QWERTYP", "tone23_home": "SDFGHJKL;", "tone15_lower": "ZXCBNM/"},
            "usedRows": [7, 9, 7],
            "wordAuxiliaryPolicy": {"word2": "21", "word3": "231", "word4": "14"},
            "ckt61Version": "ckt61-progressive-annealing-v7-pair-merge",
            "profile": "21x21-toned",
        },
        "baselineLiandao": liandao,
        "totalEvaluated": ledger.new_evals,
        "elapsedSeconds": round(time.monotonic() - t0, 1),
        "finalists": audited_entries,
    }
    OUT_BATCH_B.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf8")
    print(f"\nSaved {OUT_BATCH_B} ({len(out['finalists'])} unique finalists, {ledger.new_evals} evals, {(time.monotonic()-t0)/60:.1f}m)!", flush=True)


if __name__ == "__main__":
    main()
