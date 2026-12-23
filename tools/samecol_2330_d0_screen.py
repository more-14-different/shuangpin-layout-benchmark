"""Stage 1: Systematic screening of D=0 (wy=0, carriers=1) initial assignments (zh, ch, sh, AEO)
for 23x30 toned same-column-same-rhyme (10 full columns QAZ..P;/).

Evaluates diverse combinations across all ergonomic tiers:
  - rp35 (RP4 <= 3.5%, matching/beating Huandao 3.32%)
  - rp45 (RP4 <= 4.5%)
  - rp55 (RP4 <= 5.5%)
  - rp75 (RP4 <= 7.5%)
  - unrestricted (pure speed ceiling)
Also checks LP4, LI4, RI4, MaxF4, HomeQ5, SFBc, and occupied buckets B.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2330_common import (
    CACHE,
    COLUMNS_10,
    INITIAL_KEYS_23,
    ROOT_IDX,
    ROOTS_18,
    WorkerPool,
    build_d0_first_keys,
    columns_to_group_keys,
    memory_2330,
)

# Balanced 10-column neutral probe partition with `er` isolated on P;/ (col 9)
# so P;/ final load is minimal (~0.2%) during initial-key screening:
# col 0 QAZ: ou
# col 1 WSX: ao, v
# col 2 EDC: ang, ai
# col 3 RFV: i
# col 4 TGB: e, ei
# col 5 YHN: u
# col 6 UJM: an
# col 7 IK,: en, n, o
# col 8 OL.: a, ong, eng, ng
# col 9 P;/: er
PROBE_GROUPS_10 = [
    ["ou"],
    ["ao", "v"],
    ["ang", "ai"],
    ["i"],
    ["e", "ei"],
    ["u"],
    ["an"],
    ["en", "n", "o"],
    ["a", "ong", "eng", "ng"],
    ["er"],
]


def groups_to_partition(groups: list[list[str]]) -> list[int]:
    part = [-1] * 18
    for g, rs in enumerate(groups):
        for r in rs:
            part[ROOT_IDX[r]] = g
    assert all(x >= 0 for x in part)
    return part


def main():
    began = time.monotonic()
    n_workers = min(12, max(4, (os.cpu_count() or 8) - 2))
    print(f"Starting Stage 1 D=0 initial screen with {n_workers} workers...", flush=True)

    gk10 = columns_to_group_keys(COLUMNS_10)
    probe_part = groups_to_partition(PROBE_GROUPS_10)

    # Load Huandao baseline for reference
    hd_cfg = json.loads((ROOT / "research/config/toned-2126-qaz7-m15-er.json").read_text(encoding="utf8"))

    pool = WorkerPool(n_workers=n_workers)
    try:
        hd_res = pool.evaluate_state(hd_cfg["state"], req_id="huandao_base")
        hd_score = hd_res["score"]
        hd_erg = hd_res["ergonomics"]
        print(
            f"Huandao baseline: 1x={hd_score:.6f} 5x={hd_res['scenarios']['5']:.6f} "
            f"LP4={100*hd_erg['lpPeak4']:.2f}% RP4={100*hd_erg['rpPeak4']:.2f}% "
            f"LI4={100*hd_erg['liPeak4']:.2f}% RI4={100*hd_erg['riPeak4']:.2f}%",
            flush=True,
        )

        # Phase 1A: single-atom coordinate sweep (4 * 23 = 92 evals) from anchor (zh=K, ch=V, sh=S, aeo=/)
        anchor = {"zh": "K", "ch": "V", "sh": "S", "aeo": "/"}
        sweep_items = []
        sweep_meta = []
        for atom in ("zh", "ch", "sh", "aeo"):
            for k in INITIAL_KEYS_23:
                cfg = dict(anchor)
                cfg[atom] = k
                st = {
                    "firstKeys": build_d0_first_keys(cfg["zh"], cfg["ch"], cfg["sh"], cfg["aeo"]),
                    "groupKeys": gk10,
                    "partition": probe_part,
                }
                cid = f"sw_{atom}_{k}"
                sweep_items.append((cid, st))
                sweep_meta.append((atom, k, cfg))

        sweep_res = pool.evaluate_batch(sweep_items)
        top_keys: dict[str, list[str]] = {}
        print("\n=== Phase 1A: Single-atom sensitivity (anchor zh=K ch=V sh=S aeo=/) ===", flush=True)
        for atom in ("zh", "ch", "sh", "aeo"):
            rows = []
            for (a, k, _), r in zip(sweep_meta, sweep_res):
                if a == atom:
                    e = r["ergonomics"]
                    rows.append((r["score"], k, e["rpPeak4"], e["lpPeak4"], e["liPeak4"], e["riPeak4"]))
            rows.sort()
            top_keys[atom] = [k for _, k, *_ in rows[:10]]
            summary = " | ".join(
                f"{k}:{sc:.4f}(RP{100*rp:.1f})" for sc, k, rp, lp, li, ri in rows[:8]
            )
            print(f"  {atom:3s}: {summary}", flush=True)

        # Phase 1B: Structured combinatorial matrix across ergonomic regimes
        # Curate candidate key pools per atom (combining top sweep keys + structural free/low-freq keys)
        zh_pool = list(dict.fromkeys(top_keys["zh"][:7] + ["V", ";", "/", "K", "Z", "C", "R", "S", "P", "N"]))
        ch_pool = list(dict.fromkeys(top_keys["ch"][:7] + ["V", ";", "/", "C", "K", "R", "S", "Q", "Z", "X"]))
        sh_pool = list(dict.fromkeys(top_keys["sh"][:7] + ["V", ";", "/", "S", "K", "C", "R", "P", "X", "Z"]))
        aeo_pool = list(dict.fromkeys(top_keys["aeo"][:6] + ["/", ";", "V", "R", "C", "Q", "K", "X", "Z"]))

        combos: dict[tuple[str, str, str, str], str] = {}

        # Regime A: Zero right-pinky initials (no ; or / in zh/ch/sh/aeo) — pure 21-init + 30-final check
        for zh in ["V", "K", "R", "C", "Z", "S", "N"]:
            for ch in ["V", "C", "R", "K", "Q", "X", "Z"]:
                for sh in ["V", "S", "K", "C", "R", "X"]:
                    if len({zh, ch, sh}) < 3:
                        continue
                    for aeo in ["R", "C", "Q", "V", "X"]:
                        if aeo in (zh, sh):
                            continue
                        combos[(zh, ch, sh, aeo)] = "regA_noRPinit"

        # Regime B: Ultra-low RP (AEO on ; or /, NO zh/ch/sh on ; or /)
        for aeo in [";", "/"]:
            for zh in ["V", "K", "R", "C", "Z", "S", "N", "W", "Q"]:
                for ch in ["V", "C", "R", "K", "Q", "X", "Z", "F", "W"]:
                    for sh in ["V", "S", "K", "C", "R", "X", "Z"]:
                        if len({zh, ch, sh}) < 3:
                            continue
                        if zh == "V" or ch == "V" or sh == "V":
                            combos[(zh, ch, sh, aeo)] = "regB_aeoRP"

        # Regime C: Balanced RP (ch on ; or /, optional AEO on the other or natural)
        for ch in [";", "/"]:
            other = "/" if ch == ";" else ";"
            for aeo in [other, "R", "C", "V", "Q", "X", "K"]:
                for zh in ["V", "K", "R", "C", "Z", "S", "N", "Q"]:
                    for sh in ["V", "S", "K", "C", "R", "X", "Z"]:
                        if len({zh, ch, sh}) < 3:
                            continue
                        if aeo in (zh, sh):
                            continue
                        if zh == "V" or sh == "V" or aeo == other:
                            combos[(zh, ch, sh, aeo)] = "regC_chRP"

        # Regime D: Relaxed RP (zh or sh on ; or /, using 2 or 3 free keys {V, ;, /})
        for zh in [";", "/", "V", "K", "S", "C", "R"]:
            for ch in [";", "/", "V", "C", "R", "K", "Q"]:
                for sh in [";", "/", "V", "S", "K", "C", "R"]:
                    if len({zh, ch, sh}) < 3:
                        continue
                    if not ({zh, ch, sh} & {";", "/"}):
                        continue
                    if not (zh in {";", "/"} or sh in {";", "/"}):
                        continue
                    for aeo in ["/", ";", "V", "R", "C", "Q", "K"]:
                        if aeo in (zh, ch, sh):
                            continue
                        # Require at least 2 of the 3 free keys {V,;,/} to be used
                        if len({zh, ch, sh, aeo} & {"V", ";", "/"}) >= 2:
                            combos[(zh, ch, sh, aeo)] = "regD_zhshRP"

        print(f"\nPhase 1B: Screening {len(combos)} distinct D=0 (zh,ch,sh,aeo) combinations...", flush=True)
        # Cap to a manageable diverse set if > 900 by prioritizing distinct free-key usage & top sweep keys
        all_keys_list = list(combos.items())
        if len(all_keys_list) > 900:
            rank_zh = {k: i for i, k in enumerate(zh_pool)}
            rank_ch = {k: i for i, k in enumerate(ch_pool)}
            rank_sh = {k: i for i, k in enumerate(sh_pool)}
            rank_aeo = {k: i for i, k in enumerate(aeo_pool)}

            def prio(item):
                (z, c, s, a), reg = item
                return (
                    rank_zh.get(z, 20) + rank_ch.get(c, 20) + rank_sh.get(s, 20) + rank_aeo.get(a, 20),
                    reg,
                )

            by_reg: dict[str, list] = {}
            for item in all_keys_list:
                by_reg.setdefault(item[1], []).append(item)
            picked = []
            quotas = {"regA_noRPinit": 120, "regB_aeoRP": 260, "regC_chRP": 260, "regD_zhshRP": 260}
            for reg, q in quotas.items():
                arr = sorted(by_reg.get(reg, []), key=prio)
                picked.extend(arr[:q])
            all_keys_list = picked
            print(f"  Trimmed to {len(all_keys_list)} highest-priority diverse combinations.", flush=True)

        items = []
        for idx, ((z, c, s, a), reg) in enumerate(all_keys_list):
            st = {
                "firstKeys": build_d0_first_keys(z, c, s, a),
                "groupKeys": gk10,
                "partition": probe_part,
            }
            items.append((f"c{idx}_{z}_{c}_{s}_{a}", st))

        results = pool.evaluate_batch(items)
        records = []
        for ((z, c, s, a), reg), (_, st), res in zip(all_keys_list, items, results):
            e = res["ergonomics"]
            m = memory_2330(st)
            records.append({
                "zh": z, "ch": c, "sh": s, "aeo": a, "regime": reg,
                "score": res["score"],
                "scenarios": res["scenarios"],
                "buckets": m["buckets"],
                "lp4": e["lpPeak4"],
                "rp4": e["rpPeak4"],
                "li4": e["liPeak4"],
                "ri4": e["riPeak4"],
                "maxF4": e["maxFingerPeak4"],
                "lpQ5": e["lpQ5"],
                "rpQ5": e["rpQ5"],
                "homeQ5": e["homeQ5"],
                "sfbChar": e["sfbChar"],
                "keyP_Q5": e["keyP_Q5"],
                "keySemi_Q5": e["keySemi_Q5"],
                "keySlash_Q5": e["keySlash_Q5"],
            })

        tiers = [
            ("rp35 (RP4<=3.5%)", lambda r: r["rp4"] <= 0.035),
            ("rp45 (RP4<=4.5%)", lambda r: r["rp4"] <= 0.045),
            ("rp55 (RP4<=5.5%)", lambda r: r["rp4"] <= 0.055),
            ("rp75 (RP4<=7.5%)", lambda r: r["rp4"] <= 0.075),
            ("unrestricted", lambda r: True),
        ]
        summary_out = {
            "huandaoBaseline": {
                "score": hd_score,
                "scenarios": hd_res["scenarios"],
                "ergonomics": hd_erg,
            },
            "evalCount": pool.eval_count,
            "seconds": time.monotonic() - began,
            "records": sorted(records, key=lambda r: r["score"]),
        }
        out_path = CACHE / "stage1_d0_screen.json"
        out_path.write_text(json.dumps(summary_out, ensure_ascii=False, indent=2), encoding="utf8")

        print(f"\n=== Stage 1 Top D=0 Initials by RP4 Tier (probe partition, {pool.eval_count} evals in {time.monotonic()-began:.1f}s) ===", flush=True)
        for label, pred in tiers:
            sub = sorted([r for r in records if pred(r)], key=lambda r: r["score"])
            print(f"\n--- {label} (count={len(sub)}) ---", flush=True)
            for r in sub[:8]:
                print(
                    f"  zh={r['zh']} ch={r['ch']} sh={r['sh']} AEO={r['aeo']} [{r['regime']:13s}] "
                    f"1x={r['score']:.6f} ({r['score']-hd_score:+.4f}) 5x={r['scenarios']['5']:.4f} "
                    f"B={r['buckets']} LP4={100*r['lp4']:.2f}% RP4={100*r['rp4']:.2f}% "
                    f"LI4={100*r['li4']:.2f}% RI4={100*r['ri4']:.2f}% SFBc={100*r['sfbChar']:.2f}%",
                    flush=True,
                )
    finally:
        pool.close()


if __name__ == "__main__":
    main()
