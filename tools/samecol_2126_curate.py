"""Consolidate Stages 0-8 into a single curated, zero-redundancy database of worth-keeping
21x26 same-column-same-rhyme schemes, verify all entries independently in native JS, and
generate the unified 6D perturbation & same-column audit."""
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


def count_same_cols(state: dict, family: str | None) -> tuple[int, int, list[str]]:
    gk = state["groupKeys"]
    r0, r1 = TONE_REGIONS[0], TONE_REGIONS[1]
    triples = [gk[0][g] + gk[1][g] + gk[2][g] for g in range(10)]
    if family:
        col_set = {"".join(c) for c in COLUMN_FAMILIES[family]}
        n3 = sum(t in col_set for t in triples)
        rest = [t for t in triples if t not in col_set]
        n2 = sum(r0.index(t[0]) == r1.index(t[1]) for t in rest)
        return n3, n2, rest
    c_all = {"".join(c) for c in COLUMN_FAMILIES["qaz7"]} | {"".join(c) for c in COLUMN_FAMILIES["wsz7"]}
    n3 = sum(t in c_all for t in triples)
    n2 = sum(t not in c_all and r0.index(t[0]) == r1.index(t[1]) for t in triples)
    return n3, n2, []


def build_curated() -> Path:
    space = Toned2126Space()
    notes = ROOT / "research/notes"

    # Load all existing verified bundles before cleaning up intermediate files
    b_main = {c["id"]: c for c in json.loads((notes / "2026-12-01-samecol-2126-finalists-bundle.json").read_text(encoding="utf8"))["candidates"]}
    b_s6 = {c["id"]: c for c in json.loads((notes / "2026-12-01-samecol-2126-stage6-m16-bundle.json").read_text(encoding="utf8"))["candidates"]}
    b_s7 = {c["id"]: c for c in json.loads((notes / "2026-12-01-samecol-2126-stage7-low-rp-bundle.json").read_text(encoding="utf8"))["candidates"]}
    b_s8 = {c["id"]: c for c in json.loads((notes / "2026-12-01-samecol-2126-stage8-m15-rp-bundle.json").read_text(encoding="utf8"))["candidates"]}

    pool = {}
    for d in (b_main, b_s6, b_s7, b_s8):
        pool.update(d)

    # Strictly curated, non-dominated portfolio (1 baseline + 18 worth-keeping schemes = 19 total)
    keep_spec = [
        ("baseline_huandao_ec60a3637a99", "baseline", "生产基准：冰雪鹮道（T2126-V52-M4-ec60a3637a99，0 列，M=18/21）"),
        ("qaz7_best_v52", "speed_champion", "全场绝对 1x 冠军（7 列 qaz7，M=18/19，1x=8.5608，领先鹮道 -0.0801）"),
        ("vsplit6_best_v52", "speed_champion", "全场绝对 2x/3x 抗扰动冠军（6 列 vsplit6，M=18/19，2x=8.1601，3x=7.8801）"),
        ("wsz7_best_v52", "speed_champion", "wsz7 7 列冠军（7 列 wsz7，M=18/19，1x=8.5852，sfb=4.88%，mf=26.84%）"),
        ("wsz4_best_v52", "speed_champion", "4 列极速冠军（4 列 wsz4，M=18/19，1x=8.5736，sfb=4.55%，mf=26.83%）"),
        ("qaz7_m17_zero2_dbl", "speed_champion", "7 列 M=17/20 双倍成本精修代表（7 列 qaz7，2x=8.1626，3x=7.8909）"),
        ("qaz7_m16_zero1_5single", "m16_family", "M=16/19（5 单根）1x 极速王（7 列+2 上中，1x=8.5667）"),
        ("qaz7_s6_m16_2x3x_robust", "m16_family", "M=16/19（5 单根）2x/3x/5x 抗扰动兄弟（er 移入 QAZ，2x=8.1644，3x=7.8918）"),
        ("qaz7_s6_m16_home_fast", "m16_family", "M=16/19（5 单根）高中排速打孪生（k->S, p->C，home=35.30% 胜鹮道，lp=9.99%）"),
        ("qaz7_s6_m16_mid_rp", "m16_family", "M=16/19（5 单根）降右小指平衡王（zh->P, sh->K，rp=6.40%，1x=8.5886，2x=8.1854）"),
        ("qaz7_s6_m15_6single_fast", "m15_ultra_low", "M=15/19（6 单根）极限速度王（7 列+2 上中，1x=8.5889，home=35.31%，729/729 全胜）"),
        ("s8_qaz7_m15_rp64", "m15_ultra_low", "M=15/19（6 单根）7 列降右小指版（rp=6.40%，1x=8.6144，2x=8.2179，729/729 全胜）"),
        ("s8_vsplit6_m15_rp64", "m15_ultra_low", "M=15/19（6 单根）6 列强抗扰动降右小指版（rp=6.40%，2x=8.1966，3x=7.9137）"),
        ("s8_qaz7_m15_rp34", "m15_ultra_low", "M=15/19（6 单根）低右小指旗舰，已写入主仓库 a7_CKT_R11.html（T2126-QAZ7-M15-RP34，rp=3.40%，1x=8.6346）"),
        ("qaz7_s6_d1_m15_g18", "m15_ultra_low", "单声母移位 D=1 + M=15/18 轻记奇兵（仅移 k->S，1x=8.6334 压过鹮道，sfb=5.37%）"),
        ("s7_qaz7_m17_all_ergo_win", "low_rp_grandslam", "7 列全维大满贯独角兽（7 列+2 上中，M=17/19，1x/2x/3x/5x/729点及全五项人体工学严苛碾压鹮道，rp=3.16%，sfb=4.70%）"),
        ("s7_qaz7_m17_lowrp_fast", "low_rp_grandslam", "7 列低右小指全乘子极速版（7 列+2 上中，M=17/19，rp=3.44%，1x=8.6252，729/729 全胜）"),
        ("s7_vsplit6_m17_lowrp_2x3x", "low_rp_grandslam", "6 列低右小指强抗扰动王（6 列+1 上中，M=17/19，rp=3.55%，2x=8.2183，3x=7.9359，729/729 全胜）"),
        ("wsz4_strict_ergo", "low_rp_grandslam", "4 列极致人体工学全达标代表（4 列 wsz4，M=17/19，1x=8.6393，lp=8.49%，rp=3.89%，home=36.00%，sfb=3.96%）"),
    ]

    candidates = []
    seen = set()
    for cid, tier, desc in keep_spec:
        assert cid in pool, f"Missing curated candidate {cid}"
        src = pool[cid]
        sk = space.state_key(src["state"])
        assert sk not in seen, f"Duplicate layout state for {cid}"
        seen.add(sk)
        n3, n2, rest = count_same_cols(src["state"], src.get("family"))
        candidates.append({
            "id": cid,
            "tier": tier,
            "family": src.get("family"),
            "cols3Row": n3,
            "extra2Row": n2,
            "restTriples": rest,
            "description": desc,
            "r11PublishedId": "T2126-QAZ7-M15-RP34" if cid == "s8_qaz7_m15_rp34" else ("T2126-V52-M4-ec60a3637a99" if cid == "baseline_huandao_ec60a3637a99" else None),
            "state": src["state"],
            "memory": src["memory"],
            "metrics": src["metrics"],
            "summary": space.format_layout_summary(src["state"]),
        })

    out_path = notes / "2026-12-01-samecol-2126-curated-portfolio.json"
    out_path.write_text(
        json.dumps(
            {
                "version": "samecol-2126-curated-portfolio-v1",
                "description": "Curated non-dominated 21x26 same-column-same-rhyme (4-7 columns) portfolio across Stages 0-8, plus production baseline 冰雪鹮道.",
                "contract": {
                    "capacity": [21, 26],
                    "rowCounts": [10, 9, 7],
                    "toneRowsByTone": {"1": 2, "2": 0, "3": 0, "4": 1, "5": 2},
                    "shapeKeysByMeaning": "AEUIO",
                    "toneKeysByTone": "IEUAO",
                    "toneDigitsByShapeMeaning": "42310",
                    "wordAuxiliaryPolicy": {"word2": "21", "word3": "12", "word4": "23"},
                    "memoryBounds": {"maxLower": 18, "maxGuard": 21, "maxD": 2, "F": 0},
                },
                "candidates": candidates,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf8",
    )
    print(f"Built curated portfolio with {len(candidates)} unique entries -> {out_path}")
    return out_path


def audit_perturbations() -> None:
    notes = ROOT / "research/notes"
    ver = json.loads((notes / "2026-12-01-samecol-2126-curated-js-verification.json").read_text(encoding="utf8"))
    port = json.loads((notes / "2026-12-01-samecol-2126-curated-portfolio.json").read_text(encoding="utf8"))
    by_id = {c["id"]: c for c in port["candidates"]}
    pub = json.loads((notes / "2026-11-18-ckt-v52-all-schemes.json").read_text(encoding="utf8"))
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

    scenarios = [
        ("1x", (1, 1, 1, 1, 1, 1)),
        ("2x", (2, 2, 2, 2, 2, 2)),
        ("3x", (3, 3, 3, 3, 3, 3)),
        ("5x", (5, 5, 5, 5, 5, 5)),
        ("aux3x", (3, 3, 3, 1, 1, 1)),
        ("sel3x", (1, 1, 1, 3, 3, 3)),
    ]
    grid729 = list(itertools.product((1.0, 2.0, 3.0), repeat=6))
    base_grid = [score_vec(ver["results"][0]["tracksV52"], g) for g in grid729]

    print(
        f"\nCurated JS Verification: count={ver['verifiedCount']}, "
        f"maxScoreDiff={ver['maxScoreDiff']:.3e}, maxDoubleDiff={ver['maxDoubleDiff']:.3e}, "
        f"maxV51Diff={ver['maxV51Diff']:.3e}, maxErgoDiff={ver['maxErgoDiff']:.3e}"
    )
    print(f"\n{'ID':30s} {'Cols':6s} {'M':5s} {'D':2s} {'1x':8s} {'2x':8s} {'3x':8s} {'5x':8s} {'v51':8s} {'winH/729':9s} {'lp%':5s} {'rp%':5s} {'h%':5s} {'mf%':5s} {'sfb%':5s}")
    rows = []
    for r in ver["results"]:
        b = by_id[r["id"]]
        tr = r["tracksV52"]
        sc = {k: score_vec(tr, m) for k, m in scenarios}
        gs = [score_vec(tr, g) for g in grid729]
        win_h = sum(1 for a, c in zip(gs, base_grid) if a < c - 1e-12)
        mf = b["metrics"]["maxFingerPeak"]
        print(
            f"{r['id']:30s} {b['cols3Row']}c+{b['extra2Row']}r {r['memoryLower']:2d}/{r['memoryGuard']:2d} {r['D']:2d} "
            f"{sc['1x']:8.4f} {sc['2x']:8.4f} {sc['3x']:8.4f} {sc['5x']:8.4f} {r['cktV51']:8.4f} {win_h:4d}/729  "
            f"{r['leftPinkyPeak']*100:5.2f} {r['rightPinkyPeak']*100:5.2f} {r['minHome']*100:5.2f} {mf*100:5.2f} {r['charSFB']*100:5.2f}"
        )
        rows.append({
            "id": r["id"],
            "tier": b["tier"],
            "family": b["family"],
            "cols3Row": b["cols3Row"],
            "extra2Row": b["extra2Row"],
            "r11PublishedId": b["r11PublishedId"],
            "memoryLower": r["memoryLower"],
            "memoryGuard": r["memoryGuard"],
            "D": r["D"],
            "wy": r["wy"],
            "zero": r["zero"],
            "cktV51": r["cktV51"],
            "scores": sc,
            "winVsHuandao729": win_h,
            "ergo": {
                "leftPinkyPeak": r["leftPinkyPeak"],
                "rightPinkyPeak": r["rightPinkyPeak"],
                "minHome": r["minHome"],
                "maxFingerPeak": mf,
                "charSFB": r["charSFB"],
            },
        })
    (notes / "2026-12-01-samecol-2126-curated-perturbations.json").write_text(
        json.dumps({"version": "samecol-2126-curated-perturbations-v1", "rows": rows}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf8",
    )


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--audit":
        audit_perturbations()
    else:
        build_curated()
