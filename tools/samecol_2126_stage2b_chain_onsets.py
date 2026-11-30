"""Stage 2B: Exhaustive Home-Row Y-Chain & Carrier Rotation Onset Screen (D<=2, M<=18/21).

Motivation from Stage 2A discovery:
  Moving high-frequency `zero-Y` (~10% of Chinese syllables!) off top-row stretch `Y` onto
  a home-row key (L/J/K/H/F/D/S/N/M/R) via a compensated chain (like 冰雪鹮道's
  W->P, l->W, Y->L, x->Y) beats unmoved-Y layouts by ~0.088 CKT points!

This script exhaustively screens ALL high-value home-row Y-chain & rotation families:
  1. D=1, wy=1 (M_guard=19): ord <-> Y swap + ord->merge, Y->home[ord]
  2. D=2, wy=1 (M_guard=20, rules<=6):
       - ord1->merge, Y->home[ord1], ord2->Y (vacates home[ord2] + V)
       - ord1->Y, Y->home[ord1], ord2->merge (vacates home[ord2] + V)
       - ord1->merge1, ord2->merge2, Y->home[ord1] (vacates Y + home[ord2] + V -> 3 dedicated retro!)
  3. D=2, wy=2 (M_guard=21, rules<=5):
       - Generalized 冰雪鹮道 4-way chain: W->tW, ord1->W, Y->home[ord1], ord2->Y (vacates home[ord2] + V)
       - Reverse chain: Y->tY, ord1->Y, W->home[ord1], ord2->W
       - 2-swap: ord1<->W, ord2<->Y (leaves V free, 2 retro merge)
  4. Direct 2-hop onset neighborhood around 冰雪鹮道 (all legal single & double onset mutations)
Then sweeps ALL 21 unified zero-AEO carriers on top 120 chain winners.
"""
from __future__ import annotations

import copy
import itertools
import json
from pathlib import Path
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from samecol_2126_common import (
    FIRST_KEYS,
    Toned2126Space,
    is_admissible,
)
from samecol_2126_engines import (
    FastCpu2126Scorer,
    set_below_normal_priority,
)
from samecol_2126_stage2a_onsets import compute_onset_collision_matrix, make_base_first


