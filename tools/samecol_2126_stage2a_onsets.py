"""Stage 2A: Exhaustive & Structured D<=2, M<=18/21 Onset Screening for 21x26 Same-Column Layouts.

Systematically screens:
  1. D=0, wy=0 (M_guard=17): V + complementary retroflex merges
  2. D=0, wy=2 (M_guard=19): W->tW, Y->tY freeing {V, W, Y} for dedicated zh/ch/sh
  3. D=1, wy=0 (M_guard=18): 1 ordinary move freeing {V, home[i]}
  4. D=1, wy=1 (M_guard=19): 1 ordinary + 1 W/Y move freeing 3 dedicated keys for zh/ch/sh
  5. D=2, wy=0 (M_guard=19): 2 ordinary moves freeing {V, home[i], home[j]} for dedicated zh/ch/sh
  6. D=2, wy=1/2 (M_guard=20/21): 冰雪鹮道-neighborhood & W/Y-carrier rotations (like l->W, x->Y)
Then sweeps ALL 21 unified zero-AEO carriers on the top 160 onsets, and runs RTX 4060 GPU
exhaustive same-column relabeling on the top diverse onset families across 4~7 columns!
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
    COLUMN_FAMILIES,
    FIRST_KEYS,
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

EVAL_FAMILIES = ("wsz7", "qaz7", "vsplit6", "wsx6", "vsplit5", "wsx4", "wsz4")


def make_base_first(space: Toned2126Space) -> list[str]:
    """Return unmoved identity firstKeys for ordinary + W/Y, placeholder V/S/X/R for retro/AEO."""
    fk = [""] * 26
    for i in space.ordinary_indices:
        fk[i] = space.home_key[i]
    for i in space.wy_indices:
        fk[i] = space.home_key[i]
    fk[space.atom_idx["zh"]] = "V"
    fk[space.atom_idx["ch"]] = "S"
    fk[space.atom_idx["sh"]] = "X"
    for i in space.aeo_indices:
        fk[i] = "R"
    return fk


def compute_onset_collision_matrix(space: Toned2126Space, cpu: FastCpu2126Scorer) -> np.ndarray:
    """Estimate pairwise syllable collision penalty when merging atom a onto atom b's key.
    Uses actual 1,407 tokens weighted by character + word frequency."""
    rows = cpu.rows
    tok_w = np.zeros(space.n_tokens, dtype=np.float64)
    # Accumulate token frequency from chars & word2/3/4
    for r in rows:
        k = r[0]
        w = float(r[1])
        nt = 1 if k == 0 else (2 if k == 1 else (3 if k == 2 else 4))
        for j in range(nt):
            tok_w[r[2 + j]] += w

    # For each atom (0..25), compute distribution over (rhyme_root, tone_row)
    atom_rt = np.zeros((26, 54), dtype=np.float64)
    for t in range(space.n_tokens):
        a = int(space.token_atoms[t])
        rt = int(space.token_roots[t]) * 3 + int(space.token_rows[t])
        atom_rt[a, rt] += tok_w[t]

    # Overlap between atom a and atom b: sum_rt min(w_a, w_b)
    overlap = np.zeros((26, 26), dtype=np.float64)
    for a in range(26):
        for b in range(26):
            overlap[a, b] = np.minimum(atom_rt[a], atom_rt[b]).sum()
    return overlap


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
    s1 = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage1-gpu-relabel.json").read_text(encoding="utf8")
    )

    # Use Stage 1's best vsplit5 rhyme structure as the fast screening template
    # (has strong 5-col same-column rhyme layout with M_lower=18 at wy=2, rules=5 -> valid for ALL D<=2, wy<=2!)
    rhyme_tpl = copy.deepcopy(s1["familyBest"]["vsplit5"]["state"])
    base_fk = make_base_first(space)
    idx_zh = space.atom_idx["zh"]
    idx_ch = space.atom_idx["ch"]
    idx_sh = space.atom_idx["sh"]
    idx_w = space.atom_idx["zero-W"]
    idx_y = space.atom_idx["zero-Y"]
    aeo = space.aeo_indices

    overlap = compute_onset_collision_matrix(space, cpu)
    # Map each of the 20 non-V home keys to its home atom index
    key_to_home_atom = {space.home_key[i]: i for i in space.ordinary_indices + space.wy_indices}

    # Rank best target keys for merging each ordinary initial (by lowest overlap!)
    ord_best_targets: dict[int, list[str]] = {}
    for i in space.ordinary_indices:
        hk = space.home_key[i]
        cands = []
        for k in FIRST_KEYS:
            if k == hk or k == "V":
                continue
            ov = overlap[i, key_to_home_atom[k]]
            cands.append((ov, k))
        cands.sort()
        ord_best_targets[i] = [k for _, k in cands[:6]]

    # Rank best target keys for merging W and Y
    wy_best_targets: dict[int, list[str]] = {}
    for i in space.wy_indices:
        hk = space.home_key[i]
        cands = []
        for k in FIRST_KEYS:
            if k == hk or k == "V":
                continue
            ov = overlap[i, key_to_home_atom[k]]
            cands.append((ov, k))
        cands.sort()
        wy_best_targets[i] = [k for _, k in cands[:8]]

    # Rank best merge keys for retroflexes when they don't get a dedicated key
    retro_merge_keys = {}
    for ri in (idx_zh, idx_ch, idx_sh):
        cands = []
        for k in FIRST_KEYS:
            if k == "V":
                continue
            cands.append((overlap[ri, key_to_home_atom[k]], k))
        cands.sort()
        retro_merge_keys[ri] = [k for _, k in cands[:6]]

    seen_fk: set[tuple[str, ...]] = set()
    candidates: list[tuple[str, list[str]]] = []

    def add_fk(tag: str, fk: list[str]):
        if len(set(fk)) != 21:
            return
        t = tuple(fk)
        if t in seen_fk:
            return
        seen_fk.add(t)
        candidates.append((tag, fk))

    # 0. Include production 冰雪鹮道 onset + its single-move/swap neighbors!
    hd_fk = list(space.load_huandao_state()["firstKeys"])
    add_fk("huandao", hd_fk)
    for r_perm in itertools.permutations((hd_fk[idx_zh], hd_fk[idx_ch], hd_fk[idx_sh])):
        fk = list(hd_fk)
        fk[idx_zh], fk[idx_ch], fk[idx_sh] = r_perm
        add_fk("huandao_retro", fk)

    # 1. D=0, wy=0 (M_guard=17): one of {zh,ch,sh} gets V, other two merge with top 6 complementary keys
    for v_pos in range(3):
        others = [ri for idx, ri in enumerate((idx_zh, idx_ch, idx_sh)) if idx != v_pos]
        v_atom = (idx_zh, idx_ch, idx_sh)[v_pos]
        for k1 in retro_merge_keys[others[0]]:
            for k2 in retro_merge_keys[others[1]]:
                if k1 == k2:
                    continue
                fk = list(base_fk)
                fk[v_atom] = "V"
                fk[others[0]] = k1
                fk[others[1]] = k2
                add_fk("D0_wy0", fk)

    # 2. D=0, wy=2 (M_guard=19): W->tW, Y->tY, freeing {V, W, Y} for all 3 retroflexes!
    for tw in wy_best_targets[idx_w]:
        if tw == "Y":
            continue
        for ty in wy_best_targets[idx_y]:
            if ty == "W" or ty == tw:
                continue
            for perm in itertools.permutations(("V", "W", "Y")):
                fk = list(base_fk)
                fk[idx_w] = tw
                fk[idx_y] = ty
                fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                add_fk("D0_wy2", fk)

    # 3. D=1, wy=0 (M_guard=18): 1 ordinary move frees {V, home[i]} -> 2 retro dedicated, 1 retro merged
    for i in space.ordinary_indices:
        hi = space.home_key[i]
        for ti in ord_best_targets[i][:5]:
            for merge_pos in range(3):
                ded = [ri for idx, ri in enumerate((idx_zh, idx_ch, idx_sh)) if idx != merge_pos]
                m_atom = (idx_zh, idx_ch, idx_sh)[merge_pos]
                for km in retro_merge_keys[m_atom][:4]:
                    if km == hi:
                        continue
                    for p0, p1 in (("V", hi), (hi, "V")):
                        fk = list(base_fk)
                        fk[i] = ti
                        fk[ded[0]] = p0
                        fk[ded[1]] = p1
                        fk[m_atom] = km
                        add_fk("D1_wy0", fk)

    # 4. D=1, wy=1 (M_guard=19): 1 ordinary move + 1 W/Y move -> 3 dedicated keys {V, home[i], W/Y}!
    for wy_atom in (idx_w, idx_y):
        hwy = space.home_key[wy_atom]
        for twy in wy_best_targets[wy_atom][:6]:
            for i in space.ordinary_indices:
                hi = space.home_key[i]
                if twy == hi:
                    continue
                for ti in ord_best_targets[i][:4]:
                    if ti == hwy:
                        continue
                    for perm in itertools.permutations(("V", hi, hwy)):
                        fk = list(base_fk)
                        fk[wy_atom] = twy
                        fk[i] = ti
                        fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                        add_fk("D1_wy1", fk)

    # 5. D=2, wy=0 (M_guard=19): 2 ordinary moves freeing {V, home[i], home[j]} -> ALL 3 retro dedicated!
    # Pick top 45 single ordinary moves (i -> target) by lowest overlap + good vacated key position
    single_moves = []
    for i in space.ordinary_indices:
        hk = space.home_key[i]
        for ti in ord_best_targets[i][:4]:
            ov = overlap[i, key_to_home_atom[ti]]
            single_moves.append((ov, i, hk, ti))
    single_moves.sort()
    # Keep top 2 best targets per ordinary initial (36 moves) + top 20 lowest-overlap moves
    picked_moves = []
    seen_mv = set()
    for i in space.ordinary_indices:
        cnt = 0
        for ov, oi, hk, ti in single_moves:
            if oi == i and (oi, ti) not in seen_mv:
                seen_mv.add((oi, ti))
                picked_moves.append((oi, hk, ti))
                cnt += 1
                if cnt >= 2:
                    break
    for ov, oi, hk, ti in single_moves[:30]:
        if (oi, ti) not in seen_mv:
            seen_mv.add((oi, ti))
            picked_moves.append((oi, hk, ti))

    for idx_a in range(len(picked_moves)):
        i1, h1, t1 = picked_moves[idx_a]
        for idx_b in range(idx_a + 1, len(picked_moves)):
            i2, h2, t2 = picked_moves[idx_b]
            if i1 == i2 or t1 == h2 or t2 == h1:
                continue
            for perm in itertools.permutations(("V", h1, h2)):
                fk = list(base_fk)
                fk[i1] = t1
                fk[i2] = t2
                fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                add_fk("D2_wy0", fk)

    # 6. D=2, wy=2 (M_guard=21): 冰雪鹮道-style carrier swaps (e.g. ord1->W, ord2->Y, W->tW, Y->tY)
    # where moving ord1->W, ord2->Y vacates home[ord1], home[ord2] + V for retroflexes!
    top_to_w = sorted(space.ordinary_indices, key=lambda i: overlap[i, idx_w])[:6]
    top_to_y = sorted(space.ordinary_indices, key=lambda i: overlap[i, idx_y])[:6]
    for i1 in top_to_w:
        h1 = space.home_key[i1]
        for i2 in top_to_y:
            if i1 == i2:
                continue
            h2 = space.home_key[i2]
            for tw in wy_best_targets[idx_w][:3]:
                if tw in (h1, h2, "Y"):
                    continue
                for ty in wy_best_targets[idx_y][:3]:
                    if ty in (h1, h2, "W", tw):
                        continue
                    for perm in itertools.permutations(("V", h1, h2)):
                        fk = list(base_fk)
                        fk[i1] = "W"
                        fk[i2] = "Y"
                        fk[idx_w] = tw
                        fk[idx_y] = ty
                        fk[idx_zh], fk[idx_ch], fk[idx_sh] = perm
                        add_fk("D2_wy2_chain", fk)

    print(f"Generated {len(candidates):,} unique legal D<=2 onset layouts across all 6 structural classes", flush=True)
    by_tag = {}
    for tag, _ in candidates:
        by_tag[tag] = by_tag.get(tag, 0) + 1
    print("Class counts:", by_tag, flush=True)

    # Step 1: Fast exact C++ screen of ALL candidates on Stage 1's vsplit5 rhyme template
    t1 = time.monotonic()
    states_screen = [
        {"firstKeys": fk, "groupKeys": rhyme_tpl["groupKeys"], "partition": rhyme_tpl["partition"]}
        for _, fk in candidates
    ]
    all_mets = []
    for start in range(0, len(states_screen), 1024):
        chunk = states_screen[start : start + 1024]
        all_mets.extend(cpu.eval_states(space, chunk))
        if (start // 1024) % 5 == 0 and start > 0:
            print(f"  screened {start + len(chunk):,}/{len(states_screen):,} ({time.monotonic()-t1:.1f}s)", flush=True)

    ranked = sorted(range(len(candidates)), key=lambda i: all_mets[i]["cktV52"])
    print(f"Initial onset screen done in {time.monotonic()-t1:.1f}s!", flush=True)
    for rank_i in range(15):
        i = ranked[rank_i]
        tag, fk = candidates[i]
        m = all_mets[i]
        mem = space.memory(states_screen[i])
        print(
            f"  #{rank_i+1:2d} [{tag:12s}] v52={m['cktV52']:.6f} ({m['cktV52']-base_v52:+.4f}) "
            f"dbl={m['doubleScoreV52']:.6f} M={mem['lower']}/{mem['guard']} D={mem['D']} wy={mem['wy']} "
            f"lp={m['leftPinkyPeak']*100:.2f}% rp={m['rightPinkyPeak']*100:.2f}% | "
            f"{space.format_layout_summary(states_screen[i]).split('|')[0].strip()}",
            flush=True,
        )

    # Step 2: Sweep ALL 21 unified zero-AEO carriers for top 140 onsets (including top per class + top low-pinky)
    selected_idx = []
    seen_sel = set()
    def pick(idx_list, limit):
        c = 0
        for i in idx_list:
            if i not in seen_sel:
                seen_sel.add(i)
                selected_idx.append(i)
                c += 1
                if c >= limit:
                    break
    pick(ranked, 80)
    for tag in ("D0_wy0", "D0_wy2", "D1_wy0", "D1_wy1", "D2_wy0", "D2_wy2_chain"):
        pick([i for i in ranked if candidates[i][0] == tag], 12)
    # Also pick top low-pinky (lp <= 10.08% and rp <= 5.10%)
    pick(
        [i for i in ranked if all_mets[i]["leftPinkyPeak"] <= 0.1008 and all_mets[i]["rightPinkyPeak"] <= 0.0510],
        20,
    )

    t2 = time.monotonic()
    aeo_cands = []
    aeo_seen = set()
    for i in selected_idx:
        tag, fk = candidates[i]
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
    print(f"\nAEO 21-carrier sweep ({len(aeo_cands):,} states) done in {time.monotonic()-t2:.1f}s!", flush=True)
    for rank_i in range(15):
        i = aeo_ranked[rank_i]
        tag, fk = aeo_cands[i]
        m = aeo_mets[i]
        mem = space.memory(aeo_states[i])
        print(
            f"  AEO#{rank_i+1:2d} [{tag:12s}] v52={m['cktV52']:.6f} ({m['cktV52']-base_v52:+.4f}) "
            f"dbl={m['doubleScoreV52']:.6f} M={mem['lower']}/{mem['guard']} D={mem['D']} wy={mem['wy']} "
            f"lp={m['leftPinkyPeak']*100:.2f}% rp={m['rightPinkyPeak']*100:.2f}% | "
            f"{space.format_layout_summary(aeo_states[i]).split('|')[0].strip()}",
            flush=True,
        )

    # Step 3: Select top 18 diverse winning onsets and run RTX 4060 GPU exhaustive relabeling
    # across wsz7, qaz7, vsplit6, wsx6, vsplit5, wsx4, wsz4!
    top_onsets = []
    seen_core = set()
    def add_top(idx_list, limit, max_per_core=2):
        added = 0
        core_cnt = {}
        for i in idx_list:
            tag, fk = aeo_cands[i]
            # Core = (ordinary moves, wy moves, retroflex keys)
            core = tuple(fk[j] for j in space.ordinary_indices + space.wy_indices + space.retro_indices)
            if core_cnt.get(core, 0) >= max_per_core:
                continue
            if tuple(fk) in seen_core:
                continue
            seen_core.add(tuple(fk))
            core_cnt[core] = core_cnt.get(core, 0) + 1
            top_onsets.append((tag, fk, aeo_mets[i]["cktV52"], space.memory(aeo_states[i])))
            added += 1
            if added >= limit:
                break

    add_top(aeo_ranked, 10, max_per_core=1)
    for tag in ("D0_wy0", "D0_wy2", "D1_wy0", "D1_wy1", "D2_wy0", "D2_wy2_chain"):
        add_top([i for i in aeo_ranked if aeo_cands[i][0] == tag], 2, max_per_core=1)
    add_top(
        [i for i in aeo_ranked if aeo_mets[i]["leftPinkyPeak"] <= 0.1008 and aeo_mets[i]["rightPinkyPeak"] <= 0.0510],
        4,
        max_per_core=1,
    )
    # Also ensure production 冰雪鹮道 onset is in top_onsets for reference
    if tuple(hd_fk) not in seen_core:
        top_onsets.append(("huandao", hd_fk, base_v52, space.memory(space.load_huandao_state())))

    print(f"\nRunning RTX 4060 GPU same-column relabeling on {len(top_onsets)} diverse winning onsets...", flush=True)
    gpu_family_best: dict[str, dict] = {}
    gpu_onset_table = []
    total_gpu_perms = 0

    for fam in EVAL_FAMILIES:
        k_cols = len(COLUMN_FAMILIES[fam])
        t_f = time.monotonic()
        best_f = None
        for o_idx, (tag, fk, screen_sc, mem_info) in enumerate(top_onsets):
            gpu_wait_friendly(80)
            st = {
                "firstKeys": list(fk),
                "groupKeys": copy.deepcopy(rhyme_tpl["groupKeys"]),
                "partition": list(rhyme_tpl["partition"]),
            }
            # For 7/6/5-col: exhaustive; for 4-col: top 6 col-choices on top 10 onsets
            if k_cols == 4 and o_idx >= 12:
                continue
            cc_lim = None if k_cols >= 5 else 6
            res = solve_samecol_gpu_relabel(space, cpu, gpu, st, fam, top_k=48, objective="cktV52", max_col_choices=cc_lim)
            total_gpu_perms += res["totalGpuPerms"]
            cand = res["best"]
            if cand is None:
                continue
            cand["onsetTag"] = tag
            if best_f is None or cand["metrics"]["cktV52"] < best_f["metrics"]["cktV52"]:
                best_f = cand
        gpu_family_best[fam] = best_f
        m = best_f["metrics"]
        mem = best_f["memory"]
        print(
            f"  [{fam:7s}] ({k_cols} cols, {time.monotonic()-t_f:4.1f}s) best={m['cktV52']:.6f} ({m['cktV52']-base_v52:+.4f}) "
            f"dbl={m['doubleScoreV52']:.6f} M={mem['lower']}/{mem['guard']} D={mem['D']} wy={mem['wy']} "
            f"lp={m['leftPinkyPeak']*100:.2f}% rp={m['rightPinkyPeak']*100:.2f}% [{best_f['onsetTag']}]",
            flush=True,
        )

    out = {
        "version": "samecol-2126-stage2a-onsets-v1",
        "elapsedSeconds": time.monotonic() - t0,
        "baseline": {"cktV52": base_v52},
        "totalOnsetsScreened": len(candidates) + len(aeo_cands),
        "totalGpuPerms": total_gpu_perms,
        "topOnsets": [
            {
                "tag": tag,
                "firstKeys": fk,
                "screenV52": sc,
                "memory": mem,
                "summary": space.format_layout_summary(
                    {"firstKeys": fk, "groupKeys": rhyme_tpl["groupKeys"], "partition": rhyme_tpl["partition"]}
                ).split("|")[0].strip(),
            }
            for tag, fk, sc, mem in top_onsets
        ],
        "familyBest": gpu_family_best,
    }
    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage2a-onsets.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(f"\nStage 2A COMPLETE in {out['elapsedSeconds']:.1f}s -> {out_path.name}", flush=True)


if __name__ == "__main__":
    main()
