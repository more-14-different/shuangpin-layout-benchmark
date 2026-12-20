"""Phase 1 (Batch 1): Comprehensive D=1 (1 ordinary initial moved, wy=0, carriers=1)
23x23 same-column-same-rhyme CKT 6.1 v7 discovery, multi-tier joint optimization,
exhaustive 1-hop closure, and latest upstream v5 sensitivity verification.

Self-timed wall-clock budget (~125 min default) with periodic checkpointing so
every inspection cycle yields clean, reproducible Pareto frontiers.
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
    KEY_FINGER,
    ORDINARY_NAMES,
    TRACK_MAP,
    TRACK_SPECS,
    EvalLedger,
    audit_finalists_frozen_and_v5,
    build_first_keys,
    fast_onset_score,
    generate_onset_neighbors,
    generate_rhyme_neighbors,
    load_syllable_stats,
    onset_moves,
    onset_summary,
    penalized_objective,
    perturb_state,
    satisfies_family,
    satisfies_track,
    steepest_descent_joint,
)

CKPT_PATH = CACHE / "d1_phase1_ckpt.json"
OUT_JSON = ROOT / "research/config/toned-2323-d1-samecol-ckt61-v7-frontier.json"


def generate_stratified_d1_onsets(stats: dict[str, Any], target_total: int = 1500) -> list[tuple[list[str], str]]:
    """Exhaustively enumerate and fast-score structured D=1 onset skeletons across
    ALL 18 ordinary initials x 22 targets x smart (zh, ch, sh, AEO) assignments,
    then stratify across RP tiers, low-LP4, and all 18 moved initials.
    """
    t0 = time.monotonic()
    # High-value target keys for moving an ordinary initial:
    # - 3 free keys: E, ;, /
    # - top low-collision / ergonomic ordinary keys: S, C, R, K, F, P, Q, X, J, Z, B, N, M, L, W, Y, H, G, D, T (ALL 22!)
    # Smart pool for (zh, ch, sh, AEO) given move (a -> dst):
    # always include free keys ({E, ;, /, A_home} - {dst}) + top compatible occupied keys!
    base_merge_keys = ["K", "S", "C", "R", "P", "F", "Q", "X", "J", "Z"]

    all_cands: list[tuple[float, dict[str, float], list[str], str]] = []
    seen: set[tuple[str, ...]] = set()

    for atom in ORDINARY_NAMES:
        home = atom.upper()
        # Try all 22 target keys for moving `atom`
        for dst in SOUND_KEYS_23:
            if dst == home:
                continue
            free_keys = [k for k in ("E", ";", "/", home) if k != dst]
            # Candidate pool for zh, ch, sh, AEO:
            # All free keys + top 5 merge keys (keeping enumeration fast & high-signal)
            zh_pool = list(dict.fromkeys(free_keys + ["K", "R", "S", "F", "C", "P"]))[:7]
            ch_pool = list(dict.fromkeys(free_keys + ["S", "R", "C", "F", "K", "P"]))[:7]
            sh_pool = list(dict.fromkeys(free_keys + ["Q", "S", "F", "K"]))[:5]
            aeo_pool = list(dict.fromkeys(free_keys + ["C", "R", "Q", "J", "X", "P", "S"]))[:7]

            # Evaluate distinct-slot assignments (zh, ch, sh, aeo all on distinct keys)
            mv = {atom: dst}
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
                            if tfk in seen:
                                continue
                            seen.add(tfk)
                            sc = fast_onset_score(fk, stats)
                            # Composite proxy prioritizing low collision + high key utilization
                            proxy = sc["coll"] + 0.002 * (23.0 - sc["used_keys"])
                            local_best.append((proxy, sc, fk))
            # Keep top per (atom, dst) across RP buckets so no good move is drowned
            local_best.sort(key=lambda x: x[0])
            # Take best overall + best low-RP + best zero-RP-init per (atom, dst)
            picked = local_best[:2]
            low_rp = [x for x in local_best if x[1]["rp_init"] <= 0.025][:2]
            mid_rp = [x for x in local_best if 0.025 < x[1]["rp_init"] <= 0.050][:1]
            for item in picked + low_rp + mid_rp:
                all_cands.append((item[0], item[1], item[2], f"{atom}>{dst}"))

    # Deduplicate all_cands by tuple(fk)
    uniq: dict[tuple[str, ...], tuple[float, dict[str, float], list[str], str]] = {}
    for item in all_cands:
        t = tuple(item[2])
        if t not in uniq or item[0] < uniq[t][0]:
            uniq[t] = item
    cands = list(uniq.values())
    print(f"Pre-scored {len(seen)} unique D=1 onset skeletons -> {len(cands)} shortlisted in {time.monotonic()-t0:.2f}s", flush=True)

    # Stratify cleanly into target_total diverse skeletons!
    selected: dict[tuple[str, ...], tuple[list[str], str]] = {}

    def add_top(filtered: list[tuple[float, dict[str, float], list[str], str]], limit: int, label: str, sort_key=None):
        arr = sorted(filtered, key=sort_key or (lambda x: x[0]))
        cnt = 0
        for _, _, fk, tag in arr:
            t = tuple(fk)
            if t not in selected:
                selected[t] = (fk, f"{label}:{tag}")
                cnt += 1
                if cnt >= limit:
                    break

    # 1. Dedicated p-offload strata (p moved off right-pinky P!) & collision-free ;// offload
    add_top([c for c in cands if c[3].startswith("p>") and c[1]["rp_init"] <= 0.005], 80, "p_offload_0rp")
    add_top([c for c in cands if c[3].startswith("p>") and 0.005 < c[1]["rp_init"] <= 0.045], 120, "p_offload_use_semi")
    add_top([c for c in cands if c[3].endswith(">;") or c[3].endswith(">/")], 180, "offload_to_semi_slash")

    # 2. RP-stratified buckets (covering rp45, rp55, rp75, unr!)
    add_top([c for c in cands if c[1]["rp_init"] <= 0.015], 180, "rp0_stratum")
    add_top([c for c in cands if c[1]["rp_init"] <= 0.028], 200, "rp45_stratum")
    add_top([c for c in cands if 0.028 < c[1]["rp_init"] <= 0.050], 180, "rp55_stratum")
    add_top([c for c in cands if 0.050 < c[1]["rp_init"] <= 0.080], 160, "rp75_stratum")
    add_top(cands, 140, "unr_stratum")

    # 2. Low left-pinky stratum (LP offload: q or z moved!)
    add_top(
        [c for c in cands if c[1]["lp_init"] <= 0.045 and c[1]["rp_init"] <= 0.035],
        140,
        "lp_offload",
        sort_key=lambda x: x[0] + 0.3 * x[1]["lp_init"],
    )

    # 3. Low dual-index stratum
    add_top(
        [c for c in cands if c[1]["rp_init"] <= 0.035],
        100,
        "idx_relief",
        sort_key=lambda x: x[0] + 0.15 * (x[1]["li_init"] + x[1]["ri_init"]),
    )

    # 4. Guaranteed coverage of ALL 18 ordinary initials (at least 15 per initial!)
    by_atom: dict[str, list] = defaultdict(list)
    for c in cands:
        atom = c[3].split(">")[0]
        by_atom[atom].append(c)
    for atom in ORDINARY_NAMES:
        add_top(by_atom[atom], 12, f"atom_{atom}_any")
        add_top([c for c in by_atom[atom] if c[1]["rp_init"] <= 0.030], 10, f"atom_{atom}_lowrp")

    # Fill any remainder up to target_total
    if len(selected) < target_total:
        add_top(cands, target_total - len(selected), "fill")

    out = list(selected.values())[:target_total]
    print(f"Selected {len(out)} maximally diverse stratified D=1 onset skeletons.", flush=True)
    return out


def load_d0_rhyme_scaffolds() -> dict[str, list[dict]]:
    """Extract proven rhyme scaffolds (groupKeys + partition) from D=0 frontier by column family & G."""
    d0 = json.loads((ROOT / "research/config/toned-2323-d0-samecol-ckt61-v7-frontier.json").read_text(encoding="utf8"))
    by_bucket: dict[str, list[dict]] = defaultdict(list)
    seen: dict[str, set[str]] = defaultdict(set)

    def add_scaffold(bucket: str, gk: list[list[str]], pt: list[int]):
        sig = json.dumps({"gk": gk, "pt": pt}, separators=(",", ":"))
        if sig not in seen[bucket]:
            seen[bucket].add(sig)
            by_bucket[bucket].append({"groupKeys": gk, "partition": pt})

    for fin in d0["finalists"]:
        st = fin["state"]
        m = fin["memory"]
        gk, pt = st["groupKeys"], st["partition"]
        g = m["g"]
        if g == 8:
            add_scaffold("g8_wsx4", gk, pt)
        elif g == 9:
            if satisfies_family(st, "vsplit5_pcol"):
                add_scaffold("vsplit5_pcol", gk, pt)
            if satisfies_family(st, "vsplit5"):
                add_scaffold("vsplit5", gk, pt)
            if satisfies_family(st, "wsx4_pcol"):
                add_scaffold("wsx4_pcol", gk, pt)
            if satisfies_family(st, "wsx4"):
                add_scaffold("wsx4", gk, pt)

    # Also add clean 0-P-final rhyme templates for rp45/rp55!
    # 0:a/er/ong(WSX), 1:ao/eng/v(EDC), 2:i(TGB), 3:ai/ang(YHN), 4:en/n/o(QKM), 5:e/ei(RLZ), 6:ng/u(WJB), 7:an(RFN), 8:ou(Q;/)
    add_scaffold(
        "wsx4",
        [
            ["W", "E", "T", "Y", "Q", "R", "W", "R", "Q"],
            ["S", "D", "G", "H", "K", "L", "J", "F", ";"],
            ["X", "C", "B", "N", "M", "Z", "B", "N", "/"],
        ],
        [0, 3, 7, 3, 1, 5, 5, 4, 1, 0, 2, 4, 6, 4, 0, 8, 6, 1],
    )
    # Clean vsplit5 0-P template
    add_scaffold(
        "vsplit5",
        [
            ["W", "E", "R", "T", "Y", "Q", "W", "Q", "R"],
            ["S", "D", "F", "G", "H", "K", "J", "L", ";"],
            ["Z", "X", "C", "B", "N", "M", "/", "M", "N"],
        ],
        [0, 4, 2, 4, 1, 7, 7, 5, 1, 1, 3, 5, 6, 5, 5, 8, 6, 1],
    )
    # Clean vsplit5_pcol light-P;/ (ou or er/v on P;/)
    add_scaffold(
        "vsplit5_pcol",
        [
            ["W", "E", "R", "T", "Y", "Q", "W", "Q", "P"],
            ["S", "D", "F", "G", "H", "K", "J", "L", ";"],
            ["Z", "X", "C", "B", "N", "M", "B", "N", "/"],
        ],
        [0, 4, 2, 4, 1, 7, 7, 5, 1, 8, 3, 5, 6, 5, 5, 0, 6, 8],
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


def print_track_scoreboard(bests: dict[str, dict], closed_flags: dict[str, bool], d0_map: dict[str, float], label: str):
    print(f"\n--- {label} ---", flush=True)
    for spec in TRACK_SPECS:
        name = spec["name"]
        rec = bests.get(name)
        if rec is None:
            print(f"  {name:18s} | (none yet)", flush=True)
            continue
        m = rec["memory"]
        e = rec["ergonomics"]
        d0_sc = d0_map.get(name)
        d0_str = f"vsD0={rec['score1x']-d0_sc:+.4f}" if d0_sc is not None else "vsD0=   n/a"
        cl = "C" if closed_flags.get(name) else "."
        print(
            f"  [{cl}] {name:17s} | 1x={rec['score1x']:.6f} ({d0_str}) 5x={rec['scenarios']['5']:.5f} | "
            f"G{m['g']} M={m['lower']:2d}/{m['guard']:2d} | {onset_summary(rec['state']['firstKeys']):28s} | "
            f"LP4={100*e['lpPeak4']:4.2f}% RP4={100*e['rpPeak4']:4.2f}% LI4={100*e['liPeak4']:5.2f}% RI4={100*e['riPeak4']:5.2f}% SFBc={100*e['sfbChar']:4.2f}%",
            flush=True,
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-minutes", type=float, default=120.0, help="Total wall-clock budget in minutes")
    parser.add_argument("--workers", type=int, default=14, help="Number of parallel Rust workers")
    parser.add_argument("--seed", type=int, default=20261221, help="Random seed")
    args = parser.parse_args()

    rng = random.Random(args.seed)
    t_start = time.monotonic()
    total_budget_s = args.budget_minutes * 60.0
    deadline_stage1a = t_start + total_budget_s * 0.22
    deadline_stage1b = t_start + total_budget_s * 0.72
    deadline_stage1c = t_start + total_budget_s * 0.96

    print(f"=== Phase 1 (D=1) Campaign Started | budget={args.budget_minutes:.1f} min | workers={args.workers} ===", flush=True)
    stats = load_syllable_stats()
    scaffolds = load_d0_rhyme_scaffolds()

    # Load D=0 scores for live marginal-gain tracking
    d0 = json.loads((ROOT / "research/config/toned-2323-d0-samecol-ckt61-v7-frontier.json").read_text(encoding="utf8"))
    d0_map: dict[str, float] = {}
    for fin in d0["finalists"]:
        for tr in fin["tracks"]:
            if tr not in d0_map or fin["frozen"]["score1x"] < d0_map[tr]:
                d0_map[tr] = fin["frozen"]["score1x"]

    # ── Stage 1A: Broad Stratified D=1 Onset Screening ──
    d1_onsets = generate_stratified_d1_onsets(stats, target_total=1400)
    # Pick 3 distinct representative rhyme scaffolds from D=0:
    #   S0: rp45_wsx4 (very light P/;/ rhyme load -> fair to RP-sensitive onsets!)
    #   S1: rp55_wsx4 (balanced high-speed wsx4 rhyme!)
    #   S2: rp55_wsx4_pcol (5-col P;/ rhyme!)
    d0_by_track = {}
    for fin in d0["finalists"]:
        for tr in fin["tracks"]:
            d0_by_track[tr] = fin["state"]
    screen_rhymes = [
        ("r_rp45", d0_by_track["rp45_wsx4"]),
        ("r_rp55", d0_by_track["rp55_wsx4"]),
        ("r_pcol", d0_by_track["rp55_wsx4_pcol"]),
    ]

    pool = WorkerPool(n_workers=args.workers)
    ledger = EvalLedger(pool)
    bests: dict[str, dict] = {}
    closed_flags: dict[str, bool] = {}

    def update_bests(recs: list[dict]):
        for r in recs:
            if r["memory"]["D"] != 1:
                continue
            for spec in TRACK_SPECS:
                if satisfies_track(r, spec, target_d=1):
                    nm = spec["name"]
                    if nm not in bests or r["score1x"] < bests[nm]["score1x"] - 1e-7:
                        bests[nm] = r
                        closed_flags[nm] = False

    try:
        print(f"\n[Stage 1A] Screening {len(d1_onsets)} diverse D=1 onsets across 3 rhyme scaffolds...", flush=True)
        # Evaluate in chunks of 280 so we respect deadline cleanly
        s1a_items: list[tuple[dict, str]] = []
        # Round-robin across the 3 scaffolds so even partial completion covers all onsets on S0 first!
        for rtag, rstate in screen_rhymes:
            for fk, otag in d1_onsets:
                s1a_items.append((
                    {"firstKeys": fk, "groupKeys": rstate["groupKeys"], "partition": rstate["partition"]},
                    f"s1a:{rtag}:{otag}",
                ))

        chunk_size = 280
        for i in range(0, len(s1a_items), chunk_size):
            if time.monotonic() >= deadline_stage1a and i >= len(d1_onsets):
                print(f"  Stage 1A reached time slice at {i}/{len(s1a_items)} evals.", flush=True)
                break
            recs = ledger.eval_batch(s1a_items[i : i + chunk_size])
            update_bests(recs)
            if (i // chunk_size) % 3 == 0:
                print(
                    f"  S1A progress: {min(i+chunk_size, len(s1a_items))}/{len(s1a_items)} | new_evals={ledger.new_evals} | t={time.monotonic()-t_start:.1f}s",
                    flush=True,
                )

        # Summarize best D=1 moved initials discovered in Stage 1A!
        by_move_best: dict[str, tuple[float, float, str]] = {}
        by_move_rp45: dict[str, tuple[float, float, str]] = {}
        for r in ledger.records.values():
            if r["memory"]["D"] != 1:
                continue
            mv = onset_moves(r["state"]["firstKeys"])
            if not mv:
                continue
            mkey = f"{mv[0][0]}>{mv[0][1]}"
            sc = r["score1x"]
            rp4 = r["ergonomics"]["rpPeak4"]
            if mkey not in by_move_best or sc < by_move_best[mkey][0]:
                by_move_best[mkey] = (sc, rp4, onset_summary(r["state"]["firstKeys"]))
            if rp4 <= 0.045 and (mkey not in by_move_rp45 or sc < by_move_rp45[mkey][0]):
                by_move_rp45[mkey] = (sc, rp4, onset_summary(r["state"]["firstKeys"]))

        print("\n[Stage 1A Top 15 D=1 moves (overall)]:", flush=True)
        for mkey, (sc, rp4, osum) in sorted(by_move_best.items(), key=lambda x: x[1][0])[:15]:
            print(f"  {mkey:6s} | 1x={sc:.6f} | RP4={100*rp4:5.2f}% | {osum}", flush=True)
        print("\n[Stage 1A Top 15 D=1 moves (RP4 <= 4.5%)]:", flush=True)
        for mkey, (sc, rp4, osum) in sorted(by_move_rp45.items(), key=lambda x: x[1][0])[:15]:
            print(f"  {mkey:6s} | 1x={sc:.6f} | RP4={100*rp4:5.2f}% | {osum}", flush=True)

        print_track_scoreboard(bests, closed_flags, d0_map, f"After Stage 1A ({ledger.new_evals} evals, {time.monotonic()-t_start:.0f}s)")
        save_checkpoint(CKPT_PATH, "after_stage1a", bests, closed_flags, ledger.new_evals, time.monotonic() - t_start)

        # ── Stage 1B: Multi-Tier × Multi-Family × G∈{8,9} Seed Pairing & Joint ILS Basin Mining ──
        print(f"\n[Stage 1B] Pairing top diverse Stage 1A onsets across ALL 4 column families & G={{8,9}}...", flush=True)
        # Extract top diverse onsets per ergonomic regime (ensuring diversity of moved initial!)
        def pick_diverse_onsets(records_list: list[dict], k_total: int = 24, max_per_atom: int = 4) -> list[list[str]]:
            records_list.sort(key=lambda r: r["score1x"])
            out_fks: list[list[str]] = []
            seen_fk: set[tuple[str, ...]] = set()
            atom_cnt: dict[str, int] = defaultdict(int)
            for r in records_list:
                fk = r["state"]["firstKeys"]
                t = tuple(fk)
                if t in seen_fk:
                    continue
                mv = onset_moves(fk)
                atom = mv[0][0] if mv else "?"
                if atom_cnt[atom] >= max_per_atom:
                    continue
                seen_fk.add(t)
                atom_cnt[atom] += 1
                out_fks.append(fk)
                if len(out_fks) >= k_total:
                    break
            return out_fks

        all_d1_recs = [r for r in ledger.records.values() if r["memory"]["D"] == 1]
        onsets_rp45 = pick_diverse_onsets([r for r in all_d1_recs if r["ergonomics"]["rpPeak4"] <= 0.048], 26, 4)
        onsets_rp55 = pick_diverse_onsets([r for r in all_d1_recs if r["ergonomics"]["rpPeak4"] <= 0.058], 26, 4)
        onsets_rp75 = pick_diverse_onsets([r for r in all_d1_recs if r["ergonomics"]["rpPeak4"] <= 0.080], 24, 4)
        onsets_unr = pick_diverse_onsets(list(all_d1_recs), 24, 4)
        onsets_lp = pick_diverse_onsets([r for r in all_d1_recs if r["ergonomics"]["lpPeak4"] <= 0.082 and r["ergonomics"]["rpPeak4"] <= 0.055], 24, 6)

        # Pair these top onsets with all column families (wsx4, wsx4_pcol, vsplit5, vsplit5_pcol, g8_wsx4)!
        pair_items: list[tuple[dict, str]] = []
        family_onset_map = [
            ("wsx4", onsets_rp45[:14] + onsets_rp55[:12] + onsets_rp75[:10] + onsets_unr[:10] + onsets_lp[:12]),
            ("wsx4_pcol", onsets_rp45[:14] + onsets_rp55[:14] + onsets_rp75[:10]),
            ("vsplit5", onsets_rp45[:14] + onsets_rp55[:14] + onsets_rp75[:12]),
            ("vsplit5_pcol", onsets_rp55[:12] + onsets_rp75[:12] + onsets_unr[:14]),
            ("g8_wsx4", onsets_rp45[:14] + onsets_rp55[:14] + onsets_rp75[:12] + onsets_unr[:12]),
        ]
        for bucket_key, fk_list in family_onset_map:
            scaf_list = scaffolds.get(bucket_key, [])[:3]
            seen_fk_local: set[tuple[str, ...]] = set()
            for fk in fk_list:
                t = tuple(fk)
                if t in seen_fk_local:
                    continue
                seen_fk_local.add(t)
                for si, scaf in enumerate(scaf_list):
                    pair_items.append((
                        {"firstKeys": fk, "groupKeys": scaf["groupKeys"], "partition": scaf["partition"]},
                        f"s1b_pair:{bucket_key}:{si}",
                    ))

        print(f"  Evaluating {len(pair_items)} multi-family seed pairings...", flush=True)
        for i in range(0, len(pair_items), 280):
            recs = ledger.eval_batch(pair_items[i : i + 280])
            update_bests(recs)
        print_track_scoreboard(bests, closed_flags, d0_map, f"After Stage 1B Seed Pairing ({ledger.new_evals} evals, {time.monotonic()-t_start:.0f}s)")
        save_checkpoint(CKPT_PATH, "after_stage1b_pair", bests, closed_flags, ledger.new_evals, time.monotonic() - t_start)

        # Round-robin multi-start steepest descent + ILS escape across all 19 tracks until deadline_stage1b!
        # Priority weights: give slightly more cycles to core low-RP & balanced tracks
        track_order = [t["name"] for t in TRACK_SPECS]
        track_seeds_tried: dict[str, set[str]] = defaultdict(set)
        ils_round = 0
        last_ckpt = time.monotonic()

        while time.monotonic() < deadline_stage1b:
            ils_round += 1
            for tname in track_order:
                if time.monotonic() >= deadline_stage1b:
                    break
                spec = TRACK_MAP[tname]
                # Choose seed:
                # - Round 1: best current candidate (feasible or min penalized)
                # - Round 2-3: best candidate with a DIFFERENT moved initial (structural diversity!)
                # - Round 4+: ILS perturbation (2-3 kicks) of current champion OR crossover!
                start_rec = None
                if ils_round == 1:
                    if tname in bests:
                        start_rec = bests[tname]
                    else:
                        # Best penalized candidate matching g, family, max_merges, D=1
                        cands = [
                            r for r in ledger.records.values()
                            if r["memory"]["D"] == 1
                            and r["memory"]["g"] == spec["g"]
                            and r["memory"]["merges"] <= spec["max_merges"]
                            and satisfies_family(r["state"], spec["family"])
                        ]
                        if cands:
                            start_rec = min(cands, key=lambda r: penalized_objective(r, spec))
                elif ils_round in (2, 3):
                    # Diverse moved-initial start!
                    cur_best_mv = onset_moves(bests[tname]["state"]["firstKeys"])[0][0] if tname in bests else ""
                    cands = [
                        r for r in ledger.records.values()
                        if r["memory"]["D"] == 1
                        and r["memory"]["g"] == spec["g"]
                        and r["memory"]["merges"] <= spec["max_merges"]
                        and satisfies_family(r["state"], spec["family"])
                        and r["hash"] not in track_seeds_tried[tname]
                        and (onset_moves(r["state"]["firstKeys"])[0][0] != cur_best_mv if ils_round == 2 else True)
                    ]
                    if cands:
                        # Pick best feasible, else best penalized
                        feas = [r for r in cands if satisfies_track(r, spec, target_d=1)]
                        if feas:
                            feas.sort(key=lambda r: r["score1x"])
                            start_rec = feas[0]
                        else:
                            cands.sort(key=lambda r: penalized_objective(r, spec))
                            start_rec = cands[0]
                else:
                    # ILS kick from current champion!
                    if tname in bests:
                        kicks = 2 if ils_round % 2 == 0 else 3
                        # Occasionally cross onset from another track's champion with this track's rhyme!
                        if ils_round % 3 == 0 and len(bests) >= 3:
                            donor = rng.choice(list(bests.values()))
                            cand_st = {
                                "firstKeys": list(donor["state"]["firstKeys"]),
                                "groupKeys": [list(rr) for rr in bests[tname]["state"]["groupKeys"]],
                                "partition": list(bests[tname]["state"]["partition"]),
                            }
                            cand_st = perturb_state(cand_st, spec["family"], spec["max_merges"], 1, rng, kicks=1, stats=stats)
                        else:
                            cand_st = perturb_state(bests[tname]["state"], spec["family"], spec["max_merges"], 1, rng, kicks=kicks, stats=stats)
                        evaled = ledger.eval_batch([(cand_st, f"ils:{tname}:r{ils_round}")])
                        if evaled:
                            start_rec = evaled[0]

                if start_rec is None:
                    continue
                track_seeds_tried[tname].add(start_rec["hash"])

                # Run fast joint descent (onset checked every 2 rounds, bounded rounds per slice)
                sub_deadline = min(deadline_stage1b, time.monotonic() + 140.0)
                end_rec, is_cl = steepest_descent_joint(
                    ledger,
                    start_rec,
                    spec,
                    target_d=1,
                    stats=stats,
                    max_rounds=10 if ils_round <= 2 else 7,
                    deadline=sub_deadline,
                    include_onset_every=2,
                    max_alt_onset_moves=40,
                    include_root_swaps=(ils_round <= 2),
                )
                update_bests([end_rec])
                if tname in bests and end_rec["hash"] == bests[tname]["hash"] and is_cl and ils_round <= 2:
                    # Note: will be fully closed in Stage 1C with include_root_swaps=True and max_alt_onset_moves=90
                    pass

                if time.monotonic() - last_ckpt >= 240.0:
                    print_track_scoreboard(bests, closed_flags, d0_map, f"Stage 1B ILS r{ils_round} ({ledger.new_evals} evals, {time.monotonic()-t_start:.0f}s)")
                    save_checkpoint(CKPT_PATH, f"stage1b_r{ils_round}", bests, closed_flags, ledger.new_evals, time.monotonic() - t_start)
                    last_ckpt = time.monotonic()

            print_track_scoreboard(bests, closed_flags, d0_map, f"End Stage 1B ILS round {ils_round} ({ledger.new_evals} evals, {time.monotonic()-t_start:.0f}s)")
            save_checkpoint(CKPT_PATH, f"stage1b_r{ils_round}_end", bests, closed_flags, ledger.new_evals, time.monotonic() - t_start)

        # ── Stage 1C: Exhaustive Joint 1-Hop Closure on ALL 19 Tracks ──
        print(f"\n[Stage 1C] Running EXHAUSTIVE joint 1-hop closure across all {len(TRACK_SPECS)} tracks...", flush=True)
        for spec in TRACK_SPECS:
            tname = spec["name"]
            if tname not in bests:
                continue
            if time.monotonic() >= deadline_stage1c:
                print(f"  Stage 1C deadline reached before {tname}.", flush=True)
                break
            cur = bests[tname]
            before = cur["score1x"]
            end_rec, is_cl = steepest_descent_joint(
                ledger,
                cur,
                spec,
                target_d=1,
                stats=stats,
                max_rounds=25,
                deadline=deadline_stage1c,
                include_onset_every=1,
                max_alt_onset_moves=90,
                include_root_swaps=True,
            )
            update_bests([end_rec])
            if end_rec["hash"] == bests[tname]["hash"]:
                closed_flags[tname] = is_cl
            print(
                f"  Closed {tname:18s}: {before:.6f} -> {bests[tname]['score1x']:.6f} (closed={closed_flags.get(tname, False)}, evals={ledger.new_evals}, t={time.monotonic()-t_start:.0f}s)",
                flush=True,
            )
            save_checkpoint(CKPT_PATH, f"stage1c_{tname}", bests, closed_flags, ledger.new_evals, time.monotonic() - t_start)

        # Cross-track dominance check: check if any champion from another track improves any track, then re-close if changed!
        for _ in range(2):
            changed = []
            for r in list(bests.values()):
                for spec in TRACK_SPECS:
                    tname = spec["name"]
                    if satisfies_track(r, spec, target_d=1):
                        if tname not in bests or r["score1x"] < bests[tname]["score1x"] - 1e-7:
                            bests[tname] = r
                            closed_flags[tname] = False
                            changed.append(tname)
            if not changed:
                break
            for tname in changed:
                if time.monotonic() >= deadline_stage1c:
                    break
                spec = TRACK_MAP[tname]
                end_rec, is_cl = steepest_descent_joint(
                    ledger,
                    bests[tname],
                    spec,
                    target_d=1,
                    stats=stats,
                    max_rounds=15,
                    deadline=deadline_stage1c,
                    include_onset_every=1,
                    max_alt_onset_moves=90,
                    include_root_swaps=True,
                )
                update_bests([end_rec])
                if end_rec["hash"] == bests[tname]["hash"]:
                    closed_flags[tname] = is_cl

    finally:
        pool.close()

    # ── Final Audit: Frozen + Latest Upstream v5 Table + Occupied Buckets ──
    print(f"\n[Final Audit] Re-evaluating all unique D=1 champions under frozen & latest upstream v5 tables...", flush=True)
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

    # Print comprehensive final summary
    print(f"\n=== PHASE 1 (D=1) FINAL FRONTIER SUMMARY (total new evals={ledger.new_evals}, elapsed={(time.monotonic()-t_start)/60:.1f} min) ===", flush=True)
    for e in entries:
        m = e["memory"]
        eg = e["ergonomics"]
        frz = e["frozen"]
        v5 = e["latestUpstreamV5"]
        t0 = e["tracks"][0]
        d0_sc = d0_map.get(t0)
        d0_str = f"vsD0={frz['score1x']-d0_sc:+.4f}" if d0_sc is not None else "vsD0=   n/a"
        cl = "C" if e["closed"] else "."
        print(
            f"  [{cl}] {','.join(e['tracks']):30s} | frz={frz['score1x']:.6f}({frz['deltaVsLiandao']:+.4f}, {d0_str}) "
            f"5x={frz['scenarios']['5']:.5f} | v5Δ={v5['deltaVsLiandao']:+.4f} | G{m['g']} M={m['lower']:2d}/{m['guard']:2d} B={e['occupiedBuckets']} | "
            f"{e['onset']:28s} | LP4={100*eg['lpPeak4']:4.2f}% RP4={100*eg['rpPeak4']:4.2f}% LI4={100*eg['liPeak4']:5.2f}% RI4={100*eg['riPeak4']:5.2f}% H5={100*eg['homeQ5']:5.2f}% SFBc={100*eg['sfbChar']:4.2f}%",
            flush=True,
        )

    out_payload = {
        "version": "toned-2323-d1-samecol-ckt61-v7-v1",
        "contract": {
            "capacity": [23, 23],
            "soundKeys": "BCDEFGHJKLMNPQRSTWXYZ;/",
            "auxiliaryKeySet": "AVUIO",
            "shapeKeysByMeaning": "AVUIO",
            "toneKeysByTone": "IVUAO",
            "toneDigitsByShapeMeaning": "42310",
            "toneRegions": {"tone4_upper": "QWERTYP", "tone23_home": "SDFGHJKL;", "tone15_lower": "ZXCBNM/"},
            "wordAuxiliaryPolicy": {"word2": "21", "word3": "231", "word4": "14"},
            "D": 1,
            "wy": 0,
            "carriers": 1,
            "ckt61Version": "ckt61-progressive-annealing-v7-pair-merge",
            "profile": "21x21-toned",
        },
        "baselineLiandao": baseline,
        "totalEvaluatedPhase1": ledger.new_evals,
        "elapsedSeconds": round(time.monotonic() - t_start, 1),
        "finalists": entries,
    }
    OUT_JSON.write_text(json.dumps(out_payload, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"\nSaved D=1 frontier JSON -> {OUT_JSON}", flush=True)


if __name__ == "__main__":
    main()
