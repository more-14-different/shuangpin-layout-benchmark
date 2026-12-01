"""Stage 5: Deep Exhaustive & Multi-Basin Probe of 7-Column `qaz7` (QAZ/WSX/EDC/RFV/TGB/YHN/UJM).

Goal: Push `qaz7` as far below Stage 3A's 8.565553 (-0.07538 vs 冰雪鹮道) as mathematically
possible under strict M_lower <= 18, M_guard <= 21, D <= 2, full 21x26 (10/9/7) coverage,
and fixed 冰雪鹮道 tone rows & auxiliary policy (AEUIO/IEUAO, 21/12/23).

Untapped levers attacked systematically:
  1. Phase 5.1: Exhaustive D<=2 onset screen DIRECTLY on qaz7_best_v52's rhyme structure:
       - All high-value D=2, wy=0 (3 dedicated retroflex keys {V, h1, h2}, M_guard=19, rules<=7)
       - D=2, wy=1 (4 dedicated keys {V, h1, h2, W/Y} for zh/ch/sh/AEO, OR zero-Y->home, M_guard=20, rules<=6)
       - Split zero-A/E/O (zero=2 at M_guard=20, rules<=6; zero=3 at M_guard=21, rules<=5)
       - All 21 AEO carrier sweeps + RTX 4060 GPU exhaustive qaz7 relabeling (0.5s/onset!)
  2. Phase 5.2: 100% EXHAUSTIVE Row-1 x Row-2 non-column merge topology enumeration
     (all 48 Row-1 x 343 Row-2 = 16,464 exact topologies!) + all 6 Row-0 perms!
  3. Phase 5.3: 24-chain Coarse->Repair->Fine SA + GPU Exhaustive qaz7 Relabeling +
     Exhaustive 2-Root + Coupled Root-Key + Onset Co-Adaptation!
  4. Phase 5.4: Bonus G=11 (7 qaz7 cols + 4 non-col groups, M<=18/21, D=2, wy=0, rules<=4) probe!
"""
from __future__ import annotations

import copy
import itertools
import json
import math
from pathlib import Path
import random
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from samecol_2126_common import (
    COLUMN_FAMILIES,
    FIRST_KEYS,
    TONE_REGIONS,
    Toned2126Space,
    is_admissible,
)
from samecol_2126_engines import (
    FastCpu2126Scorer,
    GpuQap2126Relabeler,
    gpu_wait_friendly,
    set_below_normal_priority,
    solve_samecol_gpu_relabel,
)
from samecol_2126_stage2a_onsets import compute_onset_collision_matrix, make_base_first
from samecol_2126_stage2c_sa import exact_descent_samecol, propose_state, valid_samecol_canonical
from samecol_2126_stage3_breakthrough import (
    coupled_root_key_and_merge_pass,
    eval_chunked,
    onset_coadapt_pass,
    two_root_exact_pass,
)

FAM = "qaz7"
COLS = COLUMN_FAMILIES[FAM]
REST_R0 = [k for k in TONE_REGIONS[0] if k not in {c[0] for c in COLS}]  # I, O, P
REST_R1 = [k for k in TONE_REGIONS[1] if k not in {c[1] for c in COLS}]  # K, L


def make_rules6_template(space: Toned2126Space, cpu: FastCpu2126Scorer, st7: dict) -> dict:
    """Create the best rules=6 (from rules=7) qaz7 rhyme template so wy=1 or zero=2 onsets
    satisfy M_lower <= 18 immediately during onset screening."""
    p = st7["partition"]
    gk = st7["groupKeys"]
    fk = st7["firstKeys"]
    cands = []
    # Find all 2-root groups and try moving one of their roots to another multi-root group
    counts = [p.count(g) for g in range(10)]
    two_groups = [g for g in range(10) if counts[g] == 2]
    multi_groups = [g for g in range(10) if counts[g] >= 2]
    for g in two_groups:
        roots_in_g = [i for i in range(18) if p[i] == g]
        for ri in roots_in_g:
            for tgt in multi_groups:
                if tgt == g:
                    continue
                np_ = list(p)
                np_[ri] = tgt
                if sum(np_.count(x) > 1 for x in range(10)) <= 6:
                    cands.append({"firstKeys": list(fk), "groupKeys": [list(r) for r in gk], "partition": np_})
    mets = eval_chunked(space, cpu, cands)
    bi = min(range(len(mets)), key=lambda i: mets[i]["cktV52"])
    return cands[bi]


