"""Batch C (~65-80 min):
  Part C1: Rich D=2 (+ D=1,wy=1) onset universe screening (~1,600 candidates across dual-freeing
           k+s, pinky-relief p+k/s, pure 2-swaps a<->b, and other consonant pairs).
  Part C2: Deep 9-track D=2 (10-col, merges=0, M_guard=15) SA/beam mining (35 rounds).
  Part C3: Exact deterministic 1-hop closure [C1] (col swaps + root moves + root swaps + D=2
           onset moves) + Latest Upstream v5 (a551021) cross-audit.

Outputs frozen frontier JSON:
  research/config/toned-2330-d2-samecol-ckt61-v7-frontier.json
"""
from __future__ import annotations

import itertools
import json
import math
import os
import random
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2330_common import (
    ATOM_IDX,
    ATOM_NAMES,
    CACHE,
    COLUMNS_10,
    ERROR_V5,
    INITIAL_KEYS_23,
    MOTOR_V5,
    ORDINARY_INDICES,
    ROOT_IDX,
    WorkerPool,
    build_first_keys,
    canonicalize_state,
    columns_to_group_keys,
    describe_onsets,
    format_layout_diagram,
    memory_2330,
    state_hash,
)

GK10 = columns_to_group_keys(COLUMNS_10)
TRIPLE_TO_COL = {col: idx for idx, col in enumerate(COLUMNS_10)}

D2_TRACKS: list[dict[str, Any]] = [
    {"id": "d2_rp35_ergo",     "label": "D=2 严苛双小指 (RP4<=3.5%, LP4<=10.5%)",         "max_r": 8, "rp4": 0.035, "lp4": 0.105, "li4": 0.250, "ri4": 0.260},
    {"id": "d2_rp35_hd_lp",    "label": "D=2 鹮道同级小指 (RP4<=3.5%, LP4<=13.3%)",       "max_r": 8, "rp4": 0.035, "lp4": 0.133, "li4": 0.250, "ri4": 0.260},
    {"id": "d2_rp45_strict",   "label": "D=2 低右小指 (RP4<=4.5%, LP4<=10.0%)",           "max_r": 8, "rp4": 0.045, "lp4": 0.100, "li4": 0.250, "ri4": 0.260},
    {"id": "d2_rp46_all_ergo", "label": "D=2 严苛全四指 (RP4<=4.6%, LP<=9.5%, LI<=22%)",  "max_r": 8, "rp4": 0.046, "lp4": 0.095, "li4": 0.220, "ri4": 0.255},
    {"id": "d2_rp55_lowM",     "label": "D=2 均衡右小指+低M (RP4<=5.5%, M<=12/15)",       "max_r": 5, "rp4": 0.055, "lp4": 0.105, "li4": 0.255, "ri4": 0.260},
    {"id": "d2_rp55_std",      "label": "D=2 均衡右小指全速 (RP4<=5.5%, M<=15/15)",       "max_r": 8, "rp4": 0.055, "lp4": 0.105, "li4": 0.255, "ri4": 0.260},
    {"id": "d2_rp55_all_ergo", "label": "D=2 四指工效王 (RP4<=5.5%, LP<=9.5%, LI<=23%)",  "max_r": 8, "rp4": 0.055, "lp4": 0.095, "li4": 0.230, "ri4": 0.255},
    {"id": "d2_rp75_std",      "label": "D=2 宽松右小指高速 (RP4<=7.5%, M<=15/15)",       "max_r": 8, "rp4": 0.075, "lp4": 0.105, "li4": 0.255, "ri4": 0.260},
    {"id": "d2_unr",           "label": "D=2 纯速天花板 (RP4无限制, 10列)",               "max_r": 8, "rp4": 1.000, "lp4": 0.120, "li4": 0.265, "ri4": 0.265},
]


def state_to_col_part(state: dict) -> list[int]:
    gk = state["groupKeys"]
    p = state["partition"]
    return [TRIPLE_TO_COL[(gk[0][g], gk[1][g], gk[2][g])] for g in p]


def make_10col_state(fk: list[str], col_part: list[int]) -> dict:
    return canonicalize_state({"firstKeys": list(fk), "groupKeys": GK10, "partition": list(col_part)})


def d2_penalty(rec: dict, tr: dict) -> float:
    m = rec["mem"]
    e = rec["erg"]
    if not m["valid"] or m["g"] != 10 or m["merges"] != 0 or m["samecol10"] != 10:
        return 1e6
    if m["D"] + m["wy"] > 2 or m["carriers"] != 1:
        return 1e6
    pen = 0.0
    if m["rules"] > tr["max_r"]:
        pen += 2.0 * (m["rules"] - tr["max_r"])
    for k, cap in (("rpPeak4", tr["rp4"]), ("lpPeak4", tr["lp4"]), ("liPeak4", tr["li4"]), ("riPeak4", tr["ri4"])):
        if e[k] > cap:
            pen += 15.0 * (e[k] - cap)
    return pen


def d2_feasible(rec: dict, tr: dict) -> bool:
    return d2_penalty(rec, tr) == 0.0


