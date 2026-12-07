"""Describe ranking agreement and finite-neighbor evidence; never infer global optimality."""

import hashlib
import itertools
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path("D:/C2D/Documents/rime-snow-pinyin/output/ckt61-samecol-v7")
PREFIX = ROOT / "research/notes/2026-12-07-qaz7-v61-review"
read = lambda p: json.loads(Path(p).read_text(encoding="utf8"))


def correlation(a, b):
    am, bm = sum(a) / len(a), sum(b) / len(b)
    return (
        sum((x - am) * (y - bm) for x, y in zip(a, b))
        / (sum((x - am) ** 2 for x in a) * sum((y - bm) ** 2 for y in b)) ** 0.5
    )


def agreement(rows):
    a = [r["v52"] for r in rows]
    b = [r["v61"] for r in rows]
    assert len(set(a)) == len(a) and len(set(b)) == len(b), (
        "rank tie requires average ranks"
    )
    rank = lambda v: [sorted(v).index(x) + 1 for x in v]
    ra, rb = rank(a), rank(b)
    pairs = len(rows) * (len(rows) - 1) // 2
    concordant = sum(
        (a[i] - a[j]) * (b[i] - b[j]) > 0 for i in range(len(rows)) for j in range(i)
    )
    return dict(
        n=len(rows),
        pearson=correlation(a, b),
        spearman=correlation(ra, rb),
        pairAgreement=concordant / pairs,
        concordantPairs=concordant,
        pairs=pairs,
        points=[{**r, "oldRank": ra[i], "newRank": rb[i]} for i, r in enumerate(rows)],
    )


