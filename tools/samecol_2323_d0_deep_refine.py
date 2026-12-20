"""Stage 3: Targeted ergonomic breakthroughs (rp45/rp55/rp75/unrestricted),
exhaustive 1-hop closure on top Pareto champions, and latest-upstream v5 table
sensitivity verification for 23x23 (21 + ;/) D=0 same-column layouts.
"""
from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2323_common import (
    CACHE,
    COLUMN_FAMILIES_23,
    ROOTS_18,
    RP_TIERS,
    TONE_REGIONS_23,
    WorkerPool,
    build_d0_first_keys,
    canonicalize_state,
    format_layout_diagram,
    memory_2323,
    state_hash,
)


def min_merges_for_g(g: int) -> int:
    return max(0, g - 7) + max(0, g - 9) + max(0, g - 7)


def satisfies_family(state: dict, family: str) -> bool:
    gk = state["groupKeys"]
    g = len(gk[0])
    triples = {(gk[0][i], gk[1][i], gk[2][i]) for i in range(g)}
    return all(col in triples for col in COLUMN_FAMILIES_23[family])


def locked_indices(state: dict, family: str) -> set[int]:
    gk = state["groupKeys"]
    g = len(gk[0])
    cols = set(COLUMN_FAMILIES_23[family])
    return {i for i in range(g) if (gk[0][i], gk[1][i], gk[2][i]) in cols}


def generate_1hop_neighbors(
    state: dict,
    family: str,
    onset_alts: list[tuple[str, str, str, str]],
    max_merges: int,
    allow_row_swaps: bool = True,
    include_root_swaps: bool = True,
) -> list[dict]:
    """Full structured 1-hop neighborhood:
    1. Every single-root move (18 roots -> other groups)
    2. Every 2-root swap between distinct groups (high-impact pairs)
    3. Every unlocked row-key reassignment within TONE_REGIONS_23 (preserving merges <= max_merges)
    4. Every unlocked same-row key swap
    5. Every group-pair triple swap (re-assigning which groups hold which columns)
    6. Every onset alternative in onset_alts
    """
    gk = state["groupKeys"]
    p = state["partition"]
    fk = state["firstKeys"]
    g = len(gk[0])
    locked = locked_indices(state, family)
    unlocked = [i for i in range(g) if i not in locked]
    out: list[dict] = []

    def try_add(st: dict):
        st = canonicalize_state(st)
        m = memory_2323(st)
        if m["valid"] and m["g"] == g and m["merges"] <= max_merges and satisfies_family(st, family):
            out.append(st)

    # 1. All single-root moves (preserving non-empty groups)
    counts = [p.count(i) for i in range(g)]
    for r in range(18):
        if counts[p[r]] < 2:
            continue
        for dst in range(g):
            if dst != p[r]:
                p2 = list(p)
                p2[r] = dst
                try_add({"firstKeys": list(fk), "groupKeys": [list(row) for row in gk], "partition": p2})

    # 2. All unlocked single-key reassignments
    for gi in unlocked:
        for row in range(3):
            for nk in TONE_REGIONS_23[row]:
                if nk != gk[row][gi]:
                    gk2 = [list(rr) for rr in gk]
                    gk2[row][gi] = nk
                    try_add({"firstKeys": list(fk), "groupKeys": gk2, "partition": list(p)})

    # 3. Unlocked same-row key swaps (including between locked & unlocked only if unlocked-unlocked)
    if allow_row_swaps:
        for row in range(3):
            for i_idx in range(len(unlocked)):
                for j_idx in range(i_idx + 1, len(unlocked)):
                    g1, g2 = unlocked[i_idx], unlocked[j_idx]
                    if gk[row][g1] != gk[row][g2]:
                        gk2 = [list(rr) for rr in gk]
                        gk2[row][g1], gk2[row][g2] = gk2[row][g2], gk2[row][g1]
                        try_add({"firstKeys": list(fk), "groupKeys": gk2, "partition": list(p)})

    # 4. All onset alternatives
    for zh, ch, sh, aeo in onset_alts:
        fk2 = build_d0_first_keys(zh, ch, sh, aeo)
        if fk2 != fk:
            try_add({"firstKeys": fk2, "groupKeys": [list(row) for row in gk], "partition": list(p)})

    # 5. Selected high-value 2-root swaps (all pairs among distinct groups)
    if include_root_swaps:
        for r1 in range(18):
            for r2 in range(r1 + 1, 18):
                if p[r1] != p[r2]:
                    p2 = list(p)
                    p2[r1], p2[r2] = p2[r2], p2[r1]
                    try_add({"firstKeys": list(fk), "groupKeys": [list(row) for row in gk], "partition": p2})

    return out