def generate_d2_onset_universe(rng: random.Random) -> list[dict]:
    specs: dict[tuple[str, ...], dict] = {}

    def add(zh: str, ch: str, sh: str, aeo: str, ov: dict[str, str], fam: str):
        if len({zh, ch, sh}) < 3:
            return
        fk = build_first_keys(zh, ch, sh, aeo, ov)
        # Verify D + wy <= 2
        d_cnt = sum(fk[i] != ATOM_NAMES[i].upper() for i in ORDINARY_INDICES)
        wy_cnt = int(fk[ATOM_IDX["zero-W"]] != "W") + int(fk[ATOM_IDX["zero-Y"]] != "Y")
        if d_cnt + wy_cnt > 2 or d_cnt + wy_cnt < 1:
            return
        key = tuple(fk)
        if key not in specs:
            specs[key] = {"fk": fk, "family": fam, "desc": describe_onsets(fk)}

    # Archetype 1: Dual-freeing k + s (frees BOTH K and S -> 5 free slots {K, S, V, ;, /}!)
    k_dsts = ["/", ";", "P", "C", "R", "V", "Q", "X", "Z"]
    s_dsts = ["C", "/", ";", "P", "R", "V", "Z", "X", "Q"]
    for kd in k_dsts:
        for sd in s_dsts:
            if kd == "K" or sd == "S":
                continue
            ov = {"k": kd, "s": sd}
            for zh, ch, sh, aeo in [
                ("S", "V", "K", ";"), ("S", "V", "K", "/"), ("S", "V", "K", "R"), ("S", "V", "K", "C"),
                ("K", "V", "S", ";"), ("K", "V", "S", "/"), ("K", "V", "S", "R"), ("K", "V", "S", "C"),
                ("S", ";", "K", "/"), ("K", ";", "S", "/"), ("V", ";", "K", "/"), ("V", ";", "S", "/"),
                ("S", "K", "V", "/"), ("K", "S", "V", "/"), ("S", "K", ";", "/"), ("K", "S", ";", "/"),
                ("S", "V", ";", "/"), ("K", "V", ";", "/"), ("S", "V", "/", ";"), ("K", "V", "/", ";"),
            ]:
                if kd in (zh, sh) or sd in (zh, sh):
                    continue
                add(zh, ch, sh, aeo, ov, "ks_dual")

    # Archetype 2: Pinky-relief p-displaced + (k or s or c or r or z or x)
    p_dsts = ["C", "B", "F", "K", "S", "V", "Q", "R", "X", "Z"]
    for pd in p_dsts:
        for atom2, dsts2 in [
            ("k", ["/", ";", "P", "C", "R", "V", "S"]),
            ("s", ["C", "/", ";", "P", "R", "V", "Z"]),
            ("c", ["/", ";", "P", "S", "R", "V"]),
            ("r", ["P", ";", "/", "C", "V"]),
            ("z", [";", "/", "P", "C", "K"]),
            ("x", ["V", ";", "/", "P", "C"]),
        ]:
            for d2 in dsts2:
                if d2 == atom2.upper():
                    continue
                ov = {"p": pd, atom2: d2}
                f2 = atom2.upper()
                for zh, ch, sh, aeo in [
                    ("S", "V", "K", ";"), ("S", "V", "K", "/"), ("K", "V", "S", ";"), ("K", "V", "S", "/"),
                    ("S", "V", "K", "P"), ("K", "V", "S", "P"), ("S", "P", "K", ";"), ("K", "P", "S", ";"),
                    ("S", "P", "K", "/"), ("K", "P", "S", "/"), ("V", ";", "S", "/"), ("V", "P", "S", ";"),
                    ("S", "V", ";", "/"), ("S", "V", "P", "/"), ("P", "V", "S", ";"), ("K", "V", "P", ";"),
                    (f2, "V", "S", ";"), ("S", "V", f2, ";"), (f2, "V", "K", ";"), (f2, "P", "S", "/"),
                ]:
                    add(zh, ch, sh, aeo, ov, f"p_relief_{atom2}")

    # Archetype 3: Pure 2-swaps a<->b (ZERO extra collision, pure motor optimization!)
    swap_pairs = [
        ("b", "k"), ("k", "p"), ("s", "c"), ("q", "p"), ("r", "k"), ("c", "z"), ("f", "k"), ("g", "k"),
        ("h", "k"), ("m", "k"), ("n", "k"), ("d", "k"), ("t", "k"), ("j", "k"), ("x", "k"), ("b", "s"),
        ("d", "s"), ("g", "s"), ("l", "s"), ("p", "s"), ("q", "s"), ("r", "s"), ("z", "s"), ("x", "s"),
        ("b", "p"), ("f", "p"), ("q", "c"), ("n", "l"), ("f", "h"), ("g", "h"), ("d", "t"), ("j", "q"),
        ("b", "m"), ("p", "m"), ("k", "c"), ("z", "x"),
    ]
    for a, b in swap_pairs:
        ov = {a: b.upper(), b: a.upper()}
        for zh, ch, sh, aeo in [
            ("K", "V", "S", ";"), ("K", "V", "S", "/"), ("S", "V", "K", ";"), ("S", "V", "K", "/"),
            ("V", ";", "S", "/"), ("S", ";", "V", "/"), ("K", ";", "S", "/"), ("S", "V", ";", "/"),
            (";", "V", "/", "R"), ("/", "V", ";", "R"), ("S", "V", "K", "R"), ("K", "V", "S", "R"),
        ]:
            add(zh, ch, sh, aeo, ov, "pure_swap")

    # Archetype 4: (k or s) + other consonant (c, r, z, x, q, f, n, m, b, g, h, j, l, d, t) -> freeing home/index keys!
    other_atoms = ["c", "r", "z", "x", "q", "f", "n", "m", "b", "g", "h", "j", "l", "d", "t"]
    for main_a, main_dsts in [("k", ["/", ";", "C", "P", "V"]), ("s", ["C", "/", ";", "P", "R"])]:
        for oa in other_atoms:
            oa_dsts = [";", "/", "C", "P", "V", "R", "Q", "K", "S"]
            for md in main_dsts:
                for od in oa_dsts:
                    if od == oa.upper() or md == main_a.upper():
                        continue
                    ov = {main_a: md, oa: od}
                    f1, f2 = main_a.upper(), oa.upper()
                    for zh, ch, sh, aeo in [
                        (f1, "V", f2, ";"), (f2, "V", f1, ";"), (f1, "V", f2, "/"), (f2, "V", f1, "/"),
                        ("S", "V", f1, ";"), (f2, "V", "S", ";"), (f2, ";", "S", "/"), (f1, ";", f2, "/"),
                        ("S", "V", ";", "/"), (f2, "V", ";", "/"),
                    ]:
                        if md in (zh, sh) or od in (zh, sh):
                            continue
                        add(zh, ch, sh, aeo, ov, f"pair_{main_a}_{oa}")

    # Archetype 5: D=1 + wy=1 (same M_guard=15!)
    for main_a, md in [("k", "/"), ("k", ";"), ("k", "C"), ("k", "P"), ("s", "C"), ("s", "/"), ("s", ";")]:
        for wy_a in ("zero-W", "zero-Y"):
            for wd in [";", "/", "C", "P", "R", "V"]:
                if wd == wy_a[-1]:
                    continue
                ov = {main_a: md, wy_a: wd}
                for zh, ch, sh, aeo in [
                    ("S", "V", "K", ";"), ("S", "V", "K", "/"), ("K", "V", "S", ";"), ("K", "V", "S", "/"),
                    (wy_a[-1], "V", "K", ";"), ("S", "V", wy_a[-1], ";"), ("V", ";", "S", "/"), ("S", "V", ";", "/"),
                ]:
                    add(zh, ch, sh, aeo, ov, "d1_wy1")

    # Stratified sampling to ~1,650 diverse high-potential D=2 candidates
    by_fam: dict[str, list[dict]] = {}
    for sp in specs.values():
        fkey = sp["family"].split("_")[0] + "_" + (sp["family"].split("_")[1] if "_" in sp["family"] else "")
        by_fam.setdefault(fkey, []).append(sp)
    picked: list[dict] = []
    quotas = {
        "ks_dual": 420,
        "p_relief": 320,
        "pure_swap": 300,
        "pair_k": 260,
        "pair_s": 240,
        "d1_wy1": 120,
    }
    for fk_name, arr in by_fam.items():
        q = quotas.get(fk_name, 100)
        rng.shuffle(arr)
        picked.extend(arr[:q])
    return picked


