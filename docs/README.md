# 发布审计资料

- [当前研究与生产采用](../README.md#current-research)：已保留的研究路线与当前四布局／六套生产方案，链接到运行仓库的实装和 benchmark。
- [同列研究精简同步与复现](research-history/samecol-2026-12-integration.md)：21×21／21×26 最终报告、源码、小型夹具及与后续 v7 发布的边界。

- [冷存索引与持续归档规则](cold-storage/README.md)：历史研究材料的冷热路径、版本清单、恢复与校验入口。

- `snapshot.json`、`review.md`、`release-audit.json`、`sources.md`：已发布 NF3 的冻结证据，保留原文件名与内容，避免破坏历史引用。
- `R11_release-audit.json`：R11 初版的冻结文件与浏览器验证记录；后续研究和发布另有独立回执，不能据此判断当前本地 HTML 的内容或哈希。
- `CKT_v4_SPEC.md`：CKT v4 的联合候选池、21×21/四码顶编码合约、随排名/视觉扫描/翻页递增的认知公式与发布门槛。
- `CKT_v4_CORPUS_AUDIT.json`：冰雪 base/ext/Tencent 的冻结哈希、词长规模与累计频率质量审计。
- `CKT_v4_PROTOTYPE_RESULTS.json`：S005、21×26、21×28 与 25×30 代表方案的 99% 频率质量原型验证结果；不是最终全方案排名。
- `CKT_v4_VALIDATION.md`：本轮缺陷复现、上游重建、34 键域、代表跑分、联合池影响和测试结论。
- `CKT_v4_RUST_KERNEL.md`：Rust 紧凑 CPU 参考内核、增量联合池、JS 逐项/真实四轨一致性及 GPU 接入门槛。
- `CKT_v4_BINARY_FORMAT.md`：阶段 2 的分块紧凑真实夹具、来源哈希、稳定枚举和复现方法。
- `CKT_v4_NATIVE_CORPUS.md`：阶段 3 的共享语料、独立方案状态、Rust 原生行生成和倒排增量更新。
- `CKT_v4_ANNEALING.md`：阶段 4 的 67 维规则状态、分尺寸 Common399 约束、约束感知提案、增量/全量混合退火和检查点。
- `CKT_v4_SEARCH_NEIGHBORHOOD.md`：阶段 5 的十类扩展提案、34 键空闲键引入、M/D/V 护栏、性能修复及各尺寸能力矩阵。
- `CKT_v4_AUTONOMOUS_EXPLORER.md`：代际短链、精确状态档案、代表种子选择、已探索区域避让和新盆地复核队列。
- `POST_R11_EXPLORATION.md`：按时间重组 R11 之后的 CKT v3/v4、21×21、21×26 与 U357 探索路线，标明已搜索区域、结论强度、负结果和证据分支。

可重复生成的截图、浏览器输出和完整研究环境不进入 Git。R11 复现材料按[冷存索引](cold-storage/README.md)定位或恢复；历史脚本引用的 `a7_CKT_R11_integrated_materials/` 等忽略目录不保证已经挂载或保留完整数据。
