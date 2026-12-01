"""Export deduplicated Stage 7 Low-Right-Pinky (rp <= 5.0946%) portfolio bundle (including unified-AEO
M=17/19 twins!) for independent native JS verification and full 1x/2x/3x/5x + 6D 729-point audit.
"""
from __future__ import annotations

import copy
import itertools
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from samecol_2126_common import COLUMN_FAMILIES, FIRST_KEYS, KINDS, TONE_REGIONS, Toned2126Space
from samecol_2126_engines import FastCpu2126Scorer, set_below_normal_priority
from samecol_2126_stage6_m16_siblings import eval_one_enriched

WEIGHTS = (1.0, 3.0, 1.0, 1.0)


def count_same_cols(state: dict, family: str | None) -> tuple[int, int, list[str]]:
    gk = state["groupKeys"]
    r0, r1 = TONE_REGIONS[0], TONE_REGIONS[1]
    triples = [gk[0][g] + gk[1][g] + gk[2][g] for g in range(10)]
    if family:
        col_set = {"".join(c) for c in COLUMN_FAMILIES[family]}
        n3 = sum(t in col_set for t in triples)
        rest = [t for t in triples if t not in col_set]
        n2_extra = sum(r0.index(t[0]) == r1.index(t[1]) for t in rest)
        return n3, n2_extra, rest
    # Baseline: check against both qaz7 and wsz7 physical columns
    c_all = {"".join(c) for c in COLUMN_FAMILIES["qaz7"]} | {"".join(c) for c in COLUMN_FAMILIES["wsz7"]}
    n3 = sum(t in c_all for t in triples)
    n2_extra = sum(t not in c_all and r0.index(t[0]) == r1.index(t[1]) for t in triples)
    return n3, n2_extra, triples


def unify_aeo_best(space: Toned2126Space, cpu: FastCpu2126Scorer, state: dict, rp_lim: float) -> tuple[dict, dict, dict]:
    best = None
    for k in FIRST_KEYS:
        st = copy.deepcopy(state)
        for ai in space.aeo_indices:
            st["firstKeys"][ai] = k
        m = eval_one_enriched(space, cpu, st)
        if m["rightPinkyPeak"] <= rp_lim + 1e-6:
            sc = m["cktV52"]
            if best is None or sc < best[0]:
                best = (sc, st, space.memory(st), m)
    assert best is not None
    return best[1], best[2], best[3]


