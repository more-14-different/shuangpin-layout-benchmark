"""Stage 2: Multi-tier D=0 23x23 (21 + ;/) same-column low-M CKT 6.1 v7 mining.

Explores:
  - 4 right-pinky tiers: rp45 (rpPeak4 <= 4.5%), rp55 (<= 5.5%), rp75 (<= 7.5%), unrestricted
    (also tracking left-pinky lpPeak4, left-index liPeak4, right-index riPeak4, maxFingerPeak4)
  - 4 column families: wsx4 (4 col), wsx4_pcol (5 col = wsx4 + P;/),
                       vsplit5 (5 col), vsplit5_pcol (6 col = vsplit5 + P;/)
  - 3 group counts: G in {8, 9, 10} (targeting low M_lower = 11..19, M_guard = 16..22)
  - Strict D=0, wy=0, carriers=1, AVUIO/IVUAO (42310), policy 21/231/14.
"""
from __future__ import annotations

import copy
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

# Top D=0 onset skeletons from Stage 1 screening, organized by RP tier
ONSETS_BY_TIER: dict[str, list[tuple[str, str, str, str]]] = {
    "rp45": [
        ("K", ";", "E", "C"),  # ~4.42% RP when P;/ is light!
        ("S", ";", "E", "C"),  # ~4.44% RP + strong 5x
        ("K", ";", "E", "R"),
        ("S", ";", "E", "R"),
        ("K", "/", "E", "C"),
        ("K", "S", "E", ";"),  # ~2.2-3.4% RP -> leaves P;/ wide open for finals!
        ("S", "K", "E", ";"),
        ("K", "S", "E", "/"),
        ("S", "K", "E", "/"),
        ("K", "C", "E", ";"),
        ("K", "R", "E", ";"),
        ("K", "S", "E", "R"),  # ~1.3% RP (no initial on ; or /!)
        ("S", "K", "E", "R"),
    ],
    "rp55": [
        ("K", "/", "E", ";"),  # ~5.26% RP
        ("K", ";", "E", "/"),  # ~5.27% RP, high home
        ("S", "/", "E", ";"),  # ~5.29% RP, strong 5x
        ("S", ";", "E", "/"),  # ~5.30% RP, strong 5x
        ("K", ";", "E", "C"),
        ("S", ";", "E", "C"),
        ("K", ";", "E", "R"),
        ("K", "S", "E", ";"),
    ],
    "rp75": [
        (";", "K", "E", "C"),  # ~7.40% RP
        (";", "S", "E", "C"),  # ~7.42% RP, strong 5x
        (";", "K", "E", "R"),
        (";", "S", "E", "R"),
        ("/", "S", "E", "C"),
        ("/", "K", "E", "C"),
        ("K", "/", "E", ";"),
        ("K", ";", "E", "/"),
    ],
    "unrestricted": [
        (";", "/", "E", "C"),  # 3-free #1! ~10.67% RP
        (";", "/", "E", "R"),  # 3-free #2, LP=8.98%
        ("/", ";", "E", "C"),  # 3-free strong 5x
        ("/", ";", "E", "R"),
        ("/", "E", ";", "C"),  # 3-free 5x leader
        (";", "/", "E", "K"),
        (";", "/", "E", "S"),
        (";", "K", "E", "C"),
    ],
}

