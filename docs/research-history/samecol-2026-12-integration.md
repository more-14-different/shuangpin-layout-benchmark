# 同列同韵研究：精简同步与复现边界

2026-12-16 将两条研究分支最终保留的报告、研究源码、测试和小型结果夹具导入 `main`。
采用最终快照导入，不合并完整研究提交历史，避免将已删除的大型阶段输出重新带入主线历史。
来源分支保持不动，早期阶段的具体实现和中间数据仍按完整来源提交查询。
因此按提交祖先关系统计时，两条分支仍会显示独有提交；判断本次成果是否已同步，应比较下列来源提交的最终文件快照。

| 研究范围 | 来源分支 | 固定来源提交 | 新增文件数 |
| --- | --- | --- | ---: |
| 21×21 带调，至少四列同列同韵 | `research/toned-2121-samecol-v52` | `b0609675e688728338fb1304dbe7a909f5563f33` | 12 |
| 21×26 带调，四至七列同列同韵 | `research/toned-2126-samecol-v52` | `8df464b922222374b6648212039d95ee98201730` | 33 |

45 份来源文件均保留最终提交中的原始内容，合计 1,260,615 字节（约 1.20 MiB）；
逐文件 zlib 压缩估算 292,033 字节（约 285 KiB，实际 Git 打包大小可能不同）。
六份 JSON 合计 362,350 字节，最大单文件为 253,754 字节，因此保留测试和结果解释所需的完整小型夹具。
本说明、研究目录入口和 `just` 测试入口另计。
不导入 HTML、字词码表、图像、编译产物、缓存、检查点或已删除的阶段输出。

## 阅读入口与研究方法

| 范围 | 报告与结果 | 方法与代码入口 |
| --- | --- | --- |
| 21×21 | [总报告](../../research/notes/2026-12-01-samecol-2121-report.md)、[前沿及各专题结果](../../research/notes/2026-12-01-samecol-2121-frontier.json) | `tools/samecol_2121_common.py`、`samecol_gpu_relabel.py`、`samecol_m15_d2_hunt.py`、`samecol_vsplit5_m15_bothpinky.py`、`samecol_4col_m15_superiors.py`；CPU/CUDA 源码及独立 JS 核验工具一并保留 |
| 21×26 | [总报告](../../research/notes/2026-12-01-samecol-2126-report.md)、[最终八项组合](../../research/notes/2026-12-01-samecol-2126-curated-portfolio.json)、[独立核验](../../research/notes/2026-12-01-samecol-2126-curated-js-verification.json)、[费用扰动](../../research/notes/2026-12-01-samecol-2126-curated-perturbations.json)、[基线校准](../../research/notes/2026-12-01-samecol-2126-stage0-calibration.json) | `tools/samecol_2126_common.py`、`samecol_2126_engines.py` 与各阶段搜索、整理、独立 JS 核验工具；CPU/CUDA 源码一并保留 |

两条研究路线均先固定键域、声调区、词辅合同、记忆账本和人体工学约束，校准生产基线，
再以 GPU 同排重标、声母筛查、CPU 精确计分、退火／局部邻域搜索构建多目标前沿，
通过独立 JS 计分和费用扰动检查候选。它们保留的是 CKT v5.2／v5.1 历史合同下的证据。
报告中的搜索收敛、邻域闭合或“全局极值”措辞，仅应理解为对应约束、已枚举邻域及有限搜索范围的结果；
不能据此推出整个布局空间的数学最优，也不能直接推出后续 v7 合同中的最优。

辅键含义遵循 `tools/auxiliary_semantics.js`：21×21 使用
`shapeKeysByMeaning = AVUIO`、`toneKeysByTone = IVUAO`；21×26 使用
`shapeKeysByMeaning = AEUIO`、`toneKeysByTone = IEUAO`，两者均满足 `toneDigitsByShapeMeaning = 42310`。

## 与主线发布结果的关系

主线已采用部分代表布局，并继续调整词辅序、核验错误率快照和评估 CKT 6.1 v7：

- [WSX4 M15 稳健词辅说明](../../research/notes/2026-12-07-wsx4-m15-robust-aux.md)
  与 `research/config/toned-2121-wsx4-m15-policy.json` 记录后续发布合同。
- [QAZ7 v7 复评说明](../../research/notes/2026-12-07-qaz7-v61-review.md)
  与 `research/config/toned-2126-qaz7-m15-er.json` 记录后续有限局部改进及来源。

本次不覆盖上述配置、公共载荷编码工具或现有发布结果。
导入的 `publish_samecol_2121_r11.js`、`publish_s8_qaz7_m15_rp34_r11.js`
是历史合同的发布工具，运行它们可能重新写入旧合同数据，不应当作当前页面的一键更新入口。
`a7_CKT_R11.html` 为忽略文件，不随 Git 同步；本次也不运行发布脚本。

## 校验与历史复现

运行 `just samecol-research-test`，依次执行两组 Python 回归测试和现有辅键语义测试。
Python 依赖 NumPy，语义往返检查依赖 Node.js。
回归检查验证保留的布局约束、记忆账本、前沿数据与已记录的核验精度；
它不会重新运行 GPU 穷举、全量字词计分或费用网格搜索。

完整重算还依赖原语料、冻结错误率／运动表、旁仓库输入和编译环境。
部分历史源码保留原机器的路径；部分阶段工具引用已精简的早期结果，需先按来源提交取回，
不能将本次保留源码解释为无需外部数据即可执行的独立软件包。
被忽略的 `research/.cache/toned-2126-samecol` 编译缓存已登记在
[冷存索引](../cold-storage/README.md) 的 `20261209T093848Z-main-4741e73-78bd3a27` 批次。
恢复时按 catalog 与批次规则定位，不创建冷盘链接，不覆盖同名异哈希文件。

查找早期已删除工具或中间结果时，使用相应来源提交的历史，例如
`git log <来源提交> -- tools/<文件名>` 与 `git show <历史提交>:<仓内相对路径>`。
这些材料仅在确需重算时恢复，不批量加入主线。