def mutate_d2_onsets(fk: list[str], top_fks: list[list[str]], rng: random.Random) -> list[str]:
    r = rng.random()
    if r < 0.35 and top_fks:
        return list(rng.choice(top_fks))
    nf = list(fk)
    if r < 0.65:
        choice = rng.randrange(4)
        k = rng.choice(INITIAL_KEYS_23)
        if choice == 0:
            nf[ATOM_IDX["zh"]] = k
        elif choice == 1:
            nf[ATOM_IDX["ch"]] = k
        elif choice == 2:
            nf[ATOM_IDX["sh"]] = k
        else:
            for v in "AEO":
                nf[ATOM_IDX["zero-" + v]] = k
    elif r < 0.80:
        vals = [nf[ATOM_IDX["zh"]], nf[ATOM_IDX["ch"]], nf[ATOM_IDX["sh"]], nf[ATOM_IDX["zero-A"]]]
        i, j = rng.sample(range(4), 2)
        vals[i], vals[j] = vals[j], vals[i]
        nf[ATOM_IDX["zh"]], nf[ATOM_IDX["ch"]], nf[ATOM_IDX["sh"]] = vals[0], vals[1], vals[2]
        for v in "AEO":
            nf[ATOM_IDX["zero-" + v]] = vals[3]
    else:
        disps = [i for i in ORDINARY_INDICES if nf[i] != ATOM_NAMES[i].upper()]
        if disps:
            di = rng.choice(disps)
            nf[di] = rng.choice(INITIAL_KEYS_23)
        else:
            di = ATOM_IDX[rng.choice(["k", "s", "p", "c", "r", "z", "x", "b"])]
            nf[di] = rng.choice(INITIAL_KEYS_23)
    return nf


