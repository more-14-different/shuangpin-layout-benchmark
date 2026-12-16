"""Export deduplicated Stage 8 M=15/19 & 16/19 Right-Pinky Pareto Frontier bundle
for independent native JS verification and 6D 729-point perturbation audit."""
from __future__ import annotations

import itertools
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from samecol_2126_common import COLUMN_FAMILIES, KINDS, TONE_REGIONS, Toned2126Space

WEIGHTS = (1.0, 3.0, 1.0, 1.0)


def count_same_cols(state: dict, family: str | None) -> tuple[int, int]:
    gk = state["groupKeys"]
    r0, r1 = TONE_REGIONS[0], TONE_REGIONS[1]
    triples = [gk[0][g] + gk[1][g] + gk[2][g] for g in range(10)]
    if family:
        col_set = {"".join(c) for c in COLUMN_FAMILIES[family]}
        n3 = sum(t in col_set for t in triples)
        rest = [t for t in triples if t not in col_set]
        n2 = sum(r0.index(t[0]) == r1.index(t[1]) for t in rest)
        return n3, n2
    c_all = {"".join(c) for c in COLUMN_FAMILIES["qaz7"]} | {"".join(c) for c in COLUMN_FAMILIES["wsz7"]}
    n3 = sum(t in c_all for t in triples)
    n2 = sum(t not in c_all and r0.index(t[0]) == r1.index(t[1]) for t in triples)
    return n3, n2


def export_bundle() -> Path:
    space = Toned2126Space()
    main_b = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-finalists-bundle.json").read_text(encoding="utf8"))
    by_main = {c["id"]: c for c in main_b["candidates"]}
    s6_b = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-stage6-m16-bundle.json").read_text(encoding="utf8"))
    by_s6 = {c["id"]: c for c in s6_b["candidates"]}
    s8 = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-stage8-m15-rp-frontier.json").read_text(encoding="utf8"))
    by_s8 = {c["track"]: c for c in s8["candidates"]}

    candidates = [
        by_main["baseline_huandao_ec60a3637a99"],
        by_s6["qaz7_s6_m15_6single_fast"],
        by_s6["qaz7_s6_m16_mid_rp"],
        by_s6["qaz7_s6_m15_low_rp"],
    ]
    seen = {space.state_key(c["state"]) for c in candidates}

    add_list = [
        ("qaz7_m15_rp64", "s8_qaz7_m15_rp64", "qaz7", "7-col M=15/19 rp=6.40% (zh->P, sh->K)"),
        ("vsplit6_m15_rp64", "s8_vsplit6_m15_rp64", "vsplit6", "6-col M=15/19 rp=6.40% (2x/3x beats m15_6single_fast)"),
        ("qaz7_m15_rp34", "s8_qaz7_m15_rp34", "qaz7", "7-col M=15/19 rp=3.40% (k->P, s->C; faster than m15_low_rp)"),
        ("vsplit6_m16_rp50", "s8_vsplit6_m16_rp50", "vsplit6", "6-col M=16/19 rp=3.06% (3x beats Huandao)"),
        ("vsplit6_m15_rp50", "s8_vsplit6_m15_rp50", "vsplit6", "6-col M=15/19 rp=3.06%"),
    ]
    for trk, cid, fam, desc in add_list:
        it = by_s8[trk]
        sk = space.state_key(it["state"])
        assert sk not in seen, f"Duplicate: {cid}"
        seen.add(sk)
        candidates.append({
            "id": cid,
            "family": fam,
            "role": trk,
            "description": desc,
            "state": it["state"],
            "memory": it["memory"],
            "metrics": it["metrics"],
            "summary": it["summary"],
        })

    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage8-m15-rp-bundle.json"
    out_path.write_text(json.dumps({"version": "samecol-2126-stage8-m15-rp-bundle-v1", "candidates": candidates}, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"Exported {len(candidates)} unique Stage 8 candidates to {out_path}")
    return out_path


def analyze() -> None:
    ver = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-stage8-m15-rp-js-verification.json").read_text(encoding="utf8"))
    bundle = json.loads((ROOT / "research/notes/2026-12-01-samecol-2126-stage8-m15-rp-bundle.json").read_text(encoding="utf8"))
    by_id = {c["id"]: c for c in bundle["candidates"]}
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
            p += WEIGHTS[i] * ((track_eff(tracks[k], *mults) / track_eff(ref[k], *mults)) ** 4)
        return 10.0 * ((p / 6.0) ** 0.25)

    scenarios = [("1x", (1, 1, 1, 1, 1, 1)), ("2x", (2, 2, 2, 2, 2, 2)), ("3x", (3, 3, 3, 3, 3, 3)), ("5x", (5, 5, 5, 5, 5, 5))]
    grid729 = list(itertools.product((1.0, 2.0, 3.0), repeat=6))
    base_grid = [score_vec(ver["results"][0]["tracksV52"], g) for g in grid729]

    print(
        f"\nJS Verification: count={ver['verifiedCount']}, maxScoreDiff={ver['maxScoreDiff']:.3e}, "
        f"maxDoubleDiff={ver['maxDoubleDiff']:.3e}, maxV51Diff={ver['maxV51Diff']:.3e}, maxErgoDiff={ver['maxErgoDiff']:.3e}"
    )
    print(f"\n{'ID':30s} {'Cols':6s} {'M':5s} {'1x':8s} {'2x':8s} {'3x':8s} {'5x':8s} {'winH/729':9s} {'lp%':5s} {'rp%':5s} {'h%':5s} {'mf%':5s} {'sfb%':5s}")
    rows = []
    for r in ver["results"]:
        b = by_id[r["id"]]
        n3, n2 = count_same_cols(b["state"], b.get("family"))
        tr = r["tracksV52"]
        sc = {k: score_vec(tr, m) for k, m in scenarios}
        gs = [score_vec(tr, g) for g in grid729]
        win_h = sum(1 for a, c in zip(gs, base_grid) if a < c - 1e-12)
        mf = b["metrics"]["maxFingerPeak"]
        print(
            f"{r['id']:30s} {n3}c+{n2}r {r['memoryLower']:2d}/{r['memoryGuard']:2d} "
            f"{sc['1x']:8.4f} {sc['2x']:8.4f} {sc['3x']:8.4f} {sc['5x']:8.4f} {win_h:4d}/729  "
            f"{r['leftPinkyPeak']*100:5.2f} {r['rightPinkyPeak']*100:5.2f} {r['minHome']*100:5.2f} {mf*100:5.2f} {r['charSFB']*100:5.2f}"
        )
        rows.append({"id": r["id"], "cols3Row": n3, "extra2Row": n2, "memoryLower": r["memoryLower"], "memoryGuard": r["memoryGuard"], "scores": sc, "winVsHuandao729": win_h, "ergo": {"lp": r["leftPinkyPeak"], "rp": r["rightPinkyPeak"], "home": r["minHome"], "mf": mf, "sfb": r["charSFB"]}})
    (ROOT / "research/notes/2026-12-01-samecol-2126-stage8-m15-rp-perturbations.json").write_text(json.dumps({"rows": rows}, ensure_ascii=False, indent=2), encoding="utf8")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--analyze":
        analyze()
    else:
        export_bundle()