def exhaustive_merge_topology_qaz7(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    start_state: dict,
) -> tuple[dict, dict, dict, int]:
    """100% EXHAUSTIVE search over ALL Row-1 (48) x Row-2 (343) = 16,464 merge topologies
    for the 3 non-column groups (g7, g8, g9) of qaz7, followed by all 6 Row-0 permutations
    on the top 32 topologies!"""
    cur = space.reorder_columns_first(start_state, FAM)
    assert cur is not None
    fk = cur["firstKeys"]
    gk = cur["groupKeys"]
    p = cur["partition"]

    # All 48 legal Row-1 assignments for (g7, g8, g9) that include both K and L (the 2 non-col Row-1 keys)
    r1_triples = []
    for k7 in TONE_REGIONS[1]:
        for k8 in TONE_REGIONS[1]:
            for k9 in TONE_REGIONS[1]:
                s = {k7, k8, k9}
                if "K" in s and "L" in s:
                    r1_triples.append((k7, k8, k9))
    # All 343 legal Row-2 assignments for (g7, g8, g9) (all 7 Row-2 keys already covered by cols 0..6!)
    r2_triples = list(itertools.product(TONE_REGIONS[2], repeat=3))
    assert len(r1_triples) == 48 and len(r2_triples) == 343

    # Build all 16,464 codes directly in uint8 for maximum speed (~115s at 140 evals/s!)
    base_codes = space.expand_codes_int(cur).astype(np.uint8)
    tok_g = np.array(p, dtype=np.int64)[space.token_roots]
    tok_r = space.token_rows
    mask_r1_g = [(tok_r == 1) & (tok_g == g) for g in (7, 8, 9)]
    mask_r2_g = [(tok_r == 2) & (tok_g == g) for g in (7, 8, 9)]

    total = len(r1_triples) * len(r2_triples)
    best_v52 = 1e9
    top_hits: list[tuple[float, tuple[str, str, str], tuple[str, str, str]]] = []
    chunk = 1024
    buf = np.empty((chunk, space.n_tokens, 2), dtype=np.uint8)
    meta_buf = []
    done = 0

    def flush_buf(n_valid: int):
        nonlocal best_v52, top_hits, done
        raw = cpu.eval_codes_raw(buf[:n_valid])
        done += n_valid
        for i in range(n_valid):
            sc = float(raw[i, 0])
            if sc < best_v52 or len(top_hits) < 32:
                if sc < best_v52:
                    best_v52 = sc
                top_hits.append((sc, meta_buf[i][0], meta_buf[i][1]))
                if len(top_hits) > 128:
                    top_hits.sort(key=lambda x: x[0])
                    top_hits = top_hits[:32]

    idx = 0
    for r1t in r1_triples:
        r1_idx = [ord(c) - 65 for c in r1t]
        for r2t in r2_triples:
            r2_idx = [ord(c) - 65 for c in r2t]
            c = buf[idx]
            c[:] = base_codes
            for j in range(3):
                c[mask_r1_g[j], 1] = r1_idx[j]
                c[mask_r2_g[j], 1] = r2_idx[j]
            meta_buf.append((r1t, r2t))
            idx += 1
            if idx == chunk:
                flush_buf(idx)
                meta_buf.clear()
                idx = 0
    if idx > 0:
        flush_buf(idx)
        meta_buf.clear()

    top_hits.sort(key=lambda x: x[0])
    top_hits = top_hits[:32]

    # Now test ALL 6 Row-0 permutations (I, O, P) on the top 32 (Row-1, Row-2) topologies!
    final_cands = []
    for _, r1t, r2t in top_hits:
        for r0t in itertools.permutations(REST_R0):
            ngk = [
                list(gk[0][:7]) + list(r0t),
                list(gk[1][:7]) + list(r1t),
                list(gk[2][:7]) + list(r2t),
            ]
            final_cands.append({"firstKeys": list(fk), "groupKeys": ngk, "partition": list(p)})

    fmets = eval_chunked(space, cpu, final_cands)
    bi = min(range(len(fmets)), key=lambda i: fmets[i]["cktV52"])
    best_st = final_cands[bi]
    best_mem = valid_samecol_canonical(space, best_st, FAM)
    return best_st, best_mem, fmets[bi], total + len(final_cands)


