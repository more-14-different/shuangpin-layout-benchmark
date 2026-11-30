"""Exhaustive D<=2 complementary-merge + free-key retroflex onset solver + deep 2-step
coupled rhyme/onset polish across all >=4-column families (wsz4, wsx4, center4, vsplit5).

Key insight for 21x21 under strict D<=2, M<=21/24:
  21 sound keys hold 18 ordinary initials + W + Y + 1 free key (E).
  Moving D<=2 ordinary initials onto low-collision complementary partner keys (e.g.
  g/k/h/f/z/c/s/r <-> j/q/x/p, which have zero or near-zero syllable overlap!) frees
  2 extra dedicated keys (K1, K2) -- especially RIGHT-HAND keys (H, J, K, L, N, M, P) --
  for (zh, ch, sh), restoring left-right hand alternation against the 3 left-hand rhyme columns!

This script:
  1. Computes exact single-syllable collision cost between every pair of ordinary initials
     to rank the best complementary partner targets for every ordinary initial.
  2. Enumerates ALL 153 pairs of vacated keys (K1, K2) x top complementary merges x all 6
     (zh, ch, sh) assignments on (E, K1, K2), plus 1-vacated (D=1) and D=0 retroflex variants,
     plus 153 ordinary pair swaps, screening thousands of D<=2 onset layouts on C++ in ~20s!
  3. For each family (wsz4, wsx4, center4, vsplit5), applies RTX 3070 GPU Exhaustive
     Same-Column Relabeling to the top diverse D<=2 onset basins across multiple strong
     rhyme partitions, then runs deep exact descent including:
       - single/paired root moves, whole-group swaps, non-col key edits/swaps
       - cross-region 2-key edits & root+key coupled moves
       - paired (zh/ch/sh/AEO) moves & D<=2 onset moves
       - RTX 3070 GPU exhaustive same-column relabeling after every improvement
       - dedicated ergonomic-strict breakout polish!
"""
from __future__ import annotations

import copy
import itertools
import json
from pathlib import Path
import random
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from samecol_2121_common import (
    COLUMN_FAMILIES,
    ExactV52Evaluator,
    SOUND_KEYS,
    TONE_REGIONS,
    Toned2121Space,
    format_layout_table,
    load_7e_baseline,
)
from samecol_gpu_relabel import (
    FastCpuV52Scorer,
    GpuQapRelabeler,
    gpu_wait_friendly,
    set_below_normal_priority,
    solve_state_gpu_then_exact,
)
from samecol_stage2_anneal import mutate_once, reorder_columns_first, valid_samecol_state
from samecol_d2_search import exact_descent_d2, is_admissible_d2, is_ergo_strict


def build_complementary_targets(space: Toned2121Space) -> dict[int, list[str]]:
    """For each ordinary initial, find the top low-collision target keys based on exact
    syllable overlap in fixture.json + right/left hand diversity."""
    # Map each atom index -> set of (final_root, tone) syllables it actually uses
    atom_syls: dict[int, set[tuple[int, int]]] = {}
    root_by_py = {}
    for i, a in enumerate(space.fixture["rhymeAtoms"]):
        for py in a["pinyin"]:
            root_by_py[py] = space.final_roots[i]
    for i, a in enumerate(space.atoms):
        s = set()
        for py in a["pinyin"]:
            for t_i, code in enumerate(space.fixture["tonedCodes"][py]):
                if code:
                    s.add((root_by_py[py], t_i))
        atom_syls[i] = s

    key_to_atom = {a["baselineKey"]: i for i, a in enumerate(space.atoms) if len(a["initial"]) == 1 and a["initial"] != "_"}
    key_to_atom["W"] = space.atom_idx["zero-W"]
    key_to_atom["Y"] = space.atom_idx["zero-Y"]

    targets: dict[int, list[str]] = {}
    for idx in space.ordinary_indices:
        bk = space.atoms[idx]["baselineKey"]
        my_s = atom_syls[idx]
        scored = []
        for k_ch in SOUND_KEYS:
            if k_ch == bk or k_ch == "E":
                continue
            other_i = key_to_atom.get(k_ch)
            if other_i is None:
                continue
            ov = len(my_s & atom_syls[other_i])
            # Prefer zero/low overlap AND lower combined syllable count
            scored.append((ov, len(atom_syls[other_i]), k_ch))
        scored.sort()
        # Keep top 4 lowest-collision targets (plus P and C for classic k->P, s->C!)
        picks = [k for _ov, _ln, k in scored[:4]]
        for classic in ("P", "C", "Q", "X"):
            if classic != bk and classic not in picks and len(picks) < 6:
                picks.append(classic)
        targets[idx] = picks
    return targets