def propose_d2_neighbors(state: dict, tr: dict, top_fks: list[list[str]], rng: random.Random, n: int) -> list[dict]:
    cp = state_to_col_part(state)
    fk = list(state["firstKeys"])
    out: list[dict] = []
    tries = 0
    while len(out) < n and tries < n * 16:
        tries += 1
        np_ = list(cp)
        nf = list(fk)
        op = rng.random()
        if op < 0.28:
            counts = [np_.count(c) for c in range(10)]
            multi = [i for i in range(18) if counts[np_[i]] >= 2]
            if not multi:
                continue
            ri = rng.choice(multi)
            dst = rng.randrange(10)
            if dst == np_[ri]:
                continue
            np_[ri] = dst
        elif op < 0.48:
            i, j = rng.sample(range(18), 2)
            if np_[i] == np_[j]:
                continue
            np_[i], np_[j] = np_[j], np_[i]
        elif op < 0.63:
            for _ in range(2):
                counts = [np_.count(c) for c in range(10)]
                multi = [i for i in range(18) if counts[np_[i]] >= 2]
                if not multi:
                    break
                ri = rng.choice(multi)
                dst = rng.randrange(10)
                if dst != np_[ri]:
                    np_[ri] = dst
        elif op < 0.75:
            counts = [np_.count(c) for c in range(10)]
            singles = [c for c in range(10) if counts[c] == 1]
            multis = [c for c in range(10) if counts[c] >= 2]
            if not singles or not multis:
                continue
            sc = rng.choice(singles)
            mc = rng.choice(multis)
            dst = rng.choice([c for c in range(10) if c != sc])
            s_root = np_.index(sc)
            m_root = rng.choice([i for i in range(18) if np_[i] == mc])
            np_[s_root] = dst
            np_[m_root] = sc
        elif op < 0.87:
            if rng.random() < 0.65:
                c1, c2 = rng.sample(range(10), 2)
                mp = {c1: c2, c2: c1}
            else:
                c1, c2, c3 = rng.sample(range(10), 3)
                mp = {c1: c2, c2: c3, c3: c1}
            np_ = [mp.get(x, x) for x in np_]
        else:
            nf = mutate_d2_onsets(fk, top_fks, rng)

        counts = [np_.count(c) for c in range(10)]
        if any(c == 0 for c in counts) or sum(c > 1 for c in counts) > tr["max_r"]:
            continue
        if len({nf[ATOM_IDX["zh"]], nf[ATOM_IDX["ch"]], nf[ATOM_IDX["sh"]]}) < 3:
            continue
        st = make_10col_state(nf, np_)
        m = memory_2330(st)
        if not m["valid"] or m["D"] + m["wy"] > 2 or m["carriers"] != 1:
            continue
        out.append(st)
    return out