def phase51_exhaustive_onsets(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    gpu: GpuQap2126Relabeler,
    st_r7: dict,
    st_r6: dict,
) -> list[dict]:
    """Screen broad D<=2, wy in {0,1,2}, zero in {1,2} onsets directly on qaz7_best_v52."""
    t0 = time.monotonic()
    overlap = compute_onset_collision_matrix(space, cpu)
    key_to_home = {space.home_key[i]: i for i in space.ordinary_indices + space.wy_indices}
    base_fk = make_base_first(space)
    idx_zh = space.atom_idx["zh"]
    idx_ch = space.atom_idx["ch"]
    idx_sh = space.atom_idx["sh"]
    idx_w = space.atom_idx["zero-W"]
    idx_y = space.atom_idx["zero-Y"]
    aeo = space.aeo_indices

    def best_targets(atom_i: int, n: int, excl: set[str] = frozenset()) -> list[str]:
        hk = space.home_key.get(atom_i, "")
        arr = []
        for k in FIRST_KEYS:
            if k == hk or k == "V" or k in excl:
                continue
            arr.append((overlap[atom_i, key_to_home[k]], k))
        arr.sort()
        return [k for _, k in arr[:n]]

    # 1. Broad D=2, wy=0 (3 dedicated retroflex keys {V, h1, h2}, M_guard=19, rules<=7!)
    # Include ALL pairs around k/p/l/n/m/c/f/r/s/h/j/q/x/b/d/g/t/z!
    seen_r7: set[tuple[str, ...]] = set()
    cands_r7: list[tuple[str, list[str]]] = []

    def add_r7(tag: str, fk: list[str]):
        if len(set(fk)) != 21:
            return
        t = tuple(fk)
        if t not in seen_r7:
            seen_r7.add(t)
            cands_r7.append((tag, fk))

    # Anchor: qaz7_best_v52's current onset
    fk_cur = list(st_r7["firstKeys"])
    add_r7("anchor", fk_cur)

    # All 1-move single ordinary initial moves (for k, p, and top pairs)
    # Build rich set of single ordinary merges: top 4 targets per ordinary initial = 72 moves!
    single_m = []
    for i in space.ordinary_indices:
        hk = space.home_key[i]
        for tk in best_targets(i, 4):
            single_m.append((overlap[i, key_to_home[tk]], i, hk, tk))
    single_m.sort()
    # Keep top 2 per initial (36) + top 40 overall -> ~55 single moves -> C(55,2) ~ 1,200 pairs * 6 perms!
    picked = []
    seen_sm = set()
    for i in space.ordinary_indices:
        c = 0
        for _, oi, hk, tk in single_m:
            if oi == i and (oi, tk) not in seen_sm:
                seen_sm.add((oi, tk))
                picked.append((oi, hk, tk))
                c += 1
                if c >= 2:
                    break
    for _, oi, hk, tk in single_m[:50]:
        if (oi, tk) not in seen_sm:
            seen_sm.add((oi, tk))
            picked.append((oi, hk, tk))

    # Specifically ensure ALL k->any and p->any high-synergy moves are included!
    for oi_name in ("k", "p", "c", "f", "q", "x", "l", "n", "m"):
        oi = space.atom_idx[oi_name]
        hk = space.home_key[oi]
        for tk in best_targets(oi, 6):
            if (oi, tk) not in seen_sm:
                seen_sm.add((oi, tk))
                picked.append((oi, hk, tk))

    # Generate D=2, wy=0 with 3 dedicated retroflex keys {V, h1, h2} (using AEO=C as fast default)
    # To keep count ~14,000, prioritize pairs where at least one of {h1, h2} is a golden right-hand/home key {K, P, L, H, J, N, M, F, D, S}
    golden = set("KPLHJNMFDS")
    for ia in range(len(picked)):
        i1, h1, t1 = picked[ia]
        for ib in range(ia + 1, len(picked)):
            i2, h2, t2 = picked[ib]
            if i1 == i2 or t1 == h2 or t2 == h1:
                continue
            if h1 not in golden and h2 not in golden:
                continue
            # Require low combined overlap
            if overlap[i1, key_to_home[t1]] + overlap[i2, key_to_home[t2]] > 2.2e8:
                continue
            for perm in itertools.permutations(("V", h1, h2)):
                fk = list(base_fk)
                fk[i1] = t1
                fk[i2] = t2
                fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                for ai in aeo:
                    fk[ai] = "C" if "C" not in (h1, h2) else "F"
                add_r7("D2_wy0_3ded", fk)

    # Also test ALL 20x20 pairs specifically fixing k->R or p->S (exhaustive around the champion!)
    for fixed_name, fixed_tgt in (("k", "R"), ("p", "S")):
        fi = space.atom_idx[fixed_name]
        fh = space.home_key[fi]
        for oi in space.ordinary_indices:
            if oi == fi:
                continue
            oh = space.home_key[oi]
            if fixed_tgt == oh:
                continue
            for tk in FIRST_KEYS:
                if tk in (oh, fh, "V"):
                    continue
                for perm in itertools.permutations(("V", fh, oh)):
                    fk = list(base_fk)
                    fk[fi] = fixed_tgt
                    fk[oi] = tk
                    fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                    for ai in aeo:
                        fk[ai] = "C" if "C" not in (fh, oh) else "F"
                    add_r7(f"D2_wy0_fix_{fixed_name}", fk)

    # 2. Rules<=6 onsets: D=2, wy=1 (4 dedicated keys {V, h1, h2, W/Y} -> dedicated AEO too!) + split AEO (zero=2)!
    seen_r6: set[tuple[str, ...]] = set()
    cands_r6: list[tuple[str, list[str]]] = []

    def add_r6(tag: str, fk: list[str]):
        if len(set(fk)) != 21:
            return
        t = tuple(fk)
        if t not in seen_r6:
            seen_r6.add(t)
            cands_r6.append((tag, fk))

    # 2a. Split AEO (zero=2) directly on k->R, p->S | zh->K, ch->V, sh->P!
    for split_i in aeo:
        for k1 in FIRST_KEYS:
            for k2 in ("C", "F", "N", "R", "Q", "S", "H", "W", "Y", "B", "G", "M", "Z", "X"):
                if k1 == k2:
                    continue
                fk = list(fk_cur)
                for ai in aeo:
                    fk[ai] = k2
                fk[split_i] = k1
                add_r6("zero2_splitAEO", fk)

    # 2b. D=2, wy=1 with 4 DEDICATED keys {V, K, P, W} or {V, K, P, Y} (move W->tW or Y->tY around k->R, p->S!)
    for wy_atom in (idx_w, idx_y):
        hwy = space.home_key[wy_atom]
        for twy in FIRST_KEYS:
            if twy in (hwy, "V", "K", "P"):
                continue
            for perm4 in itertools.permutations(("V", "K", "P", hwy)):
                fk = list(base_fk)
                fk[space.atom_idx["k"]] = "R"
                fk[space.atom_idx["p"]] = "S"
                fk[wy_atom] = twy
                fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm4[0], perm4[1], perm4[2]
                for ai in aeo:
                    fk[ai] = perm4[3]
                add_r6("D2_wy1_4ded", fk)

    # 2c. D=2, wy=1 with zero-Y -> home_key (L/K/J/H/F/D/S) + p->S or k->R!
    for i_y in [space.atom_idx[c] for c in ("l", "k", "j", "h", "f", "d", "s", "n", "m")]:
        hy = space.home_key[i_y]
        for ty_ord in best_targets(i_y, 3, {"Y"}):
            for i_2 in [space.atom_idx[c] for c in ("p", "k", "c", "f", "q", "x", "n", "m", "l")]:
                if i_2 == i_y:
                    continue
                h2 = space.home_key[i_2]
                if ty_ord == h2:
                    continue
                for t2 in best_targets(i_2, 3, {"Y", hy}):
                    for perm in itertools.permutations(("V", "Y", h2)):
                        fk = list(base_fk)
                        fk[i_y] = ty_ord
                        fk[idx_y] = hy
                        fk[i_2] = t2
                        fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                        for ai in aeo:
                            fk[ai] = "C" if "C" not in (hy, h2) else "F"
                        add_r6("D2_wy1_Yhome_3ded", fk)

    print(
        f"Phase 5.1 generated {len(cands_r7):,} (r7) + {len(cands_r6):,} (r6) = "
        f"{len(cands_r7)+len(cands_r6):,} unique qaz7 onsets",
        flush=True,
    )

    # Evaluate r7 on st_r7 and r6 on st_r6!
    states_r7 = [
        {"firstKeys": fk, "groupKeys": st_r7["groupKeys"], "partition": st_r7["partition"]}
        for _, fk in cands_r7
    ]
    mets_r7 = eval_chunked(space, cpu, states_r7)
    states_r6 = [
        {"firstKeys": fk, "groupKeys": st_r6["groupKeys"], "partition": st_r6["partition"]}
        for _, fk in cands_r6
    ]
    mets_r6 = eval_chunked(space, cpu, states_r6)

    ord_r7 = sorted(range(len(cands_r7)), key=lambda i: mets_r7[i]["cktV52"])
    ord_r6 = sorted(range(len(cands_r6)), key=lambda i: mets_r6[i]["cktV52"])

    print(f"Phase 5.1 initial screen done in {time.monotonic()-t0:.1f}s!", flush=True)
    print("  Top 10 r7 (D=2, wy=0):")
    for r in range(min(10, len(ord_r7))):
        i = ord_r7[r]
        m = mets_r7[i]
        print(
            f"    r7#{r+1:2d} [{cands_r7[i][0]:14s}] v52={m['cktV52']:.6f} dbl={m['doubleScoreV52']:.6f} "
            f"lp={m['leftPinkyPeak']*100:.2f}% rp={m['rightPinkyPeak']*100:.2f}% | "
            f"{space.format_layout_summary(states_r7[i]).split('|')[0].strip()}",
            flush=True,
        )
    print("  Top 10 r6 (wy=1 / zero=2):")
    for r in range(min(10, len(ord_r6))):
        i = ord_r6[r]
        m = mets_r6[i]
        print(
            f"    r6#{r+1:2d} [{cands_r6[i][0]:17s}] v52={m['cktV52']:.6f} dbl={m['doubleScoreV52']:.6f} "
            f"lp={m['leftPinkyPeak']*100:.2f}% rp={m['rightPinkyPeak']*100:.2f}% | "
            f"{space.format_layout_summary(states_r6[i]).split('|')[0].strip()}",
            flush=True,
        )

    # Sweep all 21 AEO carriers on top 40 distinct r7 cores + top 20 distinct r6 cores
    aeo_states = []
    aeo_tags = []
    aeo_seen = set()

    def add_aeo_sweep(base_states, order_idx, tags_list, limit):
        cores = set()
        for i in order_idx:
            st = base_states[i]
            fk = st["firstKeys"]
            core = tuple(fk[j] for j in space.ordinary_indices + space.wy_indices + space.retro_indices)
            if core in cores:
                continue
            cores.add(core)
            if len(cores) > limit:
                break
            # Skip unified sweep for zero=2 splitAEO (already swept), keep as-is
            if tags_list[i][0] == "zero2_splitAEO":
                sk = space.state_key(st)
                if sk not in aeo_seen:
                    aeo_seen.add(sk)
                    aeo_states.append(st)
                    aeo_tags.append(tags_list[i][0])
                continue
            for k in FIRST_KEYS:
                nfk = list(fk)
                for ai in aeo:
                    nfk[ai] = k
                if len(set(nfk)) != 21:
                    continue
                nst = {"firstKeys": nfk, "groupKeys": st["groupKeys"], "partition": st["partition"]}
                if not is_admissible(valid_samecol_canonical(space, nst, FAM)):
                    continue
                sk = space.state_key(nst)
                if sk not in aeo_seen:
                    aeo_seen.add(sk)
                    aeo_states.append(nst)
                    aeo_tags.append(tags_list[i][0])

    add_aeo_sweep(states_r7, ord_r7, cands_r7, 40)
    add_aeo_sweep(states_r6, ord_r6, cands_r6, 20)
    aeo_mets = eval_chunked(space, cpu, aeo_states)
    aeo_ord = sorted(range(len(aeo_states)), key=lambda i: aeo_mets[i]["cktV52"])

    # GPU exhaustive qaz7 relabeling (0.5s each!) on top 20 distinct onset winners!
    winners = []
    seen_core = set()
    print(f"\nRunning RTX 4060 GPU exhaustive qaz7 relabeling on top 20 distinct onsets...", flush=True)
    for i in aeo_ord:
        st = aeo_states[i]
        fk = st["firstKeys"]
        core = tuple(fk[j] for j in space.ordinary_indices + space.wy_indices + space.retro_indices)
        if core in seen_core:
            continue
        seen_core.add(core)
        gpu_wait_friendly(80)
        res_g = solve_samecol_gpu_relabel(space, cpu, gpu, st, FAM, top_k=48)
        best_st = st
        best_met = aeo_mets[i]
        if res_g["best"] is not None and res_g["best"]["metrics"]["cktV52"] < best_met["cktV52"]:
            best_st = space.reorder_columns_first(res_g["best"]["state"], FAM) or st
            best_met = res_g["best"]["metrics"]
        winners.append(
            {
                "tag": aeo_tags[i],
                "state": best_st,
                "memory": valid_samecol_canonical(space, best_st, FAM),
                "metrics": best_met,
            }
        )
        if len(winners) <= 12:
            m = best_met
            mem = winners[-1]["memory"]
            print(
                f"  GPU#{len(winners):2d} [{aeo_tags[i]:15s}] v52={m['cktV52']:.6f} dbl={m['doubleScoreV52']:.6f} "
                f"M={mem['lower']}/{mem['guard']} D={mem['D']} wy={mem['wy']} zero={mem['zero']} "
                f"lp={m['leftPinkyPeak']*100:.2f}% rp={m['rightPinkyPeak']*100:.2f}% | "
                f"{space.format_layout_summary(best_st).split('|')[0].strip()}",
                flush=True,
            )
        if len(winners) >= 20:
            break

    winners.sort(key=lambda x: x["metrics"]["cktV52"])
    return winners