def generate_exhaustive_d2_onsets(space: Toned2121Space) -> list[tuple[str, list[str]]]:
    """Generate comprehensive D<=2 onset layouts covering:
      - All complementary 2-initial merges freeing 2 keys (K1, K2) + E for (zh, ch, sh)
      - Emphasis on freeing RIGHT-HAND keys (H, J, K, L, N, M, P) for zh/ch/sh
      - All 1-initial merges (D=1) + retroflexes
      - All 153 ordinary pair swaps (D=2) with top retroflex assignments
    """
    comp = build_complementary_targets(space)
    base_fk = list(space.baseline_first)
    out: list[tuple[str, list[str]]] = []
    seen = set()

    def add(lbl: str, fk: list[str]):
        t = tuple(fk)
        if t not in seen:
            seen.add(t)
            out.append((lbl, fk))

    # Focus on vacating pairs (o1, o2) among all 18 ordinary initials;
    # especially prioritize at least one right-hand key or low-freq key
    # 1. All 153 pairs (o1, o2), top 2 complementary targets each (153*4=612) x 6 retroflex perms = 3,672!
    # Keep top 2 targets for general pairs, top 3 when freeing a right-hand key (H,J,K,L,N,M,P)!
    rh_set = set("HJKLNMP")
    for o1, o2 in itertools.combinations(space.ordinary_indices, 2):
        k1 = space.atoms[o1]["baselineKey"]
        k2 = space.atoms[o2]["baselineKey"]
        n_t = 3 if (k1 in rh_set or k2 in rh_set) else 1
        t1s = [t for t in comp[o1][:n_t] if t != k2]
        t2s = [t for t in comp[o2][:n_t] if t != k1]
        for t1 in t1s:
            for t2 in t2s:
                if t1 == t2:
                    continue
                free3 = ("E", k1, k2)
                for p_zh, p_ch, p_sh in itertools.permutations(free3):
                    fk = list(base_fk)
                    fk[o1] = t1
                    fk[o2] = t2
                    fk[space.atom_idx["zh"]] = p_zh
                    fk[space.atom_idx["ch"]] = p_ch
                    fk[space.atom_idx["sh"]] = p_sh
                    # Set AEO to R (will be optimized later in descent!)
                    for n in ("A", "E", "O"):
                        fk[space.atom_idx["zero-" + n]] = "R"
                    add(f"{space.atoms[o1]['name']}>{t1},{space.atoms[o2]['name']}>{t2}|r={p_zh}{p_ch}{p_sh}", fk)

    # 2. All 153 ordinary pair swaps (D=2) with top 3 retroflex configs (ESK, KSE, HKE)
    for zhk, chk, shk in [("E", "S", "K"), ("K", "S", "E"), ("H", "K", "E"), ("J", "S", "E")]:
        for o1, o2 in itertools.combinations(space.ordinary_indices, 2):
            fk = list(base_fk)
            fk[o1], fk[o2] = fk[o2], fk[o1]
            fk[space.atom_idx["zh"]] = zhk
            fk[space.atom_idx["ch"]] = chk
            fk[space.atom_idx["sh"]] = shk
            for n in ("A", "E", "O"):
                fk[space.atom_idx["zero-" + n]] = "R"
            add(f"swap:{space.atoms[o1]['name']}<>{space.atoms[o2]['name']}|r={zhk}{chk}{shk}", fk)

    # 3. Also test 1-initial moves where a high-freq left initial (d, g, b, s, z, t) moves to a vacated right key!
    # e.g. k->P frees K, then d->K (D=2! Wait: then zh/ch/sh use E + 2 complementary merges like Q/X/C/S!)
    for free_ord in ("k", "p", "c", "s", "q", "x", "f", "r"):
        oi = space.atom_idx[free_ord]
        ko = space.atoms[oi]["baselineKey"]
        for t1 in comp[oi][:3]:
            for mover in ("d", "g", "b", "s", "z", "t", "h", "j", "l", "n", "m"):
                mi = space.atom_idx[mover]
                if mi == oi:
                    continue
                km = space.atoms[mi]["baselineKey"]
                if km == t1:
                    continue
                # mover takes ko, retroflexes take E, km, and a low-collision key (S/K/Q/X/C)
                for extra_r in ("S", "K", "C", "P", "H", "J"):
                    if extra_r in ("E", km):
                        continue
                    for p_zh, p_ch, p_sh in itertools.permutations(("E", km, extra_r)):
                        fk = list(base_fk)
                        fk[oi] = t1
                        fk[mi] = ko
                        fk[space.atom_idx["zh"]] = p_zh
                        fk[space.atom_idx["ch"]] = p_ch
                        fk[space.atom_idx["sh"]] = p_sh
                        for n in ("A", "E", "O"):
                            fk[space.atom_idx["zero-" + n]] = "R"
                        add(f"chain:{free_ord}>{t1},{mover}>{ko}|r={p_zh}{p_ch}{p_sh}", fk)

    return out