def export_bundle() -> Path:
    set_below_normal_priority()
    space = Toned2126Space()
    cpu = FastCpu2126Scorer(n_threads=10)

    main_b = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-finalists-bundle.json").read_text(encoding="utf8"))
    by_main = {c["id"]: c for c in main_b["candidates"]}
    s6_b = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-stage6-m16-bundle.json").read_text(encoding="utf8"))
    by_s6 = {c["id"]: c for c in s6_b["candidates"]}
    s7 = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-stage7-low-rp.json").read_text(encoding="utf8"))
    by_s7 = {c["track"]: c for c in s7["candidates"]}

    base_item = by_main["baseline_huandao_ec60a3637a99"]
    rp_lim = base_item["metrics"]["rightPinkyPeak"]

    candidates = [
        base_item,
        by_s6["qaz7_s6_m15_low_rp"],
    ]
    seen_keys = {space.state_key(c["state"]) for c in candidates}

    def add_cand(cid: str, fam: str, role: str, desc: str, st: dict, mem: dict, met: dict):
        sk = space.state_key(st)
        assert sk not in seen_keys, f"Duplicate state: {cid}"
        seen_keys.add(sk)
        assert met["rightPinkyPeak"] <= rp_lim + 1e-6, f"rp too high for {cid}: {met['rightPinkyPeak']}"
        assert mem["lower"] <= 18 and mem["guard"] <= 21 and mem["D"] <= 2, f"mem invalid for {cid}: {mem}"
        candidates.append({
            "id": cid,
            "family": fam,
            "role": role,
            "description": desc,
            "state": st,
            "memory": mem,
            "metrics": met,
            "summary": space.format_layout_summary(st),
        })

    # 1. qaz7 M=16/19 2x/3x improved brother
    it = by_s7["qaz7_m16_lowrp_1x2x3x"]
    add_cand("s7_qaz7_m16_lowrp_2x3x", "qaz7", "m16_lowrp_2x3x", "7-col M=16/19 rp=3.17% 2x/3x-optimized brother", it["state"], it["memory"], it["metrics"])

    # 2. qaz7 M=18/20 fastest low-rp (1x=8.6237, 2x=8.2227, 3x=7.9521) + its unified M=17/19 twin!
    it = by_s7["qaz7_m18_lowrp_1x"]
    add_cand("s7_qaz7_m18_lowrp_fast", "qaz7", "m18_lowrp_fast", "7-col M=18/20 rp=3.44% fastest low-rp (beats Huandao 1x/2x/3x)", it["state"], it["memory"], it["metrics"])
    ust, umem, umet = unify_aeo_best(space, cpu, it["state"], rp_lim)
    add_cand("s7_qaz7_m17_lowrp_fast", "qaz7", "m17_lowrp_fast", "7-col M=17/19 zero=1 rp=3.44% fast low-rp (beats Huandao 1x/2x/3x)", ust, umem, umet)

    # 3. qaz7 M=18/20 ALL-5-ERGO unicorn + its unified M=17/19 unicorn twin!!
    it = by_s7["qaz7_m18_lowrp_all_ergo"]
    add_cand("s7_qaz7_m18_all_ergo_win", "qaz7", "m18_all_ergo_win", "7-col M=18/20 rp=3.16% sfb=4.67% beats Huandao on 1x/2x/3x/v51 & ALL 5 ergo", it["state"], it["memory"], it["metrics"])
    ust, umem, umet = unify_aeo_best(space, cpu, it["state"], rp_lim)
    add_cand("s7_qaz7_m17_all_ergo_win", "qaz7", "m17_all_ergo_win", "7-col M=17/19 zero=1 rp=3.16% sfb=4.70% beats Huandao on 1x/2x/3x/v51/M & ALL 5 ergo", ust, umem, umet)

    # 4. vsplit6 M=18/20 & M=17/19 2x/3x monster
    it = by_s7["vsplit6_m18_lowrp_all"]
    add_cand("s7_vsplit6_m18_lowrp_2x3x", "vsplit6", "vsplit6_m18_lowrp", "6-col M=18/20 rp=3.55% 2x/3x monster (2x=8.2174, 3x=7.9354)", it["state"], it["memory"], it["metrics"])
    ust, umem, umet = unify_aeo_best(space, cpu, it["state"], rp_lim)
    add_cand("s7_vsplit6_m17_lowrp_2x3x", "vsplit6", "vsplit6_m17_lowrp", "6-col M=17/19 zero=1 rp=3.55% 2x/3x monster (2x=8.2183, 3x=7.9359)", ust, umem, umet)

    # 5. wsz7 M=18/19 low-rp
    it = by_s7["wsz7_m18_lowrp_all"]
    add_cand("s7_wsz7_m18_lowrp", "wsz7", "wsz7_m18_lowrp", "7-col wsz7 M=18/19 rp=4.56% strong 2x/3x", it["state"], it["memory"], it["metrics"])

    # 6. wsz4 M=18/20 all-ergo low-rp
    it = by_s7["wsz4_m18_lowrp_all"]
    add_cand("s7_wsz4_m18_all_ergo", "wsz4", "wsz4_m18_all_ergo", "4-col wsz4 M=18/20 lp=8.49% rp=3.87% sfb=3.99% all-5-ergo", it["state"], it["memory"], it["metrics"])

    out = {
        "version": "samecol-2126-stage7-low-rp-bundle-v1",
        "description": "Stage 7 Low-Right-Pinky (rp <= 5.0946%) portfolio across 4-7 columns and M=15/19..18/20",
        "candidates": candidates,
    }
    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage7-low-rp-bundle.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"Exported {len(candidates)} unique low-rp candidates to {out_path}")
    return out_path