def probe_g11_qaz7(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    st10: dict,
) -> dict | None:
    """Test G=11 (7 qaz7 columns + 4 non-col groups, M<=18/21, D=2, wy=0, rules<=4).
    Checks if splitting 1 multi-root group into an 11th group (1 merged pair on Row 0)
    can beat G=10!"""
    fk = st10["firstKeys"]
    gk = st10["groupKeys"]
    p = st10["partition"]
    # Build legal G=11 states by collapsing rules down to <=4 and splitting 1 group -> 11 groups
    # Since rules <= 4 requires at most 4 multi-root groups (leaving 7 single-root groups, 11 roots in 4 groups),
    # try targeted splits of multi-root groups into an 11th group!
    cands = []
    seen = set()
    # First collapse 7 multi-root groups -> 4 multi-root groups by sampling/greedy moves?
    # Better: directly test all 1-root splits from any 2-root group ONLY if resulting rules <= 4 (requires starting from rules<=5).
    # Build a rules=5, G=10 seed first from st10 by merging two 2-root groups into bigger multi-root groups:
    cur_p = list(p)
    for _ in range(3):
        counts = [cur_p.count(g) for g in range(10)]
        if sum(c > 1 for c in counts) <= 5:
            break
        # Merge smallest 2-root group's root into largest multi-root group
        g2 = next(g for g in range(10) if counts[g] == 2)
        gbig = max((g for g in range(10) if g != g2 and counts[g] >= 2), key=lambda g: counts[g])
        ri = next(i for i in range(18) if cur_p[i] == g2)
        cur_p[ri] = gbig

    # Now split one root from each 2-root group into group 10 (making G=11, rules<=4!)
    counts = [cur_p.count(g) for g in range(10)]
    for g in range(10):
        if counts[g] != 2:
            continue
        for ri in [i for i in range(18) if cur_p[i] == g]:
            np_ = list(cur_p)
            np_[ri] = 10
            if sum(np_.count(x) > 1 for x in range(11)) > 4:
                continue
            for k0 in REST_R0:
                for k1 in REST_R1:
                    for k2 in ("N", "M", "C", "V"):
                        ngk = [gk[0] + [k0], gk[1] + [k1], gk[2] + [k2]]
                        st = {"firstKeys": list(fk), "groupKeys": ngk, "partition": np_}
                        mem = space.memory(st, require_full_rows=True)
                        if is_admissible(mem) and space.has_family(st, FAM):
                            sk = space.state_key(st)
                            if sk not in seen:
                                seen.add(sk)
                                cands.append((st, mem))
    if not cands:
        return None
    mets = eval_chunked(space, cpu, [c[0] for c in cands[:1500]])
    bi = min(range(len(mets)), key=lambda i: mets[i]["cktV52"])
    return {"state": cands[bi][0], "memory": cands[bi][1], "metrics": mets[bi], "checked": min(len(cands), 1500)}