def two_step_rhyme_polish(
    space: Toned2121Space,
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    start_state: dict,
    family: str,
    limits: dict,
    ergo_weight: float = 0.0,
) -> tuple[dict, dict, dict, int]:
    """2-step rhyme polish: cross-region 2-noncol-key edits + root-and-noncol-key coupled edits
    + two-root simultaneous moves + GPU exhaustive relabeling."""
    cols = COLUMN_FAMILIES[family]
    k_cols = len(cols)
    cur = copy.deepcopy(start_state)
    cur_mem = space.memory(cur)
    cur_met = cpu.eval_states(space, [cur], shared_first_keys=False)[0]
    total_evals = 1

    def obj(met: dict) -> float:
        if ergo_weight <= 0.0:
            return met["cktV52"]
        pen = 0.0
        if met["pinky"] > limits["pinky"]:
            pen += 4.0 * (met["pinky"] - limits["pinky"])
        if met["rightPinky"] > limits["rightPinky"]:
            pen += 4.0 * (met["rightPinky"] - limits["rightPinky"])
        if met["maxFinger"] > limits["maxFinger"]:
            pen += 2.0 * (met["maxFinger"] - limits["maxFinger"])
        if met["sameFingerOther"] > limits["sameFingerOther"]:
            pen += 3.0 * (met["sameFingerOther"] - limits["sameFingerOther"])
        return met["cktV52"] + ergo_weight * pen

    cur_obj = obj(cur_met)

    for _pass in range(4):
        improved = False
        g_count = len(cur["groupKeys"][0])
        p = cur["partition"]
        gk = cur["groupKeys"]
        seen = {space.state_key(cur)}
        cands = []

        def add_c(st: dict):
            m = valid_samecol_state(space, st, family)
            if not is_admissible_d2(m, allow_wy=False):
                return
            k = space.state_key(st)
            if k not in seen:
                seen.add(k)
                cands.append((st, m))

        # 1. Cross-region 2-noncol-key edits (all pairs of tone regions x noncol groups)
        noncol = list(range(k_cols, g_count))
        for ra, rb in itertools.combinations(range(3), 2):
            for ga in noncol:
                for gb in noncol:
                    oa, ob = gk[ra][ga], gk[rb][gb]
                    for ka in TONE_REGIONS[ra]:
                        if ka == oa:
                            continue
                        for kb in TONE_REGIONS[rb]:
                            if kb == ob:
                                continue
                            st = copy.deepcopy(cur)
                            st["groupKeys"][ra][ga] = ka
                            st["groupKeys"][rb][gb] = kb
                            add_c(st)

        # Evaluate cross-region batch (shared_first_keys=True -> 180 evals/s!)
        if cands:
            best_o = cur_obj
            best_hit = None
            for start in range(0, len(cands), 2048):
                chunk = cands[start : start + 2048]
                mets = cpu.eval_states(space, [c[0] for c in chunk], shared_first_keys=True)
                total_evals += len(chunk)
                bi = min(range(len(mets)), key=lambda i: obj(mets[i]))
                if obj(mets[bi]) < best_o - 1e-9:
                    best_o = obj(mets[bi])
                    best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
            if best_hit is not None:
                cur, cur_mem, cur_met = best_hit
                cur_obj = best_o
                improved = True

        # 2. Root-move + non-col key edit (all single root moves x non-col key edits on touched/all non-col)
        cands2 = []
        p = cur["partition"]
        gk = cur["groupKeys"]
        counts = [p.count(g) for g in range(g_count)]
        for r_i in range(18):
            if counts[p[r_i]] <= 1:
                continue
            for tgt in range(g_count):
                if tgt == p[r_i]:
                    continue
                st_r = copy.deepcopy(cur)
                st_r["partition"][r_i] = tgt
                # Pair with changing one key of any non-col group involved (or any non-col group if tgt<k_cols)
                g_focus = [g for g in {p[r_i], tgt} if g >= k_cols]
                if not g_focus:
                    g_focus = noncol[:2]
                for gf in g_focus:
                    for reg in range(3):
                        for k_ch in TONE_REGIONS[reg]:
                            if k_ch == gk[reg][gf]:
                                continue
                            st2 = copy.deepcopy(st_r)
                            st2["groupKeys"][reg][gf] = k_ch
                            m = valid_samecol_state(space, st2, family)
                            if is_admissible_d2(m, allow_wy=False):
                                k = space.state_key(st2)
                                if k not in seen:
                                    seen.add(k)
                                    cands2.append((st2, m))
        if cands2:
            best_o = cur_obj
            best_hit = None
            for start in range(0, len(cands2), 2048):
                chunk = cands2[start : start + 2048]
                mets = cpu.eval_states(space, [c[0] for c in chunk], shared_first_keys=True)
                total_evals += len(chunk)
                bi = min(range(len(mets)), key=lambda i: obj(mets[i]))
                if obj(mets[bi]) < best_o - 1e-9:
                    best_o = obj(mets[bi])
                    best_hit = (chunk[bi][0], chunk[bi][1], mets[bi])
            if best_hit is not None:
                cur, cur_mem, cur_met = best_hit
                cur_obj = best_o
                improved = True

        if improved:
            # Follow up with full exact 1-step descent + GPU QAP
            cur, cur_mem, cur_met, n_ev = exact_descent_d2(
                space, gpu, cpu, cur, family, limits, allow_wy=False, ergo_weight=ergo_weight, max_rounds=6, include_retro_pairs=True
            )
            total_evals += n_ev
            cur_obj = obj(cur_met)
        else:
            break

    return cur, cur_mem, cur_met, total_evals