# Diverse high-quality Mars-root partitions for G=8, 9, 10
# ROOTS_18: 0:a 1:ai 2:an 3:ang 4:ao 5:e 6:ei 7:en 8:eng 9:er 10:i 11:n 12:ng 13:o 14:ong 15:ou 16:u 17:v
SEED_PARTITIONS: dict[int, list[list[int]]] = {
    8: [
        # P8_liandao (rules=5: {a,ou}, {ao,eng,er,v}, {i}, {ai,ang}, {en,n,ng,o,ong}, {e,ei}, {u}, {an})
        [0, 3, 7, 3, 1, 5, 5, 4, 1, 1, 2, 4, 4, 4, 4, 0, 6, 1],
        # P8_nv_alt ({a,ou}, {ao,eng,n}, {i}, {ai,ang}, {en,ng,o,ong,v}, {e,ei,er}, {u}, {an})
        [0, 3, 7, 3, 1, 5, 5, 4, 1, 5, 2, 1, 4, 4, 4, 0, 6, 4],
        # P8_a_single ({a}, {ao,eng,er,ou}, {i}, {ai,ang}, {en,n,ng,o,ong,v}, {e,ei}, {u}, {an})
        [0, 3, 7, 3, 1, 5, 5, 4, 1, 1, 2, 4, 4, 4, 4, 1, 6, 4],
        # P8_light_g7 ({a,ou}, {ao,eng}, {i}, {ai,ang}, {en,n,ng,o,ong}, {e,ei}, {u}, {an,er,v}) -> good when 1 group is very light
        [0, 3, 7, 3, 1, 5, 5, 4, 1, 7, 2, 4, 4, 4, 4, 0, 6, 7],
    ],
    9: [
        # P9_split_a_ou: {a}, {ou}, {ao,eng,er,v}, {i}, {ai,ang}, {en,n,ng,o,ong}, {e,ei}, {u}, {an} (rules=4!)
        [0, 4, 8, 4, 2, 6, 6, 5, 2, 2, 3, 5, 5, 5, 5, 1, 7, 2],
        # P9_split_ai_ang: {a,ou}, {ao,eng,er,v}, {i}, {ang}, {ai}, {en,n,ng,o,ong}, {e,ei}, {u}, {an} (rules=4!)
        [0, 4, 8, 3, 1, 6, 6, 5, 1, 1, 2, 5, 5, 5, 5, 0, 7, 1],
        # P9_split_e_ei: {a,ou}, {ao,eng,v}, {i}, {ai,ang}, {en,n,ng,o,ong}, {e}, {ei,er}, {u}, {an} (rules=5)
        [0, 3, 8, 3, 1, 5, 6, 4, 1, 6, 2, 4, 4, 4, 4, 0, 7, 1],
        # P9_split_ng: {a,ou}, {ao,eng,er}, {i}, {ai,ang}, {en,n,o,ong}, {ng,v}, {e,ei}, {u}, {an} (rules=6)
        [0, 3, 8, 3, 1, 6, 6, 4, 1, 1, 2, 4, 5, 4, 4, 0, 7, 5],
        # P9_light_pcol: {a,ou}, {ao,eng}, {i}, {ai,ang}, {en,n,ng,o,ong}, {e,ei}, {u}, {an}, {er,v} (group 8 is tiny ~1.5% for P;/)
        [0, 3, 7, 3, 1, 5, 5, 4, 1, 8, 2, 4, 4, 4, 4, 0, 6, 8],
        # P9_split_ao_eng: {a,ou}, {ao}, {eng,er,v}, {i}, {ai,ang}, {en,n,ng,o,ong}, {e,ei}, {u}, {an} (rules=5)
        [0, 4, 8, 4, 1, 6, 6, 5, 2, 2, 3, 5, 5, 5, 5, 0, 7, 2],
    ],
    10: [
        # P10_a_ou_ai_ang: {a}, {ou}, {ao,eng,er,v}, {i}, {ang}, {ai}, {en,n,ng,o,ong}, {e,ei}, {u}, {an} (rules=3!! M=15/20!)
        [0, 5, 9, 4, 2, 7, 7, 6, 2, 2, 3, 6, 6, 6, 6, 1, 8, 2],
        # P10_a_ou_ao_eng: {a}, {ou}, {ao}, {eng,er,v}, {i}, {ai,ang}, {en,n,ng,o,ong}, {e,ei}, {u}, {an} (rules=4)
        [0, 5, 9, 5, 2, 7, 7, 6, 3, 3, 4, 6, 6, 6, 6, 1, 8, 3],
        # P10_e_ei_a_ou: {a}, {ou}, {ao,eng,er,v}, {i}, {ai,ang}, {en,n,ng,o,ong}, {e}, {ei}, {u}, {an} (rules=3!!)
        [0, 4, 9, 4, 2, 6, 7, 5, 2, 2, 3, 5, 5, 5, 5, 1, 8, 2],
        # P10_en_ng_split: {a,ou}, {ao,eng}, {i}, {ai,ang}, {en,o,ong}, {n,ng}, {e,ei}, {u}, {an}, {er,v} (rules=7, tiny g9)
        [0, 3, 8, 3, 1, 6, 6, 4, 1, 9, 2, 5, 5, 4, 4, 0, 7, 9],
    ],
}


def build_valid_group_keys(
    family: str,
    g: int,
    rng: random.Random,
    avoid_pinky_heavy: bool = False,
) -> list[list[str]]:
    """Construct valid minimal-merge groupKeys for a given column family and group count G."""
    cols = list(COLUMN_FAMILIES_23[family])
    assert len(cols) <= g
    n_extra = g - len(cols)

    # Row pools: unused keys first (to minimize merges), then duplicate keys
    used = [{c[r] for c in cols} for r in range(3)]
    avail = [[k for k in TONE_REGIONS_23[r] if k not in used[r]] for r in range(3)]

    gk = [[c[r] for c in cols] for r in range(3)]

    for r in range(3):
        free_r = list(avail[r])
        rng.shuffle(free_r)
        if avoid_pinky_heavy:
            # Prefer non-right-pinky keys first when building extra groups
            free_r.sort(key=lambda k: (1 if k in ("P", ";", "/") else 0, rng.random()))
        row_extra = []
        # Take from unused keys first
        take_free = min(n_extra, len(free_r))
        row_extra.extend(free_r[:take_free])
        # Remaining slots must merge with existing keys in this row
        rem = n_extra - take_free
        if rem > 0:
            pool = list(TONE_REGIONS_23[r])
            if avoid_pinky_heavy:
                pool = [k for k in pool if k not in ("P", ";", "/", "Q", "Z")]
            for _ in range(rem):
                row_extra.append(rng.choice(pool))
        rng.shuffle(row_extra)
        gk[r].extend(row_extra)

    # Ensure all G triples are distinct
    for _ in range(30):
        triples = [(gk[0][i], gk[1][i], gk[2][i]) for i in range(g)]
        if len(set(triples)) == g:
            break
        # Fix duplicate extra triple
        seen = set(triples[: len(cols)])
        for i in range(len(cols), g):
            if triples[i] in seen:
                r = rng.randrange(3)
                gk[r][i] = rng.choice(list(TONE_REGIONS_23[r]))
            else:
                seen.add(triples[i])

    return gk