def main():
    began = time.monotonic()
    s2 = json.loads((CACHE / "stage2_d0_frontier.json").read_text(encoding="utf8"))

    # Seed pool from Stage 2 winners + hand-crafted ergonomic breakthrough seeds
    # (fixing P-key final overload in K/;/E// and K/;/E/C and ;/K/E/C!)
    evaluated: dict[str, dict] = {}
    for tier_name, tdata in s2["tiers"].items():
        for rec in list(tdata["top10"]) + list(tdata["byCellBest"].values()):
            evaluated[rec["hash"]] = rec

    pool = WorkerPool(n_workers=12)

    def eval_batch(states: list[tuple[dict, str]]) -> list[dict]:
        to_run = []
        seen = set()
        for st, tag in states:
            st = canonicalize_state(st)
            h = state_hash(st)
            if h in evaluated or h in seen:
                continue
            m = memory_2323(st)
            if not m["valid"]:
                continue
            seen.add(h)
            to_run.append((h, st, m, tag))
        if not to_run:
            return []
        res_list = pool.evaluate_batch([(h, st) for h, st, _, _ in to_run])
        out = []
        for (h, st, m, tag), res in zip(to_run, res_list):
            rec = {
                "hash": h,
                "tag": tag,
                "state": st,
                "memory": m,
                "score1x": res["score"],
                "scenarios": res["scenarios"],
                "ergonomics": res["ergonomics"],
            }
            evaluated[h] = rec
            out.append(rec)
        return out

    try:
        # ── Step 3A: Targeted Ergonomic Breakthrough Seeds ──
        # Key insight from Stage 2 diagnostics:
        # 1) e4324098cb (K/;/E//, 8.97134) had RP4=7.025% ONLY because en/n/o/ong was on P!
        #    Moving en/n/o/ong off P onto Q/R/W and putting ou or er/v on P;/ pushes it right into rp55 (<=5.5%) at ~8.97-9.00!
        # 2) 32064285a3 (K/;/E/C, 9.08572, 5 cols) had RP4=5.039% ONLY because ou was on P;/!
        #    Putting a tiny group (er/v, or moving ou off P to R/W) pushes K/;/E/C & S/;/E/C right into rp45 (<=4.5%)!
        # 3) ;/K/E/C & ;/S/E/C (zh=;) had RP4=7.40% on lightP — let's seed them with clean 0-P-overload layouts in rp75!
        # 4) Also seed ultra-low-M G=8 (M=11~13/17) across all 4 tiers!
        s_rp55 = s2["tiers"]["rp55"]["top10"][0]["state"]
        s_rp75 = s2["tiers"]["rp75"]["top10"][0]["state"]
        s_unr = s2["tiers"]["unrestricted"]["top10"][0]["state"]
        s_rp45 = s2["tiers"]["rp45"]["top10"][0]["state"]

        breakthrough_seeds: list[tuple[dict, str]] = []

        # (A) Fix P-key overload on s_rp75 (e4324098cb) -> drop into rp55 (<=5.5%) and rp45 (<=4.5%)!
        # s_rp75 groups:
        #   0:a/er (W S X), 1:ao/eng/v (E D C), 2:i (T G B), 3:ai/ang (Y H N),
        #   4:en/n/o/ong (P K M), 5:e/ei (Q L Z), 6:ng/u (W J B), 7:an (R F N), 8:ou (R ; /)
        # Notice swapping upper key of group 4 (P) with Q or R or W, and putting group 8 (ou) on P;/ (5 cols!) or leaving P empty!
        for onsets_tag, onset_list in [
            ("rp55_fix", [("K", ";", "E", "/"), ("K", "/", "E", ";"), ("S", ";", "E", "/"), ("S", "/", "E", ";")]),
            ("rp45_fix", [("K", ";", "E", "C"), ("S", ";", "E", "C"), ("K", ";", "E", "R"), ("S", ";", "E", "R"), ("K", "/", "E", "C")]),
            ("rp75_zhS", [(";", "K", "E", "C"), (";", "S", "E", "C"), (";", "K", "E", "R"), (";", "S", "E", "R")]),
            ("unr_fix", [(";", "/", "E", "R"), (";", "/", "E", "C"), ("/", ";", "E", "R"), ("/", ";", "E", "C")]),
        ]:
            for zh, ch, sh, aeo in onset_list:
                fk = build_d0_first_keys(zh, ch, sh, aeo)
                # Variant 1: en/n/o/ong -> Q K M, e/ei -> R L Z, ou -> P ; / (5 cols! P;/ = ou)
                gk_v1 = [
                    ["W", "E", "T", "Y", "Q", "R", "W", "R", "P"],
                    ["S", "D", "G", "H", "K", "L", "J", "F", ";"],
                    ["X", "C", "B", "N", "M", "Z", "B", "N", "/"],
                ]
                # Variant 2: ZERO finals on P! en/n/o/ong -> Q K M, e/ei -> R L Z, ou -> W ; / (or R ; /)
                gk_v2 = [
                    ["W", "E", "T", "Y", "Q", "R", "W", "R", "W"],
                    ["S", "D", "G", "H", "K", "L", "J", "F", ";"],
                    ["X", "C", "B", "N", "M", "Z", "B", "N", "/"],
                ]
                gk_v3 = [
                    ["W", "E", "T", "Y", "Q", "R", "W", "Q", "R"],
                    ["S", "D", "G", "H", "K", "L", "J", "F", ";"],
                    ["X", "C", "B", "N", "M", "Z", "B", "N", "/"],
                ]
                # Variant 4: P;/ has TINY {er, v}, ou merges back with a on WSX! (5 cols, almost ZERO rhyme RP!)
                # part_tinyP: 0:a/ou, 1:ao/eng, 2:i, 3:ai/ang, 4:en/n/ng/o/ong, 5:e/ei, 6:u, 7:an, 8:er/v
                part_tinyP = [0, 3, 7, 3, 1, 5, 5, 4, 1, 8, 2, 4, 4, 4, 4, 0, 6, 8]
                # Also variant where ng moves to u (group 6) or n moves to e/ei
                part_tinyP2 = [0, 3, 7, 3, 1, 5, 5, 4, 1, 8, 2, 4, 6, 4, 4, 0, 6, 8]
                # Variant 5: G=8 ultra-low-M (M=12/17) with ZERO finals on P!
                # 0:a/ou(WSX), 1:ao/eng/er/v(EDC), 2:i(TGB), 3:ai/ang(YHN), 4:en/n/ng/o/ong(QKM), 5:e/ei(RLZ), 6:u(WJ/), 7:an(RFN)
                gk_g8_noP = [
                    ["W", "E", "T", "Y", "Q", "R", "W", "R"],
                    ["S", "D", "G", "H", "K", "L", "J", "F"],
                    ["X", "C", "B", "N", "M", "Z", "/", "N"],
                ]
                gk_g8_semi = [
                    ["W", "E", "T", "Y", "Q", "R", "W", "R"],
                    ["S", "D", "G", "H", "K", ";", "J", "F"],
                    ["X", "C", "B", "N", "M", "/", "Z", "N"],
                ]
                part_g8 = [0, 3, 7, 3, 1, 5, 5, 4, 1, 1, 2, 4, 4, 4, 4, 0, 6, 1]
                part_g8_ng = [0, 3, 7, 3, 1, 5, 5, 4, 1, 1, 2, 4, 6, 4, 4, 0, 6, 1]
                # Variant 6: vsplit5 G=9 with light P;/ (6 cols!) or 0-P (5 cols!)
                gk_vs5_noP = [
                    ["W", "E", "R", "T", "Y", "Q", "W", "R", "Q"],
                    ["S", "D", "F", "G", "H", "K", "J", ";", "L"],
                    ["Z", "X", "C", "B", "N", "M", "/", "N", "M"],
                ]
                gk_vs5_pcol = [
                    ["W", "E", "R", "T", "Y", "Q", "W", "Q", "P"],
                    ["S", "D", "F", "G", "H", "K", "J", "L", ";"],
                    ["Z", "X", "C", "B", "N", "M", "B", "N", "/"],
                ]
                # part for vs5: 0:a/ou(WSZ), 1:ao/eng(EDX), 2:an(RFC), 3:i(TGB), 4:ai/ang(YHN), 5:en/n/ng/o/ong(QKM), 6:u(WJ/), 7:e/ei(QLN), 8:er/v(P;/)
                part_vs5_tinyP = [0, 4, 2, 4, 1, 7, 7, 5, 1, 8, 3, 5, 5, 5, 5, 0, 6, 8]
                # part for vs5 with ou on P;/: 0:a(WSZ), 1:ao/eng/er/v(EDX), 2:an(RFC), 3:i(TGB), 4:ai/ang(YHN), 5:en/n/ng/o/ong(QKM), 6:u(WJB), 7:e/ei(QLN), 8:ou(P;/)
                part_vs5_ouP = [0, 4, 2, 4, 1, 7, 7, 5, 1, 1, 3, 5, 5, 5, 5, 8, 6, 1]

                # Note: s_rp75's exact partition (using indices matching gk_v1..v3)
                p75 = s_rp75["partition"]
                for gk_c, pt_c, sub in [
                    (gk_v1, p75, "v1_ouPcol"),
                    (gk_v2, p75, "v2_noP"),
                    (gk_v3, p75, "v3_noP2"),
                    (gk_v1, part_tinyP, "v4_tinyP"),
                    (gk_v1, part_tinyP2, "v4_tinyP2"),
                    (gk_v2, part_tinyP, "v4_noP_tiny"),
                    (gk_g8_noP, part_g8, "g8_noP"),
                    (gk_g8_noP, part_g8_ng, "g8_noP_ng"),
                    (gk_g8_semi, part_g8, "g8_semi"),
                    (gk_vs5_noP, part_vs5_ouP, "vs5_noP"),
                    (gk_vs5_pcol, part_vs5_tinyP, "vs5_pcol_tiny"),
                    (gk_vs5_pcol, part_vs5_ouP, "vs5_pcol_ou"),
                ]:
                    breakthrough_seeds.append(
                        ({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk_c], "partition": list(pt_c)}, f"{onsets_tag}|{sub}")
                    )

        print(f"Step 3A: Evaluating {len(breakthrough_seeds)} targeted ergonomic breakthrough seeds...", flush=True)
        eval_batch(breakthrough_seeds)
        print(f"  Step 3A done (total={len(evaluated)}, t={time.monotonic()-began:.1f}s)", flush=True)

        # Print interim breakthrough check!
        for tier_name, rp_cap in RP_TIERS:
            cands = [
                r for r in evaluated.values()
                if r["ergonomics"]["rpPeak4"] <= rp_cap
                and (tier_name == "unrestricted" or r["ergonomics"]["lpPeak4"] <= 0.0925)
            ]
            cands.sort(key=lambda r: r["score1x"])
            print(f"  [{tier_name:12s}] best={cands[0]['score1x']:.6f} (hash={cands[0]['hash'][:10]}, G{cands[0]['memory']['g']} M={cands[0]['memory']['lower']}/{cands[0]['memory']['guard']}, LP={100*cands[0]['ergonomics']['lpPeak4']:.2f}% RP={100*cands[0]['ergonomics']['rpPeak4']:.2f}%)", flush=True)

        # ── Step 3B: Exhaustive 1-Hop Steepest Descent / Closure on Top Targets per Tier & Family ──
        # Define target tracks to close to strict 1-hop optimality!
        tracks = [
            # (label, rp_cap, lp_cap, family, max_g, max_m_lower, onset_alts)
            ("rp45_wsx4", 0.045, 0.0915, "wsx4", 9, 15, [("K",";","E","C"),("S",";","E","C"),("K",";","E","R"),("S",";","E","R"),("K","/","E","C"),("K","S","E",";"),("S","K","E",";")]),
            ("rp45_wsx4_pcol", 0.045, 0.0915, "wsx4_pcol", 9, 15, [("K",";","E","C"),("S",";","E","C"),("K",";","E","R"),("S",";","E","R"),("K","S","E",";"),("S","K","E",";")]),
            ("rp45_g8_lowM", 0.045, 0.0915, "wsx4", 8, 13, [("K",";","E","C"),("S",";","E","C"),("K",";","E","R"),("K","S","E",";"),("S","K","E",";")]),
            ("rp55_wsx4", 0.055, 0.0915, "wsx4", 9, 15, [("K",";","E","/"),("K","/","E",";"),("S",";","E","/"),("S","/","E",";"),("K",";","E","C"),("S",";","E","C")]),
            ("rp55_wsx4_pcol", 0.055, 0.0915, "wsx4_pcol", 9, 15, [("K",";","E","/"),("K","/","E",";"),("S",";","E","/"),("S","/","E",";"),("K",";","E","C"),("S",";","E","C")]),
            ("rp55_g8_lowM", 0.055, 0.0915, "wsx4", 8, 13, [("K",";","E","/"),("K","/","E",";"),("S",";","E","/"),("K",";","E","C")]),
            ("rp55_vsplit5", 0.055, 0.0925, "vsplit5", 9, 16, [("K",";","E","/"),("K","/","E",";"),("S",";","E","/"),("K",";","E","C")]),
            ("rp75_wsx4", 0.075, 0.0915, "wsx4", 9, 15, [("K",";","E","/"),("K","/","E",";"),("S",";","E","/"),(";","K","E","C"),(";","S","E","C"),(";","K","E","R"),(";","S","E","R")]),
            ("rp75_wsx4_pcol", 0.075, 0.0925, "wsx4_pcol", 9, 16, [("K",";","E","/"),("K","/","E",";"),(";","K","E","C"),(";","S","E","C"),(";","K","E","R")]),
            ("rp75_vsplit5", 0.075, 0.0925, "vsplit5", 9, 15, [("K",";","E","/"),(";","K","E","C"),(";","S","E","C"),(";","K","E","R")]),
            ("unr_wsx4", 1.0, 0.0915, "wsx4", 9, 15, [(";","/","E","R"),(";","/","E","C"),("/",";","E","R"),("/",";","E","C"),("/","E",";","C")]),
            ("unr_g8_lowM", 1.0, 0.0915, "wsx4", 8, 13, [(";","/","E","R"),(";","/","E","C"),("/",";","E","R"),("/",";","E","C")]),
            ("unr_vsplit5", 1.0, 0.115, "vsplit5", 9, 16, [(";","/","E","R"),(";","/","E","C"),("/",";","E","R"),("/",";","E","C")]),
            ("unr_vsplit5_pcol", 1.0, 0.115, "vsplit5_pcol", 9, 16, [(";","/","E","R"),(";","/","E","C"),("/",";","E","R"),("/",";","E","C")]),
        ]

        closed_results: dict[str, dict] = {}
        for label, rp_cap, lp_cap, fam, max_g, max_m, onset_alts in tracks:
            req_cols = len(COLUMN_FAMILIES_23[fam])

            def find_best():
                cands = [
                    r for r in evaluated.values()
                    if r["ergonomics"]["rpPeak4"] <= rp_cap
                    and r["ergonomics"]["lpPeak4"] <= lp_cap
                    and r["memory"]["familyMatches"][fam] == req_cols
                    and r["memory"]["g"] <= max_g
                    and r["memory"]["lower"] <= max_m
                ]
                return min(cands, key=lambda r: r["score1x"]) if cands else None

            cur = find_best()
            if cur is None:
                print(f"  [Track {label}] NO feasible seed!", flush=True)
                continue

            # Phase 1: fast steepest descent (single-root + key + onset, ~140 evals/step) up to 6 steps
            # Phase 2: full 1-hop closure including all 2-root swaps (~310 evals) up to 2 passes
            closed = False
            for step_i in range(1, 9):
                g = cur["memory"]["g"]
                max_merges = max(min_merges_for_g(g), cur["memory"]["merges"])
                fast_phase = step_i <= 6
                nbrs = generate_1hop_neighbors(
                    cur["state"],
                    fam,
                    onset_alts,
                    max_merges=max_merges,
                    include_root_swaps=not fast_phase,
                )
                new_recs = eval_batch([(st, f"1hop|{label}|s{step_i}") for st in nbrs])
                nxt = find_best()
                if nxt is not None and nxt["score1x"] < cur["score1x"] - 1e-9:
                    delta = nxt["score1x"] - cur["score1x"]
                    cur = nxt
                    print(
                        f"  [Track {label:16s} step {step_i}] IMPROVED {delta:+.6f} -> {cur['score1x']:.6f} "
                        f"(G{cur['memory']['g']} M={cur['memory']['lower']}/{cur['memory']['guard']} "
                        f"LP={100*cur['ergonomics']['lpPeak4']:.2f}% RP={100*cur['ergonomics']['rpPeak4']:.2f}% "
                        f"RI={100*cur['ergonomics']['riPeak4']:.2f}%, +{len(new_recs)} evals)",
                        flush=True,
                    )
                else:
                    if fast_phase:
                        # Immediately run full 2-root swap closure pass!
                        nbrs_full = generate_1hop_neighbors(
                            cur["state"], fam, onset_alts, max_merges=max_merges, include_root_swaps=True
                        )
                        new_full = eval_batch([(st, f"1hop_full|{label}|s{step_i}") for st in nbrs_full])
                        nxt2 = find_best()
                        if nxt2 is not None and nxt2["score1x"] < cur["score1x"] - 1e-9:
                            delta = nxt2["score1x"] - cur["score1x"]
                            cur = nxt2
                            print(
                                f"  [Track {label:16s} full {step_i}] IMPROVED {delta:+.6f} -> {cur['score1x']:.6f} "
                                f"(G{cur['memory']['g']} M={cur['memory']['lower']}/{cur['memory']['guard']} "
                                f"LP={100*cur['ergonomics']['lpPeak4']:.2f}% RP={100*cur['ergonomics']['rpPeak4']:.2f}% "
                                f"RI={100*cur['ergonomics']['riPeak4']:.2f}%, +{len(new_full)} evals)",
                                flush=True,
                            )
                            continue
                        closed = True
                        print(
                            f"  [Track {label:16s} full {step_i}] 1-HOP CLOSED at {cur['score1x']:.6f} "
                            f"(G{cur['memory']['g']} M={cur['memory']['lower']}/{cur['memory']['guard']} "
                            f"LP={100*cur['ergonomics']['lpPeak4']:.2f}% RP={100*cur['ergonomics']['rpPeak4']:.2f}% "
                            f"RI={100*cur['ergonomics']['riPeak4']:.2f}%, +{len(new_full)} evals)",
                            flush=True,
                        )
                        break
                    else:
                        closed = True
                        print(
                            f"  [Track {label:16s} step {step_i}] 1-HOP CLOSED at {cur['score1x']:.6f} "
                            f"(G{cur['memory']['g']} M={cur['memory']['lower']}/{cur['memory']['guard']} "
                            f"LP={100*cur['ergonomics']['lpPeak4']:.2f}% RP={100*cur['ergonomics']['rpPeak4']:.2f}% "
                            f"RI={100*cur['ergonomics']['riPeak4']:.2f}%, +{len(new_recs)} evals)",
                            flush=True,
                        )
                        break
            closed_results[label] = {"closed": closed, "record": cur}
            # Incremental checkpoint after every track!
            (CACHE / "stage3_checkpoint.json").write_text(
                json.dumps(
                    {
                        "totalEvaluated": len(evaluated),
                        "elapsedSeconds": time.monotonic() - began,
                        "closedResults": {
                            lb: {
                                "closed": inf["closed"],
                                "hash": inf["record"]["hash"],
                                "score1x": inf["record"]["score1x"],
                                "scenarios": inf["record"]["scenarios"],
                                "memory": inf["record"]["memory"],
                                "ergonomics": inf["record"]["ergonomics"],
                                "state": inf["record"]["state"],
                            }
                            for lb, inf in closed_results.items()
                        },
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf8",
            )

        # Close frozen pool before launching latest-upstream v5 pool
        pool.close()

        # ── Step 3C: Latest-Upstream v5 Table Sensitivity Verification ──
        print(f"\nStep 3C: Running latest-upstream v5 sensitivity audit on {len(closed_results)} finalists + production Liandao...", flush=True)
        liandao_cfg = json.loads((ROOT / "research/config/toned-2121-wsx4-nv-qr.json").read_text(encoding="utf8"))
        liandao_state = liandao_cfg["state"]

        # Unique finalists
        finalist_map: dict[str, tuple[list[str], dict]] = {}
        for label, info in closed_results.items():
            rec = info["record"]
            h = rec["hash"]
            if h not in finalist_map:
                finalist_map[h] = ([label], rec)
            else:
                finalist_map[h][0].append(label)

        # Also add best G=10 if any beat G=9 inside each tier!
        for tier_name, rp_cap in RP_TIERS:
            cands = [
                r for r in evaluated.values()
                if r["ergonomics"]["rpPeak4"] <= rp_cap
                and (tier_name == "unrestricted" or r["ergonomics"]["lpPeak4"] <= 0.0925)
                and r["memory"]["g"] == 10
            ]
            if cands:
                best10 = min(cands, key=lambda r: r["score1x"])
                h = best10["hash"]
                if h not in finalist_map:
                    finalist_map[h] = ([f"{tier_name}_g10"], best10)

        # Evaluate Liandao + all finalists freshly on BOTH frozen and latest v5 tables (full ergonomics + exact cross-check)!
        pool_frozen = WorkerPool(n_workers=4)
        try:
            liandao_frozen = pool_frozen.evaluate_state(liandao_state, req_id="liandao_frozen")
            frz_items = [(h, rec["state"]) for h, (_, rec) in finalist_map.items()]
            frz_res = pool_frozen.evaluate_batch(frz_items)
        finally:
            pool_frozen.close()

        pool_v5 = WorkerPool(
            n_workers=4,
            motor_path=CACHE / "motor_latest_v5.json",
            error_path=CACHE / "error_latest_v5.json",
        )
        try:
            liandao_v5 = pool_v5.evaluate_state(liandao_state, req_id="liandao_v5")
            v5_items = [(h, rec["state"]) for h, (_, rec) in finalist_map.items()]
            v5_res = pool_v5.evaluate_batch(v5_items)
        finally:
            pool_v5.close()

        # Re-normalize v5 scores relative to Liandao = 9.104905 anchor (same ratio scale)
        liandao_v5_raw = liandao_v5["score"]
        liandao_fr_raw = liandao_frozen["score"]

        # Compute occupied buckets on 1,407 toned syllables for every finalist!
        # Load the 1,407 toned syllables from benchmark repo fixture
        inv = json.loads((ROOT / "research/config/ckt-v51-toned-2121-seeds.json").read_text(encoding="utf8"))
        onsets_src = json.loads((ROOT / "research/config/toned-2126-v52-onset-atoms.json").read_text(encoding="utf8"))
        tokens_src = json.loads((ROOT / "research/notes/2026-11-19-toned-2126-v52-r2-refine-finalists.json").read_text(encoding="utf8"))
        decomp = {r["pinyin"]: r for r in inv["decomposition"]}
        roots_sorted = sorted({r["fullFinal"] if r["rhymeBody"] == "_" else r["rhymeBody"] for r in inv["decomposition"]})
        root_idx = {r: i for i, r in enumerate(roots_sorted)}
        tone_row_map = {"1": 2, "2": 1, "3": 1, "4": 0, "5": 2}
        syl_triples = [
            (a, tone_row_map[p[-1]], root_idx[decomp[p[:-1]]["fullFinal"] if decomp[p[:-1]]["rhymeBody"] == "_" else decomp[p[:-1]]["rhymeBody"]])
            for p, a in zip(tokens_src["tokenKeys"], onsets_src["tokenAtoms"])
        ]

        def occupied_buckets(st: dict) -> int:
            fk = st["firstKeys"]
            gk = st["groupKeys"]
            pt = st["partition"]
            return len({(fk[a], gk[tr][pt[ri]]) for a, tr, ri in syl_triples})

        print(f"\n=== FINAL PARETO FRONTIER + LATEST UPSTREAM v5 SENSITIVITY AUDIT (total evals={len(evaluated)}, t={time.monotonic()-began:.1f}s) ===")
        print(f"Baseline Liandao (21x21 D=2 M=15/20): frozen={liandao_fr_raw:.6f} (5x={liandao_frozen['scenarios']['5']:.6f}) | latest_v5_raw={liandao_v5_raw:.6f} | buckets={occupied_buckets(liandao_state)}")
        print(f"  Liandao Ergo: LP4={100*liandao_frozen['ergonomics']['lpPeak4']:.2f}% RP4={100*liandao_frozen['ergonomics']['rpPeak4']:.2f}% LI4={100*liandao_frozen['ergonomics']['liPeak4']:.2f}% RI4={100*liandao_frozen['ergonomics']['riPeak4']:.2f}% Home5={100*liandao_frozen['ergonomics']['homeQ5']:.2f}% SFBc={100*liandao_frozen['ergonomics']['sfbChar']:.2f}%")

        finalist_records = []
        for (h, (labels, rec)), rfrz, rv5 in zip(finalist_map.items(), frz_res, v5_res):
            m = rec["memory"]
            e = rfrz["ergonomics"]
            fk = rec["state"]["firstKeys"]
            onset_str = f"zh={fk[25]} ch={fk[2]} sh={fk[16]} AEO={fk[20]}"
            df = rfrz["score"] - liandao_fr_raw
            dv5 = rv5["score"] - liandao_v5_raw
            bkt = occupied_buckets(rec["state"])
            entry = {
                "hash": h,
                "tracks": labels,
                "closed": any(closed_results.get(lb, {}).get("closed", False) for lb in labels),
                "onset": onset_str,
                "memory": m,
                "occupiedBuckets": bkt,
                "frozen": {
                    "score1x": rfrz["score"],
                    "deltaVsLiandao": df,
                    "scenarios": rfrz["scenarios"],
                },
                "latestUpstreamV5": {
                    "score1x": rv5["score"],
                    "deltaVsLiandao": dv5,
                    "scenarios": rv5["scenarios"],
                },
                "ergonomics": {
                    k: e[k]
                    for k in (
                        "lpPeak4", "rpPeak4", "liPeak4", "riPeak4", "maxFingerPeak4",
                        "lpPeak5", "rpPeak5", "liPeak5", "riPeak5", "maxFingerPeak5",
                        "lpQ5", "rpQ5", "liQ5", "riQ5", "homeQ5", "sfbChar", "sfbQ5",
                        "keyP_Q5", "keySemi_Q5", "keySlash_Q5",
                        "fingerRatios",
                    )
                },
                "state": rec["state"],
                "diagram": format_layout_diagram(rec["state"]),
            }
            finalist_records.append(entry)

        finalist_records.sort(key=lambda x: x["frozen"]["score1x"])
        for entry in finalist_records:
            m = entry["memory"]
            e = entry["ergonomics"]
            frz = entry["frozen"]
            v5 = entry["latestUpstreamV5"]
            cols_str = f"wsx{m['samecolWsx']}/pcol{int(m['usesPcol'])}/vs{m['samecolVsplit']}"
            print(
                f"  {','.join(entry['tracks']):28s} | frz={frz['score1x']:.6f}({frz['deltaVsLiandao']:+.4f}) 5x={frz['scenarios']['5']:.5f} | "
                f"v5Δ={v5['deltaVsLiandao']:+.4f} | G{m['g']:2d} M={m['lower']:2d}/{m['guard']:2d} B={entry['occupiedBuckets']} {cols_str} | "
                f"{entry['onset']:22s} | LP4={100*e['lpPeak4']:5.2f}% RP4={100*e['rpPeak4']:5.2f}% LI4={100*e['liPeak4']:5.2f}% RI4={100*e['riPeak4']:5.2f}% H5={100*e['homeQ5']:5.2f}% SFBc={100*e['sfbChar']:5.2f}%",
                flush=True,
            )

        out_json = ROOT / "research/config/toned-2323-d0-samecol-ckt61-v7-frontier.json"
        out_json.write_text(
            json.dumps(
                {
                    "version": "toned-2323-d0-samecol-ckt61-v7-v1",
                    "contract": {
                        "capacity": [23, 23],
                        "soundKeys": "BCDEFGHJKLMNPQRSTWXYZ;/",
                        "auxiliaryKeySet": "AVUIO",
                        "shapeKeysByMeaning": "AVUIO",
                        "toneKeysByTone": "IVUAO",
                        "toneDigitsByShapeMeaning": "42310",
                        "toneRegions": {"tone4_upper": "QWERTYP", "tone23_home": "SDFGHJKL;", "tone15_lower": "ZXCBNM/"},
                        "wordAuxiliaryPolicy": {"word2": "21", "word3": "231", "word4": "14"},
                        "D": 0,
                        "wy": 0,
                        "carriers": 1,
                        "ckt61Version": "ckt61-progressive-annealing-v7-pair-merge",
                        "profile": "21x21-toned",
                    },
                    "baselineLiandao": {
                        "id": "T2121-WSX4-G8-M15-NV-QR",
                        "layoutId": "WSX4-LOCAL-3adc870fdde4",
                        "occupiedBuckets": occupied_buckets(liandao_state),
                        "frozen": {
                            "score1x": liandao_fr_raw,
                            "scenarios": liandao_frozen["scenarios"],
                        },
                        "latestUpstreamV5": {
                            "score1x": liandao_v5_raw,
                            "scenarios": liandao_v5["scenarios"],
                        },
                        "ergonomics": {
                            k: liandao_frozen["ergonomics"][k]
                            for k in (
                                "lpPeak4", "rpPeak4", "liPeak4", "riPeak4", "maxFingerPeak4",
                                "lpPeak5", "rpPeak5", "liPeak5", "riPeak5", "maxFingerPeak5",
                                "lpQ5", "rpQ5", "liQ5", "riQ5", "homeQ5", "sfbChar", "sfbQ5",
                                "keyP_Q5", "keySemi_Q5", "keySlash_Q5",
                            )
                        },
                    },
                    "totalEvaluatedStage3": len(evaluated),
                    "finalists": finalist_records,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf8",
        )
        print(f"\nSaved final frontier JSON -> {out_json} (total {time.monotonic()-began:.1f}s)", flush=True)
    except Exception:
        pool.close()
        raise


if __name__ == "__main__":
    main()