def run_exhaustive_d2_campaign():
    set_below_normal_priority()
    space = Toned2121Space()
    ev = ExactV52Evaluator()
    gpu = GpuQapRelabeler(ev)
    cpu = FastCpuV52Scorer(ev, max_threads=6)
    rng = random.Random(202611319)

    try:
        base_state = load_7e_baseline()
        base_m = ev.evaluate(space, base_state)
        limits = {k: base_m[k] for k in ("pinky", "rightPinky", "maxFinger", "sameFingerOther")}
        print(
            f"=== EXHAUSTIVE D<=2, M<=21/24 Complementary-Merge Onset + Multi-Family Search ===\n"
            f"Baseline 7e650f7a4c: cktV52={base_m['cktV52']:.6f}, dbl={base_m['doubledV52']:.6f}, "
            f"M=21/24, D=2, lp={limits['pinky']*100:.2f}%, rp={limits['rightPinky']*100:.2f}%, "
            f"mf={limits['maxFinger']*100:.2f}%, sfb={limits['sameFingerOther']*100:.2f}%",
            flush=True,
        )
        t0 = time.perf_counter()
        onsets = generate_exhaustive_d2_onsets(space)
        print(f"Generated {len(onsets):,d} distinct D<=2 onset layouts (complementary merges + swaps + chains).", flush=True)

        # Quick screen ALL onset layouts on 7e's rhyme partition (exact full CKT v5.2 on C++!)
        # ~8,000-12,000 layouts / 135 evals/s ≈ ~65-90s!
        # Wait: to be fast & resource-friendly, screen in chunks and keep top 60 diverse onset layouts!
        base_rhyme_states = []
        for _lbl, fk in onsets:
            st = copy.deepcopy(base_state)
            st["firstKeys"] = fk
            base_rhyme_states.append(st)

        print(f"Screening {len(base_rhyme_states):,d} D<=2 onset layouts on 7e codebook (6 gentle threads)...", flush=True)
        all_scores = np.empty((len(base_rhyme_states), 14), dtype=np.float64)
        for start in range(0, len(base_rhyme_states), 1024):
            stop = min(start + 1024, len(base_rhyme_states))
            batch = np.vstack([space.physical_80(s).astype(np.int32) for s in base_rhyme_states[start:stop]])
            all_scores[start:stop] = cpu.eval_phys_batch(batch, shared_first_keys=False)
            if (start // 1024) % 4 == 3 or stop == len(base_rhyme_states):
                best_so_far = float(np.min(all_scores[:stop, 0]))
                print(
                    f"  onset screen {stop:,d}/{len(base_rhyme_states):,d} ({time.perf_counter()-t0:.1f}s) | "
                    f"best_on_7e={best_so_far:.6f}",
                    flush=True,
                )

        # Select top 45 diverse D<=2 onset layouts:
        #   - Top 25 by overall cktV52 on 7e
        #   - Top 20 by right-hand onset weight (sum of word3/word4 + right-hand retroflexes!)
        order_all = np.argsort(all_scores[:, 0])
        # Also rank specifically those with >=2 of (zh, ch, sh) on RIGHT HAND (Y,P,H,J,K,L,N,M)!
        rh_set = set("YPHJKLNM")
        rh_indices = [
            i
            for i in order_all
            if sum(onsets[i][1][space.atom_idx[n]] in rh_set for n in ("zh", "ch", "sh")) >= 2
        ]
        print("Top 10 D<=2 onsets (overall on 7e codebook):", flush=True)
        for rank_i in range(10):
            idx = int(order_all[rank_i])
            print(f"  #{rank_i+1:2d}: ckt={all_scores[idx,0]:.6f} ({onsets[idx][0]})", flush=True)
        print("Top 10 RIGHT-HAND-RETROFLEX (>=2 of zh/ch/sh on right hand) D<=2 onsets:", flush=True)
        for rank_i in range(min(10, len(rh_indices))):
            idx = int(rh_indices[rank_i])
            print(f"  RH#{rank_i+1:2d}: ckt={all_scores[idx,0]:.6f} ({onsets[idx][0]})", flush=True)

        selected_idx = list(dict.fromkeys(list(order_all[:25]) + list(rh_indices[:25])))
        print(f"Selected {len(selected_idx)} diverse D<=2 onset basins for GPU same-column relabeling across ALL 4 families!", flush=True)

        # Also include existing D<=2 rhyme partitions from wsz4/wsx4 as extra rhyme templates!
        rhyme_templates = [("7e", base_state)]
        for rel, tag in [
            ("research/notes/2026-11-30-samecol-2121-d2-wsz4.json", "d2_wsz4"),
            ("research/notes/2026-11-30-samecol-2121-stage2-wsz4.json", "s2_wsz4"),
            ("research/notes/2026-11-30-samecol-2121-stage2-wsx4.json", "s2_wsx4"),
        ]:
            p = ROOT / rel
            if not p.exists():
                continue
            d = json.loads(p.read_text(encoding="utf8"))
            for key_c in ("d2_wy0_bestCkt", "best_G10_2124"):
                ent = d.get("champions", {}).get(key_c)
                if ent and "state" in ent and ent["mem"]["g"] == 10:
                    rhyme_templates.append((f"{tag}_{key_c}", ent["state"]))

        total_evals = len(base_rhyme_states)
        family_results = {}

        for fam in ("wsz4", "wsx4", "center4", "vsplit5"):
            print(f"\n================ FAMILY [{fam}] {COLUMN_FAMILIES[fam]} (STRICT D<=2, M<=21/24) ================", flush=True)
            gpu_wait_friendly()

            # Step 1: GPU Exhaustive Same-Column Relabeling for all 50 selected D<=2 onsets x top 2 rhyme templates!
            hits = []
            for oi in selected_idx:
                lbl, fk = onsets[oi]
                for t_name, tmpl in rhyme_templates[:2]:
                    st = copy.deepcopy(tmpl)
                    st["firstKeys"] = fk
                    if not is_admissible_d2(space.memory(st), allow_wy=False):
                        continue
                    res = solve_state_gpu_then_exact(
                        gpu, cpu, space, st, (fam,), limits, topk_ckt=96, topk_strict=48
                    )
                    hit = res[fam].get("bestCkt")
                    if hit:
                        reord = reorder_columns_first(hit["state"], fam)
                        if reord is not None and is_admissible_d2(valid_samecol_state(space, reord, fam), allow_wy=False):
                            hits.append((hit["metrics"]["cktV52"], f"{t_name}|{lbl}", reord, hit["metrics"]))
            hits.sort(key=lambda x: x[0])
            print(f"  GPU screen [{fam}]: {len(hits)} basins, top-5:", flush=True)
            for ri, (cv, lb, _st, mt) in enumerate(hits[:5]):
                print(f"    #{ri+1}: ckt={cv:.6f} (vs 7e:{cv-base_m['cktV52']:+.6f}) lp={mt['pinky']*100:.2f}% rp={mt['rightPinky']*100:.2f}% ({lb})", flush=True)

            # Step 2: Deep exact descent + 2-step coupled rhyme polish on top 6 distinct onset basins!
            champions = {"pure": None, "ergoStrict": None, "bestDbl": None}

            def rec(st, mem, met, tag):
                if not is_admissible_d2(mem, allow_wy=False):
                    return
                ent = {"key": space.state_key(st), "tag": tag, "mem": mem, "metrics": met, "state": copy.deepcopy(st)}
                if champions["pure"] is None or met["cktV52"] < champions["pure"]["metrics"]["cktV52"]:
                    champions["pure"] = ent
                if champions["bestDbl"] is None or met["doubledV52"] < champions["bestDbl"]["metrics"]["doubledV52"]:
                    champions["bestDbl"] = ent
                if is_ergo_strict(met, limits):
                    if champions["ergoStrict"] is None or met["cktV52"] < champions["ergoStrict"]["metrics"]["cktV52"]:
                        champions["ergoStrict"] = ent

            seen_fk_p = set()
            chosen_for_polish = []
            for cv, lb, st, mt in hits:
                rec(st, space.memory(st), mt, f"gpu:{lb}")
                fkt = tuple(st["firstKeys"])
                if fkt not in seen_fk_p:
                    seen_fk_p.add(fkt)
                    chosen_for_polish.append((lb, st))
                if len(chosen_for_polish) >= 6:
                    break

            for idx, (lb, st) in enumerate(chosen_for_polish):
                p_st, p_mem, p_met, n1 = exact_descent_d2(
                    space, gpu, cpu, st, fam, limits, allow_wy=False, ergo_weight=0.0, max_rounds=10, include_retro_pairs=True
                )
                total_evals += n1
                rec(p_st, p_mem, p_met, f"desc_{idx}:{lb}")
                # 2-step cross-region + root-key coupled polish on top 3!
                if idx < 3 or p_met["cktV52"] <= champions["pure"]["metrics"]["cktV52"] + 0.01:
                    p_st, p_mem, p_met, n2 = two_step_rhyme_polish(
                        space, gpu, cpu, p_st, fam, limits, ergo_weight=0.0
                    )
                    total_evals += n2
                    rec(p_st, p_mem, p_met, f"2step_{idx}:{lb}")
                print(
                    f"  [polished #{idx+1}] ckt={p_met['cktV52']:.6f} ({p_met['cktV52']-base_m['cktV52']:+.6f}) "
                    f"dbl={p_met['doubledV52']:.6f} M={p_mem['m']}/{p_mem['guard']} D={p_mem['d']} "
                    f"lp={p_met['pinky']*100:.2f}% rp={p_met['rightPinky']*100:.2f}% mf={p_met['maxFinger']*100:.2f}% "
                    f"sfb={p_met['sameFingerOther']*100:.2f}%",
                    flush=True,
                )

            # Step 3: 5 ILS kicks from pure champion (strict D<=2!) + 2-step polish
            for k_i in range(5):
                src = champions["pure"]["state"]
                cand = copy.deepcopy(src)
                for _ in range(120):
                    tmp = copy.deepcopy(src)
                    for _s in range(rng.randint(2, 4)):
                        tmp = mutate_once(space, tmp, fam, rng, allow_g_change=False, phase="coarse")
                    mm = valid_samecol_state(space, tmp, fam)
                    if is_admissible_d2(mm, allow_wy=False) and tmp != src:
                        cand = tmp
                        break
                p_st, p_mem, p_met, n1 = exact_descent_d2(
                    space, gpu, cpu, cand, fam, limits, allow_wy=False, ergo_weight=0.0, max_rounds=8, include_retro_pairs=False
                )
                total_evals += n1
                prev = champions["pure"]["metrics"]["cktV52"]
                rec(p_st, p_mem, p_met, f"ils_{k_i}")
                if p_met["cktV52"] < prev - 1e-9:
                    p_st, p_mem, p_met, n2 = two_step_rhyme_polish(space, gpu, cpu, p_st, fam, limits, ergo_weight=0.0)
                    total_evals += n2
                    rec(p_st, p_mem, p_met, f"ils2step_{k_i}")
                    print(
                        f"  [ILS NEW BEST #{k_i}] ckt={p_met['cktV52']:.6f} ({p_met['cktV52']-base_m['cktV52']:+.6f}) "
                        f"M={p_mem['m']}/{p_mem['guard']} D={p_mem['d']}",
                        flush=True,
                    )

            # Step 4: Dedicated Ergonomic-Strict Breakout (strict D<=2, M<=21/24, all 4 ergo metrics <= 7e!)
            for e_i, e_st in enumerate([champions["pure"]["state"]] + [st for _lb, st in chosen_for_polish[:2]]):
                st1, mem1, met1, n1 = exact_descent_d2(
                    space, gpu, cpu, e_st, fam, limits, allow_wy=False, ergo_weight=2.0, max_rounds=8, include_retro_pairs=False
                )
                total_evals += n1
                rec(st1, mem1, met1, f"ergo1_{e_i}")
                st2, mem2, met2, n2 = exact_descent_d2(
                    space, gpu, cpu, st1, fam, limits, allow_wy=False, ergo_weight=6.0, max_rounds=8, include_retro_pairs=True
                )
                total_evals += n2
                rec(st2, mem2, met2, f"ergo2_{e_i}")
                if is_ergo_strict(met2, limits):
                    st3, mem3, met3, n3 = two_step_rhyme_polish(space, gpu, cpu, st2, fam, limits, ergo_weight=6.0)
                    total_evals += n3
                    rec(st3, mem3, met3, f"ergo3_{e_i}")

            # Verify with independent Numba evaluator
            verified = {}
            print(f"\n  --- Verified STRICT D<=2 Champions [{fam}] ---", flush=True)
            for cname, ent in champions.items():
                if ent is None:
                    verified[cname] = None
                    continue
                nm = ev.evaluate(space, ent["state"])
                assert abs(nm["cktV52"] - ent["metrics"]["cktV52"]) < 1e-11
                assert nm["d"] <= 2 and nm["m"] <= 21 and nm["guard"] <= 24 and nm["wy"] == 0
                assert space.satisfies_family(ent["state"], fam)
                verified[cname] = {
                    "key": ent["key"],
                    "tag": ent["tag"],
                    "mem": ent["mem"],
                    "state": ent["state"],
                    "metrics": {k: v for k, v in nm.items() if k != "tracks"},
                    "tracks": nm["tracks"],
                }
                print(
                    f"  [{cname:10s}] ckt={nm['cktV52']:.6f} ({nm['cktV52']-base_m['cktV52']:+.6f}) "
                    f"dbl={nm['doubledV52']:.6f} ({nm['doubledV52']-base_m['doubledV52']:+.6f}) "
                    f"G={nm['g']} M={nm['m']}/{nm['guard']} D={nm['d']} "
                    f"lp={nm['pinky']*100:.2f}% rp={nm['rightPinky']*100:.2f}% mf={nm['maxFinger']*100:.2f}% "
                    f"sfb={nm['sameFingerOther']*100:.2f}% homeS2={nm['homeS2']*100:.2f}%",
                    flush=True,
                )
                if cname in ("pure", "ergoStrict"):
                    print(format_layout_table(space, ent["state"]), flush=True)
            family_results[fam] = verified

        out_path = ROOT / "research/notes/2026-11-30-samecol-2121-d2-exhaustive-finalists.json"
        out_path.write_text(
            json.dumps(
                {
                    "version": "samecol-2121-d2-exhaustive-v1",
                    "constraints": {"maxD": 2, "maxM": 21, "maxGuard": 24, "wy": 0},
                    "onsetCandidatesScreened": len(onsets),
                    "totalEvals": total_evals,
                    "elapsedSeconds": time.perf_counter() - t0,
                    "baseline": {
                        "id": "CR-REF-7e650f7a4c",
                        "state": base_state,
                        "metrics": {k: v for k, v in base_m.items() if k != "tracks"},
                        "tracks": base_m["tracks"],
                    },
                    "families": family_results,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf8",
        )
        print("\nWrote", out_path, flush=True)
    finally:
        gpu.close()
        cpu.close()


if __name__ == "__main__":
    run_exhaustive_d2_campaign()
