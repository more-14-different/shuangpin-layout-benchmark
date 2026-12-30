# 交互式、可复现 の 双拼方案 选型探索

本仓库保存双拼布局的搜索方法、冻结配置、前沿数据与研究报告。本地离线页 `a7_CKT_R11.html` 提供方案筛选、键图和逐音节码表；它是被忽略的生成产物，当前生产采用情况见[实战采用](#production-layouts)，安装与实际使用见 [rime-snow-pinyin](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/README.md#current-layouts)。

## 指标速读与口径

<a id="common399"></a>

[Common399](https://wwwhomes.uni-bielefeld.de/gibbon/Syllables/Mandarin)[^common399] 是共同的 399 个无调音节集合；带调研究另用 1,407 个合法带调音节，不能混用其记忆账本和重码统计。

指标速读：[M-R2](https://github.com/more-14-different/shuangpin-layout-benchmark)[^memory] 的 `M` 为记忆项，`D`/`V` 为传统声母/基础韵母原键偏移数[^dv]，这些是规则与偏移计数，不能直接解释为实测学习难度；诊断量 `I` 在 `D` 外计入 W/Y，`A` 再计入 A/E/O，合写为 `A/I/D/V`，但不改写 M、D 或历史 D+V 排名；`U` 为 Common399 中的不同二键码数[^u]，越高越好；[A7E-v5/v4](https://github.com/more-14-different/shuangpin-layout-benchmark)[^ensemble]、[v6-CW150](https://github.com/more-14-different/shuangpin-layout-benchmark)[^v6] 与 [CKT](https://github.com/zhanghaozhecn/conditional-keystroke-timing)[^ckt] 均越低越好。所有结果都是冻结合同[^contracts]下的模型值，不代表全局最优或真人实验结论。

拼音拓扑以 `ve` 作为 `üe` 的唯一规范韵母，来源中写成 `ue` 的形式在进入布局映射前统一规范化为 `ve`。冻结语料里的 `jue/que/xue/yue` 原已按同一语义处理，且当前评测集不含 `gue`，因此这一别名规则不改变 Common399、CKT、人因或搜索排名；未来扩展集若加入 `gue`，它会复用各方案的 `ve` 键，只影响 Common399 之外的扩展重码与空码统计。

<a id="current-research"></a>

## 当前研究与生产采用

截至 2026-12-16，主线已保留 21×21／21×26 同列同韵研究的最终报告、CPU／CUDA 搜索源码、独立核验与小型结果数据，见[精简同步与复现说明](docs/research-history/samecol-2026-12-integration.md)。旧阶段的完整中间输出按来源提交或[冷存索引](docs/cold-storage/README.md)取回；`just samecol-research-test` 只做保留结果的回归检查。

当前生产采用七份布局、十套衍生双拼方案，见[实战采用与来源对照](#production-layouts)。模型结果分别使用 CKT v5.2 与修正后的五轨 CKT 6.1 v7，二者不可直接相减；对应实际配置与评测见[运行仓库的 benchmark](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/README.md#current-benchmark)。

- 带调同列研究：[21×21 总报告](research/notes/2026-12-01-samecol-2121-report.md)、[21×26 总报告](research/notes/2026-12-01-samecol-2126-report.md)；后续 [QAZ7 v7 复评](research/notes/2026-12-07-qaz7-v61-review.md)与 [WSX4 词辅审计](research/notes/2026-12-07-wsx4-m15-robust-aux.md)需按各自合同阅读。
- 无调 v7 前沿：[21×21 WSX4 n/v QR 搜索报告](research/notes/2026-12-08-untoned-2121-wsx4-nv-qr-ckt61-v7-mining-report.md)、[21×26 FINAL_M2_D2_CGX 等前沿总结](research/notes/2026-12-08-untoned-2126-ckt61-v7-mining-summary.md)。研究前沿中只有部分候选实际投产，当前布局以运行仓库为准。
- 带调 23×23 扩域与 21×21 闭合续探（12 月 21—24 日）：[精简总结报告](research/notes/2026-12-24-toned-2121-2323-curated-summary.md)与 [14 套非支配帕累托数据库](research/config/toned-2121-2323-curated-frontiers.json)，产出 R11 新增方案 `T2323-WSX5P-G9-M14-D1`（`ec5d877c [C]`）与 `T2121-WSX4-G8-M15-NV-QR` 升级版（`2debfa94 [C]`）；两份布局分别用于冰雪柳道和冰雪莲道。
- 带调 23×30 满十列扩域探索（12 月 24—30 日）：[精简总结报告](research/notes/2026-12-24-samecol-2330-d0-d3-master-report.md)与 [8 套非支配帕累托数据库](research/config/toned-2330-curated-frontiers.json)，产出 R11 新增方案 `T2330-COL10-M11-D1-RP75`（`65d506a4`，`k→;、AEO→/`，`21/21/13`）；该布局已用于冰雪蝉道。
- 无调 21×21 共用带调莲道声母（`2debfa94`）探索（12 月 25—28 日）：[阶段性结论报告](research/notes/2026-12-28-2121-toned-vs-untoned-shared-initial-conclusion.md)、[全流程过程详报](research/notes/2026-12-25-untoned-2121-wsx4-2deb-ckt61-v7-report.md)与[精简 20 套非支配前沿库](research/config/untoned-2121-wsx4-2deb-ckt61-v7-frontier.json)。累计 54,689 次 CKT 6.1 v7 精确双轨评测并经 144×4,096 Minimax 审计，结论为**暂时不推荐 21×21 带调与无调共用同一套声母布局**，生产无调主线维持现役兰系 `10aaf1dda23f`。
- 无调 23×23 声韵联合探索与 R11 收录（12 月 26—30 日）：先继承带调 `T2323-WSX5P-G9-M14-D1` 声母（`ec5d877c`，`k→S, AEO→/`）完成[多档韵组与右小指净化详报](research/notes/2026-12-26-untoned-2323-wsx5p-ec5d-ckt61-v7-report.md)（[精简 18 套库](research/config/untoned-2323-wsx5p-ec5d-ckt61-v7-frontier.json)，8 对代表 `3ec74a02304f [C1]` 已写入 R11）；再放开声母穷举 `D≤2` 与借用声母并实测全部 17 个传统声母 `x→/`（[原生 D≤2 报告](research/notes/2026-12-28-untoned-2323-native-d1d2-rp6-ckt61-v7-report.md) · [精简 15 套库](research/config/untoned-2323-native-d1d2-rp6-ckt61-v7-frontier.json)），锁定原生低右指 `D=1` 最优声母 `k→/ zh=K ch=; sh=E ØAEO=R` 并打通 `12/12→4/12` 广义易记对帕累托全前沿（[易记对前沿报告](research/notes/2026-12-29-untoned-2323-d1-ksl-mnemonic-pareto-report.md) · [前沿库](research/config/untoned-2323-d1-ksl-mnemonic-pareto-ckt61-v7.json)），将 `[C1/C2]` 闭合的 `cde16cd0e256` 正式写入 R11；其中冰雪竹道和冰雪竹拼共用 `cde16cd0e256 [C1]`。

以下 11 月报告保留各自当时的布局、辅序和评分口径，不代表当前部署状态。

[11 月四份历史布局的无辅四码 CKT 评估](research/notes/2026-11-22-main-code-ckt-expanded-memory.md)固定四个主码后直接选重，比较兰道／兰拼、鹤道／鹤拼、莲道、鹮道在扩大M预算后距同口径第一名的耗时差，并列出对手数量及候选成本×1／×2／×3／×5的结果。690套原始评分和分组数据均已提交；`just main-code-ckt-report`可直接从已提交结果重建报告。

[首道、小鹤、原键道与 11 月布局的四码 CKT 比较](research/notes/2026-11-22-main-code-ckt-legacy-comparison.md)补算标准小鹤S004，并将七种布局放在相同二／四字词池及二／三／四字词池下比较；`just main-code-ckt-legacy`可复算三套传统基线及其候选成本分解。

新的[连续双拼移手分（5500 字实验口径）](docs/continuous-shuangpin.md)按每字两个声韵键计算连续间隔耗时，替换原 daily/default 测试文本；提供毫秒/字、f19=100 的相对分及词内/跨词拆分。历史几何移手分保留原定义，两者数值不能直接比较。运行 `just continuous-shuangpin-5500` 可复现。

2026 年 11 月的性能选型以 CKT v5.2 为主。[f19 的辅序与生产候选复核](research/notes/2026-11-19-f19-v52-production-audit.md)比较 63 个带调 21×21 布局各自的全部 144 辅序，并列出 M、D 和人体工学指标：f19 仍是默认参数下的冠军，但未满足宽参数范围稳居第一的生产替换前提。

[RTX 3070 长跑代表方案的 v5.2 续核](research/notes/2026-11-19-lan213-v52-followup.md)恢复并核验 `91e3605` 报告中的十个代表布局，将比较扩至 72 个布局：默认第二名变为 `391c0afa96`，与 f19 仅差约 0.0049%；成本扰动下存在反转。当时生产莲道采用 f19；此报告记录历史研究结果，当前布局见[实战采用](#production-layouts)。

[1f9 移走 P 上翘舌声母的定向搜索](research/notes/2026-11-19-1f9-remove-p.md)保持 M≤22/24、D≤2，对比默认与认知成本加倍的 CKT v5.2，并独立复核小指、主行与单指负荷；提供默认性能优先和加倍成本性能优先两类低右小指候选。

[cd3 的有限邻域续优](research/notes/2026-11-19-cd3-refinement.md)新增评估 6,769 个状态，得到默认和加倍 CKT 均略优、M 下界减至 21 的 `9f0408d0e5`；其同指异键率有所上升，完整报告同时列出负荷取舍与默认成本方向的新候选。

[研究分支时间线与 81 个提交审阅](docs/research-history/report.html)汇总 11 月 13—21 日各路线的继承关系、成果复用、正负结论与停止原因；附 [逐提交清单](docs/research-history/81-commits.csv)。这次整合保留旧精简归档，不重新启动研究或重写忽略的 R11 页面。

## 探索阶段

PR1–NF3 建立了历史方案、五类键域和单首键前沿；R11 页面保留其结果，并以 NF4 为后续演进起点。

| 阶段 | 相对上一阶段的进步与已探明范围 | 新增 / 累计 | 代表方案 |
|---|---|---:|---|
| NF4 | 引入可逐项核对的 [M-R1](https://github.com/more-14-different/shuangpin-layout-benchmark)[^memory] 记忆账；扩展 21×26 严格无[飞键](https://pingshunhuangalex.gitbook.io/rime-xkjd/advance-in-xkjd/alt-code)[^no-fly]与规则零声母分支 | +34 / 350 | `SNF4-M37-AE-12` |
| R2 | 升级为 [M-R2](https://github.com/more-14-different/shuangpin-layout-benchmark)[^memory] 映射＋路由账本，单列 D，并修正 [S005](https://pingshunhuangalex.gitbook.io/rime-xkjd/learn-xkjd/layouts)[^s005]；搜索低记忆、低声母偏移前沿 | +18 / 368 | `R2-21X21-M38-01` |
| R3 | 加入语料加权非首选硬约束[^nonfirst]，分开统计 D/V，并穷举[五辅](https://input.tansongchen.com/snow-jiandao/)[^aux]顺序 | +16 / 384 | `R3-21X21-M43-06` |
| R4 | 将全 20 合同[^contracts]右小指负担纳入约束，探明 21×21 的 D≤1 / D≤2 取舍 | +17 / 401 | `R4-21X21-M41-07` |
| R5 | 把含[形辅](https://input.tansongchen.com/snow-jiandao/)[^aux]主行率、角色键频与空格敏感性纳入复核，推进低偏移 21×26 前沿 | +11 / 412 | `R5-21X26-M39-09` |
| R6 | 固定五辅映射，围绕 D=1 与含辅主行率做 21×26 有界搜索 | +19 / 431 | `R6-21X26-M42-16` |
| R7 | 转向固定 [AVUIO](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/docs/landao.md)[^aux] 的 21×21 补全约束邻域，分别核验系综、主行与记忆 | +14 / 445 | `R7-21X21-M40-01` |
| R8 | 补全例外键口径并加入 v6 情景指标；闭合固定五辅的 21×21 / 21×26 局部邻域 | +10 / 455 | `R8-21X21-M40-01` |
| R9 | 新增完整 [moving-hand](https://github.com/macroxue/shuangpin)[^mx34] 文稿评测与 34 键扩展；21×26 放宽 D/HF[^hf] 寻找低记忆取舍 | +21 / 476 | `R9-21X26-M37-05` |
| R10 | 修正跨键域比较资格，将日常纯汉字 [MX34](https://macroxue.github.io/shuangpin/eval.html)[^mx34] 纳入目标；限定 21×26、D≤5、V≤1、Common399 无重无飞、固定五辅 | +8 / 484 | `R10-21X26-M39-08` |
| R11 | 在 R10 约束内加入复合操作、定向韵键与有限两层搜索；同时整合文稿热图、检索和说明卡片 | +8 / 492 | `R11-21X26-M39-05` |

### R11 之后：CKT v4 多级探索与次世代前沿

R11 冻结后没有直接顺延为 R12，而是先重建 CKT v4 精确评分、代际避重与 CUDA 后端，再深入多条生产与前沿探索路线。21×21 无调路线经 ProdGate 产出 U357 并证明固定五辅、D=0 且性能／工效均不退化时的 M40 下界，随后定向退火收敛至当时的次世代旗舰 QZ-e8f37a；21×26 路线在当时固定声韵拓扑下探明 D≥1 结构下界，从 D≤1（初代 Overall-17）放宽至 D≤3/V≤2 获得 9.040617 极速饱和，并由 D3/V1 确立为当时的次世代旗舰；同时拓展了 21×21 带调拼读与火星声韵因子化探索，随后扩展到 21×26 带调、双域同列低记忆搜索与 v7 复评。下表续列这些后续阶段及对应证据。

| 路线 | 已探索区域 | 当时结论 |
|---|---|---|
| 方法层 | CKT v4 CPU/JS 精确回归、SQLite 避重、CUDA finalists；次世代 CKT v5.1 联合候选池与柔性词长平衡（`soft-page-fill-v2`）、`11⁶` 辅序稳健扰动审计 | 探索轮次共享同一评分真值；CUDA 与 CPU 浮点严格等价；辅序选择在宽扰动网格中达到 80%–99% Top-1 稳健领先 |
| 21×21 无调 | 分级下降 → 严格 IVUAO → ProdGate（产出 U357）→ 定向退火收敛至 QZ-e8f37a（M42/D2/V5） | U357 的 M40 下界仅在固定五辅、D=0、CKT 与全部工效不退化时成立；QZ-e8f37a（CKT v4 9.560735，CKT v5.1 9.567898）在三字词第三辅与四字两辅下确立为当时的旗舰 |
| 21×26 无调早期生产 | 宽域低 V → M≤40/D≤1/V≤1（Overall-17 初代）→ M≤40/D≤3/V≤1（P8 前沿 9.050693）→ M≤40/D≤3/V≤2 极速饱和（P8-v2 前沿 9.040617）→ 综合旗舰 D3/V1（M40/D3/V1） | 固定当时声韵拓扑时 D=0 不可行；P8-v2 在 400 代、12.8 万状态内得到 9.040617，后续平台仅说明该次搜索饱和；D3/V1 经柔性词长平衡与稳健辅序评测（CKT v4 9.083575，CKT v5.1 9.1029998）确立为当时的旗舰 |
| 21×21 带调研究 | 上游拼读声介规则约束下 11 韵（D11/F9，M24–26）与火星 10 韵（D1/F1，M20–22）× 7:8:6 / 3×7 调区探索 | 在指定上游声介投影、保留键集与调区条件下推导规则下界；拼读 11 韵全量 CKT v5.1 达 9.559142，火星 10 韵初筛达 9.589470 |
| 21×21 带调根韵与工效续探（11 月 12—19 日） | [QZ/ZQ 双空重分组](research/notes/2026-11-12-toned-dual-regroup.md)、[小指／移手联合探索](research/notes/2026-11-13-toned-comfort.md)，随后用 v5.2 对 GPU 长跑代表及全部 144 辅序复核 | [f19 审计](research/notes/2026-11-19-f19-v52-production-audit.md)与[长跑续核](research/notes/2026-11-19-lan213-v52-followup.md)说明默认领先与宽参数稳健性是两回事；不把小样本入围集第一名当作全空间最优 |
| 21×26 带调起步（11 月 12—14 日） | 从 21×21 火星根韵路线扩展到 26 韵键；固定 D3/V1 首键，独立搜索声调行分配、根韵重组和 144 辅序 | 确立上二三／中四／下一轻分区；[全次键与 Q 韵空键代表](research/notes/2026-11-14-toned-2126-r11.md)接入 R11，CKT v5.1 分别为 8.871530、8.890382；Q 空仅指韵次键 |
| 21×26 带调长跑与精修（11 月 16—17 日） | 全次键 10/9/7 GPU 退火后，按完整语料穷举根韵、行键位及辅序邻域；另保留 Q 空路线 | [精修代表](research/notes/2026-11-17-toned-2126-full26-polish.md)达到 CKT v5.1 8.832091；[六个发布代表](research/notes/2026-11-17-toned-2126-r11-representatives.md)分别做辅序稳健审计，保留性能、记忆与负荷取舍 |
| 21×26 带调 v5.2 联合优化（11 月 19 日） | 从固定首键转向[声母与韵组联合搜索](research/notes/2026-11-19-toned-2126-v52-onsets.md)，继续收紧 M20/22 → M19/22、M19/21，精修默认／加倍成本两条路线 | [R1／R2／C1](research/notes/2026-11-19-toned-2126-r1-r2-c1-r11.md)均达 M-T1 18/21、D=2；CKT v5.2 分别为 8.632425／8.640932／8.627569，R2 是后续同列研究的历史鹮道基线 |
| 21×26 带调固定声母对照（11 月 20 日） | 冻结 UM40 声母，新增 39,550 个完整 v5.2 状态，做跨根韵分组、行键位与多步扰动 | [默认／加倍最好值](research/notes/2026-11-20-toned-2126-um40-wide.md)仍为 8.835057／8.515139，未超过 R2；说明该次固定声母搜索未找到突破，不能据此证明全空间不可行 |
| 21×21 带调同列与低记忆（12 月） | 从莲道历史基线转向至少四列同列同韵；GPU 重标、声母筛查与根韵联动，兼顾 D≤2、低 M 和双小指 | [四／五列前沿及低记忆专题](research/notes/2026-12-01-samecol-2121-report.md)形成 WSX4、WSZ4、vsplit5 等多目标家族；WSX4 M15/20 代表成为后续 v7 辅序审计与 n/v QR 局部改进的起点 |
| 21×26 带调同列与低记忆（12 月） | 在历史 R2 基线合同下探索四至七列八个列族，继续挖掘 M16/19、M15/19 与低右小指组合，并独立核验 | [最终保留基线加七个研究代表](research/notes/2026-12-01-samecol-2126-report.md)；CKT v5.2 下七列 `qaz7_best_v52` 达 8.560795，低右小指 `s8_qaz7_m15_rp34` 为 8.634579、M15/19，二者定位不同 |
| 带调双域 v7 复评与发布（12 月 7—8 日） | [QAZ7 有限局部复评](research/notes/2026-12-07-qaz7-v61-review.md)、[WSX4 辅序审计](research/notes/2026-12-07-wsx4-m15-robust-aux.md)，按 144 辅序与 4096 费用点检查，并应用[二字词合流修正](research/notes/2026-12-08-ckt61-pair-merge-r11.md) | 形成 `T2126-QAZ7-M15-RP34-ER`，并发布 [WSX4 n/v QR 代表](research/notes/2026-12-08-wsx4-nv-qr-r11-publication.json) `T2121-WSX4-G8-M15-NV-QR`；布局、辅序与运行适配以[实战采用](#production-layouts)为准，v5.2 与五轨 v7 不跨版本比较分差 |
| 无调双域 v7 前沿（12 月 8 日） | 带调研究提供声母种子，再按无调 Common399、记忆及各自路由重新搜索韵母和稳健辅序；[21×21](research/notes/2026-12-08-untoned-2121-wsx4-nv-qr-ckt61-v7-mining-report.md)与[21×26](research/notes/2026-12-08-untoned-2126-ckt61-v7-mining-summary.md)分别保留多目标前沿 | `FINAL_M2_D2_CGX` 为 21×26 当前采用布局；21×21 的当前 `10aaf1dda23f` 属于 WSX4 同族后续采用，精确生产快照见[实战采用](#production-layouts)，不等同于前沿报告中的推荐项 |
| 23×23 带调同列同韵探索（12 月 21—23 日） | 在 21 键基础上引入 `;`、`/` 构成 23×23 键域（`[7,9,7]` 行分布，沿用 `AVUIO`/`IVUAO` 五辅）；依次完成 30 键 CKT 6.1 v7 延拓核验、D=0→D=3 饱和度探底、反置上下排声调消融、低规则 `G=9`/`r=3..4` 长跑、`95602158` 六轴拆列证明、低右小指（`RP4≤6.6%/5.5%/4.5%`）多档分型、严格 5 整列 2-hop 闭合与 223 整组置换审计，并经 144×4,096 宽扰动复核接入 R11（[精简总结](research/notes/2026-12-24-toned-2121-2323-curated-summary.md) · [发布记录](research/notes/2026-12-23-wsx5p-2323-ec5d877c-r11-publication.json)） | 反置声调明确劣化；放开右小指裸极速天花板为 `d3f4e970 [C]`（D=2, 8.7748, `RP4=11.22%`），而低记忆＋强人体工学＋多同列实用甜点收敛至 `T2323-WSX5P-G9-M14-D1`（`ec5d877c [C]`，严格 5 整列＋纯 `R-F-N`，M=14/19、D=1，词辅 `21/231/41`，CKT 6.1 v7 `8.858649`／5× `8.132017`，`B=498/529`，`RP4=7.48%`，`SFBc=5.86%`，距同约束拆列极限 `95602158 [C]` 仅差 `0.0088`；更严右小指档另留 `50d4a72c [C]`、`71c7372f [C]`、`e322979b [C]`） |
| 21×21 带调同列续探与闭合（12 月 23—24 日） | 受 23×23 `Q-L-Z` 启发，先在原莲道上对调 `Q↔P` 得到 `ba4a54c4`（`9.0993`），再围绕 `M=15/20, D=2` 开展 6/8–7/8 同列联合声韵深挖、`472c3258`/`2debfa94` 2-hop 闭合（1,226 邻域）、159 整组两两置换／三轮换／四列全排列校验及 144×4,096 宽扰动辅序审计，并解析有无 `;/` 下两域布局 16/18 根同构与 `WSX↔EDC` 翻转机理（[精简总结](research/notes/2026-12-24-toned-2121-2323-curated-summary.md) · [发布记录](research/notes/2026-12-24-wsx4-nv-qr-2deb-r11-publication.json)） | `M=15/20, D=2` 实用前沿收敛至 `2debfa94 [C]`（已原地更新 R11 中 `T2121-WSX4-G8-M15-NV-QR`：6/8 同列 `WSX4+RF+QZ`，`k→S, p→R`，词辅 `21/231/41`，CKT 6.1 v7 `9.080426`／5× `8.483301`，`B=429/441`，`RP4=4.02%`，`LP4=9.33%`，`SFBc=7.20%`；159 整组置换全集第 1，距同记忆拆列参考 `ec5cc733`/`2d6f97c8` 仅差 `0.008–0.010`；严卡 `LP4≤9.05%` 另留 `2d0c7948 [C]`） |
| 23×30 带调满十列探索（12 月 24—25 日） | 在 21×26 基础上引入 `;`、`/` 作声韵键，`,`、`.` 仅作韵键，沿用鹮道五辅（`AEUIO`/`IEUAO`）与上 2/3、中 4、下 1/5 调区构成 `3×10` 满排 10/10 同列键域；依次完成 30 键上游测速表审计（确认 `; , . /` 均为原生实测键）、`D=0 → D=1 → D=2 → D=3` 跨档授粉与 `[C2]` 2-hop 闭合、`3!=6` 声调行全排列消融、`Home(4) K↔A` 破列机理审计、对 `118c7d17`/`c44cc8c9`/`65d506a4` 的高阶列置换（240 三轮换＋630 双对换＋S10 全局退火）与双原子声母互换（发现 `k↔AEO` 同步增效）闭包验证，以及 144×4,096 宽扰动辅序审计并接入 R11（[精简总结](research/notes/2026-12-24-samecol-2330-d0-d3-master-report.md) · [发布记录](research/notes/2026-12-24-col10-2330-c44cc8c9-r11-publication.json)） | 实证 `D=2` 为 23×30 收益饱和拐点（`D2→D3` 边际收益坍缩至 `<0.010`），鹮道声调行分区在 6 排列中严格第 1；低记忆 10 列 R11 旗舰收敛至 `T2330-COL10-M11-D1-RP75`（`65d506a4`，严格 10/10 同列、`M=11/14`、`D=1` 仅 `k→;`、词辅 `21/21/13` 双料第 1，CKT 6.1 v7 `8.083844`／5× `6.800724`、最新 v5 `8.194565`、CKT v5.2 `8.486449`、`B=626/690`、`RP4=7.45%`、`LP4=9.15%`）；更严右小指与 `D=2`／破列前沿另保留 `118c7d17`（`D=1, RP4=5.22%, 8.1282`）、`bf903f43`（`D=2, RP4=4.33%, 8.0979`）、`55b95862`（`D=2, B=640, 8.0755`）、`3c80c1ed`（`8/10 K↔A, 8.0405`）与破 8 天花板 `9ea95d5c`（`7.9880`） |
| 21×21 无调共用带调声母（`2debfa94`）深挖与阶段性评估（12 月 25—28 日） | 固定最新带调莲道声母 `T2121-WSX4-G8-M15-NV-QR`（`2debfa94`，`p→R, A/E/O→C`），在 CKT 6.1 v7（`AVUIO`/`IVUAO`）下完成 10 个批次共 54,689 次精确双轨评测：依次构建零偏置全物理 V2 引擎＋3×MLP 残差集成、HiGHS 证明 Common399 精确桶数上限（`free/lan4=358`、`lan5/S7=357` 均可零三韵达成）、开展 10 小时全档突破（`free/lan4/lan5/he7..9`、`ia/ua`、高桶 `u399=357/358`、4+1 及严格 6/7 对）与 12 小时五阶段低右小指（剔除 `P:[i]`）＋`E` 键助记（`E:[en,iu]`/`E:[ei]`/`E:[ie]`/`E:[ei,er]`/`M=40`）深挖，全前沿经 144×4,096 Minimax 审计、`[C1]` 穷举闭合与单进程比特级复核后精简归档 20 套非支配方案（[阶段性结论](research/notes/2026-12-28-2121-toned-vs-untoned-shared-initial-conclusion.md) · [过程详报](research/notes/2026-12-25-untoned-2121-wsx4-2deb-ckt61-v7-report.md) · [前沿库](research/config/untoned-2121-wsx4-2deb-ckt61-v7-frontier.json)） | 虽在单点极端值上分别击穿 `10aaf1dda23f`（`1x` 极限 `3e55a0c2c87a` 达 `9.47798`；`5x` 极限 `e58997133385` `9.48090`、`dc0680eb1ae5` `u357/9.48366`、兰 5 满桶 `f16674090e75` `u357/9.48925`；全 7 对低右小指 `669f5e23f9b5` `rp=3.39%/9.50451`、`cfa76985cbb5` `rp=2.91%/9.50583`、`f3eeb3300c3f` `E:[en,iu]/9.51140`），但因 `p→R` 触发 `en/ian`（`ren/pian`）冲突撕裂且 `A/E/O→C` 引入 `C+E` 同指瓶颈，全库 54,689 评测无一方案在核心 `2x`（极限 `9.48566`）或 `3x`（极限 `9.48200`）超越现役生产兰系 `10aaf1dda23f`（`9.48774 / 9.48079 / 9.48195 / 9.48994, rp=2.91%`）；**阶段结论：暂不推荐 21×21 带调与无调共用同一套声母，各自保持自身口径最优声母布局** |
| 23×23 无调声韵探索与原生 `D=1` 易记前沿（12 月 26—30 日） | 沿用 23×23 键域与 `AVUIO`/`IVUAO` 五辅（`QZ/ZQ` 空桶，兰鹤韵对口径剔除 `ian/ua`），分两阶段推进：① 继承带调 `T2323-WSX5P-G9-M14-D1` 声母（`ec5d877c`，`k→S, AEO→/`）完成 99,749 次双轨精确评测，覆盖 8/7/6/5/4 兰鹤韵对与 `rp_ps`/`rp6`/`rp9` 右小指净化，将 8 对代表 `3ec74a02304f [C1]` 接入 R11（[ec5d 详报](research/notes/2026-12-26-untoned-2323-wsx5p-ec5d-ckt61-v7-report.md) · [精简 18 套库](research/config/untoned-2323-wsx5p-ec5d-ckt61-v7-frontier.json)）；② 放开声母穷举 429,020 组 `D≤2` 原生与兰／莲／带调借用声母（101 组锦标赛＋全部 17 个传统声母 `x→/` 160 组实测，累计 44,470 次双轨评测），锁定原生最优低右指 `D=1` 声母 `k→/ zh=K ch=; sh=E ØAEO=R`，在严格 `b2`（12 对）＋`rp_ps`（`P/ /P P; ;P` 全空）下打通 `12/12→4/12` 广义易记对帕累托全前沿，并对 `e199175a7109`（65,895 2-hop）与 `cde16cd0e256`（104,085 2-hop）完成 `[C1]/[C2]` 闭合与 `144×4,096` Minimax 审计，将 `cde16cd0e256 [C1]` 算齐全指标写入 R11；并追加完成 `cde16cd0e256` 邻域独立 `144×4,096` 辅序复核（0 超越）及 22 组 `D=1` 右小指零翘舌（类 `T2330` / 团音正交）声母精确证伪（[原生 D≤2 报告](research/notes/2026-12-28-untoned-2323-native-d1d2-rp6-ckt61-v7-report.md) · [精简 15 套库](research/config/untoned-2323-native-d1d2-rp6-ckt61-v7-frontier.json) · [易记对报告](research/notes/2026-12-29-untoned-2323-d1-ksl-mnemonic-pareto-report.md) · [帕累托库](research/config/untoned-2323-d1-ksl-mnemonic-pareto-ckt61-v7.json)） | 实证 23×23 无调同样应采用自身原生声母：`k→/ zh=K ch=; sh=E ØAEO=R`（`M=40, D=1`）较继承带调 `ec5d` 同档领先 `-0.019 ~ -0.031` 且右小指更低、桶数多 `+6~+9`，且在 `D=1` 下若强求右小指零翘舌（类 `T2330` 或团音正交）将受 24→23 鸽巢瓶颈迫使辅音共键，全线劣化 `+0.079 ~ +0.507`；无约束 `D=1` 低右指极限为 `727a6b54f17e [C1]`（`9.27755 / 9.20621`，`RP=7.20%`），`D=2` 极限为 `f0e05d8eaa2f [C1]`（`k→P p→S`，`9.26742 / 9.19829`，`RP=6.92%`）。R11 新增两套代表：① 沿用带调声母 8 兰鹤对 `3ec74a02304f [C1]`（`u399=381`，CKT 6.1 v7 `9.32225 / 9.25608`，CKT v5.2 `9.39906`，`RP=7.42%`）；② 原生最优 `D=1` 贴地易记代表 `cde16cd0e256 [C1]`（`u399=388`，4 严格易记 `ui/v, iong/ong, a/ia, ing/uai`＋`uan/vn`，词辅 `12/231/23 + 12/213/41`，CKT 6.1 v7 `9.28093 / 9.24439 / 9.22691 / 9.21138`，CKT v5.2 `9.34492 / 9.18015`，`homeS2=52.88%`，`RP=7.20%`，`SFB=8.08%`，全 `≥4/12` 档 `5x` 与满桶第 1）。同声母帕累托库另留 `15eb52ad4eda [C1/C2]`（4/12 总 `bal` 第 1，`9.27894 / 9.21270`）、`74d59ca54a55 [C1]`（`1x=9.27642` 超 `727a6b`）、`e199175a7109 [C1]`（6/12 最低 `SFB=7.91%`，`9.28082 / 9.22079`）、`2ba905e59bf7 [C1]`（8/12，`9.25613`）、`6496fccf559b [C1]`（10/12 仅 2 杂配，`9.26560`）与 `dca4c8c606b2 [C1]`（12/12 全易记，`9.30577`） |

早期 CKT v3/v4 的时间线、状态规模与负结果见 [`docs/POST_R11_EXPLORATION.md`](docs/POST_R11_EXPLORATION.md)，11 月至 12 月带调研究见各行报告。M-T1 的下界／保守值不与无调 M-R2 混排；表中分数属于各自模型版本、词辅合同与错误率快照，不能跨版本直接比较，也不代表全空间最优或真人输入速度。

2026-11-14 的[无调21×26局部下潜](research/notes/2026-11-14-untoned-production-v51-descent.md)在当时生产辅序、M40/D3/V1、Common399无重码及QZ/ZQ双空下找到研究候选：CKT v5.1由9.103000降至9.087580，移手、主行及传统当量改善，W峰值增加0.2313个百分点。该次研究未替换当时生产布局；报告同时列出已计算后停止的21×21结果。

随后完成[双空候选的完整邻域接力](research/notes/2026-11-14-untoned-2126-double-empty-closure.md)：840个不同状态全量评分、三个中心各283/283合法邻居覆盖，CKT v5.1进一步降至9.083773并达到该轮交换／迁移算子的一跳局部停滞。移手142.742905、S2主行44.1184%，记忆和双空约束保持；当量较上一候选略回退，仍优于原生产基线。该结论不代表全空间最优，未改生产部署。

[两步联动与较远布局续探](research/notes/2026-11-14-untoned-2126-coupled-basin.md)又新增320个完整CKT评分：112个预选两步终态、80个较远终态及128个较远点下降邻居，未突破9.083773。较远最优点从9.103572下降至9.087126；两步空间采用预选，尚未穷举其CKT。

## 代表方案性能

<!-- README_REPRESENTATIVES:START（由 tools/update_readme_representatives.mjs 生成，请勿手改） -->

本表保留历史 [CKT v4](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/main/docs/CKT_v4_SPEC.md) 成绩（越低越好，S005＝10），从冻结结果重算 NF4—R11，并列出早期速度极值、生产门禁方案和当时的实战均衡点。当前采用状态见下方「实战采用」；不以历史分数替代当前 CKT v5.2／CKT 6.1 v7。CKT v4 与历史「补全 CKT ms」不是同一数值轴；「—」表示未按旧指标补算。

| 方案 | 阶段／定位 | 键域 | M/D/V | U | CKT v4 ↓ | A7E-v5 / v4 / v6 ↓ | 补全 CKT ms ↓ |
|---|---|---:|---:|---:|---:|---:|---:|
| `SNF4-M37-AE-12` | NF4 | 21×26 | 37/4/0 | 399 | 9.195416 | 9.9692 / 10.6046 / 9.0590 | 67.855 |
| `R2-21X21-M38-01` | R2 | 21×21 | 38/0/5 | 373 | 10.084493 | 10.7153 / 10.7618 / 9.6446 | 86.832 |
| `R3-21X21-M43-06` | R3 | 21×21 | 43/0/5 | 373 | 9.861039 | 10.6631 / 10.6797 / 9.5851 | 95.221 |
| `R4-21X21-M41-07` | R4 | 21×21 | 41/0/5 | 373 | 10.062029 | 10.3236 / 10.7454 / 9.4286 | 88.827 |
| `R5-21X26-M39-09` | R5 | 21×26 | 39/3/2 | 399 | 9.233220 | 10.0252 / 10.6172 / 9.0640 | 68.716 |
| `R6-21X26-M42-16` | R6 | 21×26 | 42/1/5 | 399 | 9.352607 | 10.3905 / 10.6906 / 9.4175 | 70.856 |
| `R7-21X21-M40-01` | R7 | 21×21 | 40/0/5 | 373 | 10.006506 | 10.3619 / 10.7235 / 9.4840 | 87.031 |
| `R8-21X21-M40-01` | R8 | 21×21 | 40/0/5 | 373 | 9.939897 | 10.4131 / 10.7489 / 9.4988 | 82.038 |
| `R9-21X26-M37-05` | R9 | 21×26 | 37/4/0 | 399 | 9.237304 | 9.9382 / 10.5892 / 9.0343 | 67.490 |
| `R10-21X26-M39-08` | R10 | 21×26 | 39/5/0 | 399 | 9.237569 | 9.9167 / 10.5691 / 9.0195 | 67.324 |
| `R11-21X26-M39-05` | R11 冻结 | 21×26 | 39/5/0 | 399 | 9.234330 | 9.9158 / 10.5724 / 9.0241 | 67.215 |
| [`P3-Finetune-best`](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/97b58a868caab6734afd150b687ecc2e0a8333bf/research/milestones/finetune/finetune-batch-04-gen-0100.json) | P3 · 21×21 低温微调 | 21×21 | 40/0/5 | — | 9.420200 | — | — |
| [`U357-21X21-M40-D0`](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/11713b652cd6a2350d8bf6d0a16d3383d8f0038f/research/notes/2026-10-29-prodgate-directed-repair-final-report.md) | P4 · ProdGate／初代 | 21×21 | 40/0/5 | 357 | 9.716421 | 10.4733 / 10.8046 / 9.5129 | 89.917 |
| [`P5-Wide-best`](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/dc3b0ca4852d923f2384385910e3907eeb766d6e/research/seeds/ckt-v4/low-disp-20261026-gen0400/manifest.json) | P5 · 21×26 宽域速度极值 | 21×26 | ≤46/≤10/≤1 | — | 8.949768 | — | — |
| [`P6-D1-Speed`](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/7a7e154f3f7d0c86653ee15e755ccd72e866e5e2/research/milestones/strict-d0/2026-10-30-strict-d0-production-closure-report.md) | P6 · D≤1 速度极值 | 21×26 | 37/1/1 | — | 9.167862 | — | — |
| [`Overall-17`](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/7a7e154f3f7d0c86653ee15e755ccd72e866e5e2/research/milestones/strict-d0/2026-10-30-strict-d0-production-closure-report.md) | P6 · 低记忆均衡／初代 | 21×26 | 36/1/1 | 399 | 9.185254 | 10.8219 / 10.6847 / 9.5341 | 75.672 |
| [`P8-D3-Speed`](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/70545d9f182a97700f7b404e18487fb12738ce01/research/milestones/m40-d3/2026-10-31-m40-d3-production-final-report.md) | P8 · D≤3 速度极值 | 21×26 | 38/3/1 | — | 9.050693 | — | — |
| [`P8-D3-V0`](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/70545d9f182a97700f7b404e18487fb12738ce01/research/milestones/m40-d3/2026-10-31-m40-d3-production-final-report.md) | P8 · 基础元音原位极值 | 21×26 | 38/3/0 | — | 9.073755 | — | — |
| [`P8-v2-D3-Speed`](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/7ab6982/research/milestones/m40-d3-v2/2026-11-08-m40-d3-v2-production-final-report.md) | P8-v2 · 21×26 极速饱和 | 21×26 | 39/3/1 | 399 | 9.040617 | — | — |
| [`D3/V1 旗舰`](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/ea30b89/research/notes/2026-11-09-d3v1-ckt-v51-soft-balance-aux-order-robustness.md) | 2026-11 · 21×26 历史旗舰 | 21×26 | 40/3/1 | 399 | 9.083575 | — | — |
| [`QZ-e8f37a`](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/ee5d9ba/research/notes/2026-11-09-e8f37a-ckt-v51-aux-order-robustness.md) | 2026-11 · 21×21 历史旗舰 | 21×21 | 42/2/5 | 345 | 9.560735 | — | — |

另一个带调研究代表 [Pindu11-D11](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/ec47304/research/notes/2026-11-09-ckt-v51-toned-2121-pindu11-lowmd.md) 的 9.559142 是 **shape-only CKT v5.1**，记忆为该研究口径下的规则下界／守门值 24/26，437 是固定 11→7 韵列投影空间的带调占桶上界。这三项均不并入上表的 CKT v4、无调 M-R2 或 Common399 U 列。

P3/P5/P6/P8/P8-v2 的“速度极值”用于标记已探索地形，不等于可直接采用的生产方案；可投产性还需看人体工学门禁、重码和记忆成本。完整层级、状态规模与负结果见 [R11 后探索总览](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/main/docs/POST_R11_EXPLORATION.md)。

<!-- README_REPRESENTATIVES:END -->

## 实战采用

<!-- README_ADOPTION:START（由 tools/update_readme_representatives.mjs 生成，请勿手改） -->

<a id="production-layouts"></a>

截至 2026-12-30，[rime-snow-pinyin 的当前布局说明](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/README.md#current-layouts) 采用本项目的 **7 份布局、10 套生产双拼方案**。三份无调布局各由形辅和调辅两套方案共用，四份带调布局各用于一套形辅方案。

| 布局标识 | 编码范围 | 当前采用方案 | 研究来源 | 运行仓库 |
|---|---|---|---|---|
| `10aaf1dda23f` | 无调 21×21 | [冰雪兰道](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/snow_landao.schema.yaml)／[冰雪兰拼](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/snow_lanpin.schema.yaml) | [同族研究前沿](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/main/research/config/untoned-2121-wsx4-nv-qr-frontier.json) | [精确生产快照](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/docs/shenyun-10aaf1dda23f-source.json) · [生产实现与辅序](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/docs/landao.md) |
| `cde16cd0e256` | 无调 23×23 | [冰雪竹道](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/snow_zhudao.schema.yaml)／[冰雪竹拼](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/snow_zhupin.schema.yaml) | [研究前沿 C1](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/main/research/config/untoned-2323-d1-ksl-mnemonic-pareto-ckt61-v7.json) | [生产实现与辅序](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/docs/zhu.md) |
| `FINAL_M2_D2_CGX` | 无调 21×26 | [冰雪鹤道](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/snow_hedao.schema.yaml)／[冰雪鹤拼](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/snow_hepin.schema.yaml) | [研究配置](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/main/research/config/untoned-2126-final-m2-d2-cgx.json) | [生产实现与辅序](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/docs/hedao.md) |
| `T2121-WSX4-G8-M15-NV-QR` | 带调 21×21 | [冰雪莲道](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/snow_liandao.schema.yaml) | [研究配置 2debfa94](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/main/research/config/toned-2121-wsx4-nv-qr.json) | [生产实现与辅序](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/docs/liandao.md) |
| `T2323-WSX5P-G9-M14-D1` | 带调 23×23 | [冰雪柳道](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/snow_liudao.schema.yaml) | [研究配置 ec5d877c](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/main/research/config/toned-2323-wsx5p-g9-m14-d1.json) | [生产实现与辅序](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/docs/liudao.md) |
| `T2330-COL10-M11-D1-RP75` | 带调 23×30 | [冰雪蝉道](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/snow_chandao.schema.yaml) | [研究配置 65d506a4](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/main/research/config/toned-2330-col10-m11-d1-rp75.json) | [生产实现与辅序](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/docs/chandao.md) |
| `T2126-QAZ7-M15-RP34-ER` | 带调 21×26 | [冰雪鹮道](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/snow_huandao.schema.yaml) | [研究配置](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/main/research/config/toned-2126-qaz7-m15-er.json) | [生产实现与辅序](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/docs/huandao.md) |

当前模型比较见 [运行仓库 README 的完整 benchmark](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/README.md#current-benchmark)；实际编码、简码、选词与按键回放见 [研究报告与审计资料](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/README.md#research-evidence)。本仓库保存搜索方法、前沿与冻结配置；运行仓库保存生产路由、辅序及实际输入评测，两边的合同和指标版本需分别核对。

运行仓库的[5500 字实测总榜](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/reports/5500字_生产方案键频总榜.md)按批次列出十四套冰雪方案的实际按键，包含辅码、空格、Shift、标点与选重。这里的[连续双拼移手分](https://github.com/more-14-different/shuangpin-layout-benchmark/blob/main/docs/continuous-shuangpin.md)按每字两个声韵键建模，两者的统计单位和输入任务不同。

经典[冰雪键道](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/snow_jiandao.schema.yaml)与[冰雪三拼](https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/snow_sanpin.schema.yaml)仍随运行仓库发布，但不计入上表十套衍生方案。D3/V1、QZ-e8f37a、Overall-17 与 U357 是历史采用阶段，来源和成绩保留在上表之前的历史性能节，不再指向已经移除的初代 schema 或旧 README 锚点。

`10aaf1dda23f` 不在上述同族前沿 JSON 的候选集合中；其精确码表、辅序和来源哈希以运行仓库的生产快照为准。

布局来源与实装链接跟随两仓库的 `main`；精确复现版本应查看配置中的来源提交、数据哈希及对应报告。

<!-- README_ADOPTION:END -->

下载：[GitHub Releases](https://github.com/more-14-different/shuangpin-layout-benchmark/releases/latest) · [Gitee Releases](https://gitee.com/xie-chenzhu/shuangpin-layout-benchmark/releases)

[^common399]: 普通话的 399 个共同音节集合；本项目以它作为方案覆盖、二键唯一性与多项评测的共同口径。
[^memory]: 无调 M-R2 逐项计入非原键声韵映射与额外路由规则，M-R1 是其上一版口径。带调 M-T1 分列压缩规则下限和保守关联上界。运行仓库的跨组排名采用上界，结果仅为模型估算。
[^dv]: D 是 18 个传统单字母声母 `b/p/m/f/d/t/n/l/g/k/h/j/q/x/r/z/c/s` 的可用键集不再恰好等于同名原键的数量，明确不含翘舌声母，也不含零声母载体 A/E/O/W/Y；I＝D 加 W/Y 乱序，A＝I 再加 A/E/O 乱序；V 是 `a/e/i/o/u` 五个基础韵母的同口径乱序数量。因此保留原键同时增加飞键仍计乱序，例如 B04 的 E→E/U 使 A 增加 1，但不影响 I、D。所有非直映映射和额外路由费用都已进入 M，故 M 与 D 本身不因新增 A/I 诊断而修正；历史排名仍按 D+V。
[^u]: U 是实际占用的不同二键码数量。无调以 Common399 的 399 个音节为分母，带调以 1407 个合法带调音节为分母。跨域比较使用 U/N，同一音节域内 U 越小，重码越多。
[^ensemble]: A7E-v5 仅以 CKT 计时模型汇总冻结合同；A7E-v4 是同时汇总公开击键当量与几何模型的历史综合分，二者均越低越好。
[^v6]: v6-CW150 是实验性字词情景分：对 19 个合同的组内 CKT 加入 `150 ms × 非首选率`，并以 S005＝10 归一化；不含抽象 S2。
[^ckt]: [Conditional Keystroke Timing](https://github.com/zhanghaozhecn/conditional-keystroke-timing) 根据键对条件估算击键时间；“补全 CKT”还为重码桶追加固定规则后缀。
[^no-fly]: “飞键”指同一逻辑成分因上下文改走其他物理键；“无飞键”方案避免这种条件换键。
[^s005]: S005 是星空键道的同键域历史基线；本项目保留其原作条件首键和同口径冻结成绩。
[^nonfirst]: 按冻结字词频率统计音节或词条未落在首选候选的加权比例，用于区分高频重码与低频重码的实际影响。
[^aux]: 五辅是五个互斥的声调或形码辅助键。正文谈具体映射时，`AVUIO` 表示键道形辅“折、横、撇、竖、点”的有序键位，配对声调“一、二、三、四、轻”为 `IVUAO`，按形辅键序观察声调恒为 `42310`；数据字段 `auxiliaryClass` 及历史方案 ID 中的 `AEUIO` / `AVUIO` 仅是保留键／顶功键集合类别，不表示有序映射，也不一定等于 `tone` 使用的键集，实际声调与形辅映射以 `tone` 字段及语义转换为准。
[^contracts]: 「合同」是数据集、编码规则、路由、候选池、费用和参考归一方式的固定组合。历史 20 合同覆盖裸声韵、单字含辅和多种二字词场景；原生 CKT v5.2 使用四轨，CKT 6.1 v7 使用含五字及以上词的五轨，不能把它们都称作 20 合同或跨版本混排。
[^hf]: HF 是指定单字与词组合同中含辅码主行占比的较小值，用于约束较差场景而非只看平均值。
[^mx34]: [macroxue/shuangpin](https://github.com/macroxue/shuangpin) 的 moving-hand 模型逐键跟踪双手位置；MX34 在原生 30 键模型上扩展 `[ ] \\ '` 四键，分数越高越好，不含形辅、空格或选重。
