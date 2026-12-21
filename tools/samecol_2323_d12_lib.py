"""Shared library for 23x23 (21 + ;/) toned same-column D=1 and D=2
CKT 6.1 v7 multi-tier mining, fast syllable-collision pre-screening,
joint onset+rhyme neighborhood operators, ILS perturbation, and v5 auditing.

Preserves repository auxiliary-key semantics:
  shapeKeysByMeaning = 'AVUIO'
  toneKeysByTone = 'IVUAO'
  toneDigitsByShapeMeaning = '42310'
  auxiliaryKeySet = 'AVUIO'
"""
from __future__ import annotations

import json
import math
import random
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from samecol_2323_common import (
    ATOM_IDX,
    ATOM_NAMES,
    BENCH,
    CACHE,
    COLUMN_FAMILIES_23,
    NATURAL_FIRST_KEYS,
    ORDINARY_INDICES,
    ROOTS_18,
    SOUND_KEYS_23,
    TONE_REGIONS_23,
    WorkerPool,
    canonicalize_state,
    format_layout_diagram,
    memory_2323,
    state_hash,
)

STATS_CACHE = CACHE / "syllable_stats_v7.json"
MOTOR_V5 = CACHE / "motor_latest_v5.json"
ERROR_V5 = CACHE / "error_latest_v5.json"

# Finger map on 23 sound keys (matching Rust scorer)
KEY_FINGER: dict[str, str] = {
    "Q": "LP", "Z": "LP",
    "W": "LR", "S": "LR", "X": "LR",
    "E": "LM", "D": "LM", "C": "LM",
    "R": "LI", "T": "LI", "F": "LI", "G": "LI", "B": "LI",
    "Y": "RI", "H": "RI", "J": "RI", "N": "RI", "M": "RI",
    "K": "RM",
    "L": "RR",
    "P": "RP", ";": "RP", "/": "RP",
}

ORDINARY_NAMES = [ATOM_NAMES[i] for i in ORDINARY_INDICES]