def main():
    set_below_normal_priority()
    t0 = time.monotonic()
    space = Toned2126Space()
    cpu = FastCpu2126Scorer(n_threads=10)
    gpu = GpuQap2126Relabeler(cpu)

    calib = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage0-calibration.json").read_text(encoding="utf8")
    )
    base_v52 = calib["baseline"]["cktV52"]
    s3a = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage3a-breakthrough.json").read_text(encoding="utf8")
    )
    anchor_st = copy.deepcopy(s3a["results"]["qaz7"]["best"]["state"])
    anchor_met = cpu.eval_state(space, anchor_st)
    print(f"Starting Stage 5 qaz7 deep probe from anchor v52={anchor_met['cktV52']:.6f} (vs huandao {base_v52:.6f})", flush=True)

    # Phase 5.1: Exhaustive onset discovery directly on qaz7_best_v52
    st_r6 = make_rules6_template(space, cpu, anchor_st)
    onset_winners = phase51_exhaustive_onsets(space, cpu, gpu, anchor_st, st_r6)

    # Collect top distinct basins for Phase 5.2 exhaustive merge topology search!
    basins = [anchor_st]
    seen_b = {space.state_key(anchor_st)}
    for w in onset_winners[:6]:
        sk = space.state_key(w["state"])
        if sk not in seen_b:
            seen_b.add(sk)
            basins.append(w["state"])

    # Phase 5.2: 100% EXHAUSTIVE 16,464 Row-1 x Row-2 merge topology search on top 3 distinct basins!
    print(f"\n=== Phase 5.2: 100% EXHAUSTIVE 16,464 (Row-1 x Row-2) merge topology search on top 3 qaz7 basins ===", flush=True)
    best_st = copy.deepcopy(anchor_st)
    best_mem = valid_samecol_canonical(space, best_st, FAM)
    best_met = dict(anchor_met)
    total_evals = 0

    def update_best(st, mem, met, label):
        nonlocal best_st, best_mem, best_met
        if is_admissible(mem) and space.has_family(st, FAM) and met["cktV52"] < best_met["cktV52"] - 1e-10:
            best_st = space.reorder_columns_first(st, FAM) or copy.deepcopy(st)
            best_mem = dict(mem)
            best_met = dict(met)
            print(
                f"  *** NEW qaz7 RECORD [{label}] v52={met['cktV52']:.6f} ({met['cktV52']-base_v52:+.6f}) "
                f"dbl={met['doubleScoreV52']:.6f} v51={met['cktV51']:.6f} "
                f"M={mem['lower']}/{mem['guard']} D={mem['D']} wy={mem['wy']} zero={mem['zero']} "
                f"lp={met['leftPinkyPeak']*100:.2f}% rp={met['rightPinkyPeak']*100:.2f}% sfb={met['charSFB']*100:.2f}%",
                flush=True,
            )

    for w in onset_winners:
        update_best(w["state"], w["memory"], w["metrics"], f"5.1_{w['tag']}")

    polished_basins = []
    for b_idx, bst in enumerate(basins[:3]):
        t_m = time.monotonic()
        mst, mmem, mmet, mev = exhaustive_merge_topology_qaz7(space, cpu, bst)
        total_evals += mev
        print(
            f"  basin {b_idx} exhaustive 16,464 merges ({time.monotonic()-t_m:.1f}s): "
            f"v52={mmet['cktV52']:.6f} dbl={mmet['doubleScoreV52']:.6f} | "
            f"{space.format_layout_summary(mst)}",
            flush=True,
        )
        update_best(mst, mmem, mmet, f"5.2_merge_b{b_idx}")
        # Follow with exact 1-step descent + 2-root exact pass!
        dst, dmem, dmet, dev = exact_descent_samecol(space, cpu, mst, FAM, max_rounds=8)
        total_evals += dev
        update_best(dst, dmem, dmet, f"5.2_desc_b{b_idx}")
        t_st, t_mem, t_met, tev = two_root_exact_pass(space, cpu, dst, FAM, lambda m: m["cktV52"], max_passes=2)
        total_evals += tev
        update_best(t_st, t_mem, t_met, f"5.2_2root_b{b_idx}")
        polished_basins.append(t_st)

    # Phase 5.3: Deep 24-chain Coarse->Repair->Fine SA specifically for qaz7 (4 cycles x 260 steps = 25k evals!)
    print(f"\n=== Phase 5.3: Deep 24-chain qaz7 Coarse->Repair->Fine SA + GPU Exhaustive Relabeling ===", flush=True)
    elite_onsets = [w["state"]["firstKeys"] for w in onset_winners[:20]]
    rng = random.Random(2026120155)
    chains = []
    for c in range(24):
        src = polished_basins[c % len(polished_basins)] if c < 12 else onset_winners[c % len(onset_winners)]["state"]
        st = copy.deepcopy(space.reorder_columns_first(src, FAM) or src)
        if c >= 6:
            for _ in range(rng.randint(2, 5)):
                pr = propose_state(space, st, FAM, rng, elite_onsets, coarse=True, allow_soft_m=False)
                if pr is not None:
                    st = pr[0]
        mem = valid_samecol_canonical(space, st, FAM)
        chains.append({"state": st, "mem": mem})

    cmets = eval_chunked(space, cpu, [ch["state"] for ch in chains])
    total_evals += len(chains)
    for ch, m in zip(chains, cmets):
        ch["met"] = m
        ch["e"] = m["cktV52"]
        update_best(ch["state"], ch["mem"], m, "5.3_init")

    n_cycles = 4
    steps = 260
    for cyc in range(n_cycles):
        t_c = time.monotonic()
        c_coarse = int(steps * 0.40)
        c_repair = int(steps * 0.72)
        for step in range(steps):
            if step < c_coarse:
                temp = 0.045 * (0.006 / 0.045) ** (step / max(1, c_coarse - 1))
                coarse, soft_m = True, True
            elif step < c_repair:
                temp = 0.008 * (0.0008 / 0.008) ** ((step - c_coarse) / max(1, c_repair - c_coarse - 1))
                coarse, soft_m = False, False
            else:
                temp = 0.0010 * (0.00005 / 0.0010) ** ((step - c_repair) / max(1, steps - c_repair - 1))
                coarse, soft_m = False, False

            if step == c_coarse:
                for ch in chains:
                    if not is_admissible(ch["mem"]):
                        ch["state"] = copy.deepcopy(best_st)
                        ch["mem"] = dict(best_mem)
                        ch["met"] = dict(best_met)
                        ch["e"] = best_met["cktV52"]

            props, p_idx = [], []
            for idx, ch in enumerate(chains):
                pr = propose_state(space, ch["state"], FAM, rng, elite_onsets, coarse=coarse, allow_soft_m=soft_m)
                if pr is not None:
                    props.append(pr)
                    p_idx.append(idx)
            if not props:
                continue
            pmets = cpu.eval_states(space, [pr[0] for pr in props])
            total_evals += len(props)
            for idx, (pst, pmem), pmet in zip(p_idx, props, pmets):
                update_best(pst, pmem, pmet, f"5.3_sa_c{cyc+1}")
                pe = pmet["cktV52"] + 0.06 * max(0, pmem["lower"] - 18) + 0.06 * max(0, pmem["guard"] - 21)
                delta = pe - chains[idx]["e"]
                if delta <= 0.0 or rng.random() < math.exp(-delta / max(temp, 1e-9)):
                    chains[idx]["state"] = pst
                    chains[idx]["mem"] = pmem
                    chains[idx]["met"] = pmet
                    chains[idx]["e"] = pe

        # End of cycle: GPU exhaustive qaz7 relabeling on top 4 distinct chains + exact_descent!
        gpu_wait_friendly(80)
        top_c = sorted(
            [ch for ch in chains if is_admissible(ch["mem"])],
            key=lambda x: x["met"]["cktV52"],
        )
        seen_t = set()
        targets = [best_st]
        seen_t.add(space.state_key(best_st))
        for ch in top_c:
            sk = space.state_key(ch["state"])
            if sk not in seen_t and len(targets) < 5:
                seen_t.add(sk)
                targets.append(ch["state"])
        for tgt in targets:
            rg = solve_samecol_gpu_relabel(space, cpu, gpu, tgt, FAM, top_k=64)
            total_evals += rg["exactChecks"]
            if rg["best"] is not None:
                gs = space.reorder_columns_first(rg["best"]["state"], FAM)
                if gs is not None:
                    update_best(gs, rg["best"]["memory"], rg["best"]["metrics"], f"5.3_gpu_c{cyc+1}")

        dst, dmem, dmet, dev = exact_descent_samecol(space, cpu, best_st, FAM, max_rounds=8)
        total_evals += dev
        update_best(dst, dmem, dmet, f"5.3_desc_c{cyc+1}")

        # Refresh weakest 10 chains from best_st + kicks
        chains.sort(key=lambda x: x["e"])
        for ch in chains[14:]:
            ch["state"] = copy.deepcopy(best_st)
            ch["mem"] = dict(best_mem)
            ch["met"] = dict(best_met)
            ch["e"] = best_met["cktV52"]

        print(
            f"  [qaz7 SA] cyc {cyc+1}/{n_cycles} ({time.monotonic()-t_c:.1f}s) | "
            f"best={best_met['cktV52']:.6f} ({best_met['cktV52']-base_v52:+.6f}) "
            f"dbl={best_met['doubleScoreV52']:.6f} M={best_mem['lower']}/{best_mem['guard']} "
            f"D={best_mem['D']} wy={best_mem['wy']} zero={best_mem['zero']}",
            flush=True,
        )

    # Phase 5.4: Final Exhaustive Closure on global qaz7 winner:
    #   2-root exact -> exhaustive 16,464 merge topology -> onset coadapt -> exact 1-step descent!
    print(f"\n=== Phase 5.4: Final Exhaustive Closure (2-Root + 16,464 Merges + Onset + GPU) ===", flush=True)
    for loop in range(3):
        prev = best_met["cktV52"]
        t_st, t_mem, t_met, tev = two_root_exact_pass(space, cpu, best_st, FAM, lambda m: m["cktV52"], max_passes=2)
        total_evals += tev
        update_best(t_st, t_mem, t_met, f"5.4_2root_l{loop}")

        m_st, m_mem, m_met, mev = exhaustive_merge_topology_qaz7(space, cpu, best_st)
        total_evals += mev
        update_best(m_st, m_mem, m_met, f"5.4_merge16k_l{loop}")

        c_st, c_mem, c_met, cev = coupled_root_key_and_merge_pass(space, cpu, best_st, FAM, lambda m: m["cktV52"], max_passes=1)
        total_evals += cev
        update_best(c_st, c_mem, c_met, f"5.4_rk_l{loop}")

        o_st, o_mem, o_met, oev, _ = onset_coadapt_pass(space, cpu, gpu, best_st, FAM, elite_onsets, lambda m: m["cktV52"])
        total_evals += oev
        update_best(o_st, o_mem, o_met, f"5.4_onset_l{loop}")

        d_st, d_mem, d_met, dev = exact_descent_samecol(space, cpu, best_st, FAM, max_rounds=10)
        total_evals += dev
        update_best(d_st, d_mem, d_met, f"5.4_desc_l{loop}")

        if best_met["cktV52"] >= prev - 1e-10:
            break

    # Bonus G=11 check
    g11 = probe_g11_qaz7(space, cpu, best_st)
    if g11 is not None:
        print(
            f"  [Bonus G=11 qaz7 check] checked={g11['checked']} best v52={g11['metrics']['cktV52']:.6f} "
            f"(vs G=10 {best_met['cktV52']:.6f})",
            flush=True,
        )

    out = {
        "version": "samecol-2126-stage5-qaz7-deep-v1",
        "elapsedSeconds": time.monotonic() - t0,
        "totalExactEvals": total_evals,
        "previousQaz7Best": anchor_met["cktV52"],
        "huandaoBaseline": base_v52,
        "best": {
            "state": best_st,
            "memory": best_mem,
            "metrics": best_met,
            "summary": space.format_layout_summary(best_st),
        },
        "topOnsetBasins": onset_winners[:10],
        "bonusG11": g11,
    }
    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage5-qaz7-deep.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(
        f"\nSTAGE 5 qaz7 DEEP PROBE COMPLETE in {out['elapsedSeconds']:.1f}s!\n"
        f"  Prev qaz7 = {anchor_met['cktV52']:.6f} -> New qaz7 = {best_met['cktV52']:.6f} "
        f"(gain={best_met['cktV52']-anchor_met['cktV52']:+.6f}, vs huandao={best_met['cktV52']-base_v52:+.6f})\n"
        f"  dbl={best_met['doubleScoreV52']:.6f} v51={best_met['cktV51']:.6f} "
        f"M={best_mem['lower']}/{best_mem['guard']} D={best_mem['D']} wy={best_mem['wy']} zero={best_mem['zero']}\n"
        f"  lp={best_met['leftPinkyPeak']*100:.2f}% rp={best_met['rightPinkyPeak']*100:.2f}% "
        f"home={best_met['minHome']*100:.2f}% mf={best_met['maxFingerPeak']*100:.2f}% sfb={best_met['charSFB']*100:.2f}%\n"
        f"  {space.format_layout_summary(best_st)}",
        flush=True,
    )


if __name__ == "__main__":
    main()