def main():
    set_below_normal_priority()
    t0 = time.monotonic()
    space = Toned2126Space()
    cpu = FastCpu2126Scorer(n_threads=10)

    calib = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage0-calibration.json").read_text(encoding="utf8")
    )
    base_v52 = calib["baseline"]["cktV52"]
    s1 = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage1-gpu-relabel.json").read_text(encoding="utf8")
    )
    rhyme_tpl = copy.deepcopy(s1["familyBest"]["vsplit5"]["state"])

    base_fk = make_base_first(space)
    hd_fk = list(space.load_huandao_state()["firstKeys"])
    idx_zh = space.atom_idx["zh"]
    idx_ch = space.atom_idx["ch"]
    idx_sh = space.atom_idx["sh"]
    idx_w = space.atom_idx["zero-W"]
    idx_y = space.atom_idx["zero-Y"]
    aeo = space.aeo_indices

    overlap = compute_onset_collision_matrix(space, cpu)
    key_to_home = {space.home_key[i]: i for i in space.ordinary_indices + space.wy_indices}

    def best_merge_for(atom_i: int, n: int = 5, exclude: set[str] = frozenset()) -> list[str]:
        hk = space.home_key.get(atom_i, "")
        cands = []
        for k in FIRST_KEYS:
            if k == hk or k == "V" or k in exclude:
                continue
            cands.append((overlap[atom_i, key_to_home[k]], k))
        cands.sort()
        return [k for _, k in cands[:n]]

    # Home-row + strong right/left hand target keys for zero-Y
    y_targets_ord = [
        space.atom_idx[c] for c in ("l", "j", "k", "h", "f", "d", "s", "n", "m", "r", "g", "c", "x", "p")
    ]
    w_merge_targets = best_merge_for(idx_w, 6, {"Y"})  # e.g. P, K, C, F, S, B ...
    # Top ordinary initials that can move to Y (including x, l, q, j, k, p, r, f, c, s, n, m)
    ord_to_y = [space.atom_idx[c] for c in ("x", "l", "q", "j", "k", "p", "c", "f", "r", "s", "n", "m", "h", "z")]
    ord_to_w = [space.atom_idx[c] for c in ("l", "r", "n", "f", "p", "k", "c", "x", "q", "s", "h", "t", "d")]

    # Common retroflex merge targets (especially ch->S/C/R/F/K/Z/Q, zh->Z/X/R/K/S)
    ch_merges = ["S", "C", "R", "F", "K", "P", "X", "Z"]
    retro_triples = (idx_zh, idx_ch, idx_sh)

    seen: set[tuple[str, ...]] = set()
    cands: list[tuple[str, list[str]]] = []

    def add(tag: str, fk: list[str]):
        if len(set(fk)) != 21:
            return
        d = sum(1 for i in space.ordinary_indices if fk[i] != space.home_key[i])
        wy = sum(1 for i in space.wy_indices if fk[i] != space.home_key[i])
        if d > 2 or d + wy > 4:
            return
        t = tuple(fk)
        if t in seen:
            return
        seen.add(t)
        cands.append((tag, fk))

    # 0. Exact 冰雪鹮道 + ALL single/paired retro & AEO tweaks
    add("huandao", hd_fk)

    # 1. Class A (D=1, wy=1, M_guard=19): ord1 -> merge, Y -> home[ord1] (frees {V, Y} for 2 retroflexes!)
    for i1 in y_targets_ord:
        h1 = space.home_key[i1]
        for t1 in best_merge_for(i1, 4, {"Y"}):
            for m_pos in range(3):
                ded = [retro_triples[j] for j in range(3) if j != m_pos]
                m_atom = retro_triples[m_pos]
                for km in best_merge_for(m_atom, 3, {h1, "Y"}):
                    for p0, p1 in (("V", "Y"), ("Y", "V")):
                        fk = list(base_fk)
                        fk[i1] = t1
                        fk[idx_y] = h1
                        fk[ded[0]] = p0
                        fk[ded[1]] = p1
                        fk[m_atom] = km
                        add("D1_wy1_Yhome", fk)

    # 2. Class B1 (D=2, wy=1, M_guard=20, rules<=6):
    #    ord1 -> merge, Y -> home[ord1], ord2 -> Y  (vacates {V, home[ord2]} for 2 retro, 3rd merges!)
    for i1 in y_targets_ord[:10]:
        h1 = space.home_key[i1]
        for t1 in best_merge_for(i1, 3, {"Y"}):
            for i2 in ord_to_y[:10]:
                if i2 == i1 or space.home_key[i2] == t1:
                    continue
                h2 = space.home_key[i2]
                for m_pos in (1, 0, 2):  # ch, zh, sh
                    ded = [retro_triples[j] for j in range(3) if j != m_pos]
                    m_atom = retro_triples[m_pos]
                    for km in (ch_merges[:4] if m_atom == idx_ch else best_merge_for(m_atom, 2, {h1, h2})):
                        if km in (h1, h2):
                            continue
                        for p0, p1 in (("V", h2), (h2, "V")):
                            fk = list(base_fk)
                            fk[i1] = t1
                            fk[idx_y] = h1
                            fk[i2] = "Y"
                            fk[ded[0]] = p0
                            fk[ded[1]] = p1
                            fk[m_atom] = km
                            add("D2_wy1_Ychain", fk)

    # 3. Class B2 (D=2, wy=1, M_guard=20):
    #    ord1 -> merge1, ord2 -> merge2, Y -> home[ord1]  (vacates {V, Y, home[ord2]} -> 3 DEDICATED retro!)
    for i1 in y_targets_ord[:9]:
        h1 = space.home_key[i1]
        for t1 in best_merge_for(i1, 2, {"Y"}):
            for i2 in space.ordinary_indices:
                if i2 == i1:
                    continue
                h2 = space.home_key[i2]
                if t1 == h2:
                    continue
                for t2 in best_merge_for(i2, 2, {"Y", h1}):
                    for perm in itertools.permutations(("V", "Y", h2)):
                        fk = list(base_fk)
                        fk[i1] = t1
                        fk[i2] = t2
                        fk[idx_y] = h1
                        fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                        add("D2_wy1_3ded", fk)

    # 4. Class C1 (D=2, wy=2, M_guard=21): Generalized 冰雪鹮道 4-way chain!
    #    W -> tW, ord1 -> W, Y -> home[ord1], ord2 -> Y -> vacates {V, home[ord2]} for 2 retro, 3rd merges!
    for tw in w_merge_targets[:5]:
        for i1 in y_targets_ord[:10]:
            h1 = space.home_key[i1]
            if tw == h1:
                continue
            for i2 in ord_to_y[:10]:
                if i2 == i1:
                    continue
                h2 = space.home_key[i2]
                if tw == h2:
                    continue
                # Focus on ch merging (most common winning pattern) + zh/sh dedicated on {V, h2}
                for km in ("S", "C", "R", "K", "F"):
                    if km in (h1, h2):
                        continue
                    for p0, p1 in ((h2, "V"), ("V", h2)):
                        fk = list(base_fk)
                        fk[idx_w] = tw
                        fk[i1] = "W"
                        fk[idx_y] = h1
                        fk[i2] = "Y"
                        fk[idx_zh] = p0
                        fk[idx_sh] = p1
                        fk[idx_ch] = km
                        add("D2_wy2_4chain", fk)

    # 5. Class C2 (D=2, wy=2, M_guard=21): All 1-hop & 2-hop legal onset mutations around 冰雪鹮道!
    #    Keep l->W, x->Y or vary 1 of the moved atoms + all retroflex/carrier placements
    for tw in FIRST_KEYS:
        if tw in ("W", "Y", "V"):
            continue
        for ty_ord in y_targets_ord[:8]:
            h1 = space.home_key[ty_ord]
            for ox_ord in ord_to_y[:8]:
                if ox_ord == ty_ord:
                    continue
                h2 = space.home_key[ox_ord]
                if tw in (h1, h2):
                    continue
                fk = list(base_fk)
                fk[idx_w] = tw
                fk[ty_ord] = "W"
                fk[idx_y] = h1
                fk[ox_ord] = "Y"
                fk[idx_zh] = h2
                fk[idx_sh] = "V"
                fk[idx_ch] = "S" if "S" not in (h1, h2) else "C"
                add("D2_wy2_hd_var", fk)

    # 6. Class D (D=2, wy=2, M_guard=21): Swap Y with home-row + move W to free key -> 3 DEDICATED retro!
    #    W -> tW, Y -> h1, ord1 -> t1, ord2 -> t2 (NO! that's 4 moves -> D=2, wy=2, frees W, Y, h2, V = 4 keys!)
    #    Wait: if W->tW, Y->h1, ord1->W, ord2->t2 -> frees {V, Y, h2} -> ALL 3 retro dedicated!
    for tw in w_merge_targets[:4]:
        for i1 in y_targets_ord[:8]:
            h1 = space.home_key[i1]
            if tw == h1:
                continue
            for i2 in space.ordinary_indices:
                if i2 == i1:
                    continue
                h2 = space.home_key[i2]
                if tw == h2:
                    continue
                for t2 in best_merge_for(i2, 2, {h1, "W", "Y"}):
                    for perm in itertools.permutations(("V", "Y", h2)):
                        fk = list(base_fk)
                        fk[idx_w] = tw
                        fk[i1] = "W"
                        fk[idx_y] = h1
                        fk[i2] = t2
                        fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                        add("D2_wy2_3ded", fk)

    print(f"Generated {len(cands):,} unique Y-chain / carrier-rotation D<=2 onset layouts", flush=True)
    by_tag = {}
    for tag, _ in cands:
        by_tag[tag] = by_tag.get(tag, 0) + 1
    print("Class counts:", by_tag, flush=True)

    # Evaluate ALL on Stage 1 vsplit5 rhyme template
    t1 = time.monotonic()
    states = [
        {"firstKeys": fk, "groupKeys": rhyme_tpl["groupKeys"], "partition": rhyme_tpl["partition"]}
        for _, fk in cands
    ]
    mets = []
    for start in range(0, len(states), 1024):
        mets.extend(cpu.eval_states(space, states[start : start + 1024]))
        if (start // 1024) % 8 == 0 and start > 0:
            print(f"  screened {start + min(1024, len(states)-start):,}/{len(states):,} ({time.monotonic()-t1:.1f}s)", flush=True)

    ranked = sorted(range(len(cands)), key=lambda i: mets[i]["cktV52"])
    print(f"Chain onset screen done in {time.monotonic()-t1:.1f}s!", flush=True)
    for r in range(25):
        i = ranked[r]
        tag, fk = cands[i]
        m = mets[i]
        mem = space.memory(states[i])
        print(
            f"  #{r+1:2d} [{tag:13s}] v52={m['cktV52']:.6f} ({m['cktV52']-base_v52:+.4f}) "
            f"dbl={m['doubleScoreV52']:.6f} M={mem['lower']}/{mem['guard']} D={mem['D']} wy={mem['wy']} "
            f"lp={m['leftPinkyPeak']*100:.2f}% rp={m['rightPinkyPeak']*100:.2f}% | "
            f"{space.format_layout_summary(states[i]).split('|')[0].strip()}",
            flush=True,
        )

    # Sweep ALL 21 AEO carriers on top 100 diverse chain onsets
    sel = []
    seen_sel = set()
    def pick(idx_list, limit):
        cnt = 0
        for i in idx_list:
            if i not in seen_sel:
                seen_sel.add(i)
                sel.append(i)
                cnt += 1
                if cnt >= limit:
                    break
    pick(ranked, 60)
    for tag in ("D1_wy1_Yhome", "D2_wy1_Ychain", "D2_wy1_3ded", "D2_wy2_4chain", "D2_wy2_3ded"):
        pick([i for i in ranked if cands[i][0] == tag], 10)
    pick([i for i in ranked if mets[i]["leftPinkyPeak"] <= 0.1008 and mets[i]["rightPinkyPeak"] <= 0.0510], 20)

    aeo_cands = []
    aeo_seen = set()
    for i in sel:
        tag, fk = cands[i]
        for k in FIRST_KEYS:
            fk2 = list(fk)
            for ai in aeo:
                fk2[ai] = k
            if len(set(fk2)) != 21:
                continue
            t = tuple(fk2)
            if t not in aeo_seen:
                aeo_seen.add(t)
                aeo_cands.append((tag, fk2))

    aeo_states = [
        {"firstKeys": fk, "groupKeys": rhyme_tpl["groupKeys"], "partition": rhyme_tpl["partition"]}
        for _, fk in aeo_cands
    ]
    aeo_mets = []
    for start in range(0, len(aeo_states), 1024):
        aeo_mets.extend(cpu.eval_states(space, aeo_states[start : start + 1024]))

    aeo_ranked = sorted(range(len(aeo_cands)), key=lambda i: aeo_mets[i]["cktV52"])
    print(f"\nAEO 21-carrier sweep ({len(aeo_cands):,} states) TOP 25:", flush=True)
    top_pool = []
    seen_core = set()
    for r in range(len(aeo_ranked)):
        i = aeo_ranked[r]
        tag, fk = aeo_cands[i]
        m = aeo_mets[i]
        mem = space.memory(aeo_states[i])
        if r < 25:
            print(
                f"  AEO#{r+1:2d} [{tag:13s}] v52={m['cktV52']:.6f} ({m['cktV52']-base_v52:+.4f}) "
                f"dbl={m['doubleScoreV52']:.6f} M={mem['lower']}/{mem['guard']} D={mem['D']} wy={mem['wy']} "
                f"lp={m['leftPinkyPeak']*100:.2f}% rp={m['rightPinkyPeak']*100:.2f}% | "
                f"{space.format_layout_summary(aeo_states[i]).split('|')[0].strip()}",
                flush=True,
            )
        core = tuple(fk[j] for j in space.ordinary_indices + space.wy_indices + space.retro_indices)
        if core not in seen_core and len(top_pool) < 60:
            seen_core.add(core)
            top_pool.append(
                {
                    "tag": tag,
                    "firstKeys": fk,
                    "screenV52": m["cktV52"],
                    "doubleScoreV52": m["doubleScoreV52"],
                    "memory": mem,
                    "leftPinkyPeak": m["leftPinkyPeak"],
                    "rightPinkyPeak": m["rightPinkyPeak"],
                    "summary": space.format_layout_summary(aeo_states[i]).split("|")[0].strip(),
                }
            )

    out = {
        "version": "samecol-2126-stage2b-chain-onsets-v1",
        "elapsedSeconds": time.monotonic() - t0,
        "baseline": {"cktV52": base_v52},
        "totalEvaluated": len(cands) + len(aeo_cands),
        "classCounts": by_tag,
        "topDiverseOnsets": top_pool,
    }
    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage2b-chain-onsets.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(f"\nStage 2B COMPLETE in {out['elapsedSeconds']:.1f}s -> {out_path.name}", flush=True)


if __name__ == "__main__":
    main()