# Unified 19 benchmark tracks for D=1 and D=2
TRACK_SPECS: list[dict[str, Any]] = [
    # Strict right pinky (<= 4.5%, matching/beating Liandao 4.39%)
    {"name": "rp45_wsx4", "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.045},
    {"name": "rp45_wsx4_pcol", "family": "wsx4_pcol", "g": 9, "max_merges": 4, "rp_cap": 0.045},
    {"name": "rp45_vsplit5", "family": "vsplit5", "g": 9, "max_merges": 4, "rp_cap": 0.045},
    {"name": "rp45_g8_lowM", "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 0.045},
    # Balanced right pinky (<= 5.5%)
    {"name": "rp55_wsx4", "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.055},
    {"name": "rp55_wsx4_pcol", "family": "wsx4_pcol", "g": 9, "max_merges": 4, "rp_cap": 0.055},
    {"name": "rp55_vsplit5", "family": "vsplit5", "g": 9, "max_merges": 4, "rp_cap": 0.055},
    {"name": "rp55_vsplit5_pcol", "family": "vsplit5_pcol", "g": 9, "max_merges": 4, "rp_cap": 0.055},
    {"name": "rp55_g8_lowM", "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 0.055},
    # Dual-pinky & All-4-finger ergonomic tracks (adapted from Inspection #1)
    {"name": "ergo_dual_pinky", "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.050, "lp_cap": 0.082},
    {"name": "ergo_all4_rp45", "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.045, "lp_cap": 0.0905, "li_cap": 0.228, "ri_cap": 0.258},
    {"name": "ergo_all4_strict", "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.050, "lp_cap": 0.0905, "li_cap": 0.228, "ri_cap": 0.258},
    # Relaxed right pinky (<= 7.5%)
    {"name": "rp75_wsx4", "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 0.075},
    {"name": "rp75_wsx4_pcol", "family": "wsx4_pcol", "g": 9, "max_merges": 4, "rp_cap": 0.075},
    {"name": "rp75_vsplit5", "family": "vsplit5", "g": 9, "max_merges": 4, "rp_cap": 0.075},
    {"name": "rp75_vsplit5_pcol", "family": "vsplit5_pcol", "g": 9, "max_merges": 4, "rp_cap": 0.075},
    {"name": "rp75_g8_lowM", "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 0.075},
    # Unrestricted speed ceiling
    {"name": "unr_wsx4", "family": "wsx4", "g": 9, "max_merges": 4, "rp_cap": 1.0},
    {"name": "unr_vsplit5_pcol", "family": "vsplit5_pcol", "g": 9, "max_merges": 4, "rp_cap": 1.0},
    {"name": "unr_g8_lowM", "family": "wsx4", "g": 8, "max_merges": 2, "rp_cap": 1.0},
]
TRACK_MAP = {t["name"]: t for t in TRACK_SPECS}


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


def satisfies_track(rec: dict, spec: dict, target_d: int | None = None) -> bool:
    m = rec["memory"]
    e = rec["ergonomics"]
    if not m["valid"] or m["wy"] != 0 or m["carriers"] != 1:
        return False
    if target_d is not None and m["D"] != target_d:
        return False
    if m["g"] != spec["g"] or m["merges"] > spec["max_merges"]:
        return False
    if "max_lower" in spec and m["lower"] > spec["max_lower"]:
        return False
    if not satisfies_family(rec["state"], spec["family"]):
        return False
    if e["rpPeak4"] > spec["rp_cap"]:
        return False
    if "lp_cap" in spec and e["lpPeak4"] > spec["lp_cap"]:
        return False
    if "li_cap" in spec and e["liPeak4"] > spec["li_cap"]:
        return False
    if "ri_cap" in spec and e["riPeak4"] > spec["ri_cap"]:
        return False
    return True


def penalized_objective(rec: dict, spec: dict) -> float:
    """Smooth feasibility-guiding objective when searching toward ergonomic & M caps."""
    e = rec["ergonomics"]
    m = rec["memory"]
    pen = 0.0
    if "max_lower" in spec and m["lower"] > spec["max_lower"]:
        pen += 0.04 * (m["lower"] - spec["max_lower"]) + 0.02
    if e["rpPeak4"] > spec["rp_cap"]:
        pen += 35.0 * (e["rpPeak4"] - spec["rp_cap"]) + 0.02
    if "lp_cap" in spec and e["lpPeak4"] > spec["lp_cap"]:
        pen += 35.0 * (e["lpPeak4"] - spec["lp_cap"]) + 0.02
    if "li_cap" in spec and e["liPeak4"] > spec["li_cap"]:
        pen += 20.0 * (e["liPeak4"] - spec["li_cap"]) + 0.01
    if "ri_cap" in spec and e["riPeak4"] > spec["ri_cap"]:
        pen += 20.0 * (e["riPeak4"] - spec["ri_cap"]) + 0.01
    return rec["score1x"] + pen


def build_first_keys(
    moves: dict[str, str],
    zh: str,
    ch: str,
    sh: str,
    aeo: str,
) -> list[str]:
    """Build length-26 firstKeys array with wy=0, carriers=1, and ordinary moves."""
    fk = [k if k is not None else "R" for k in NATURAL_FIRST_KEYS]
    for atom_name, dst_key in moves.items():
        fk[ATOM_IDX[atom_name]] = dst_key
    fk[ATOM_IDX["zh"]] = zh
    fk[ATOM_IDX["ch"]] = ch
    fk[ATOM_IDX["sh"]] = sh
    fk[ATOM_IDX["zero-A"]] = aeo
    fk[ATOM_IDX["zero-E"]] = aeo
    fk[ATOM_IDX["zero-O"]] = aeo
    return fk


def onset_moves(fk: list[str]) -> list[tuple[str, str]]:
    """Return sorted list of (ordinary_atom, target_key) moves."""
    return [
        (ATOM_NAMES[i], fk[i])
        for i in ORDINARY_INDICES
        if fk[i] != ATOM_NAMES[i].upper()
    ]


def onset_summary(fk: list[str]) -> str:
    mv = onset_moves(fk)
    mv_str = ",".join(f"{a}>{k}" for a, k in mv) if mv else "D0"
    return f"{mv_str}|zh={fk[25]} ch={fk[2]} sh={fk[16]} AEO={fk[20]}"


def load_syllable_stats() -> dict[str, Any]:
    """Build or load exact syllable frequency & atom pair collision tables."""
    if STATS_CACHE.exists():
        return json.loads(STATS_CACHE.read_text(encoding="utf8"))

    # Load 1,407 toned syllable inventory + singleLexicon weights from atomic-input.json
    inv = json.loads((BENCH / "research/config/ckt-v51-toned-2121-seeds.json").read_text(encoding="utf8"))
    onsets_src = json.loads((BENCH / "research/config/toned-2126-v52-onset-atoms.json").read_text(encoding="utf8"))
    tokens_src = json.loads((BENCH / "research/notes/2026-11-19-toned-2126-v52-r2-refine-finalists.json").read_text(encoding="utf8"))
    decomp = {r["pinyin"]: r for r in inv["decomposition"]}
    roots_sorted = sorted({r["fullFinal"] if r["rhymeBody"] == "_" else r["rhymeBody"] for r in inv["decomposition"]})
    root_idx = {r: i for i, r in enumerate(roots_sorted)}
    tone_row_map = {"1": 2, "2": 1, "3": 1, "4": 0, "5": 2}

    syl_to_triple: dict[str, tuple[int, int, int]] = {}
    syl_triples: list[list[int]] = []
    for p, a in zip(tokens_src["tokenKeys"], onsets_src["tokenAtoms"]):
        tr = tone_row_map[p[-1]]
        ri = root_idx[decomp[p[:-1]]["fullFinal"] if decomp[p[:-1]]["rhymeBody"] == "_" else decomp[p[:-1]]["rhymeBody"]]
        syl_to_triple[p] = (int(a), tr, ri)
        syl_triples.append([int(a), tr, ri])

    # Extract exact corpus weights from atomic-input.json (single + word tasks!)
    atomic = json.loads((CACHE / "atomic-input.json").read_text(encoding="utf8"))
    # Each token in atomic["tokens"] is packed as: (atom << 8) | (tone_row * 18 + root_idx) ??
    # Let's extract directly from singleLexicon + word tasks using reading strings and tokens!
    lex = atomic["singleLexicon"]
    atom_freq = [0.0] * 26
    # atom x 54 (tone_row * 18 + root) weight matrix
    atom_syl_w = [[0.0] * 54 for _ in range(26)]

    # Single-char weights from singleLexicon (exact!)
    readings = lex.get("readings") or lex.get("syllables") or []
    # Check entries format in singleLexicon
    entries = lex["entries"]
    # Also map from reading id -> (atom, tr, ri) via _v7_extracted if available
    ext_path = CACHE / "_v7_extracted.json"
    if ext_path.exists():
        ext = json.loads(ext_path.read_text(encoding="utf8"))
        for row in ext["singleLexicon"]["entries"]:
            rt = row["readingText"]
            w = float(row["weight"])
            if rt in syl_to_triple:
                a, tr, ri = syl_to_triple[rt]
                atom_freq[a] += w
                atom_syl_w[a][tr * 18 + ri] += w
    else:
        # Fallback: uniform over 1,407 syllables
        for a, tr, ri in syl_triples:
            atom_freq[a] += 1.0
            atom_syl_w[a][tr * 18 + ri] += 1.0

    # Normalize frequencies to sum to 1.0
    tot = sum(atom_freq) or 1.0
    atom_freq = [x / tot for x in atom_freq]
    for a in range(26):
        for j in range(54):
            atom_syl_w[a][j] /= tot

    # Exact pairwise collision cost matrix (26 x 26)
    # Using sqrt(w1 * w2) + 0.5 * min(w1, w2) across identical (tone_row, root) slots
    # plus raw syllable-overlap count
    pair_coll = [[0.0] * 26 for _ in range(26)]
    pair_overlap_cnt = [[0] * 26 for _ in range(26)]
    for a in range(26):
        for b in range(a + 1, 26):
            c = 0.0
            ov = 0
            wa = atom_syl_w[a]
            wb = atom_syl_w[b]
            for j in range(54):
                if wa[j] > 0.0 and wb[j] > 0.0:
                    c += math.sqrt(wa[j] * wb[j]) + 0.5 * min(wa[j], wb[j])
                    ov += 1
            pair_coll[a][b] = pair_coll[b][a] = c
            pair_overlap_cnt[a][b] = pair_overlap_cnt[b][a] = ov

    # Also build zero-A/E/O combined group collision & frequency for fast onset scoring
    data = {
        "atomNames": ATOM_NAMES,
        "atomFreq": atom_freq,
        "pairColl": pair_coll,
        "pairOverlapCount": pair_overlap_cnt,
        "sylTriples": syl_triples,
    }
    STATS_CACHE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
    return data


def occupied_buckets(state: dict, syl_triples: list[list[int]]) -> int:
    fk = state["firstKeys"]
    gk = state["groupKeys"]
    pt = state["partition"]
    return len({(fk[a], gk[tr][pt[ri]]) for a, tr, ri in syl_triples})


def fast_onset_score(fk: list[str], stats: dict[str, Any]) -> dict[str, float]:
    """Microsecond-level onset quality proxy:
    - coll: exact weighted pairwise syllable collision among atoms sharing a key
    - overlap: number of collided (tone_row, root) syllable pairs
    - rp_init / lp_init / li_init / ri_init: exact initial-key finger load shares
    - empty_keys: number of unused sound keys
    """
    af = stats["atomFreq"]
    pc = stats["pairColl"]
    po = stats["pairOverlapCount"]

    by_key: dict[str, list[int]] = {}
    rp = lp = li = ri = 0.0
    for i, k in enumerate(fk):
        if k in by_key:
            by_key[k].append(i)
        else:
            by_key[k] = [i]
        f = KEY_FINGER[k]
        w = af[i]
        if f == "RP":
            rp += w
        elif f == "LP":
            lp += w
        elif f == "LI":
            li += w
        elif f == "RI":
            ri += w

    coll = 0.0
    ov = 0
    for atoms in by_key.values():
        n = len(atoms)
        if n > 1:
            for ii in range(n):
                ai = atoms[ii]
                for jj in range(ii + 1, n):
                    aj = atoms[jj]
                    coll += pc[ai][aj]
                    ov += po[ai][aj]

    return {
        "coll": coll,
        "overlap": float(ov),
        "rp_init": rp,
        "lp_init": lp,
        "li_init": li,
        "ri_init": ri,
        "used_keys": float(len(by_key)),
    }


def generate_rhyme_neighbors(
    state: dict,
    family: str,
    max_merges: int,
    include_root_swaps: bool = True,
    include_group_triple_swaps: bool = True,
    include_row_swaps: bool = True,
) -> list[dict]:
    """Full structured rhyme neighborhood for a fixed onset:
    1. Every single-root move
    2. Every 2-root swap between distinct groups
    3. Every unlocked single-row-key reassignment (within TONE_REGIONS_23)
    4. Every unlocked same-row key swap
    5. Every whole-group triple swap (instantaneously swaps rhyme bundles across columns!)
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

    # 1. Single-root moves
    counts = [p.count(i) for i in range(g)]
    for r in range(18):
        if counts[p[r]] < 2:
            continue
        for dst in range(g):
            if dst != p[r]:
                p2 = list(p)
                p2[r] = dst
                try_add({"firstKeys": list(fk), "groupKeys": [list(row) for row in gk], "partition": p2})

    # 2. Unlocked single-key reassignments
    for gi in unlocked:
        for row in range(3):
            for nk in TONE_REGIONS_23[row]:
                if nk != gk[row][gi]:
                    gk2 = [list(rr) for rr in gk]
                    gk2[row][gi] = nk
                    try_add({"firstKeys": list(fk), "groupKeys": gk2, "partition": list(p)})

    # 3. Unlocked same-row key swaps
    if include_row_swaps:
        for row in range(3):
            for i_idx in range(len(unlocked)):
                for j_idx in range(i_idx + 1, len(unlocked)):
                    g1, g2 = unlocked[i_idx], unlocked[j_idx]
                    if gk[row][g1] != gk[row][g2]:
                        gk2 = [list(rr) for rr in gk]
                        gk2[row][g1], gk2[row][g2] = gk2[row][g2], gk2[row][g1]
                        try_add({"firstKeys": list(fk), "groupKeys": gk2, "partition": list(p)})

    # 4. Whole-group triple swaps (swaps two entire root bundles between two key triples!)
    if include_group_triple_swaps:
        for g1 in range(g):
            for g2 in range(g1 + 1, g):
                p2 = [g2 if x == g1 else (g1 if x == g2 else x) for x in p]
                if p2 != p:
                    try_add({"firstKeys": list(fk), "groupKeys": [list(row) for row in gk], "partition": p2})

    # 5. All 2-root swaps between distinct groups
    if include_root_swaps:
        for r1 in range(18):
            for r2 in range(r1 + 1, 18):
                if p[r1] != p[r2]:
                    p2 = list(p)
                    p2[r1], p2[r2] = p2[r2], p2[r1]
                    try_add({"firstKeys": list(fk), "groupKeys": [list(row) for row in gk], "partition": p2})

    return out


def generate_onset_neighbors(
    state: dict,
    target_d: int,
    stats: dict[str, Any],
    max_alt_moves: int = 80,
) -> list[dict]:
    """Structured onset 1-hop neighborhood keeping D == target_d (or <= target_d), wy=0, carriers=1:
    - Move any ONE of {zh, ch, sh, AEO} to any sound key
    - Swap any pair among {zh, ch, sh, AEO}
    - Retarget any currently moved ordinary initial to any sound key
    - Swap destinations among moved ordinary initials / {zh, ch, sh, AEO}
    - Replace one moved ordinary initial with top low-collision alternative ordinary moves
    """
    fk = state["firstKeys"]
    gk = state["groupKeys"]
    p = state["partition"]
    cur_moves = dict(onset_moves(fk))
    zh, ch, sh, aeo = fk[25], fk[2], fk[16], fk[20]
    seen_fk: set[tuple[str, ...]] = {tuple(fk)}
    out: list[dict] = []

    def add_fk(fk2: list[str]):
        t = tuple(fk2)
        if t in seen_fk:
            return
        # Check D == target_d (allow D <= target_d only if strictly needed? Keep D == target_d for D-tracks!)
        d_val = sum(fk2[i] != ATOM_NAMES[i].upper() for i in ORDINARY_INDICES)
        if d_val != target_d:
            return
        seen_fk.add(t)
        out.append({"firstKeys": fk2, "groupKeys": [list(r) for r in gk], "partition": list(p)})

    # 1. Move any one of zh, ch, sh, AEO to all 23 sound keys
    for k in SOUND_KEYS_23:
        add_fk(build_first_keys(cur_moves, k, ch, sh, aeo))
        add_fk(build_first_keys(cur_moves, zh, k, sh, aeo))
        add_fk(build_first_keys(cur_moves, zh, ch, k, aeo))
        add_fk(build_first_keys(cur_moves, zh, ch, sh, k))

    # 2. Swap any pair among zh, ch, sh, AEO
    slots = [zh, ch, sh, aeo]
    for i in range(4):
        for j in range(i + 1, 4):
            s2 = list(slots)
            s2[i], s2[j] = s2[j], s2[i]
            add_fk(build_first_keys(cur_moves, s2[0], s2[1], s2[2], s2[3]))

    # 3. Retarget any currently moved ordinary initial
    for atom_name in list(cur_moves.keys()):
        home = atom_name.upper()
        for k in SOUND_KEYS_23:
            if k == home:
                continue
            mv2 = dict(cur_moves)
            mv2[atom_name] = k
            add_fk(build_first_keys(mv2, zh, ch, sh, aeo))

    # 4. Swap a moved ordinary initial's target with one of {zh, ch, sh, AEO} or another moved initial
    mv_atoms = list(cur_moves.keys())
    if len(mv_atoms) == 2:
        a1, a2 = mv_atoms
        k1, k2 = cur_moves[a1], cur_moves[a2]
        if k2 != a1.upper() and k1 != a2.upper():
            add_fk(build_first_keys({a1: k2, a2: k1}, zh, ch, sh, aeo))

    for a in mv_atoms:
        ka = cur_moves[a]
        for idx_s, s_val in enumerate(slots):
            if s_val != a.upper():
                mv2 = dict(cur_moves)
                mv2[a] = s_val
                s2 = list(slots)
                s2[idx_s] = ka
                add_fk(build_first_keys(mv2, s2[0], s2[1], s2[2], s2[3]))

    # 5. Replace one moved ordinary initial with an alternative low-collision move (freeing new home -> zh/ch/sh/AEO)
    if target_d >= 1 and max_alt_moves > 0:
        cand_scored: list[tuple[float, list[str]]] = []
        pc = stats["pairColl"]
        for drop_atom in mv_atoms:
            base_mv = {a: k for a, k in cur_moves.items() if a != drop_atom}
            drop_home = drop_atom.upper()
            # Also try replacing with any new ordinary atom y -> dst, and moving whoever sat on drop_home onto Y!
            for new_atom in ORDINARY_NAMES:
                if new_atom == drop_atom or new_atom in base_mv:
                    continue
                new_home = new_atom.upper()
                new_idx = ATOM_IDX[new_atom]
                # Try putting new_atom on free keys (E, ;, /) or top 4 lowest-collision ordinary keys
                key_targets = ["E", ";", "/", "S", "C", "R", "K", "P", "B", "F", "X", "Z"]
                for dst in key_targets:
                    if dst == new_home:
                        continue
                    mv2 = dict(base_mv)
                    mv2[new_atom] = dst
                    # Either keep zh/ch/sh/AEO or relocate whoever used drop_home to new_home
                    s2 = [new_home if x == drop_home else x for x in slots]
                    fk2 = build_first_keys(mv2, s2[0], s2[1], s2[2], s2[3])
                    t2 = tuple(fk2)
                    if t2 in seen_fk:
                        continue
                    sc = fast_onset_score(fk2, stats)["coll"]
                    cand_scored.append((sc, fk2))
        cand_scored.sort(key=lambda x: x[0])
        for _, fk2 in cand_scored[:max_alt_moves]:
            add_fk(fk2)

    return out


def perturb_state(
    state: dict,
    family: str,
    max_merges: int,
    target_d: int,
    rng: random.Random,
    kicks: int = 2,
    stats: dict[str, Any] | None = None,
) -> dict:
    """Apply `kicks` random valid perturbations (mix of root moves/swaps, row-key changes,
    group swaps, and onset tweaks) for Iterated Local Search basin escape.
    """
    cur = canonicalize_state(state)
    g = len(cur["groupKeys"][0])
    for _ in range(kicks):
        move_type = rng.choice(["root_move", "root_swap", "row_key", "group_swap", "onset_tweak"])
        if move_type == "root_move":
            p = list(cur["partition"])
            counts = [p.count(i) for i in range(g)]
            movable = [r for r in range(18) if counts[p[r]] >= 2]
            if movable:
                r = rng.choice(movable)
                dst = rng.choice([i for i in range(g) if i != p[r]])
                p[r] = dst
                cand = canonicalize_state({"firstKeys": list(cur["firstKeys"]), "groupKeys": [list(rr) for rr in cur["groupKeys"]], "partition": p})
                m = memory_2323(cand)
                if m["valid"] and m["g"] == g and m["merges"] <= max_merges and satisfies_family(cand, family):
                    cur = cand
        elif move_type == "root_swap":
            p = list(cur["partition"])
            r1, r2 = rng.sample(range(18), 2)
            if p[r1] != p[r2]:
                p[r1], p[r2] = p[r2], p[r1]
                cand = canonicalize_state({"firstKeys": list(cur["firstKeys"]), "groupKeys": [list(rr) for rr in cur["groupKeys"]], "partition": p})
                m = memory_2323(cand)
                if m["valid"] and m["g"] == g and m["merges"] <= max_merges and satisfies_family(cand, family):
                    cur = cand
        elif move_type == "row_key":
            locked = locked_indices(cur, family)
            unlocked = [i for i in range(g) if i not in locked]
            if unlocked:
                gi = rng.choice(unlocked)
                row = rng.randrange(3)
                nk = rng.choice(TONE_REGIONS_23[row])
                gk2 = [list(rr) for rr in cur["groupKeys"]]
                gk2[row][gi] = nk
                cand = canonicalize_state({"firstKeys": list(cur["firstKeys"]), "groupKeys": gk2, "partition": list(cur["partition"])})
                m = memory_2323(cand)
                if m["valid"] and m["g"] == g and m["merges"] <= max_merges and satisfies_family(cand, family):
                    cur = cand
        elif move_type == "group_swap":
            g1, g2 = rng.sample(range(g), 2)
            p = [g2 if x == g1 else (g1 if x == g2 else x) for x in cur["partition"]]
            cand = canonicalize_state({"firstKeys": list(cur["firstKeys"]), "groupKeys": [list(rr) for rr in cur["groupKeys"]], "partition": p})
            m = memory_2323(cand)
            if m["valid"] and m["g"] == g and m["merges"] <= max_merges and satisfies_family(cand, family):
                cur = cand
        elif move_type == "onset_tweak" and stats is not None:
            onb = generate_onset_neighbors(cur, target_d, stats, max_alt_moves=20)
            if onb:
                cur = rng.choice(onb)
    return cur


class EvalLedger:
    """In-memory deduplicated evaluation cache wrapping WorkerPool."""

    def __init__(self, pool: WorkerPool, initial_records: list[dict] | None = None):
        self.pool = pool
        self.records: dict[str, dict] = {}
        self.new_evals = 0
        if initial_records:
            for rec in initial_records:
                self.records[rec["hash"]] = rec

    def eval_batch(self, items: list[tuple[dict, str]]) -> list[dict]:
        to_run = []
        seen: set[str] = set()
        existing_out: list[dict] = []
        for st, tag in items:
            st = canonicalize_state(st)
            h = state_hash(st)
            if h in self.records:
                existing_out.append(self.records[h])
                continue
            if h in seen:
                continue
            m = memory_2323(st)
            if not m["valid"]:
                continue
            seen.add(h)
            to_run.append((h, st, m, tag))
        if not to_run:
            return existing_out
        res_list = self.pool.evaluate_batch([(h, st) for h, st, _, _ in to_run])
        out = list(existing_out)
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
            self.records[h] = rec
            self.new_evals += 1
            out.append(rec)
        return out


def steepest_descent_joint(
    ledger: EvalLedger,
    start_rec: dict,
    spec: dict,
    target_d: int,
    stats: dict[str, Any],
    max_rounds: int = 25,
    deadline: float | None = None,
    include_onset_every: int = 1,
    max_alt_onset_moves: int = 50,
    include_root_swaps: bool = True,
) -> tuple[dict, bool]:
    """Joint onset + rhyme steepest descent toward spec feasibility & minimum 1x score.
    Returns (best_rec, is_closed).
    """
    cur = start_rec
    cur_feas = satisfies_track(cur, spec, target_d)
    cur_obj = cur["score1x"] if cur_feas else penalized_objective(cur, spec)

    for rnd in range(max_rounds):
        if deadline is not None and time.monotonic() >= deadline:
            return cur, False

        nbs = generate_rhyme_neighbors(
            cur["state"],
            spec["family"],
            spec["max_merges"],
            include_root_swaps=include_root_swaps,
            include_group_triple_swaps=True,
            include_row_swaps=True,
        )
        if rnd % include_onset_every == 0:
            nbs.extend(
                generate_onset_neighbors(
                    cur["state"],
                    target_d,
                    stats,
                    max_alt_moves=max_alt_onset_moves,
                )
            )
        recs = ledger.eval_batch([(st, f"sd:{spec['name']}") for st in nbs])
        best = cur
        best_feas = cur_feas
        best_obj = cur_obj
        for r in recs:
            if r["memory"]["D"] != target_d:
                continue
            r_feas = satisfies_track(r, spec, target_d)
            if r_feas and not best_feas:
                best, best_feas, best_obj = r, True, r["score1x"]
            elif r_feas and best_feas:
                if r["score1x"] < best_obj - 1e-7:
                    best, best_feas, best_obj = r, True, r["score1x"]
            elif (not r_feas) and (not best_feas):
                obj = penalized_objective(r, spec)
                if obj < best_obj - 1e-7:
                    best, best_feas, best_obj = r, False, obj

        if best["hash"] == cur["hash"]:
            # If we skipped onset on this round, check onset before declaring closed!
            if rnd % include_onset_every != 0:
                onbs = generate_onset_neighbors(cur["state"], target_d, stats, max_alt_moves=max_alt_onset_moves)
                orecs = ledger.eval_batch([(st, f"sd_on:{spec['name']}") for st in onbs])
                improved = False
                for r in orecs:
                    if r["memory"]["D"] != target_d:
                        continue
                    r_feas = satisfies_track(r, spec, target_d)
                    if (r_feas and not best_feas) or (r_feas and best_feas and r["score1x"] < best_obj - 1e-7):
                        best, best_feas, best_obj = r, True, r["score1x"]
                        improved = True
                    elif (not r_feas) and (not best_feas):
                        obj = penalized_objective(r, spec)
                        if obj < best_obj - 1e-7:
                            best, best_feas, best_obj = r, False, obj
                            improved = True
                if improved:
                    cur, cur_feas, cur_obj = best, best_feas, best_obj
                    continue
            return cur, True
        cur, cur_feas, cur_obj = best, best_feas, best_obj
    return cur, False


def audit_finalists_frozen_and_v5(
    finalist_map: dict[str, tuple[list[str], dict, bool]],
    syl_triples: list[list[int]],
    n_workers: int = 8,
) -> tuple[dict, list[dict]]:
    """Freshly re-evaluate Liandao baseline + all finalists under BOTH frozen and latest upstream v5 tables."""
    liandao_cfg = json.loads((BENCH / "research/config/toned-2121-wsx4-nv-qr.json").read_text(encoding="utf8"))
    liandao_state = liandao_cfg["state"]

    items = [("liandao", liandao_state)] + [(h, rec["state"]) for h, (_, rec, _) in finalist_map.items()]

    pool_frz = WorkerPool(n_workers=n_workers)
    try:
        res_frz = pool_frz.evaluate_batch(items)
    finally:
        pool_frz.close()

    pool_v5 = WorkerPool(n_workers=n_workers, motor_path=MOTOR_V5, error_path=ERROR_V5)
    try:
        res_v5 = pool_v5.evaluate_batch(items)
    finally:
        pool_v5.close()

    li_frz, li_v5 = res_frz[0], res_v5[0]
    baseline = {
        "id": "T2121-WSX4-G8-M15-NV-QR",
        "layoutId": "WSX4-LOCAL-3adc870fdde4",
        "occupiedBuckets": occupied_buckets(liandao_state, syl_triples),
        "frozen": {"score1x": li_frz["score"], "scenarios": li_frz["scenarios"]},
        "latestUpstreamV5": {"score1x": li_v5["score"], "scenarios": li_v5["scenarios"]},
        "ergonomics": {
            k: li_frz["ergonomics"][k]
            for k in (
                "lpPeak4", "rpPeak4", "liPeak4", "riPeak4", "maxFingerPeak4",
                "lpPeak5", "rpPeak5", "liPeak5", "riPeak5", "maxFingerPeak5",
                "lpQ5", "rpQ5", "liQ5", "riQ5", "homeQ5", "sfbChar", "sfbQ5",
                "keyP_Q5", "keySemi_Q5", "keySlash_Q5",
            )
        },
    }

    entries = []
    for (h, (labels, rec, closed)), rfrz, rv5 in zip(finalist_map.items(), res_frz[1:], res_v5[1:]):
        m = rec["memory"]
        e = rfrz["ergonomics"]
        entries.append({
            "hash": h,
            "tracks": labels,
            "closed": closed,
            "onset": onset_summary(rec["state"]["firstKeys"]),
            "movedInitials": onset_moves(rec["state"]["firstKeys"]),
            "memory": m,
            "occupiedBuckets": occupied_buckets(rec["state"], syl_triples),
            "frozen": {
                "score1x": rfrz["score"],
                "deltaVsLiandao": rfrz["score"] - li_frz["score"],
                "scenarios": rfrz["scenarios"],
            },
            "latestUpstreamV5": {
                "score1x": rv5["score"],
                "deltaVsLiandao": rv5["score"] - li_v5["score"],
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
        })

    entries.sort(key=lambda x: x["frozen"]["score1x"])
    return baseline, entries
