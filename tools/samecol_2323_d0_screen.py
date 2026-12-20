"""Stage 1: Systematic D=0 onset screening across all 4 right-pinky ergonomic tiers
(rpPeak4 <= 4.5%, <= 5.5%, <= 7.5%, unrestricted) on 23x23 (21 + ;/) CKT 6.1 v7.
"""
from __future__ import annotations

import itertools
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2323_common import (
    CACHE,
    RP_TIERS,
    WorkerPool,
    build_d0_first_keys,
    memory_2323,
)


def generate_d0_onsets() -> list[tuple[str, str, str, str, str]]:
    """Return list of (tag, zh, ch, sh, aeo) unique D=0 onset skeletons."""
    seen: set[tuple[str, str, str, str]] = set()
    out: list[tuple[str, str, str, str, str]] = []

    def add(tag: str, zh: str, ch: str, sh: str, aeo: str):
        if len({zh, ch, sh}) < 3:
            return
        key = (zh, ch, sh, aeo)
        if key not in seen:
            seen.add(key)
            out.append((tag, zh, ch, sh, aeo))

    # 1. Pure 3-free: {zh, ch, sh} = perm(E, ;, /)
    for zh, ch, sh in itertools.permutations(("E", ";", "/")):
        for aeo in ("R", "C", "N", "K", "S", "Q", "Z", "B", "E", ";", "/"):
            add("3free", zh, ch, sh, aeo)

    # 2. Balanced 2-free: sh=E, ch on ; or /, zh on ordinary key (rp45 / rp55!)
    ord_targets = ("K", "S", "C", "R", "N", "F", "T", "B", "L", "M", "Q", "Z", "X", "G", "D")
    for ch in (";", "/"):
        other_p = "/" if ch == ";" else ";"
        for zh in ord_targets:
            for aeo in (other_p, "R", "C", "N"):
                add("2free_shE_chP", zh, ch, "E", aeo)

    # 3. Balanced 2-free: sh=E, zh on ; or /, ch on ordinary key (rp75!)
    for zh in (";", "/"):
        other_p = "/" if zh == ";" else ";"
        for ch in ord_targets:
            for aeo in (other_p, "R", "C", "N"):
                add("2free_shE_zhP", zh, ch, "E", aeo)

    # 4. Balanced 2-free: zh=E, ch on ; or /, sh on ordinary key
    for ch in (";", "/"):
        other_p = "/" if ch == ";" else ";"
        for sh in ("K", "S", "C", "R", "N", "F", "T", "B", "L", "Q", "Z"):
            for aeo in (other_p, "R", "C"):
                add("2free_zhE_chP", "E", ch, sh, aeo)

    # 5. Ultra-low right-pinky (0 retroflex on ; /): sh=E, {zh, ch} on ordinary keys, aeo on ; / R C N
    low_ord = ("K", "S", "C", "R", "N", "F", "T", "Z", "B", "L")
    for zh in low_ord:
        for ch in low_ord:
            if zh == ch:
                continue
            for aeo in (";", "/", "R"):
                add("0pinky_retro_shE", zh, ch, "E", aeo)

    # 6. Also check ch=E with {zh, sh} on {;, /} or ordinary
    for zh in (";", "/"):
        for sh in ("K", "S", "C", "R", "N"):
            add("2free_chE", zh, "E", sh, "R")
    for sh in (";", "/"):
        for zh in ("K", "S", "C", "R", "N"):
            add("2free_chE", zh, "E", sh, "R")

    return out