def main():
    curated = read(SOURCE / "scores.json")["records"]
    points = [
        dict(
            id=r["id"],
            family=r.get("family"),
            M=r["memory"]["lower"],
            v52=r["metrics"]["cktV52"],
            v61=r["sample"]["score"],
        )
        for r in curated
    ]
    groups = {
        "curated19": agreement(points),
        "qaz7MixedMemory12": agreement([r for r in points if r["family"] == "qaz7"]),
    }
    legacy = {r["id"]: r for r in read(SOURCE / "finalists-legacy.json")["rows"]}
    new = {r["id"]: r for r in read(SOURCE / "neighbors-scores.json")["records"]}
    ids = [
        "s8_qaz7_m15_rp34",
        "s8_direct_kC_sP",
        "s8_direct_kC_sP__er_to_0",
        "s8_qaz7_m15_rp34__er_to_0",
    ]
    groups["strictFourLocal"] = agreement(
        [dict(id=i, v52=legacy[i]["score"], v61=new[i]["sample"]["score"]) for i in ids]
    )
    gains = {
        i: (1 - new[i]["sample"]["score"] / new[ids[0]]["sample"]["score"]) * 100
        for i in ids
    }
    refs = {
        i: read(
            Path("D:/C2D/Documents/rime-snow-pinyin/output/ckt61-progressive/scores-v7")
            / (i + ".json")
        )["sample"]
        for i in ("classic-shape", "classic-tone")
    }
    q = read(SOURCE / "summary.json")["q"]
    fees = [300, 300, 300, 600, 50, 300]

    def costs(sample, multipliers):
        return [
            (
                t["motor"]
                + sum(v * f * m for v, f, m in zip(components, fees, multipliers))
            )
            / t["mass"]
            for t, components in zip(sample["tracks"], sample["feeComponents"])
        ]

    wins = dict.fromkeys(ids, 0)
    defeats_original = dict.fromkeys(ids, 0)
    for multipliers in itertools.product((1, 2, 3), repeat=6):
        a, b = (costs(refs[i], multipliers) for i in refs)
        baseline = [(x + y) / 2 for x, y in zip(a, b)]

        def raw(c):
            return sum(w * (x / y) ** 4 for w, x, y in zip(q, c, baseline)) ** 0.25

        anchor = (raw(a) + raw(b)) / 2
        scores = {
            i: 10 * raw(costs(new[i]["sample"], multipliers)) / anchor for i in ids
        }
        wins[min(scores, key=scores.get)] += 1
        for i in ids:
            defeats_original[i] += scores[i] < scores[ids[0]] - 1e-12
    result = dict(
        version="qaz7-v61-review-v1",
        groups=groups,
        relativeGainPercent=gains,
        grid=dict(
            dimensions=[
                "firstAux",
                "secondAux",
                "thirdPlusAux",
                "selection",
                "scan",
                "page",
            ],
            values=[1, 2, 3],
            points=729,
            winnerCounts=wins,
            defeatsOriginal=defeats_original,
            scope="four finite local candidates; same classic normalization per grid point; no new search",
        ),
        recommendation="Do not restart a large annealing campaign now; retain CKT6.1 v7 for final reranking and bounded checks. Ranking agreement is imperfect and does not prove equivalence or an upper bound on unexplored gains.",
        sources={
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (
                SOURCE / "scores.json",
                SOURCE / "neighbors-scores.json",
                SOURCE / "finalists-legacy.json",
                SOURCE / "multiplier-replay.json",
            )
        },
    )
    PREFIX.with_suffix(".json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    text = [
        "# qaz7 低记忆候选：是否值得重新按 CKT 6.1 v7 退火",
        "",
        "建议暂不重跑大规模退火。保留现有 5.2 搜索成果，使用 v7 终审和有限局部检查；并非因为两版指标等价，而是目前已经找到的收益很小，还不足以支撑重新投入原 Stage 9 规模的搜索。",
        "本节排名相关性及四候选比较固定为 21/12/23。随后对只移 er 布局单独枚举 144 种标准辅序、4096 费用情景，选出 21/12/42；R11 新条目采用该辅序。详见同目录 2026-12-07-qaz7-er-word-policy-audit.json。不能将辅序变更后的分差全部归因为韵根布局改善。",
        "",
        "| 比较集合 | n | 分数 Pearson r | 排名 Spearman ρ | 成对顺序一致 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for label in ("curated19", "qaz7MixedMemory12"):
        g = groups[label]
        text.append(
            f"| {label} | {g['n']} | {g['pearson']:.6f} | {g['spearman']:.6f} | {g['concordantPairs']}/{g['pairs']}（{g['pairAgreement'] * 100:.2f}%） |"
        )
    text += [
        "",
        "19 个代表混合列族、记忆量与右小指限制；qaz7 子集仍混合记忆量。它们是精挑候选，不是随机布局抽样，因此这些相关性只描述当前样本，不能外推整个退火空间，也不能证明严格 M≤15/19 可行域排名近似成比例。",
        "",
        "反例：qaz7_best_v52 在这 19 个中的旧分排第 1，新分排第 11；s8_vsplit6_m15_rp64 从旧第 11 变为新第 1，但它不是满足 qaz7 七列及低右小指限制的替代方案。严格局部集合中旧原方案亦已被明确反例超越，故不能拿 5.2 唯一最优点代替 v7 最优点。",
        "",
        f"严格局部已发现的最大 1× v7 改善约 {max(gains.values()):.5f}%；只移 er 的改善约 {gains[ids[3]]:.5f}%。这是已发现收益，不是未探索收益的上界，也没有被验证为实际输入速度差。倍率变化还会改变局部排序，不能只盯一次 1× 最低。",
        "",
        "更合算的后续工作是：冻结当前字词频、比例和辅序，保留原 RP34、只移 er、声母孪生三个检查锚点；更换字词合同或放宽记忆／人体工学约束后，再考虑把 v7 作为新一轮主要优化目标。可以用 5.2 做快速候选生成，并定期以 v7 重排多个盆地；这种筛选是工程折中，不能保证不漏 v7 独有的好方案。",
        "",
        "## 六种费用独立扰动的补充检查",
        "",
        "首辅、次辅、第三及后续辅、选重、扫描、翻页各取 1／2／3 倍，共 729 点；仅重排上述四个严格局部候选，经典参考也同参数归一，未运行退火。",
        "",
        "| 候选 | 四候选中最低次数 | 优于原 RP34 的次数 |",
        "| --- | ---: | ---: |",
    ]
    text += [f"| `{i}` | {wins[i]}/729 | {defeats_original[i]}/729 |" for i in ids]
    text += [
        "",
        "不能把『四候选中最低』写成全空间扰动冠军。完整点集来源和统计保存在同名 JSON。",
        "",
    ]
    PREFIX.with_suffix(".md").write_text("\n".join(text), encoding="utf8")
    print(
        json.dumps(
            {
                "r": groups["curated19"]["pearson"],
                "rho": groups["curated19"]["spearman"],
                "wins": wins,
                "defeatsOriginal": defeats_original,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