def main():
    began = time.monotonic()
    rng = random.Random(2026122403)
    n_workers = min(10, max(4, (os.cpu_count() or 8) - 2))
    print(f"=== Batch C: D=2 Onset Screen + 9-Track Mining + [C1] Closure + v5 Audit ({n_workers} workers) ===", flush=True)

    hd_cfg = json.loads((ROOT / "research/config/toned-2126-qaz7-m15-er.json").read_text(encoding="utf8"))
    d1_fr = json.loads((ROOT / "research/config/toned-2330-d1-samecol-ckt61-v7-frontier.json").read_text(encoding="utf8"))
    d0_fr = json.loads((ROOT / "research/config/toned-2330-d0-samecol-ckt61-v7-frontier.json").read_text(encoding="utf8"))

    # Anchor partition: Batch B's crown jewel 118c7d17 (B=625, 1x=8.1288, r=6, M=12/14)!
    anchor_part = state_to_col_part(d1_fr["tracks"]["d1_rp55_std"]["winner"]["state"])

    cache: dict[str, dict] = {}
    # Pre-seed cache with D=1 winners too (since D<=2 allows D=1 as fallback, though D=2 should crush them!)
    for tid, data in d1_fr["tracks"].items():
        w = data["winner"]
        cache[w["hash"]] = w

    pool = WorkerPool(n_workers=n_workers)
    try:
        hd_res = pool.evaluate_state(hd_cfg["state"], req_id="hd_base")
        hd_score = hd_res["score"]
        print(f"Huandao baseline: 1x={hd_score:.6f} 5x={hd_res['scenarios']['5']:.6f}", flush=True)

        def eval_states(states: list[dict], tag: str) -> list[dict]:
            todo: list[tuple[str, dict]] = []
            seen: set[str] = set()
            hashes: list[str] = []
            for st in states:
                h = state_hash(st)
                hashes.append(h)
                if h not in cache and h not in seen:
                    seen.add(h)
                    todo.append((f"{tag}_{len(todo)}", st))
            if todo:
                results = pool.evaluate_batch(todo)
                for (_, st), res in zip(todo, results):
                    h = state_hash(st)
                    cache[h] = {
                        "hash": h,
                        "state": st,
                        "mem": memory_2330(st),
                        "score": res["score"],
                        "scenarios": res["scenarios"],
                        "erg": res["ergonomics"],
                    }
            return [cache[h] for h in hashes]

        # =====================================================================
        # PART C1: D=2 Onset Universe Screen (~1,650 candidates)
        # =====================================================================
        d2_specs = generate_d2_onset_universe(rng)
        print(f"\n--- Part C1: Screening {len(d2_specs)} diverse D=2 onset candidates on anchor 118c7d17 ---", flush=True)
        d2_states = [make_10col_state(sp["fk"], anchor_part) for sp in d2_specs]
        d2_recs = eval_states(d2_states, "c1_d2")

        d2_rows = []
        for sp, rec in zip(d2_specs, d2_recs):
            e = rec["erg"]; m = rec["mem"]
            d2_rows.append({
                "hash": rec["hash"], "family": sp["family"], "desc": sp["desc"],
                "D": m["D"], "wy": m["wy"], "buckets": m["buckets"],
                "score": rec["score"], "scenarios": rec["scenarios"],
                "rp4": e["rpPeak4"], "lp4": e["lpPeak4"], "li4": e["liPeak4"], "ri4": e["riPeak4"],
                "firstKeys": sp["fk"],
            })
        d2_rows.sort(key=lambda r: r["score"])

        (CACHE / "batch_c_d2_screen.json").write_text(
            json.dumps({"huandaoScore": hd_score, "d2Rows": d2_rows[:400]}, ensure_ascii=False, indent=2),
            encoding="utf8",
        )
        print(f"Part C1 done (evals={pool.eval_count}, elapsed={(time.monotonic()-began)/60:.1f}m). Top D=2 onsets by tier:", flush=True)
        for label, pred in [
            ("D2 rp35 (RP4<=3.5%)", lambda r: r["rp4"] <= 0.035),
            ("D2 rp45 (RP4<=4.5%)", lambda r: r["rp4"] <= 0.045),
            ("D2 rp55 (RP4<=5.5%)", lambda r: r["rp4"] <= 0.055),
            ("D2 all4 (RP<=5.5, LP<=9.5, LI<=23, RI<=25.5)", lambda r: r["rp4"] <= 0.055 and r["lp4"] <= 0.095 and r["li4"] <= 0.230 and r["ri4"] <= 0.255),
            ("D2 rp75 (RP4<=7.5%)", lambda r: r["rp4"] <= 0.075),
            ("D2 unrestricted", lambda r: True),
        ]:
            sub = [r for r in d2_rows if pred(r)]
            print(f"  [{label}] (n={len(sub)}):", flush=True)
            for r in sub[:6]:
                print(
                    f"    {r['desc']:42s} B={r['buckets']} 1x={r['score']:.6f} ({r['score']-hd_score:+.4f}) "
                    f"5x={r['scenarios']['5']:.4f} RP4={100*r['rp4']:.2f}% LP4={100*r['lp4']:.2f}% LI4={100*r['li4']:.2f}% RI4={100*r['ri4']:.2f}%",
                    flush=True,
                )

        # Select top 14 diverse D=2 onset seeds per track!
        track_top_fks: dict[str, list[list[str]]] = {}
        for tr in D2_TRACKS:
            cand_rows = [
                r for r in d2_rows
                if r["rp4"] <= tr["rp4"] + 0.015  # generous slack since anchor has [eng v] on P;/!
                and r["lp4"] <= tr["lp4"] + 0.012
                and r["li4"] <= tr["li4"] + 0.018
                and r["ri4"] <= tr["ri4"] + 0.018
            ]
            picked_fks: list[list[str]] = []
            seen_fk: set[tuple[str, ...]] = set()
            fam_cnt: dict[str, int] = {}
            for r in cand_rows:
                k = tuple(r["firstKeys"])
                fam = r["family"]
                if k in seen_fk or fam_cnt.get(fam, 0) >= 5:
                    continue
                seen_fk.add(k)
                fam_cnt[fam] = fam_cnt.get(fam, 0) + 1
                picked_fks.append(r["firstKeys"])
                if len(picked_fks) >= 14:
                    break
            track_top_fks[tr["id"]] = picked_fks

        # Diverse 10-col partitions from D=1 closed frontier (includes ultra-light P;/=[v] & [ng], [eng v], [eng ong v], hd_lp!)
        seed_parts: list[list[int]] = []
        seen_p: set[tuple[int, ...]] = set()
        for tid in ("d1_rp55_std", "d1_rp35_ergo", "d1_rp35_hd_lp", "d1_rp45_strict", "d1_rp46_all_ergo", "d1_rp55_lowM", "d1_rp75_std", "d1_unr"):
            cp = state_to_col_part(d1_fr["tracks"][tid]["winner"]["state"])
            if tuple(cp) not in seen_p:
                seen_p.add(tuple(cp))
                seed_parts.append(cp)

        # Cross-pollinate top 6 D=2 onsets x all distinct D=1 partitions (~350 states)
        cross_states: list[dict] = []
        for tr in D2_TRACKS:
            for fk in track_top_fks[tr["id"]][:6]:
                for cp in seed_parts:
                    if sum(cp.count(c) > 1 for c in range(10)) <= tr["max_r"]:
                        cross_states.append(make_10col_state(fk, cp))
        eval_states(cross_states, "c2_seed")

        def best_for_track(tr: dict) -> dict | None:
            feas = [r for r in cache.values() if d2_feasible(r, tr)]
            if not feas:
                return None
            feas.sort(key=lambda r: (r["score"], r["scenarios"]["5"], r["hash"]))
            return feas[0]

        def top_k_diverse(tr: dict, k: int = 3) -> list[dict]:
            cands = sorted(cache.values(), key=lambda r: (0 if d2_feasible(r, tr) else 1, r["score"] + d2_penalty(r, tr)))
            out = []
            seen_o = set()
            for r in cands:
                if len(out) >= k:
                    break
                ok = tuple(r["state"]["firstKeys"])
                if len(out) == 0 or ok not in seen_o:
                    out.append(r)
                    seen_o.add(ok)
            return out

        print(f"\nAfter Part C2 cross-seeds (evals={pool.eval_count}, elapsed={(time.monotonic()-began)/60:.1f}m):", flush=True)
        for tr in D2_TRACKS:
            b = best_for_track(tr)
            if b:
                e = b["erg"]; m = b["mem"]
                print(
                    f"  {tr['id']:17s} {b['hash'][:8]} D={m['D']} M={m['lower']:2d}/{m['guard']:2d} B={m['buckets']} "
                    f"1x={b['score']:.6f} ({b['score']-hd_score:+.4f}) RP4={100*e['rpPeak4']:.2f}% LP4={100*e['lpPeak4']:.2f}% "
                    f"LI4={100*e['liPeak4']:.2f}% RI4={100*e['riPeak4']:.2f}% | {describe_onsets(b['state']['firstKeys'])}",
                    flush=True,
                )

        # =====================================================================
        # PART C2: Deep 34-round Multi-Chain SA / Beam Mining (~4,000 evals)
        # =====================================================================
        chains: dict[str, list[dict]] = {tr["id"]: top_k_diverse(tr, 3) for tr in D2_TRACKS}
        n_rounds = 34
        for rnd in range(1, n_rounds + 1):
            temp = 0.018 * (0.0005 / 0.018) ** ((rnd - 1) / max(1, n_rounds - 1))
            prop_map: list[tuple[str, int, dict]] = []
            batch_states: list[dict] = []
            for tr in D2_TRACKS:
                if rnd % 8 == 1:
                    gb = best_for_track(tr)
                    if gb and gb["hash"] != chains[tr["id"]][0]["hash"]:
                        chains[tr["id"]][0] = gb
                for ci, cur in enumerate(chains[tr["id"]]):
                    cnt = 6 if ci == 0 else 4
                    cands = propose_d2_neighbors(cur["state"], tr, track_top_fks[tr["id"]], rng, cnt)
                    for st in cands:
                        prop_map.append((tr["id"], ci, st))
                        batch_states.append(st)
            recs = eval_states(batch_states, f"c2_r{rnd}")
            grouped: dict[tuple[str, int], list[dict]] = {}
            for (tid, ci, _), rec in zip(prop_map, recs):
                grouped.setdefault((tid, ci), []).append(rec)
            for tr in D2_TRACKS:
                for ci in range(len(chains[tr["id"]])):
                    cur = chains[tr["id"]][ci]
                    cur_obj = cur["score"] + d2_penalty(cur, tr)
                    cands_r = grouped.get((tr["id"], ci), [])
                    if not cands_r:
                        continue
                    best_c = min(cands_r, key=lambda r: r["score"] + d2_penalty(r, tr))
                    cand_obj = best_c["score"] + d2_penalty(best_c, tr)
                    if cand_obj < cur_obj or rng.random() < math.exp((cur_obj - cand_obj) / temp):
                        chains[tr["id"]][ci] = best_c

            if rnd % 10 == 0 or rnd == n_rounds:
                print(f"\n--- Part C2 Round {rnd:2d}/{n_rounds} (T={temp:.4f}, evals={pool.eval_count}, elapsed={(time.monotonic()-began)/60:.1f}m) ---", flush=True)
                for tr in D2_TRACKS:
                    b = best_for_track(tr)
                    if b:
                        e = b["erg"]; m = b["mem"]
                        print(
                            f"  {tr['id']:17s} {b['hash'][:8]} D={m['D']} M={m['lower']:2d}/{m['guard']:2d} B={m['buckets']} "
                            f"1x={b['score']:.6f} ({b['score']-hd_score:+.4f}) 5x={b['scenarios']['5']:.4f} "
                            f"RP4={100*e['rpPeak4']:.2f}% LP4={100*e['lpPeak4']:.2f}% LI4={100*e['liPeak4']:.2f}% RI4={100*e['riPeak4']:.2f}% | {describe_onsets(b['state']['firstKeys'])}",
                            flush=True,
                        )

        # Save mid-checkpoint before closure
        (CACHE / "batch_c_d2_preclosure.json").write_text(
            json.dumps({tr["id"]: best_for_track(tr) for tr in D2_TRACKS}, ensure_ascii=False, indent=2),
            encoding="utf8",
        )

        # =====================================================================
        # PART C3: Exact Deterministic 1-Hop Closure [C1] across ALL 9 D=2 tracks
        # =====================================================================
        def sweep_d2_onsets(cur: dict, tr: dict) -> dict | None:
            fk = list(cur["state"]["firstKeys"])
            cp = state_to_col_part(cur["state"])
            cands: list[dict] = []
            # 1) Single-atom changes to zh, ch, sh, AEO
            for atom_i in (ATOM_IDX["zh"], ATOM_IDX["ch"], ATOM_IDX["sh"]):
                for k in INITIAL_KEYS_23:
                    if k == fk[atom_i]:
                        continue
                    nf = list(fk); nf[atom_i] = k
                    if len({nf[ATOM_IDX["zh"]], nf[ATOM_IDX["ch"]], nf[ATOM_IDX["sh"]]}) == 3:
                        cands.append(make_10col_state(nf, cp))
            for k in INITIAL_KEYS_23:
                if k == fk[ATOM_IDX["zero-A"]]:
                    continue
                nf = list(fk)
                for v in "AEO":
                    nf[ATOM_IDX["zero-" + v]] = k
                cands.append(make_10col_state(nf, cp))
            # 2) Swaps among (zh, ch, sh, AEO)
            vals = [fk[ATOM_IDX["zh"]], fk[ATOM_IDX["ch"]], fk[ATOM_IDX["sh"]], fk[ATOM_IDX["zero-A"]]]
            for i, j in itertools.combinations(range(4), 2):
                nv = list(vals); nv[i], nv[j] = nv[j], nv[i]
                nf = list(fk)
                nf[ATOM_IDX["zh"]], nf[ATOM_IDX["ch"]], nf[ATOM_IDX["sh"]] = nv[0], nv[1], nv[2]
                for v in "AEO":
                    nf[ATOM_IDX["zero-" + v]] = nv[3]
                if len({nf[ATOM_IDX["zh"]], nf[ATOM_IDX["ch"]], nf[ATOM_IDX["sh"]]}) == 3:
                    cands.append(make_10col_state(nf, cp))
            # 3) Retarget EACH displaced ordinary consonant across all 23 initial keys
            disps = [i for i in ORDINARY_INDICES if fk[i] != ATOM_NAMES[i].upper()]
            for di in disps:
                for k in INITIAL_KEYS_23:
                    if k == fk[di]:
                        continue
                    nf = list(fk); nf[di] = k
                    cands.append(make_10col_state(nf, cp))
            # 4) All top 14 D=2 onset basins from Part C1 on this exact partition
            for alt_fk in track_top_fks[tr["id"]]:
                cands.append(make_10col_state(alt_fk, cp))
            recs = eval_states(cands, f"{tr['id']}_on")
            better = [r for r in recs if d2_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
            return min(better, key=lambda r: r["score"]) if better else None

        closed_d2: dict[str, dict] = {}
        print("\n=== Part C3: Exact 1-Hop Closure [C1] across all 9 D=2 tracks ===", flush=True)
        for tr in D2_TRACKS:
            cur = best_for_track(tr)
            assert cur is not None
            steps = 0
            print(f"\n--- Closing {tr['id']} (start {cur['hash'][:8]} 1x={cur['score']:.6f}) ---", flush=True)
            while True:
                gb = best_for_track(tr)
                if gb and gb["score"] < cur["score"] - 1e-9:
                    cur = gb
                fk = cur["state"]["firstKeys"]
                cp = state_to_col_part(cur["state"])
                improved = False

                # 1) Col swaps (45)
                cands = [make_10col_state(fk, [c2 if x == c1 else (c1 if x == c2 else x) for x in cp])
                         for c1, c2 in itertools.combinations(range(10), 2)]
                recs = eval_states(cands, f"{tr['id']}_col")
                better = [r for r in recs if d2_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
                if better:
                    cur = min(better, key=lambda r: r["score"]); steps += 1; improved = True
                    print(f"  [{steps:2d}] col_swap  -> {cur['hash'][:8]} D={cur['mem']['D']} M={cur['mem']['lower']}/{cur['mem']['guard']} B={cur['mem']['buckets']} 1x={cur['score']:.6f} ({cur['score']-hd_score:+.4f})", flush=True)
                    continue

                # 2) Root moves
                counts = [cp.count(c) for c in range(10)]
                cands = []
                for ri in range(18):
                    src = cp[ri]
                    if counts[src] < 2:
                        continue
                    for dst in range(10):
                        if dst == src:
                            continue
                        np_ = list(cp); np_[ri] = dst
                        nc = list(counts); nc[src] -= 1; nc[dst] += 1
                        if sum(x > 1 for x in nc) <= tr["max_r"]:
                            cands.append(make_10col_state(fk, np_))
                recs = eval_states(cands, f"{tr['id']}_rm")
                better = [r for r in recs if d2_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
                if better:
                    cur = min(better, key=lambda r: r["score"]); steps += 1; improved = True
                    print(f"  [{steps:2d}] root_move -> {cur['hash'][:8]} D={cur['mem']['D']} M={cur['mem']['lower']}/{cur['mem']['guard']} B={cur['mem']['buckets']} 1x={cur['score']:.6f} ({cur['score']-hd_score:+.4f})", flush=True)
                    continue

                # 3) D=2 onsets
                nxt = sweep_d2_onsets(cur, tr)
                if nxt is not None:
                    cur = nxt; steps += 1; improved = True
                    print(f"  [{steps:2d}] d2_onset  -> {cur['hash'][:8]} D={cur['mem']['D']} M={cur['mem']['lower']}/{cur['mem']['guard']} B={cur['mem']['buckets']} 1x={cur['score']:.6f} ({cur['score']-hd_score:+.4f}) | {describe_onsets(cur['state']['firstKeys'])}", flush=True)
                    continue

                # 4) Root swaps
                cands = []
                for i, j in itertools.combinations(range(18), 2):
                    if cp[i] == cp[j]:
                        continue
                    np_ = list(cp); np_[i], np_[j] = np_[j], np_[i]
                    cands.append(make_10col_state(fk, np_))
                recs = eval_states(cands, f"{tr['id']}_rs")
                better = [r for r in recs if d2_feasible(r, tr) and r["score"] < cur["score"] - 1e-9]
                if better:
                    cur = min(better, key=lambda r: r["score"]); steps += 1; improved = True
                    print(f"  [{steps:2d}] root_swap -> {cur['hash'][:8]} D={cur['mem']['D']} M={cur['mem']['lower']}/{cur['mem']['guard']} B={cur['mem']['buckets']} 1x={cur['score']:.6f} ({cur['score']-hd_score:+.4f})", flush=True)
                    continue

                if not improved:
                    e = cur["erg"]; m = cur["mem"]
                    print(
                        f"  >>> {tr['id']} CLOSED [C1] at {cur['hash'][:8]} D={m['D']} M={m['lower']}/{m['guard']} B={m['buckets']} "
                        f"1x={cur['score']:.6f} ({cur['score']-hd_score:+.4f}) 5x={cur['scenarios']['5']:.4f} "
                        f"RP4={100*e['rpPeak4']:.2f}% LP4={100*e['lpPeak4']:.2f}% LI4={100*e['liPeak4']:.2f}% RI4={100*e['riPeak4']:.2f}% "
                        f"(steps={steps}, evals={pool.eval_count}, elapsed={(time.monotonic()-began)/60:.1f}m)",
                        flush=True,
                    )
                    closed_d2[tr["id"]] = {
                        "track": tr,
                        "winner": cur,
                        "closureSteps": steps,
                        "closed1Hop": True,
                    }
                    break
    finally:
        pool.close()

    # Part C4: Latest Upstream v5 (a551021) Cross-Audit
    print("\n=== Part C4: Latest Upstream v5 (a551021) Cross-Audit ===", flush=True)
    pool_v5 = WorkerPool(n_workers=min(8, n_workers), motor_path=MOTOR_V5, error_path=ERROR_V5)
    try:
        hd_v5 = pool_v5.evaluate_state(hd_cfg["state"], req_id="hd_v5")
        hd_v5_score = hd_v5["score"]
        v5_items = [(tid, data["winner"]["state"]) for tid, data in closed_d2.items()]
        v5_res = pool_v5.evaluate_batch(v5_items)
        for (tid, _), vr in zip(v5_items, v5_res):
            closed_d2[tid]["v5"] = {
                "score": vr["score"],
                "deltaVsHuandao": vr["score"] - hd_v5_score,
                "scenarios": vr["scenarios"],
            }
    finally:
        pool_v5.close()

    print("\n" + "=" * 135, flush=True)
    print("BATCH C FINAL: 23x30 D=2 10-COLUMN [C1] FRONTIER (vs Production 冰雪鹮道, D=0, D=1)", flush=True)
    print("=" * 135, flush=True)
    for tid, data in closed_d2.items():
        w = data["winner"]; m = w["mem"]; e = w["erg"]; v5 = data["v5"]
        d1_tid = tid.replace("d2_", "d1_")
        d1_sc = d1_fr["tracks"][d1_tid]["winner"]["score"]
        print(
            f"{tid:17s} | {w['hash'][:8]} | D={m['D']} M={m['lower']:2d}/{m['guard']:2d} B={m['buckets']:3d} | "
            f"1x={w['score']:.6f} ({w['score']-hd_score:+8.4f}, vsD1={w['score']-d1_sc:+7.4f}) | 5x={w['scenarios']['5']:.4f} | "
            f"v5={v5['score']:.4f} ({v5['deltaVsHuandao']:+8.4f}) | LP4={100*e['lpPeak4']:5.2f}% RP4={100*e['rpPeak4']:5.2f}% "
            f"LI4={100*e['liPeak4']:5.2f}% RI4={100*e['riPeak4']:5.2f}% Home={100*e['homeQ5']:5.2f}% SFBc={100*e['sfbChar']:4.2f}% | {describe_onsets(w['state']['firstKeys'])}",
            flush=True,
        )

    out = {
        "schemaVersion": "samecol-2330-d2-ckt61-v7-v1",
        "date": "2026-12-24",
        "contract": d1_fr["contract"],
        "huandaoBaseline": d1_fr["huandaoBaseline"],
        "evalSummary": {
            "batchCEvals": pool.eval_count,
            "uniqueStates": len(cache),
            "batchCSeconds": time.monotonic() - began,
        },
        "tracks": closed_d2,
    }
    out_path = ROOT / "research/config/toned-2330-d2-samecol-ckt61-v7-frontier.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"\nSaved D=2 frontier JSON -> {out_path}", flush=True)

    for tid, data in closed_d2.items():
        w = data["winner"]; m = w["mem"]; e = w["erg"]
        print(f"\n[{tid}] {w['hash'][:8]} [C1] D={m['D']} M={m['lower']}/{m['guard']} (r={m['rules']}) B={m['buckets']} 1x={w['score']:.6f} ({w['score']-hd_score:+.4f}) 5x={w['scenarios']['5']:.4f} v5Δ={data['v5']['deltaVsHuandao']:+.4f}")
        print(f"  {describe_onsets(w['state']['firstKeys'])} | LP4={100*e['lpPeak4']:.2f}% RP4={100*e['rpPeak4']:.2f}% LI4={100*e['liPeak4']:.2f}% RI4={100*e['riPeak4']:.2f}% Home={100*e['homeQ5']:.2f}% SFBc={100*e['sfbChar']:.2f}%")
        print(format_layout_diagram(w["state"]))


if __name__ == "__main__":
    main()