def make_templates() -> list[tuple[str, list[list[str]], list[int]]]:
    """Two clean 23x23 rhyme templates for onset screening:
    - T_lightP: G=9 wsx4 with 0 home-row merges and VERY light right-pinky rhyme load (only u on P/;/ or minimal er/v on P;/),
      so onset right-pinky bounds are cleanly exposed without being swamped by finals.
    - T_wsx4_g9: G=9 wsx4 where ; and / carry moderate finals (e/ei on Q/;/, u on W/J//) with 0 home merges!
    """
    # ROOTS_18 = [a, ai, an, ang, ao, e, ei, en, eng, er, i, n, ng, o, ong, ou, u, v]
    #             0  1   2   3    4   5  6   7   8    9  10 11 12 13 14   15  16 17
    # Template 1: G=9, 0 home merges, light right-pinky (only group 8 = {er, v} on P, ;, /)
    # Groups:
    # 0: a, ou -> W S X (col)
    # 1: ao, eng -> E D C (col)
    # 2: i -> T G B (col)
    # 3: ai, ang -> Y H N (col)
    # 4: en, n, ng, o, ong -> Q K M
    # 5: e, ei -> R L Z
    # 6: u -> W J /
    # 7: an -> R F N
    # 8: er, v -> P ; /  (tiny frequency ~1% -> exposes true onset RP!)
    gk1 = [
        ["W", "E", "T", "Y", "Q", "R", "W", "R", "P"],
        ["S", "D", "G", "H", "K", "L", "J", "F", ";"],
        ["X", "C", "B", "N", "M", "Z", "/", "N", "/"],
    ]
    part1 = [0, 3, 7, 3, 1, 5, 5, 4, 1, 8, 2, 4, 4, 4, 4, 0, 6, 8]

    # Template 2: G=9, 0 home merges, P;/ carries a clean medium group {u} while {er, v} joins EDC
    # 0: a, ou -> W S X
    # 1: ao, eng, er, v -> E D C
    # 2: i -> T G B
    # 3: ai, ang -> Y H N
    # 4: en, ng, o, ong -> Q K M
    # 5: e, ei -> R L Z
    # 6: u -> P ; /  (right pinky column!)
    # 7: an -> R F N
    # 8: n (in/vn) -> Q J M
    gk2 = [
        ["W", "E", "T", "Y", "Q", "R", "P", "R", "T"],
        ["S", "D", "G", "H", "K", "L", ";", "F", "J"],
        ["X", "C", "B", "N", "M", "Z", "/", "N", "M"],
    ]
    part2 = [0, 3, 7, 3, 1, 5, 5, 4, 1, 1, 2, 8, 4, 4, 4, 0, 6, 1]

    return [("T1_lightP_g9", gk1, part1), ("T2_uPcol_g9", gk2, part2)]


