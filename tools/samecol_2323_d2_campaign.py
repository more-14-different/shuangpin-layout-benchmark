"""Phase 2 (Batch 2): Comprehensive D=2 (2 ordinary initials moved, wy=0, carriers=1)
23x23 same-column-same-rhyme CKT 6.1 v7 discovery, multi-tier joint optimization,
exhaustive 1-hop closure, and latest upstream v5 sensitivity verification.

Incorporates all Inspection #1 adaptations:
  - All 5 D=2 onset topologies (k+p, k+other, p+other, non-k/p pairs, 2-swaps & 3-cycles)
  - Light-LP (Q/Z light-rhyme) scaffolds for dual-pinky (LP4 <= 8.2%, RP4 <= 5.0%)
  - Strict all-4-finger rp45 track (LP4 <= 9.05%, RP4 <= 4.5%, LI4 <= 22.8%, RI4 <= 25.8%)
  - Expanded Stage 2C closure budget (35%) prioritizing all core tracks
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2323_common import (
    ATOM_IDX,
    ATOM_NAMES,
    CACHE,
    COLUMN_FAMILIES_23,
    ORDINARY_INDICES,
    SOUND_KEYS_23,
    WorkerPool,
    canonicalize_state,
    format_layout_diagram,
    memory_2323,
    state_hash,
)
from samecol_2323_d12_lib import (
    ORDINARY_NAMES,
    TRACK_MAP,
    TRACK_SPECS,
    EvalLedger,
    audit_finalists_frozen_and_v5,
    build_first_keys,
    fast_onset_score,
    load_syllable_stats,
    onset_moves,
    onset_summary,
    penalized_objective,
    perturb_state,
    satisfies_family,
    satisfies_track,
    steepest_descent_joint,
)

CKPT_PATH = CACHE / "d2_phase2_ckpt.json"
OUT_JSON = ROOT / "research/config/toned-2323-d2-samecol-ckt61-v7-frontier.json"


def generate_stratified_d2_onsets(stats: dict[str, Any], target_total: int = 1800) -> list[tuple[list[str], str]]:
    """Fast-score structured D=2 onset skeletons across ALL 5 topological families:
      A) k + p dual moves (including Liandao-like k>S,p>C and k>;,p>C)
      B) k + {s,c,f,r,q,z,m,n,d,b,l,j,t,x} dual moves (offload + merge-free)
      C) p + {s,c,f,r,q,z,m,n,d,b,l,j} dual moves (right-pinky offload + 2nd move)
      D) non-k, non-p low-frequency pairs (f/s/c/r/q/z/d/b/l/m/n)
      E) 2-swaps (a<->b) and 3-cycles (a->b->c)
    """
    t0 = time.monotonic()
    # Build candidate (a1, dst1, a2, dst2, family_tag) pair moves
    pair_specs: list[tuple[str, str, str, str, str]] = []
    seen_mv: set[tuple[tuple[str, str], ...]] = set()

    def add_pair(a1: str, d1: str, a2: str, d2: str, ftag: str):
        if a1 == a2 or d1 == a1.upper() or d2 == a2.upper():
            return
        mv_sig = tuple(sorted(((a1, d1), (a2, d2))))
        if mv_sig in seen_mv:
            return
        seen_mv.add(mv_sig)
        pair_specs.append((a1, d1, a2, d2, ftag))

    low_freq_atoms = ["f", "s", "c", "p", "k", "r", "q", "l", "j", "m", "n", "z", "d", "b"]
    best_targets_for = {
        "k": [";", "/", "S", "C", "R", "F", "P", "N", "Q", "M", "L"],
        "p": ["C", "S", "F", "R", "B", "M", "N", ";", "/", "K", "Q", "X", "Z"],
        "s": ["/", ";", "C", "R", "K", "F", "P", "Q", "Z"],
        "c": ["/", ";", "S", "F", "R", "Z", "P", "Q", "K"],
        "f": [";", "/", "Q", "C", "S", "J", "K", "R", "N", "P"],
        "r": [";", "/", "S", "C", "Q", "M", "N", "F", "L"],
        "q": ["F", "R", "S", "C", ";", "/", "J", "K", "P"],
        "z": ["C", "S", "R", ";", "/", "F", "K", "P"],
        "d": [";", "/", "K", "S", "C"],
        "b": ["/", ";", "P", "S", "C"],
        "l": [";", "/", "R", "K", "S"],
        "m": [";", "/", "R", "K", "P"],
        "n": [";", "/", "K", "R", "F"],
        "j": [";", "/", "F", "Q", "X"],
    }

    # Family A: k + p (exhaustive over top targets!)
    for dk in best_targets_for["k"]:
        for dp in best_targets_for["p"]:
            add_pair("k", dk, "p", dp, "kp")

    # Family B: k + other (all 13 other low/mid atoms)
    for other in ["s", "c", "f", "r", "q", "z", "l", "m", "n", "d", "b", "j"]:
        for dk in [";", "/", "S", "C", "R", "F"]:
            for do in best_targets_for[other][:6]:
                add_pair("k", dk, other, do, f"k_{other}")

    # Family C: p + other (right-pinky offload + 2nd move!)
    for other in ["s", "c", "f", "r", "q", "z", "d", "b", "l", "m", "n"]:
        for dp in ["C", "S", "F", "R", "B", "Q", ";", "/"]:
            for do in best_targets_for[other][:5]:
                add_pair("p", dp, other, do, f"p_{other}")

    # Family D: non-k, non-p high-value pairs (especially f/s/c/r/q/z/d/b!)
    non_kp = ["f", "s", "c", "r", "q", "z", "d", "b", "l"]
    for i, a1 in enumerate(non_kp):
        for a2 in non_kp[i + 1 :]:
            for d1 in best_targets_for[a1][:4]:
                for d2 in best_targets_for[a2][:4]:
                    add_pair(a1, d1, a2, d2, f"nkp_{a1}{a2}")

    # Family E: 2-swaps (a<->b) among all pairs of low_freq_atoms
    for i, a1 in enumerate(low_freq_atoms):
        for a2 in low_freq_atoms[i + 1 :]:
            add_pair(a1, a2.upper(), a2, a1.upper(), "swap2")

    print(f"Generated {len(pair_specs)} distinct D=2 ordinary-move pairs across 5 topologies.", flush=True)

    # For each pair move, fast-score smart (zh, ch, sh, AEO) assignments!
    all_cands: list[tuple[float, dict[str, float], list[str], str]] = []
    seen_fk: set[tuple[str, ...]] = set()
    total_scored = 0

    for a1, d1, a2, d2, ftag in pair_specs:
        mv = {a1: d1, a2: d2}
        h1, h2 = a1.upper(), a2.upper()
        # Free keys: {E, ;, /, h1, h2} minus {d1, d2}
        free_keys = [k for k in ("E", ";", "/", h1, h2) if k not in (d1, d2)]
        # Keep candidate pools tight & high-signal
        zh_pool = list(dict.fromkeys(free_keys + ["K", "R", "S", "C"]))[:6]
        ch_pool = list(dict.fromkeys(free_keys + ["S", "C", "R", "P", "K"]))[:6]
        sh_pool = list(dict.fromkeys(["E"] + free_keys))[:4]
        aeo_pool = list(dict.fromkeys(free_keys + ["C", "R", "Q", "P", "S"]))[:6]

        local_best: list[tuple[float, dict[str, float], list[str]]] = []
        for sh in sh_pool:
            for zh in zh_pool:
                if zh == sh:
                    continue
                for ch in ch_pool:
                    if ch == sh or ch == zh:
                        continue
                    for aeo in aeo_pool:
                        if aeo == sh or aeo == zh or aeo == ch:
                            continue
                        fk = build_first_keys(mv, zh, ch, sh, aeo)
                        tfk = tuple(fk)
                        if tfk in seen_fk:
                            continue
                        seen_fk.add(tfk)
                        total_scored += 1
                        sc = fast_onset_score(fk, stats)
                        proxy = sc["coll"] + 0.002 * (23.0 - sc["used_keys"])
                        local_best.append((proxy, sc, fk))
        if not local_best:
            continue
        local_best.sort(key=lambda x: x[0])
        picked = local_best[:1]
        low_rp = [x for x in local_best if x[1]["rp_init"] <= 0.025][:1]
        low_lp = [x for x in local_best if x[1]["lp_init"] <= 0.040 and x[1]["rp_init"] <= 0.030][:1]
        tag_s = f"{ftag}:{a1}>{d1},{a2}>{d2}"
        for item in picked + low_rp + low_lp:
            all_cands.append((item[0], item[1], item[2], tag_s))

    # Deduplicate
    uniq: dict[tuple[str, ...], tuple[float, dict[str, float], list[str], str]] = {}
    for item in all_cands:
        t = tuple(item[2])
        if t not in uniq or item[0] < uniq[t][0]:
            uniq[t] = item
    cands = list(uniq.values())
    print(f"Pre-scored {total_scored} unique D=2 onset skeletons -> {len(cands)} shortlisted in {time.monotonic()-t0:.2f}s", flush=True)

    # Stratify into target_total maximally diverse D=2 skeletons!
    selected: dict[tuple[str, ...], tuple[list[str], str]] = {}

    def add_top(filtered: list, limit: int, label: str, sort_key=None, max_per_pair: int = 3):
        arr = sorted(filtered, key=sort_key or (lambda x: x[0]))
        pair_cnt: dict[str, int] = defaultdict(int)
        cnt = 0
        for _, _, fk, tag in arr:
            t = tuple(fk)
            if t in selected:
                continue
            pkey = tag.split(":")[-1]
            if pair_cnt[pkey] >= max_per_pair:
                continue
            pair_cnt[pkey] += 1
            selected[t] = (fk, f"{label}:{tag}")
            cnt += 1
            if cnt >= limit:
                break

    # 1. Explicit Liandao-heritage k+p family (all RP levels!)
    kp_cands = [c for c in cands if c[3].startswith("kp:")]
    add_top([c for c in kp_cands if c[1]["rp_init"] <= 0.025], 160, "kp_rp45", max_per_pair=2)
    add_top([c for c in kp_cands if 0.025 < c[1]["rp_init"] <= 0.050], 100, "kp_rp55", max_per_pair=2)
    add_top(kp_cands, 80, "kp_any", max_per_pair=2)

    # 2. k + other (s/c/f/r/q/z/...) across RP tiers
    ko_cands = [c for c in cands if c[3].startswith("k_")]
    add_top([c for c in ko_cands if c[1]["rp_init"] <= 0.025], 180, "ko_rp45", max_per_pair=2)
    add_top([c for c in ko_cands if 0.025 < c[1]["rp_init"] <= 0.050], 160, "ko_rp55", max_per_pair=2)
    add_top([c for c in ko_cands if 0.050 < c[1]["rp_init"] <= 0.080], 120, "ko_rp75", max_per_pair=2)
    add_top(ko_cands, 120, "ko_unr", max_per_pair=2)

    # 3. p + other (right-pinky offload + 2nd move)
    po_cands = [c for c in cands if c[3].startswith("p_")]
    add_top([c for c in po_cands if c[1]["rp_init"] <= 0.020], 140, "po_rp45", max_per_pair=2)
    add_top([c for c in po_cands if 0.020 < c[1]["rp_init"] <= 0.050], 120, "po_rp55", max_per_pair=2)
    add_top(po_cands, 80, "po_any", max_per_pair=2)

    # 4. Dual-pinky offload (LP4 <= 8.2% & RP4 <= 5.0%: q/z + p or q/z + k/s/f!)
    add_top(
        [c for c in cands if c[1]["lp_init"] <= 0.038 and c[1]["rp_init"] <= 0.028],
        180,
        "dual_pinky",
        sort_key=lambda x: x[0] + 0.35 * x[1]["lp_init"] + 0.25 * x[1]["rp_init"],
        max_per_pair=2,
    )

    # 5. Non-k, non-p pairs & 2-swaps (anti-tunnel-vision!)
    add_top([c for c in cands if c[3].startswith("nkp_") and c[1]["rp_init"] <= 0.030], 120, "nkp_lowrp", max_per_pair=2)
    add_top([c for c in cands if c[3].startswith("nkp_")], 100, "nkp_any", max_per_pair=2)
    add_top([c for c in cands if c[3].startswith("swap2:")], 80, "swap2", max_per_pair=2)

    # 6. Global zero-collision top fill
    if len(selected) < target_total:
        add_top(cands, target_total - len(selected), "fill", max_per_pair=2)

    out = list(selected.values())[:target_total]
    print(f"Selected {len(out)} maximally diverse stratified D=2 onset skeletons.", flush=True)
    return out


def load_rhyme_scaffolds_from_d0_and_d1() -> dict[str, list[dict]]:
    """Load best proven rhyme scaffolds from BOTH D=0 and D=1 frontiers + light-LP (Q/Z light) templates!"""
    by_bucket: dict[str, list[dict]] = defaultdict(list)
    seen: dict[str, set[str]] = defaultdict(set)

    def add_scaffold(bucket: str, gk: list[list[str]], pt: list[int]):
        sig = json.dumps({"gk": gk, "pt": pt}, separators=(",", ":"))
        if sig not in seen[bucket]:
            seen[bucket].add(sig)
            by_bucket[bucket].append({"groupKeys": gk, "partition": pt})

    # D=1 finalists FIRST (already adapted to 23x23 with k>; / k>S!)
    for cfg_name in (
        "research/config/toned-2323-d1-samecol-ckt61-v7-frontier.json",
        "research/config/toned-2323-d0-samecol-ckt61-v7-frontier.json",
    ):
        p = ROOT / cfg_name
        if not p.exists():
            continue
        data = json.loads(p.read_text(encoding="utf8"))
        for fin in data["finalists"]:
            st = fin["state"]
            m = fin["memory"]
            gk, pt = st["groupKeys"], st["partition"]
            if m["g"] == 8:
                add_scaffold("g8_wsx4", gk, pt)
            elif m["g"] == 9:
                if satisfies_family(st, "vsplit5_pcol"):
                    add_scaffold("vsplit5_pcol", gk, pt)
                if satisfies_family(st, "vsplit5"):
                    add_scaffold("vsplit5", gk, pt)
                if satisfies_family(st, "wsx4_pcol"):
                    add_scaffold("wsx4_pcol", gk, pt)
                if satisfies_family(st, "wsx4"):
                    add_scaffold("wsx4", gk, pt)

    # Light-LP (Q & Z carry TINY finals or ZERO finals!) templates for ergo_dual_pinky (LP4 <= 8.2%)!
    # Template LP1: move e/ei OFF Q/Z onto R/L/M or W/L/N; put tiny {er, v} or {ou} on Q/;/Z or omit Q/Z completely!
    # Notice: Upper has 7 keys QWERTYP -> if we merge 2 upper keys onto W/R/P, we can leave Q with ONLY {er,v} or EMPTY!
    # Lower has 7 keys ZXCBNM/ -> we can put e/ei on (R, L, /) or (P, L, /) and leave Z with ONLY {er,v} or EMPTY!
    # 0:a/ong(WSX), 1:ao/eng(EDC), 2:i(TGB), 3:ai/ang(YHN), 4:en/n/o(RKM), 5:e/ei(RL/), 6:ng/u(WJB), 7:an(RFN), 8:er/ou/v(Q;Z)
    add_scaffold(
        "wsx4_lightlp",
        [
            ["W", "E", "T", "Y", "R", "P", "W", "R", "Q"],
            ["S", "D", "G", "H", "K", "L", "J", "F", ";"],
            ["X", "C", "B", "N", "M", "/", "B", "N", "Z"],
        ],
        [0, 3, 7, 3, 1, 5, 5, 4, 1, 8, 2, 4, 6, 4, 0, 8, 6, 8],
    )
    # Template LP2: ZERO finals on Q and Z! (upper uses W,E,T,Y,R,P -> 3 merges? Wait: 9-6=3 upper merges, 0 home, 9-6=3 lower = 6 merges > 4;
    # so for max_merges=4, each of Q and Z MUST appear once -> put the TWO smallest roots {er, v} or {ou} on Q and Z!)
    # 0:a/ou(WSX), 1:ao/eng(EDC), 2:i(TGB), 3:ai/ang(YHN), 4:en/n/ng/o/ong(PKM), 5:e/ei(RL/), 6:u(WJB), 7:an(RFN), 8:er/v(Q;Z)
    add_scaffold(
        "wsx4_lightlp",
        [
            ["W", "E", "T", "Y", "P", "R", "W", "R", "Q"],
            ["S", "D", "G", "H", "K", "L", "J", "F", ";"],
            ["X", "C", "B", "N", "M", "/", "B", "N", "Z"],
        ],
        [0, 3, 7, 3, 1, 5, 5, 4, 1, 8, 2, 4, 4, 4, 4, 0, 6, 8],
    )
    # Template LP3: Q carries {er, v} (upper), Z carries {er, v} (lower), P carries {ou} (5-col friendly) or R carries en/n/o
    add_scaffold(
        "wsx4_lightlp",
        [
            ["W", "E", "T", "Y", "R", "P", "W", "R", "Q"],
            ["S", "D", "G", "H", "K", "L", "J", "F", ";"],
            ["X", "C", "B", "N", "M", "/", "M", "N", "Z"],
        ],
        [0, 3, 7, 3, 1, 5, 5, 4, 1, 8, 2, 4, 6, 4, 0, 0, 6, 8],
    )
    return by_bucket


def save_checkpoint(
    path: Path,
    stage: str,
    bests: dict[str, dict],
    closed_flags: dict[str, bool],
    total_evals: int,
    elapsed: float,
):
    payload = {
        "stage": stage,
        "totalEvals": total_evals,
        "elapsedSeconds": round(elapsed, 1),
        "tracks": {
            k: {
                "hash": rec["hash"],
                "score1x": rec["score1x"],
                "scenarios": rec["scenarios"],
                "memory": rec["memory"],
                "ergonomics": rec["ergonomics"],
                "onset": onset_summary(rec["state"]["firstKeys"]),
                "closed": closed_flags.get(k, False),
                "state": rec["state"],
            }
            for k, rec in bests.items()
        },
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf8")


def print_scoreboard(bests: dict[str, dict], closed_flags: dict[str, bool], d1_map: dict[str, float], label: str):
    print(f"\n--- {label} ---", flush=True)
    for spec in TRACK_SPECS:
        name = spec["name"]
        rec = bests.get(name)
        if rec is None:
            print(f"  {name:18s} | (none yet)", flush=True)
            continue
        m = rec["memory"]
        e = rec["ergonomics"]
        d1_sc = d1_map.get(name)
        d1_str = f"vsD1={rec['score1x']-d1_sc:+.4f}" if d1_sc is not None else "vsD1=   n/a"
        cl = "C" if closed_flags.get(name) else "."
        print(
            f"  [{cl}] {name:17s} | 1x={rec['score1x']:.6f} ({d1_str}) 5x={rec['scenarios']['5']:.5f} | "
            f"G{m['g']} M={m['lower']:2d}/{m['guard']:2d} | {onset_summary(rec['state']['firstKeys']):32s} | "
            f"LP4={100*e['lpPeak4']:4.2f}% RP4={100*e['rpPeak4']:4.2f}% LI4={100*e['liPeak4']:5.2f}% RI4={100*e['riPeak4']:5.2f}% SFBc={100*e['sfbChar']:4.2f}%",
            flush=True,
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=140.0, help="Total wall-clock budget in minutes")
    parser.add_argument("--workers", type=int, default=14, help="Number of parallel Rust workers")
    parser.add_argument("--seed", type=int, default=20261222, help="Random seed")
    args = parser.parse_args()

    rng = random.Random(args.seed)
    t_start = time.monotonic()
    total_budget_s = args.budget_minutes * 60.0
    deadline_stage2a = t_start + total_budget_s * 0.22
    deadline_stage2b = t_start + total_budget_s * 0.64
    deadline_stage2c = t_start + total_budget_s * 0.96

    print(f"=== Phase 2 (D=2) Campaign Started | budget={args.budget_minutes:.1f} min | workers={args.workers} ===", flush=True)
    stats = load_syllable_stats()
    scaffolds = load_rhyme_scaffolds_from_d0_and_d1()

    # Load D=1 scores for live marginal-gain tracking
    d1 = json.loads((ROOT / "research/config/toned-2323-d1-samecol-ckt61-v7-frontier.json").read_text(encoding="utf8"))
    d1_map: dict[str, float] = {}
    d1_by_track: dict[str, dict] = {}
    for fin in d1["finalists"]:
        for tr in fin["tracks"]:
            if tr not in d1_map or fin["frozen"]["score1x"] < d1_map[tr]:
                d1_map[tr] = fin["frozen"]["score1x"]
                d1_by_track[tr] = fin["state"]

    # ── Stage 2A: Broad Stratified D=2 Onset Screening ──
    d2_onsets = generate_stratified_d2_onsets(stats, target_total=1750)
    # 3 distinct representative rhyme scaffolds:
    #   S0: D=1 rp45_wsx4_pcol (5-col! very clean RP + fast)
    #   S1: D=1 rp55_wsx4 (balanced ultra-fast wsx4)
    #   S2: light-LP wsx4 (Q/Z on {er, v} -> enables dual-pinky LP4 <= 8.2%!)
    screen_rhymes = [
        ("r_d1_rp45", d1_by_track["rp45_wsx4"]),
        ("r_d1_rp55", d1_by_track["rp55_wsx4"]),
        ("r_lightlp", {"groupKeys": scaffolds["wsx4_lightlp"][1]["groupKeys"], "partition": scaffolds["wsx4_lightlp"][1]["partition"]}),
    ]

    pool = WorkerPool(n_workers=args.workers)
    ledger = EvalLedger(pool)
    bests: dict[str, dict] = {}
    closed_flags: dict[str, bool] = {}

    def update_bests(recs: list[dict]):
        for r in recs:
            if r["memory"]["D"] != 2:
                continue
            for spec in TRACK_SPECS:
                if satisfies_track(r, spec, target_d=2):
                    nm = spec["name"]
                    if nm not in bests or r["score1x"] < bests[nm]["score1x"] - 1e-7:
                        bests[nm] = r
                        closed_flags[nm] = False

    try:
        print(f"\n[Stage 2A] Screening {len(d2_onsets)} diverse D=2 onsets across 3 rhyme scaffolds...", flush=True)
        s2a_items: list[tuple[dict, str]] = []
        for rtag, rstate in screen_rhymes:
            for fk, otag in d2_onsets:
                s2a_items.append((
                    {"firstKeys": fk, "groupKeys": rstate["groupKeys"], "partition": rstate["partition"]},
                    f"s2a:{rtag}:{otag}",
                ))

        chunk_size = 280
        for i in range(0, len(s2a_items), chunk_size):
            if time.monotonic() >= deadline_stage2a and i >= len(d2_onsets):
                print(f"  Stage 2A reached time slice at {i}/{len(s2a_items)} evals.", flush=True)
                break
            recs = ledger.eval_batch(s2a_items[i : i + chunk_size])
            update_bests(recs)
            if (i // chunk_size) % 3 == 0:
                print(
                    f"  S2A progress: {min(i+chunk_size, len(s2a_items))}/{len(s2a_items)} | new_evals={ledger.new_evals} | t={time.monotonic()-t_start:.1f}s",
                    flush=True,
                )

        # Print top D=2 pair moves discovered in Stage 2A!
        by_pair_all: dict[str, tuple[float, float, float, str]] = {}
        by_pair_rp45: dict[str, tuple[float, float, float, str]] = {}
        by_pair_lp: dict[str, tuple[float, float, float, str]] = {}
        for r in ledger.records.values():
            if r["memory"]["D"] != 2:
                continue
            mv = onset_moves(r["state"]["firstKeys"])
            if len(mv) != 2:
                continue
            pkey = f"{mv[0][0]}>{mv[0][1]},{mv[1][0]}>{mv[1][1]}"
            sc = r["score1x"]
            rp4 = r["ergonomics"]["rpPeak4"]
            lp4 = r["ergonomics"]["lpPeak4"]
            osum = onset_summary(r["state"]["firstKeys"])
            if pkey not in by_pair_all or sc < by_pair_all[pkey][0]:
                by_pair_all[pkey] = (sc, rp4, lp4, osum)
            if rp4 <= 0.045 and (pkey not in by_pair_rp45 or sc < by_pair_rp45[pkey][0]):
                by_pair_rp45[pkey] = (sc, rp4, lp4, osum)
            if lp4 <= 0.082 and rp4 <= 0.050 and (pkey not in by_pair_lp or sc < by_pair_lp[pkey][0]):
                by_pair_lp[pkey] = (sc, rp4, lp4, osum)

        print("\n[Stage 2A Top 15 D=2 pair moves (overall)]:", flush=True)
        for pkey, (sc, rp4, lp4, osum) in sorted(by_pair_all.items(), key=lambda x: x[1][0])[:15]:
            print(f"  {pkey:11s} | 1x={sc:.6f} | LP4={100*lp4:4.2f}% RP4={100*rp4:5.2f}% | {osum}", flush=True)
        print("\n[Stage 2A Top 15 D=2 pair moves (RP4 <= 4.5%)]:", flush=True)
        for pkey, (sc, rp4, lp4, osum) in sorted(by_pair_rp45.items(), key=lambda x: x[1][0])[:15]:
            print(f"  {pkey:11s} | 1x={sc:.6f} | LP4={100*lp4:4.2f}% RP4={100*rp4:5.2f}% | {osum}", flush=True)
        print("\n[Stage 2A Top 10 D=2 pair moves (Dual Pinky LP4<=8.2% & RP4<=5.0%)]:", flush=True)
        for pkey, (sc, rp4, lp4, osum) in sorted(by_pair_lp.items(), key=lambda x: x[1][0])[:10]:
            print(f"  {pkey:11s} | 1x={sc:.6f} | LP4={100*lp4:4.2f}% RP4={100*rp4:5.2f}% | {osum}", flush=True)

        print_scoreboard(bests, closed_flags, d1_map, f"After Stage 2A ({ledger.new_evals} evals, {time.monotonic()-t_start:.0f}s)")
        save_checkpoint(CKPT_PATH, "after_stage2a", bests, closed_flags, ledger.new_evals, time.monotonic() - t_start)

        # ── Stage 2B: Multi-Family Pairing + Joint Onset×Rhyme ILS Mining ──
        print(f"\n[Stage 2B] Pairing top diverse Stage 2A D=2 onsets across ALL 4 column families & G={{8,9}}...", flush=True)
        def pick_diverse_d2(recs_list: list[dict], k_total: int = 24, max_per_pair_atoms: int = 3) -> list[list[str]]:
            recs_list.sort(key=lambda r: r["score1x"])
            out_fks: list[list[str]] = []
            seen_fk: set[tuple[str, ...]] = set()
            pair_cnt: dict[tuple[str, str], int] = defaultdict(int)
            for r in recs_list:
                fk = r["state"]["firstKeys"]
                t = tuple(fk)
                if t in seen_fk:
                    continue
                mv = onset_moves(fk)
                if len(mv) != 2:
                    continue
                pa = (mv[0][0], mv[1][0])
                if pair_cnt[pa] >= max_per_pair_atoms:
                    continue
                seen_fk.add(t)
                pair_cnt[pa] += 1
                out_fks.append(fk)
                if len(out_fks) >= k_total:
                    break
            return out_fks

        all_d2 = [r for r in ledger.records.values() if r["memory"]["D"] == 2]
        on_rp45 = pick_diverse_d2([r for r in all_d2 if r["ergonomics"]["rpPeak4"] <= 0.048], 26, 3)
        on_rp55 = pick_diverse_d2([r for r in all_d2 if r["ergonomics"]["rpPeak4"] <= 0.058], 26, 3)
        on_rp75 = pick_diverse_d2([r for r in all_d2 if r["ergonomics"]["rpPeak4"] <= 0.080], 24, 3)
        on_unr = pick_diverse_d2(list(all_d2), 24, 3)
        on_lp = pick_diverse_d2([r for r in all_d2 if r["ergonomics"]["lpPeak4"] <= 0.084 and r["ergonomics"]["rpPeak4"] <= 0.055], 20, 4)

        pair_items: list[tuple[dict, str]] = []
        family_onset_map = [
            ("wsx4", on_rp45[:14] + on_rp55[:12] + on_rp75[:10] + on_unr[:10]),
            ("wsx4_lightlp", on_lp[:16] + on_rp45[:10]),
            ("wsx4_pcol", on_rp45[:14] + on_rp55[:14] + on_rp75[:10]),
            ("vsplit5", on_rp45[:14] + on_rp55[:14] + on_rp75[:12]),
            ("vsplit5_pcol", on_rp55[:12] + on_rp75[:12] + on_unr[:14]),
            ("g8_wsx4", on_rp45[:14] + on_rp55[:14] + on_rp75[:12] + on_unr[:12]),
        ]
        for bucket_key, fk_list in family_onset_map:
            scaf_list = scaffolds.get(bucket_key, [])[:3]
            seen_loc: set[tuple[str, ...]] = set()
            for fk in fk_list:
                t = tuple(fk)
                if t in seen_loc:
                    continue
                seen_loc.add(t)
                for si, scaf in enumerate(scaf_list):
                    pair_items.append((
                        {"firstKeys": fk, "groupKeys": scaf["groupKeys"], "partition": scaf["partition"]},
                        f"s2b_pair:{bucket_key}:{si}",
                    ))

        print(f"  Evaluating {len(pair_items)} multi-family D=2 seed pairings...", flush=True)
        for i in range(0, len(pair_items), 280):
            recs = ledger.eval_batch(pair_items[i : i + 280])
            update_bests(recs)
        print_scoreboard(bests, closed_flags, d1_map, f"After Stage 2B Pairing ({ledger.new_evals} evals, {time.monotonic()-t_start:.0f}s)")
        save_checkpoint(CKPT_PATH, "after_stage2b_pair", bests, closed_flags, ledger.new_evals, time.monotonic() - t_start)

        # Round-robin multi-start joint descent + ILS across all 20 tracks until deadline_stage2b
        track_order = [t["name"] for t in TRACK_SPECS]
        track_seeds_tried: dict[str, set[str]] = defaultdict(set)
        ils_round = 0
        last_ckpt = time.monotonic()

        while time.monotonic() < deadline_stage2b:
            ils_round += 1
            for tname in track_order:
                if time.monotonic() >= deadline_stage2b:
                    break
                spec = TRACK_MAP[tname]
                start_rec = None
                if ils_round == 1:
                    if tname in bests:
                        start_rec = bests[tname]
                    else:
                        cands = [
                            r for r in ledger.records.values()
                            if r["memory"]["D"] == 2
                            and r["memory"]["g"] == spec["g"]
                            and r["memory"]["merges"] <= spec["max_merges"]
                            and satisfies_family(r["state"], spec["family"])
                        ]
                        if cands:
                            start_rec = min(cands, key=lambda r: penalized_objective(r, spec))
                elif ils_round == 2:
                    cur_mv = tuple(onset_moves(bests[tname]["state"]["firstKeys"])) if tname in bests else ()
                    cands = [
                        r for r in ledger.records.values()
                        if r["memory"]["D"] == 2
                        and r["memory"]["g"] == spec["g"]
                        and r["memory"]["merges"] <= spec["max_merges"]
                        and satisfies_family(r["state"], spec["family"])
                        and r["hash"] not in track_seeds_tried[tname]
                        and tuple(onset_moves(r["state"]["firstKeys"])) != cur_mv
                    ]
                    if cands:
                        feas = [r for r in cands if satisfies_track(r, spec, target_d=2)]
                        start_rec = min(feas, key=lambda r: r["score1x"]) if feas else min(cands, key=lambda r: penalized_objective(r, spec))
                else:
                    if tname in bests:
                        kicks = 2 if ils_round % 2 == 1 else 3
                        if ils_round % 3 == 0 and len(bests) >= 3:
                            donor = rng.choice(list(bests.values()))
                            cand_st = {
                                "firstKeys": list(donor["state"]["firstKeys"]),
                                "groupKeys": [list(rr) for rr in bests[tname]["state"]["groupKeys"]],
                                "partition": list(bests[tname]["state"]["partition"]),
                            }
                            cand_st = perturb_state(cand_st, spec["family"], spec["max_merges"], 2, rng, kicks=1, stats=stats)
                        else:
                            cand_st = perturb_state(bests[tname]["state"], spec["family"], spec["max_merges"], 2, rng, kicks=kicks, stats=stats)
                        ev = ledger.eval_batch([(cand_st, f"ils2:{tname}:r{ils_round}")])
                        if ev:
                            start_rec = ev[0]

                if start_rec is None:
                    continue
                track_seeds_tried[tname].add(start_rec["hash"])

                sub_deadline = min(deadline_stage2b, time.monotonic() + 125.0)
                end_rec, _ = steepest_descent_joint(
                    ledger,
                    start_rec,
                    spec,
                    target_d=2,
                    stats=stats,
                    max_rounds=8 if ils_round <= 2 else 6,
                    deadline=sub_deadline,
                    include_onset_every=2,
                    max_alt_onset_moves=40,
                    include_root_swaps=(ils_round == 1),
                )
                update_bests([end_rec])

                if time.monotonic() - last_ckpt >= 240.0:
                    print_scoreboard(bests, closed_flags, d1_map, f"Stage 2B ILS r{ils_round} ({ledger.new_evals} evals, {time.monotonic()-t_start:.0f}s)")
                    save_checkpoint(CKPT_PATH, f"stage2b_r{ils_round}", bests, closed_flags, ledger.new_evals, time.monotonic() - t_start)
                    last_ckpt = time.monotonic()

            print_scoreboard(bests, closed_flags, d1_map, f"End Stage 2B ILS round {ils_round} ({ledger.new_evals} evals, {time.monotonic()-t_start:.0f}s)")
            save_checkpoint(CKPT_PATH, f"stage2b_r{ils_round}_end", bests, closed_flags, ledger.new_evals, time.monotonic() - t_start)

        # ── Stage 2C: Prioritized Exhaustive Joint 1-Hop Closure (32% budget!) ──
        # Prioritize the highest-value core tracks first so they are 100% closed!
        closure_priority = [
            "rp45_wsx4", "rp45_wsx4_pcol", "ergo_all4_rp45", "ergo_all4_strict", "ergo_dual_pinky",
            "rp55_wsx4", "rp55_wsx4_pcol", "rp45_g8_lowM", "rp55_g8_lowM",
            "rp75_wsx4", "rp75_wsx4_pcol", "unr_wsx4", "unr_vsplit5_pcol", "unr_g8_lowM",
            "rp45_vsplit5", "rp55_vsplit5", "rp55_vsplit5_pcol", "rp75_vsplit5", "rp75_vsplit5_pcol", "rp75_g8_lowM",
        ]
        print(f"\n[Stage 2C] Running EXHAUSTIVE joint 1-hop closure (prioritized order)...", flush=True)
        for tname in closure_priority:
            if tname not in bests:
                continue
            if time.monotonic() >= deadline_stage2c:
                print(f"  Stage 2C deadline reached before {tname}.", flush=True)
                break
            spec = TRACK_MAP[tname]
            before = bests[tname]["score1x"]
            # Cap single track closure to 240s so many tracks get fully closed in Stage 2C
            tr_deadline = min(deadline_stage2c, time.monotonic() + 260.0)
            end_rec, is_cl = steepest_descent_joint(
                ledger,
                bests[tname],
                spec,
                target_d=2,
                stats=stats,
                max_rounds=20,
                deadline=tr_deadline,
                include_onset_every=1,
                max_alt_onset_moves=75,
                include_root_swaps=True,
            )
            update_bests([end_rec])
            if end_rec["hash"] == bests[tname]["hash"]:
                closed_flags[tname] = is_cl
            print(
                f"  Closed {tname:18s}: {before:.6f} -> {bests[tname]['score1x']:.6f} (closed={closed_flags.get(tname, False)}, evals={ledger.new_evals}, t={time.monotonic()-t_start:.0f}s)",
                flush=True,
            )
            save_checkpoint(CKPT_PATH, f"stage2c_{tname}", bests, closed_flags, ledger.new_evals, time.monotonic() - t_start)

        # Cross-track dominance propagation
        for r in list(bests.values()):
            for spec in TRACK_SPECS:
                tname = spec["name"]
                if satisfies_track(r, spec, target_d=2):
                    if tname not in bests or r["score1x"] < bests[tname]["score1x"] - 1e-7:
                        bests[tname] = r
                        closed_flags[tname] = False

    finally:
        pool.close()

    # ── Final Audit: Frozen + Latest Upstream v5 Table + Occupied Buckets ──
    print(f"\n[Final Audit] Re-evaluating all unique D=2 champions under frozen & latest upstream v5 tables...", flush=True)
    finalist_map: dict[str, tuple[list[str], dict, bool]] = {}
    for spec in TRACK_SPECS:
        tname = spec["name"]
        rec = bests.get(tname)
        if rec is None:
            continue
        h = rec["hash"]
        if h not in finalist_map:
            finalist_map[h] = ([tname], rec, closed_flags.get(tname, False))
        else:
            lbls, r0, cl0 = finalist_map[h]
            lbls.append(tname)
            finalist_map[h] = (lbls, r0, cl0 or closed_flags.get(tname, False))

    baseline, entries = audit_finalists_frozen_and_v5(finalist_map, stats["sylTriples"], n_workers=min(10, args.workers))

    print(f"\n=== PHASE 2 (D=2) FINAL FRONTIER SUMMARY (total new evals={ledger.new_evals}, elapsed={(time.monotonic()-t_start)/60:.1f} min) ===", flush=True)
    for e in entries:
        m = e["memory"]
        eg = e["ergonomics"]
        frz = e["frozen"]
        v5 = e["latestUpstreamV5"]
        t0 = e["tracks"][0]
        d1_sc = d1_map.get(t0)
        d1_str = f"vsD1={frz['score1x']-d1_sc:+.4f}" if d1_sc is not None else "vsD1=   n/a"
        cl = "C" if e["closed"] else "."
        print(
            f"  [{cl}] {','.join(e['tracks']):30s} | frz={frz['score1x']:.6f}({frz['deltaVsLiandao']:+.4f}, {d1_str}) "
            f"5x={frz['scenarios']['5']:.5f} | v5Δ={v5['deltaVsLiandao']:+.4f} | G{m['g']} M={m['lower']:2d}/{m['guard']:2d} B={e['occupiedBuckets']} | "
            f"{e['onset']:32s} | LP4={100*eg['lpPeak4']:4.2f}% RP4={100*eg['rpPeak4']:4.2f}% LI4={100*eg['liPeak4']:5.2f}% RI4={100*eg['riPeak4']:5.2f}% H5={100*eg['homeQ5']:5.2f}% SFBc={100*eg['sfbChar']:4.2f}%",
            flush=True,
        )

    out_payload = {
        "version": "toned-2323-d2-samecol-ckt61-v7-v1",
        "contract": {
            "capacity": [23, 23],
            "soundKeys": "BCDEFGHJKLMNPQRSTWXYZ;/",
            "auxiliaryKeySet": "AVUIO",
            "shapeKeysByMeaning": "AVUIO",
            "toneKeysByTone": "IVUAO",
            "toneDigitsByShapeMeaning": "42310",
            "toneRegions": {"tone4_upper": "QWERTYP", "tone23_home": "SDFGHJKL;", "tone15_lower": "ZXCBNM/"},
            "wordAuxiliaryPolicy": {"word2": "21", "word3": "231", "word4": "14"},
            "D": 2,
            "wy": 0,
            "carriers": 1,
            "ckt61Version": "ckt61-progressive-annealing-v7-pair-merge",
            "profile": "21x21-toned",
        },
        "baselineLiandao": baseline,
        "totalEvaluatedPhase2": ledger.new_evals,
        "elapsedSeconds": round(time.monotonic() - t_start, 1),
        "finalists": entries,
    }
    OUT_JSON.write_text(json.dumps(out_payload, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"\nSaved D=2 frontier JSON -> {OUT_JSON}", flush=True)


if __name__ == "__main__":
    main()