def satisfies_family(state: dict, family: str) -> bool:
    gk = state["groupKeys"]
    g = len(gk[0])
    triples = {(gk[0][i], gk[1][i], gk[2][i]) for i in range(g)}
    return all(col in triples for col in COLUMN_FAMILIES_23[family])


def locked_column_indices(state: dict, family: str) -> list[int]:
    gk = state["groupKeys"]
    g = len(gk[0])
    triples = [(gk[0][i], gk[1][i], gk[2][i]) for i in range(g)]
    cols = set(COLUMN_FAMILIES_23[family])
    return [i for i, t in enumerate(triples) if t in cols]


def mutate_state(
    state: dict,
    family: str,
    tier: str,
    rng: random.Random,
    max_merges: int | None = None,
    allow_g_change: bool = False,
) -> dict | None:
    """Propose a valid same-column D=0 neighbor."""
    st = {
        "firstKeys": list(state["firstKeys"]),
        "groupKeys": [list(r) for r in state["groupKeys"]],
        "partition": list(state["partition"]),
    }
    gk = st["groupKeys"]
    p = st["partition"]
    g = len(gk[0])
    locked = set(locked_column_indices(st, family))
    unlocked = [i for i in range(g) if i not in locked]

    op = rng.choices(
        ["root_move", "root_swap", "group_perm", "key_tweak", "key_swap_row", "onset_tweak", "double_root"],
        weights=[30, 24, 18, 16, 12, 10, 10],
        k=1,
    )[0]

    if op == "root_move":
        # Pick a root from a group with size >= 2
        counts = [p.count(i) for i in range(g)]
        movable = [r for r in range(18) if counts[p[r]] >= 2]
        if not movable:
            return None
        r = rng.choice(movable)
        dst = rng.randrange(g)
        if dst == p[r]:
            return None
        p[r] = dst

    elif op == "root_swap":
        r1, r2 = rng.sample(range(18), 2)
        if p[r1] == p[r2]:
            return None
        p[r1], p[r2] = p[r2], p[r1]

    elif op == "double_root":
        # Move one root and swap another (2-hop jump)
        counts = [p.count(i) for i in range(g)]
        movable = [r for r in range(18) if counts[p[r]] >= 2]
        if movable:
            r = rng.choice(movable)
            p[r] = rng.randrange(g)
        r1, r2 = rng.sample(range(18), 2)
        p[r1], p[r2] = p[r2], p[r1]

    elif op == "group_perm":
        # Swap which 2 groups get which 3-key triples (preserves exact same-column set!)
        g1, g2 = rng.sample(range(g), 2)
        for i in range(18):
            if p[i] == g1:
                p[i] = g2
            elif p[i] == g2:
                p[i] = g1

    elif op == "key_tweak":
        if not unlocked:
            return None
        gi = rng.choice(unlocked)
        row = rng.randrange(3)
        reg = list(TONE_REGIONS_23[row])
        if tier == "rp45" and rng.random() < 0.7:
            reg = [k for k in reg if k not in ("P", ";", "/")]
        nk = rng.choice(reg)
        if nk == gk[row][gi]:
            return None
        gk[row][gi] = nk

    elif op == "key_swap_row":
        if len(unlocked) < 2:
            return None
        g1, g2 = rng.sample(unlocked, 2)
        row = rng.randrange(3)
        if gk[row][g1] == gk[row][g2]:
            return None
        gk[row][g1], gk[row][g2] = gk[row][g2], gk[row][g1]

    elif op == "onset_tweak":
        zh, ch, sh, aeo = rng.choice(ONSETS_BY_TIER[tier])
        st["firstKeys"] = build_d0_first_keys(zh, ch, sh, aeo)

    st = canonicalize_state(st)
    mem = memory_2323(st)
    if not mem["valid"]:
        return None
    if mem["g"] != g and not allow_g_change:
        return None
    if not satisfies_family(st, family):
        return None
    if max_merges is not None and mem["merges"] > max_merges:
        return None
    return st


def min_merges_for_g(g: int) -> int:
    return max(0, g - 7) + max(0, g - 9) + max(0, g - 7)


def objective_for_tier(
    res: dict,
    mem: dict,
    tier: str,
    rp_cap: float,
    lp_cap: float = 0.0915,
    ri_cap: float = 0.275,
) -> float:
    """Scalarized objective with smooth soft penalties outside ergonomic caps."""
    erg = res["ergonomics"]
    s = res["score1x"]
    rp = erg["rpPeak4"]
    lp = erg["lpPeak4"]
    ri = erg["riPeak4"]
    pen = 0.0
    if rp > rp_cap:
        pen += 30.0 * (rp - rp_cap) + 0.05
    if lp > lp_cap and tier != "unrestricted":
        pen += 12.0 * (lp - lp_cap)
    if ri > ri_cap:
        pen += 6.0 * (ri - ri_cap)
    # Mild preference for not wasting merges beyond minimal merges
    excess_m = max(0, mem["merges"] - min_merges_for_g(mem["g"]))
    pen += 0.008 * excess_m
    return s + pen