def main():
    began = time.monotonic()
    onsets = generate_d0_onsets()
    templates = make_templates()
    print(f"Stage 1 D=0 onset screen: {len(onsets)} unique D=0 onsets x {len(templates)} templates = {len(onsets)*len(templates)} exact CKT 6.1 v7 evals", flush=True)

    pool = WorkerPool(n_workers=12)
    try:
        # Phase 1A: Screen ALL onsets on Template 1 (lightP) first to rank cleanly
        t_name, gk1, part1 = templates[0]
        batch = []
        for idx, (tag, zh, ch, sh, aeo) in enumerate(onsets):
            st = {"firstKeys": build_d0_first_keys(zh, ch, sh, aeo), "groupKeys": gk1, "partition": part1}
            batch.append((f"s1_{idx}", st))

        results = pool.evaluate_batch(batch)
        rows = []
        for (tag, zh, ch, sh, aeo), res in zip(onsets, results):
            erg = res["ergonomics"]
            rows.append({
                "tag": tag,
                "zh": zh, "ch": ch, "sh": sh, "aeo": aeo,
                "score1x": res["score"],
                "score5x": res["scenarios"]["5"],
                "lpPeak4": erg["lpPeak4"],
                "rpPeak4": erg["rpPeak4"],
                "liPeak4": erg["liPeak4"],
                "riPeak4": erg["riPeak4"],
                "maxF4": erg["maxFingerPeak4"],
                "lpQ5": erg["lpQ5"],
                "rpQ5": erg["rpQ5"],
                "liQ5": erg["liQ5"],
                "riQ5": erg["riQ5"],
                "homeQ5": erg["homeQ5"],
                "sfbChar": erg["sfbChar"],
            })

        elapsed = time.monotonic() - began
        print(f"Phase 1A done: {len(rows)} evals in {elapsed:.1f}s ({len(rows)/elapsed:.1f} evals/s)", flush=True)

        # Print top 10 per RP tier (filtering LP <= 9.6% for reasonable left pinky, plus unrestricted LP)
        tier_tops = {}
        for tier_name, rp_cap in RP_TIERS:
            cands = [r for r in rows if r["rpPeak4"] <= rp_cap]
            cands.sort(key=lambda r: r["score1x"])
            tier_tops[tier_name] = cands[:20]
            print(f"\n=== Tier {tier_name} (rpPeak4 <= {100*rp_cap:.1f}%): {len(cands)} feasible | Top 10 ===")
            print("  Rank | Tag              | zh ch sh aeo |   1x     |   5x     | LP4%   RP4%   LI4%   RI4%  | Home5%  SFBc%")
            for rank, r in enumerate(cands[:10], 1):
                print(
                    f"  {rank:4d} | {r['tag']:16s} | {r['zh']:2s} {r['ch']:2s} {r['sh']:2s} {r['aeo']:3s} | "
                    f"{r['score1x']:.6f} | {r['score5x']:.6f} | "
                    f"{100*r['lpPeak4']:5.2f}% {100*r['rpPeak4']:5.2f}% {100*r['liPeak4']:5.2f}% {100*r['riPeak4']:5.2f}% | "
                    f"{100*r['homeQ5']:5.2f}%  {100*r['sfbChar']:5.2f}%"
                )

        # Phase 1B: Cross-check Top 15 from each tier on Template 2 (u on P;/)
        top_keys = []
        seen_k = set()
        for tier_name, _ in RP_TIERS:
            for r in tier_tops[tier_name][:15]:
                k = (r["zh"], r["ch"], r["sh"], r["aeo"])
                if k not in seen_k:
                    seen_k.add(k)
                    top_keys.append(r)

        _, gk2, part2 = templates[1]
        batch2 = [
            (f"s2_{i}", {"firstKeys": build_d0_first_keys(r["zh"], r["ch"], r["sh"], r["aeo"]), "groupKeys": gk2, "partition": part2})
            for i, r in enumerate(top_keys)
        ]
        res2 = pool.evaluate_batch(batch2)
        rows2 = []
        for r, res in zip(top_keys, res2):
            erg = res["ergonomics"]
            rows2.append({
                **{k: r[k] for k in ("tag", "zh", "ch", "sh", "aeo")},
                "t1_1x": r["score1x"],
                "t2_1x": res["score"],
                "t2_5x": res["scenarios"]["5"],
                "t1_rp4": r["rpPeak4"],
                "t2_rp4": erg["rpPeak4"],
                "t2_lp4": erg["lpPeak4"],
                "t2_ri4": erg["riPeak4"],
                "t2_home5": erg["homeQ5"],
            })
        rows2.sort(key=lambda x: x["t2_1x"])
        print(f"\n=== Phase 1B Cross-check on T2 (u on P;/ col, {len(rows2)} top onsets) ===")
        for rank, r in enumerate(rows2[:15], 1):
            print(
                f"  {rank:2d} | {r['tag']:16s} | {r['zh']:2s} {r['ch']:2s} {r['sh']:2s} {r['aeo']:3s} | "
                f"T1={r['t1_1x']:.5f} T2={r['t2_1x']:.5f} (5x={r['t2_5x']:.5f}) | "
                f"LP={100*r['t2_lp4']:5.2f}% RP={100*r['t2_rp4']:5.2f}% RI={100*r['t2_ri4']:5.2f}% Home={100*r['t2_home5']:5.2f}%"
            )

        out_path = CACHE / "stage1_onset_screen.json"
        out_path.write_text(
            json.dumps({"rows_t1": rows, "rows_t2": rows2, "tier_tops": tier_tops}, ensure_ascii=False, indent=2),
            encoding="utf8",
        )
        print(f"\nSaved Stage 1 screen -> {out_path} (total {time.monotonic()-began:.1f}s)", flush=True)
    finally:
        pool.close()


if __name__ == "__main__":
    main()
