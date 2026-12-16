"""Export deduplicated Stage 6 M<=16/19 `qaz7` sibling portfolio bundle for independent JS verification,
and analyze multi-multiplier cognitive perturbation robustness (1x/2x/3x/5x, aux-only, sel-only, 6D grid).
"""
from __future__ import annotations

import itertools
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT))

from samecol_2126_common import KINDS, Toned2126Space

WEIGHTS = (1.0, 3.0, 1.0, 1.0)


def export_bundle() -> Path:
    space = Toned2126Space()
    main_bundle = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-finalists-bundle.json").read_text(encoding="utf8")
    )
    by_main = {c["id"]: c for c in main_bundle["candidates"]}

    s6 = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage6-m16-siblings.json").read_text(encoding="utf8")
    )
    by_track = {c["track"]: c for c in s6["siblings"]}

    # Ordered, non-redundant Stage 6 portfolio (baseline + M=16/19 anchor + 9 distinct Pareto siblings)
    selected_tracks = [
        ("m16_best_2x3x", "m16_2x3x_robust", "2x/3x cognitive-robust twin at M=16/19"),
        ("m16_home_fast", "m16_home_fast", "High-home (>35.19%) fast twin at M=16/19"),
        ("m16_mid_rp", "m16_mid_rp", "Balanced right-pinky (6.40%) & low-SFB brother at M=16/19"),
        ("m15_6single", "m15_6single_fast", "Ultra-low M=15/19 (6 single-root groups) fast brother"),
        ("d1_m15_g18", "d1_m15_g18", "Single-displacement D=1 & M=15/18 brother beating Huandao"),
        ("m15_low_rp", "m15_low_rp", "Ultra-low M=15/19 + rp=3.16% brother beating Huandao"),
        ("m16_strict_ergo_push", "m16_strict_all_ergo", "Strict all-5-ergo <= Huandao (rp=3.06%, mf=26.50%) at M=16/19"),
        ("m16_ultra_sfb_rp", "m16_ultra_sfb_rp", "Ultra-low SFB (4.67%) + rp=3.06% + strict all-5-ergo at M=16/19"),
        ("d0_zero_disp", "d0_m15_g17", "Zero ordinary displacement D=0 & M=15/17 boundary reference"),
    ]

    candidates = [
        by_main["baseline_huandao_ec60a3637a99"],
        by_main["qaz7_m16_zero1_5single"],
    ]
    seen_keys = {space.state_key(c["state"]) for c in candidates}

    for trk, role, desc in selected_tracks:
        item = by_track[trk]
        sk = space.state_key(item["state"])
        assert sk not in seen_keys, f"Duplicate state in track {trk}"
        seen_keys.add(sk)
        mem = item["memory"]
        assert mem["lower"] <= 16 and mem["guard"] <= 19 and mem["D"] <= 2, f"Budget violated in {trk}: {mem}"
        candidates.append({
            "id": f"qaz7_s6_{role}",
            "family": "qaz7",
            "role": role,
            "description": desc,
            "state": item["state"],
            "memory": mem,
            "metrics": item["metrics"],
            "summary": item["summary"],
        })

    out = {
        "version": "samecol-2126-stage6-m16-bundle-v1",
        "description": "Stage 6 deduplicated qaz7 (7-column, M<=16/19, D<=2) sibling portfolio + baseline Huandao + Stage 5 anchor",
        "candidates": candidates,
    }
    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage6-m16-bundle.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"Exported {len(candidates)} unique candidates to {out_path}")
    return out_path


def analyze_perturbations() -> None:
    ver_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage6-m16-js-verification.json"
    ver = json.loads(ver_path.read_text(encoding="utf8"))
    bundle = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage6-m16-bundle.json").read_text(encoding="utf8")
    )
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
        ("aux2x", (2, 2, 2, 1, 1, 1)),
        ("aux3x", (3, 3, 3, 1, 1, 1)),
        ("sel2x", (1, 1, 1, 2, 2, 2)),
        ("sel3x", (1, 1, 1, 3, 3, 3)),
    ]
    grid729 = list(itertools.product((1.0, 2.0, 3.0), repeat=6))

    results = ver["results"]
    base_tr = results[0]["tracksV52"]
    anchor_tr = results[1]["tracksV52"]
    base_grid = [score_vec(base_tr, g) for g in grid729]
    anchor_grid = [score_vec(anchor_tr, g) for g in grid729]

    print(
        f"\nJS Verification Summary: count={ver['verifiedCount']}, "
        f"maxScoreDiff={ver['maxScoreDiff']:.3e}, maxDoubleDiff={ver['maxDoubleDiff']:.3e}, "
        f"maxV51Diff={ver['maxV51Diff']:.3e}, maxErgoDiff={ver['maxErgoDiff']:.3e}"
    )
    print(
        f"\n{'ID':30s} {'M':5s} {'D':2s} {'1x':8s} {'2x':8s} {'3x':8s} {'5x':8s} "
        f"{'aux3x':8s} {'sel3x':8s} {'winH/729':9s} {'winA/729':9s} {'lp%':5s} {'rp%':5s} {'h%':5s} {'mf%':5s} {'sfb%':5s}"
    )
    out_rows = []
    for r in results:
        tr = r["tracksV52"]
        sc = {name: score_vec(tr, m) for name, m in scenarios}
        g_scores = [score_vec(tr, g) for g in grid729]
        win_h = sum(1 for a, b in zip(g_scores, base_grid) if a < b - 1e-12)
        win_a = sum(1 for a, b in zip(g_scores, anchor_grid) if a < b - 1e-12)
        mf = r.get("maxFingerPeak", bundle_by_id[r["id"]]["metrics"]["maxFingerPeak"])
        print(
            f"{r['id']:30s} {r['memoryLower']:2d}/{r['memoryGuard']:2d} {r['D']:2d} "
            f"{sc['1x']:8.4f} {sc['2x']:8.4f} {sc['3x']:8.4f} {sc['5x']:8.4f} "
            f"{sc['aux3x']:8.4f} {sc['sel3x']:8.4f} {win_h:4d}/729  {win_a:4d}/729  "
            f"{r['leftPinkyPeak']*100:5.2f} {r['rightPinkyPeak']*100:5.2f} "
            f"{r['minHome']*100:5.2f} {mf*100:5.2f} {r['charSFB']*100:5.2f}"
        )
        out_rows.append({
            "id": r["id"],
            "memoryLower": r["memoryLower"],
            "memoryGuard": r["memoryGuard"],
            "D": r["D"],
            "wy": r["wy"],
            "zero": r["zero"],
            "scores": sc,
            "winVsHuandao729": win_h,
            "winVsAnchor729": win_a,
            "ergo": {
                "leftPinkyPeak": r["leftPinkyPeak"],
                "rightPinkyPeak": r["rightPinkyPeak"],
                "minHome": r["minHome"],
                "maxFingerPeak": mf,
                "charSFB": r["charSFB"],
            },
        })

    out_p = ROOT / "research/notes/2026-12-01-samecol-2126-stage6-m16-perturbations.json"
    out_p.write_text(json.dumps({"rows": out_rows}, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"\nSaved perturbation analysis to {out_p}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--analyze":
        analyze_perturbations()
    else:
        export_bundle()