def analyze_perturbations() -> None:
    ver_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage7-low-rp-js-verification.json"
    ver = json.loads(ver_path.read_text(encoding="utf8"))
    bundle = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-stage7-low-rp-bundle.json").read_text(encoding="utf8"))
    bundle_by_id = {c["id"]: c for c in bundle["candidates"]}
    pub = json.loads((ROOT / "research/notes/2026-11-18-ckt-v52-all-schemes.json").read_text(encoding="utf8"))
    ref = pub["references"]["v52"]["keytao"]

    def track_eff(tr: dict, m_a1: float, m_a2: float, m_a3: float, m_sel: float, m_rej: float, m_pg: float) -> float:
        return (
            tr["motorUpperMs"]
            + 300.0 * m_a1 * tr["firstAuxRate"]
            + 300.0 * m_a2 * tr["secondAuxRate"]
            + 300.0 * m_a3 * tr.get("thirdAuxRate", 0.0)
            + 600.0 * m_sel * tr["selectionRate"]
            + 50.0 * m_rej * tr["meanRejectedCandidates"]
            + 300.0 * m_pg * tr["meanPageActions"]
        )

    def score_vec(tracks: dict, mults: tuple[float, float, float, float, float, float]) -> float:
        p = 0.0
        for i, k in enumerate(KINDS):
            e = track_eff(tracks[k], *mults)
            r = track_eff(ref[k], *mults)
            p += WEIGHTS[i] * ((e / r) ** 4)
        return 10.0 * ((p / 6.0) ** 0.25)

    scenarios = [
        ("1x", (1, 1, 1, 1, 1, 1)),
        ("2x", (2, 2, 2, 2, 2, 2)),
        ("3x", (3, 3, 3, 3, 3, 3)),
        ("5x", (5, 5, 5, 5, 5, 5)),
        ("aux3x", (3, 3, 3, 1, 1, 1)),
        ("sel3x", (1, 1, 1, 3, 3, 3)),
    ]
    grid729 = list(itertools.product((1.0, 2.0, 3.0), repeat=6))

    results = ver["results"]
    base_tr = results[0]["tracksV52"]
    m15_tr = results[1]["tracksV52"]
    base_grid = [score_vec(base_tr, g) for g in grid729]
    m15_grid = [score_vec(m15_tr, g) for g in grid729]

    print(
        f"\nJS Verification Summary: count={ver['verifiedCount']}, "
        f"maxScoreDiff={ver['maxScoreDiff']:.3e}, maxDoubleDiff={ver['maxDoubleDiff']:.3e}, "
        f"maxV51Diff={ver['maxV51Diff']:.3e}, maxErgoDiff={ver['maxErgoDiff']:.3e}"
    )
    print(
        f"\n{'ID':30s} {'Cols':7s} {'M':5s} {'1x':8s} {'2x':8s} {'3x':8s} {'5x':8s} "
        f"{'winH/729':9s} {'winM15':9s} {'lp%':5s} {'rp%':5s} {'h%':5s} {'mf%':5s} {'sfb%':5s}"
    )
    out_rows = []
    for r in results:
        bitem = bundle_by_id[r["id"]]
        n3, n2, rest = count_same_cols(bitem["state"], bitem.get("family"))
        tr = r["tracksV52"]
        sc = {name: score_vec(tr, m) for name, m in scenarios}
        g_scores = [score_vec(tr, g) for g in grid729]
        win_h = sum(1 for a, b in zip(g_scores, base_grid) if a < b - 1e-12)
        win_m15 = sum(1 for a, b in zip(g_scores, m15_grid) if a < b - 1e-12)
        mf = bitem["metrics"]["maxFingerPeak"]
        print(
            f"{r['id']:30s} {n3}c+{n2}r  {r['memoryLower']:2d}/{r['memoryGuard']:2d} "
            f"{sc['1x']:8.4f} {sc['2x']:8.4f} {sc['3x']:8.4f} {sc['5x']:8.4f} "
            f"{win_h:4d}/729  {win_m15:4d}/729  "
            f"{r['leftPinkyPeak']*100:5.2f} {r['rightPinkyPeak']*100:5.2f} "
            f"{r['minHome']*100:5.2f} {mf*100:5.2f} {r['charSFB']*100:5.2f}"
        )
        out_rows.append({
            "id": r["id"],
            "family": bitem.get("family"),
            "cols3Row": n3,
            "extra2Row": n2,
            "restTriples": rest if bitem.get("family") else [],
            "memoryLower": r["memoryLower"],
            "memoryGuard": r["memoryGuard"],
            "D": r["D"],
            "wy": r["wy"],
            "zero": r["zero"],
            "cktV51": r["cktV51"],
            "scores": sc,
            "winVsHuandao729": win_h,
            "winVsM15LowRp729": win_m15,
            "ergo": {
                "leftPinkyPeak": r["leftPinkyPeak"],
                "rightPinkyPeak": r["rightPinkyPeak"],
                "minHome": r["minHome"],
                "maxFingerPeak": mf,
                "charSFB": r["charSFB"],
            },
        })

    out_p = ROOT / "research/notes/2026-12-01-samecol-2126-stage7-low-rp-perturbations.json"
    out_p.write_text(json.dumps({"rows": out_rows}, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"\nSaved Stage 7 perturbation analysis to {out_p}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--analyze":
        analyze_perturbations()
    else:
        export_bundle()