def main():
    began = time.monotonic()
    rng = random.Random(20261221)
    families = ["wsx4", "wsx4_pcol", "vsplit5", "vsplit5_pcol"]
    g_values = [8, 9, 10]
    rp_cap_map = dict(RP_TIERS)

    # Global deduplicated archive of all evaluated states
    evaluated: dict[str, dict] = {}
    pool = WorkerPool(n_workers=12)

    def eval_new(cands: list[tuple[dict, str]]) -> list[tuple[str, dict]]:
        """Deduplicate against `evaluated`, run batch in parallel, record all."""
        to_run = []
        hashes = []
        for st, meta_tag in cands:
            st = canonicalize_state(st)
            h = state_hash(st)
            if h in evaluated or h in hashes:
                continue
            mem = memory_2323(st)
            if not mem["valid"]:
                continue
            hashes.append(h)
            to_run.append((h, st, mem, meta_tag))
        if not to_run:
            return []
        res_list = pool.evaluate_batch([(h, st) for h, st, _, _ in to_run])
        out = []
        for (h, st, mem, meta_tag), res in zip(to_run, res_list):
            rec = {
                "hash": h,
                "tag": meta_tag,
                "state": st,
                "memory": mem,
                "score1x": res["score"],
                "scenarios": res["scenarios"],
                "ergonomics": res["ergonomics"],
            }
            evaluated[h] = rec
            out.append((h, rec))
        return out

    def save_checkpoint(stage_label: str):
        # Extract non-dominated / best per (tier, family, G, M_lower)
        summary = {}
        for tier_name, rp_cap in RP_TIERS:
            tier_recs = [
                r for r in evaluated.values()
                if r["ergonomics"]["rpPeak4"] <= rp_cap
                and (tier_name == "unrestricted" or r["ergonomics"]["lpPeak4"] <= 0.0925)
            ]
            # Also track best per (family, M_lower)
            by_cell: dict[str, dict] = {}
            for r in tier_recs:
                mem = r["memory"]
                for fam in families:
                    if mem["familyMatches"][fam] == len(COLUMN_FAMILIES_23[fam]):
                        ck = f"{fam}|G{mem['g']}|M{mem['lower']}"
                        if ck not in by_cell or r["score1x"] < by_cell[ck]["score1x"]:
                            by_cell[ck] = r
            tier_recs.sort(key=lambda r: r["score1x"])
            summary[tier_name] = {
                "count": len(tier_recs),
                "top10": [
                    {
                        "hash": r["hash"],
                        "score1x": r["score1x"],
                        "scenarios": r["scenarios"],
                        "memory": r["memory"],
                        "ergonomics": {
                            k: r["ergonomics"][k]
                            for k in (
                                "lpPeak4", "rpPeak4", "liPeak4", "riPeak4", "maxFingerPeak4",
                                "lpQ5", "rpQ5", "liQ5", "riQ5", "homeQ5", "sfbChar", "sfbQ5",
                                "keyP_Q5", "keySemi_Q5", "keySlash_Q5",
                            )
                        },
                        "state": r["state"],
                    }
                    for r in tier_recs[:10]
                ],
                "byCellBest": {
                    ck: {
                        "hash": r["hash"],
                        "score1x": r["score1x"],
                        "scenarios": r["scenarios"],
                        "memory": r["memory"],
                        "ergonomics": {
                            k: r["ergonomics"][k]
                            for k in (
                                "lpPeak4", "rpPeak4", "liPeak4", "riPeak4", "maxFingerPeak4",
                                "lpQ5", "rpQ5", "liQ5", "riQ5", "homeQ5", "sfbChar", "sfbQ5",
                                "keyP_Q5", "keySemi_Q5", "keySlash_Q5",
                            )
                        },
                        "state": r["state"],
                    }
                    for ck, r in sorted(by_cell.items())
                },
            }
        out_path = CACHE / "stage2_d0_frontier.json"
        out_path.write_text(
            json.dumps(
                {
                    "stage": stage_label,
                    "totalEvaluated": len(evaluated),
                    "elapsedSeconds": time.monotonic() - began,
                    "tiers": summary,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf8",
        )

    def print_leaderboard(header: str):
        print(f"\n================ {header} (total={len(evaluated)}, t={time.monotonic()-began:.1f}s) ================", flush=True)
        for tier_name, rp_cap in RP_TIERS:
            tier_recs = [
                r for r in evaluated.values()
                if r["ergonomics"]["rpPeak4"] <= rp_cap
                and (tier_name == "unrestricted" or r["ergonomics"]["lpPeak4"] <= 0.0925)
            ]
            tier_recs.sort(key=lambda r: r["score1x"])
            print(f"  [{tier_name:12s} | rp4<={100*rp_cap:5.1f}% | n={len(tier_recs):4d}]", flush=True)
            # Show overall best + best per family
            shown = set()
            picks = []
            for r in tier_recs[:3]:
                picks.append(("TOP", r))
                shown.add(r["hash"])
            for fam in families:
                for r in tier_recs:
                    if r["memory"]["familyMatches"][fam] == len(COLUMN_FAMILIES_23[fam]):
                        if r["hash"] not in shown:
                            picks.append((fam, r))
                            shown.add(r["hash"])
                        break
            for tag, r in picks:
                m = r["memory"]
                e = r["ergonomics"]
                fk = r["state"]["firstKeys"]
                onset_s = f"{fk[25]}/{fk[2]}/{fk[16]}/{fk[20]}"
                cols_s = f"w{m['samecolWsx']}p{int(m['usesPcol'])}v{m['samecolVsplit']}"
                print(
                    f"    {tag:12s} {r['hash'][:10]} | 1x={r['score1x']:.5f} 5x={r['scenarios']['5']:.5f} | "
                    f"G{m['g']:2d} M={m['lower']:2d}/{m['guard']:2d} {cols_s} | {onset_s:8s} | "
                    f"LP={100*e['lpPeak4']:5.2f}% RP={100*e['rpPeak4']:5.2f}% LI={100*e['liPeak4']:5.2f}% RI={100*e['riPeak4']:5.2f}% H={100*e['homeQ5']:5.2f}%",
                    flush=True,
                )

    try:
        # ── Phase 2A: Smart Structured + Diverse Seed Bank (all 4 tiers x 4 families x G={8,9,10}) ──
        # Structured Liandao-inspired base assignments (zero bad merges, balanced hands, low pinky!)
        # ROOTS_18: 0:a 1:ai 2:an 3:ang 4:ao 5:e 6:ei 7:en 8:eng 9:er 10:i 11:n 12:ng 13:o 14:ong 15:ou 16:u 17:v
        # Group roles in SEED_PARTITIONS[8][0]:
        #   0:a/ou, 1:ao/eng/er/v, 2:i, 3:ai/ang, 4:en/n/ng/o/ong, 5:e/ei, 6:u, 7:an
        # Group roles in SEED_PARTITIONS[9][0]:
        #   0:a, 1:ou, 2:ao/eng/er/v, 3:i, 4:ai/ang, 5:en/n/ng/o/ong, 6:e/ei, 7:u, 8:an
        # Group roles in SEED_PARTITIONS[9][4] (light group 8 = er/v for P;/!):
        #   0:a/ou, 1:ao/eng, 2:i, 3:ai/ang, 4:en/n/ng/o/ong, 5:e/ei, 6:u, 7:an, 8:er/v
        # Group roles in SEED_PARTITIONS[10][0]:
        #   0:a, 1:ou, 2:ao/eng/er/v, 3:i, 4:ang, 5:ai, 6:en/n/ng/o/ong, 7:e/ei, 8:u, 9:an
        structured_templates = [
            # (fam, g, groupKeys, partition)
            # wsx4 G=8: exact Liandao 4 cols + ; / relieving merges!
            ("wsx4", 8, [["W","E","T","Y","Q","P","W","R"], ["S","D","G","H","K","L","J","F"], ["X","C","B","N","M","Z","/","N"]], SEED_PARTITIONS[8][0]),
            ("wsx4", 8, [["W","E","T","Y","Q","R","W","P"], ["S","D","G","H","K","L","J","F"], ["X","C","B","N","M","/","Z","N"]], SEED_PARTITIONS[8][0]),
            ("wsx4", 8, [["W","E","T","Y","Q","P","R","W"], ["S","D","G","H","K",";","J","F"], ["X","C","B","N","M","Z","/","M"]], SEED_PARTITIONS[8][1]),
            # wsx4_pcol G=8: 5 cols (WSX EDC TGB YHN P;/), light group (e/ei or u) on P;/
            ("wsx4_pcol", 8, [["W","E","T","Y","Q","P","W","R"], ["S","D","G","H","K",";","J","F"], ["X","C","B","N","M","/","Z","N"]], SEED_PARTITIONS[8][0]),
            ("wsx4_pcol", 8, [["W","E","T","Y","Q","R","P","W"], ["S","D","G","H","K","L",";","F"], ["X","C","B","N","M","Z","/","B"]], SEED_PARTITIONS[8][0]),
            ("wsx4_pcol", 8, [["W","E","T","Y","P","Q","W","R"], ["S","D","G","H",";","K","J","F"], ["X","C","B","N","/","M","Z","B"]], SEED_PARTITIONS[8][0]),
            # vsplit5 G=8: 5 cols (WSZ EDX RFC TGB YHN) + ; / relieving merges!
            ("vsplit5", 8, [["W","E","T","Y","Q","P","R","W"], ["S","D","G","H","K","L","F","J"], ["Z","X","B","N","M","/","C","N"]], [0,3,6,3,1,5,5,4,1,1,2,4,4,4,4,0,7,1]),
            ("vsplit5", 8, [["W","E","R","T","Y","Q","P","W"], ["S","D","F","G","H","K",";","J"], ["Z","X","C","B","N","M","/","N"]], [0,4,5,4,1,6,6,5,1,1,3,5,5,5,5,0,7,2]),
            # vsplit5_pcol G=8: 6 cols! (WSZ EDX RFC TGB YHN P;/)
            ("vsplit5_pcol", 8, [["W","E","R","T","Y","P","Q","W"], ["S","D","F","G","H",";","K","J"], ["Z","X","C","B","N","/","M","M"]], [0,4,2,4,1,5,5,6,1,1,3,6,6,6,6,0,7,1]),
            # wsx4 G=9: ZERO home-row merges! All 9 home keys S D F G H J K L ; used 1-to-1!
            ("wsx4", 9, [["W","R","E","T","Y","Q","P","W","R"], ["S",";","D","G","H","K","L","J","F"], ["X","/","C","B","N","M","Z","B","N"]], SEED_PARTITIONS[9][0]),
            ("wsx4", 9, [["W","E","T","Y","R","Q","P","W","R"], ["S","D","G","H",";","K","L","J","F"], ["X","C","B","N","/","M","Z","B","N"]], SEED_PARTITIONS[9][1]),
            ("wsx4", 9, [["W","E","T","Y","Q","R","W","R","P"], ["S","D","G","H","K","L","J","F",";"], ["X","C","B","N","M","Z","B","N","/"]], SEED_PARTITIONS[9][4]),
            # wsx4_pcol G=9: 5 cols + 0 home merges!
            ("wsx4_pcol", 9, [["W","P","E","T","Y","Q","R","W","R"], ["S",";","D","G","H","K","L","J","F"], ["X","/","C","B","N","M","Z","B","N"]], SEED_PARTITIONS[9][0]),
            ("wsx4_pcol", 9, [["W","E","T","Y","P","Q","R","W","R"], ["S","D","G","H",";","K","L","J","F"], ["X","C","B","N","/","M","Z","B","N"]], SEED_PARTITIONS[9][1]),
            ("wsx4_pcol", 9, [["W","E","T","Y","Q","R","W","R","P"], ["S","D","G","H","K","L","J","F",";"], ["X","C","B","N","M","Z","B","N","/"]], SEED_PARTITIONS[9][4]),
            # vsplit5 G=9: 5 cols + 0 home merges!
            ("vsplit5", 9, [["W","Q","E","T","Y","R","P","W","R"], ["S",";","D","G","H","F","L","J","K"], ["Z","/","X","B","N","C","M","B","M"]], SEED_PARTITIONS[9][0]),
            ("vsplit5", 9, [["W","E","T","Y","R","Q","P","W","Q"], ["S","D","G","H","F","K","L","J",";"], ["Z","X","B","N","C","M","/","B","N"]], SEED_PARTITIONS[9][1]),
            # vsplit5_pcol G=9: 6 cols + 0 home merges!
            ("vsplit5_pcol", 9, [["W","P","E","T","Y","R","Q","W","R"], ["S",";","D","G","H","F","K","J","L"], ["Z","/","X","B","N","C","M","B","M"]], SEED_PARTITIONS[9][0]),
            ("vsplit5_pcol", 9, [["W","E","T","Y","R","Q","W","R","P"], ["S","D","G","H","F","K","J","L",";"], ["Z","X","B","N","C","M","B","N","/"]], SEED_PARTITIONS[9][4]),
            # G=10 templates (wsx4, wsx4_pcol, vsplit5, vsplit5_pcol)
            ("wsx4", 10, [["W","Q","E","T","Y","R","Q","P","W","R"], ["S",";","D","G","H","L","K","L","J","F"], ["X","/","C","B","N","Z","M","Z","B","N"]], SEED_PARTITIONS[10][0]),
            ("wsx4_pcol", 10, [["W","P","E","T","Y","R","Q","R","W","Q"], ["S",";","D","G","H","L","K","L","J","F"], ["X","/","C","B","N","Z","M","/","B","N"]], SEED_PARTITIONS[10][0]),
            ("vsplit5", 10, [["W","Q","E","T","Y","R","Q","P","W","R"], ["S",";","D","G","H","F","K","L","J","L"], ["Z","/","X","B","N","C","M","M","B","N"]], SEED_PARTITIONS[10][0]),
            ("vsplit5_pcol", 10, [["W","P","E","T","Y","R","Q","R","W","Q"], ["S",";","D","G","H","F","K","L","J","L"], ["Z","/","X","B","N","C","M","M","B","N"]], SEED_PARTITIONS[10][0]),
        ]

        seeds = []
        # 1. Cross every structured template with the top 2 onsets of EACH tier (23 * 4 * 2 = 184 high-quality seeds!)
        for tier_name, _ in RP_TIERS:
            onsets = ONSETS_BY_TIER[tier_name]
            for fam, g, gk, part in structured_templates:
                for k in range(2):
                    zh, ch, sh, aeo = onsets[k]
                    st = {"firstKeys": build_d0_first_keys(zh, ch, sh, aeo), "groupKeys": [list(r) for r in gk], "partition": list(part)}
                    seeds.append((st, f"struct|{tier_name}|{fam}|G{g}"))
            # Also pair rp45's ultra-low 0-pinky-retroflex onsets (K/S/E/; and S/K/E/;) with pcol templates!
            if tier_name == "rp45":
                for zh, ch, sh, aeo in [("K", "S", "E", ";"), ("S", "K", "E", ";"), ("K", "S", "E", "R")]:
                    for fam, g, gk, part in structured_templates:
                        if fam.endswith("_pcol") or g == 9:
                            st = {"firstKeys": build_d0_first_keys(zh, ch, sh, aeo), "groupKeys": [list(r) for r in gk], "partition": list(part)}
                            seeds.append((st, f"struct0p|rp45|{fam}|G{g}"))
        # 2. Add 48 random diverse seeds across all 4 families x G in {8,9,10}
        for tier_name, _ in RP_TIERS:
            onsets = ONSETS_BY_TIER[tier_name]
            avoid_p = tier_name in ("rp45", "rp55")
            for fam in families:
                for g in g_values:
                    zh, ch, sh, aeo = rng.choice(onsets[:6])
                    part = list(rng.choice(SEED_PARTITIONS[g]))
                    gk = build_valid_group_keys(fam, g, rng, avoid_pinky_heavy=avoid_p)
                    st = {"firstKeys": build_d0_first_keys(zh, ch, sh, aeo), "groupKeys": gk, "partition": part}
                    seeds.append((st, f"rand|{tier_name}|{fam}|G{g}"))

        print(f"Phase 2A: Evaluating {len(seeds)} structured + diverse seeds...", flush=True)
        eval_new(seeds)
        print_leaderboard("After Phase 2A Seed Bank")
        save_checkpoint("phase2a")

        # ── Phase 2B: Parallel Multi-Track Beam + ILS Descent ──
        # Track active elites per (tier, fam, g) — 4 * 4 * 3 = 48 cells!
        # Run 22 parallel rounds; each round picks top active cells and expands 48-60 neighbors in parallel.
        cell_best: dict[tuple[str, str, int], dict] = {}
        cell_stall: dict[tuple[str, str, int], int] = {}

        def refresh_cells():
            for tier_name, rp_cap in RP_TIERS:
                for fam in families:
                    req_cols = len(COLUMN_FAMILIES_23[fam])
                    for g in g_values:
                        cands = [
                            r for r in evaluated.values()
                            if r["memory"]["g"] == g and r["memory"]["familyMatches"][fam] == req_cols
                        ]
                        if not cands:
                            continue
                        best = min(cands, key=lambda r: objective_for_tier(r, r["memory"], tier_name, rp_cap))
                        ck = (tier_name, fam, g)
                        prev = cell_best.get(ck)
                        if prev is None or best["hash"] != prev["hash"]:
                            cell_best[ck] = best
                            cell_stall[ck] = 0
                        else:
                            cell_stall[ck] = cell_stall.get(ck, 0) + 1

        refresh_cells()

        n_rounds = 24
        for rnd in range(1, n_rounds + 1):
            batch_cands = []
            # Pick cells round-robin + focus more on high-value cells (wsx4, wsx4_pcol, vsplit5, vsplit5_pcol across all tiers)
            all_cells = [(t, f, g) for t, _ in RP_TIERS for f in families for g in g_values]
            # In each round, expand every cell with 2 targeted proposals (~96 proposals -> deduped ~72 evals/round)
            for ck in all_cells:
                tier_name, fam, g = ck
                parent = cell_best.get(ck)
                if parent is None:
                    continue
                max_m = min_merges_for_g(g) + 1
                stalled = cell_stall.get(ck, 0) >= 3
                n_prop = 2 if (rnd % 2 == 1 or g in (8, 9)) else 1
                for _ in range(n_prop):
                    base_st = parent["state"]
                    if stalled and rng.random() < 0.45:
                        # Perturb 2 steps (ILS kick) to escape local basin
                        tmp = mutate_state(base_st, fam, tier_name, rng, max_merges=max_m)
                        if tmp is not None:
                            tmp2 = mutate_state(tmp, fam, tier_name, rng, max_merges=max_m)
                            if tmp2 is not None:
                                batch_cands.append((tmp2, f"ils|{tier_name}|{fam}|G{g}"))
                                continue
                    child = mutate_state(base_st, fam, tier_name, rng, max_merges=max_m)
                    if child is not None:
                        batch_cands.append((child, f"mut|{tier_name}|{fam}|G{g}"))

            # Cap per round at 72 unique proposals for crisp progress reporting
            rng.shuffle(batch_cands)
            new_evals = eval_new(batch_cands[:72])
            refresh_cells()
            if rnd % 4 == 0 or rnd == n_rounds:
                print_leaderboard(f"Phase 2B Round {rnd}/{n_rounds}")
                save_checkpoint(f"phase2b_r{rnd}")
            else:
                print(f"  Round {rnd:2d}/{n_rounds}: +{len(new_evals)} evals (total={len(evaluated)}, t={time.monotonic()-began:.1f}s)", flush=True)

        # ── Phase 2C: Focused Polish on Top 16 Pareto Champions (1-hop root & key polish + onset cross-check) ──
        print("\nPhase 2C: Focused 1-hop polish on top multi-tier Pareto champions...", flush=True)
        champions = []
        seen_c = set()
        for tier_name, rp_cap in RP_TIERS:
            tier_recs = [
                r for r in evaluated.values()
                if r["ergonomics"]["rpPeak4"] <= rp_cap
                and (tier_name == "unrestricted" or r["ergonomics"]["lpPeak4"] <= 0.0925)
            ]
            tier_recs.sort(key=lambda r: r["score1x"])
            # Top 2 overall + best of each family + best low-M (M <= 14)
            picks = list(tier_recs[:2])
            for fam in families:
                for r in tier_recs:
                    if r["memory"]["familyMatches"][fam] == len(COLUMN_FAMILIES_23[fam]):
                        picks.append(r)
                        break
            for m_cap in (12, 13, 14, 15):
                for r in tier_recs:
                    if r["memory"]["lower"] <= m_cap:
                        picks.append(r)
                        break
            for r in picks:
                if r["hash"] not in seen_c:
                    seen_c.add(r["hash"])
                    # Determine strongest satisfied family
                    best_fam = "wsx4"
                    for f in ("vsplit5_pcol", "wsx4_pcol", "vsplit5", "wsx4"):
                        if r["memory"]["familyMatches"][f] == len(COLUMN_FAMILIES_23[f]):
                            best_fam = f
                            break
                    champions.append((tier_name, best_fam, r))

        print(f"Polishing {len(champions)} Pareto champions (2 passes of targeted 1-hop root + key + onset moves)...", flush=True)
        for p_round in range(1, 4):
            polish_cands = []
            for tier_name, fam, rec in champions:
                st = rec["state"]
                gk = st["groupKeys"]
                p = st["partition"]
                g = len(gk[0])
                max_m = min_merges_for_g(g)
                # 1. Try top onset alternatives in this tier
                for zh, ch, sh, aeo in ONSETS_BY_TIER[tier_name][:5]:
                    st2 = {"firstKeys": build_d0_first_keys(zh, ch, sh, aeo), "groupKeys": [list(r) for r in gk], "partition": list(p)}
                    polish_cands.append((st2, f"pol_onset|{tier_name}|{fam}"))
                # 2. Try single-root moves of key flexible roots (er, v, n, ng, o, ong, ou, ei, ai, eng)
                counts = [p.count(i) for i in range(g)]
                for root_idx in (9, 17, 11, 12, 13, 14, 15, 6, 1, 8, 4, 5, 7):
                    if counts[p[root_idx]] < 2:
                        continue
                    for dst in range(g):
                        if dst == p[root_idx]:
                            continue
                        p2 = list(p)
                        p2[root_idx] = dst
                        st2 = {"firstKeys": list(st["firstKeys"]), "groupKeys": [list(r) for r in gk], "partition": p2}
                        polish_cands.append((st2, f"pol_root|{tier_name}|{fam}"))
                # 3. Try unlocked row key tweaks
                locked = set(locked_column_indices(st, fam))
                for gi in range(g):
                    if gi in locked:
                        continue
                    for row in range(3):
                        for nk in TONE_REGIONS_23[row]:
                            if nk == gk[row][gi]:
                                continue
                            gk2 = [list(r) for r in gk]
                            gk2[row][gi] = nk
                            st2 = canonicalize_state({"firstKeys": list(st["firstKeys"]), "groupKeys": gk2, "partition": list(p)})
                            m2 = memory_2323(st2)
                            if m2["valid"] and m2["g"] == g and m2["merges"] <= max_m and satisfies_family(st2, fam):
                                polish_cands.append((st2, f"pol_key|{tier_name}|{fam}"))

            # Sample up to 240 unique proposals per polish pass
            rng.shuffle(polish_cands)
            new_p = eval_new(polish_cands[:240])
            print(f"  Polish pass {p_round}/3: +{len(new_p)} evals (total={len(evaluated)}, t={time.monotonic()-began:.1f}s)", flush=True)
            # Refresh champions from updated global pool
            new_champs = []
            for tier_name, fam, old_rec in champions:
                rp_cap = rp_cap_map[tier_name]
                req_cols = len(COLUMN_FAMILIES_23[fam])
                cands = [
                    r for r in evaluated.values()
                    if r["ergonomics"]["rpPeak4"] <= rp_cap
                    and (tier_name == "unrestricted" or r["ergonomics"]["lpPeak4"] <= 0.0925)
                    and r["memory"]["familyMatches"][fam] == req_cols
                    and r["memory"]["lower"] <= old_rec["memory"]["lower"]
                ]
                if cands:
                    best = min(cands, key=lambda r: r["score1x"])
                    new_champs.append((tier_name, fam, best))
                else:
                    new_champs.append((tier_name, fam, old_rec))
            champions = new_champs

        print_leaderboard("FINAL Stage 2 D=0 Frontier")
        save_checkpoint("final")
    finally:
        pool.close()


if __name__ == "__main__":
    main()
