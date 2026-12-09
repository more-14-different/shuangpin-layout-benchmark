# 本地研究材料冷存索引

冷盘根目录：`N:\shuangpin_layout_benchmark`。所有批次统一收拢在冷盘 `archives/<archiveId>/` 与仓库 `docs/cold-storage/batches/<archiveId>/`，`payload/` 下保持仓库原始相对路径。首批沿用 `日期-捕获分支-捕获提交短哈希` 命名（2026-12-09 在不改写任何冻结文件字节的前提下从根目录移入 `archives/` 与 `batches/`）；新批次使用秒级 UTC 时间与随机后缀。

| 批次 | 捕获分支与提交 | 说明 |
| --- | --- | --- |
| [2026-11-28-main-fe5e46a](batches/2026-11-28-main-fe5e46a/README.md) | main · fe5e46ac6f9fd367129b783d2209712929618c4d | 11 组研究缓存；572 文件；5,958,227,600 字节（2026-12-09 统一收拢至 `archives/` 与 `batches/`，冻结哈希不变） |
| [20261209T093848Z-main-4741e73-78bd3a27](batches/20261209T093848Z-main-4741e73-78bd3a27/README.md) | main · 4741e73ee92fe7ec90a6556182afd9d8497c9440 | 8 组精简历史与校验材料；88 文件；319,028,038 字节（同步清理 2.85 GiB 可重建缓存与 3 个闲置 worktree） |

每批两端均保存字节完全一致的 README、manifest、校验程序和清理回执。manifest 的 `sourceRelative` 对应冷盘批次的 `coldRelative`；其中包含各批材料相关的历史时期、完整 commit 和分支谱系。缓存精确版本由逐文件 SHA-256 标识，不以目录日期代替生成来源。

冷盘内的这些材料没有进入 Git。运行依赖它们的历史实验、报告或测试之前，请按批次说明或使用 `just cold-storage-restore` 恢复所需目录。不要使用 `git clean -fdx` 清理研究工作区。

## 目录职责与统一布局

```text
热盘（仓库）                                      冷盘（N:\shuangpin_layout_benchmark）
docs/cold-storage/                                ├── README.md                （与仓库端字节一致）
├── README.md                                     ├── catalog.json             （与仓库端字节一致）
├── catalog.json                                  ├── archives/
├── .gitattributes                                │   ├── 2026-11-28-main-fe5e46a/
└── batches/                                      │   │   ├── manifest.json …  （与仓库端字节一致）
    ├── 2026-11-28-main-fe5e46a/                  │   │   └── payload/<sourceRelative>
    └── 20261209T093848Z-main-4741e73-78bd3a27/   │   └── 20261209T093848Z-main-4741e73-78bd3a27/
research/scratch/cold-storage-operations/         └── operations/              （发布／重定位／恢复回执）
```

| 职责 | 仓库端（热盘） | 冷盘端 |
| --- | --- | --- |
| 可变总索引／规则 | `docs/cold-storage/{README.md,catalog.json}` | 根目录 `{README.md,catalog.json}` |
| 各批次清单与说明 | `docs/cold-storage/batches/<archiveId>/` | `archives/<archiveId>/`，与 `payload/` 同目录 |
| 大型冻结数据 | 不提交；当前活跃数据留在原工作路径 | `archives/<archiveId>/payload/<sourceRelative>` |
| 维护／发布／恢复回执 | 本机忽略目录 `research/scratch/cold-storage-operations/` | `operations/`，引用 `archiveId` 与元数据哈希 |

`.gitattributes` 为本目录关闭 Git 换行转换，避免 Windows checkout 改变哈希绑定的元数据字节。所有机器生成文件应明确使用 UTF-8 与 LF；已冻结文件按原字节保存。没有备份需求时不预建 `snapshots/` 或内容寻址对象库。

## 热冷盘映射关系与资产分层规则

### 三层资产归属

每次仓库清理与归档前，按以下边界划分文件去向，避免把可重建垃圾塞进冷盘，也避免误删不可重建的历史证据：

| 层级 | 处理方式 | 典型范围 |
| --- | --- | --- |
| **热盘常驻** | 保留在主仓，不迁冷盘、不改写 Git 历史 | 全部 Git 追踪源码／测试／配置／`research/notes/`、当前 `a7_CKT_R11.html`、预编译 `research/ckt-v4-core/target/release/` 顶层程序、共享角色表 `tools/ckt_v4_upstream_role_tables.json`、本机操作回执 `research/scratch/cold-storage-operations/` |
| **冷盘归档（`move`）** | 经临时目录复制 → SHA-256 双端核验 → 删热副本 | 历史冻结成品与缘起（`old_publication/`）、跨实验共享网格／模板／编译内核（如 `f19-v52-audit`、`toned-2126-samecol`）、各次 R11 发布的轻量校验回执／截图／评分／配置、历史清理审计与归档脚本 |
| **可重建暂存（直接清理）** | 删除前记录路径、大小、SHA-256 与分类至 `cleanup-receipt.json`，不入冷盘 | R11 发布中间态 `payload.json`／`payload.gz`、中间阶段 `before.html`／`candidate.html`、上游字典临时副本（`base.dict.yaml`／`ext.dict.yaml`／`tencent.dict.yaml`）、Cargo `target/debug` 与 `release/{deps,build,.fingerprint,incremental}`、`__pycache__`／`.pytest_cache`／`.ruff_cache` |

### 路径映射与重定位规则

1. **主仓相对路径映射**：热盘 `<repoRoot>/<sourceRelative>` 严格对应冷盘 `<coldRoot>/<archiveRelative>/payload/<sourceRelative>`。所有相对路径不得包含盘符、`..` 或根目录前缀，严禁建立跨盘软链／junction。
2. **旁路 worktree 清理与映射**：删除闲置 worktree 前，必须先核验相对目标 Git 分支零未提交追踪修改且目标提交已并入 `main` 或已推送远端。若该 worktree 含有需保留的独有忽略缓存，按其**仓内相对路径**（例如 `research/.cache/toned-2126-samecol/...`）归档进新批次 `payload/`，并在 `manifest.groups[].sourceWorktree` 记录原 worktree 路径、分支与提交，确保符合 `verify_cold_storage.py` 的路径安全边界。
3. **冻结证据与运行期路径解耦**：批次 `manifest.json` 内的 `sourceRoot` 与 `coldRoot` 属于捕获时冻结证据（provenance），**永不原地改写**。实际定位、校验或恢复时，一律从 `catalog.json` 读取 `coldRootHint`（可由 `--cold-root` 覆盖）与每条记录的 `archiveRelative`／`metadataRelative`。当冷盘换盘符或目录重排（如将首批收拢进 `archives/`）时，仅更新 `catalog.json` 并在 `operations/` 写入重定位回执，已冻结批次的 SHA-256 保持完全不变。
4. **同名多版本解析**：同一 `sourceRelative` 可在不同批次对应不同 SHA-256。跨批查找时使用 `just cold-storage-locate` 按路径或哈希检索，显式指定 `archiveId` 恢复，不以目录日期猜测。

## 常用维护、检索与恢复入口

在仓库根运行：

```powershell
# 1. 元数据与索引校验（离线 / 挂盘双端一致）
just cold-storage-check
just cold-storage-check-mounted
just cold-storage-check-mounted 'X:/shuangpin_layout_benchmark'

# 2. 按 catalog.json 跨批检索热冷盘映射（支持路径子串或 SHA-256 前缀）
just cold-storage-locate 'old_publication'
just cold-storage-locate 'toned-2126-samecol'

# 3. 经 catalog.json 解析路径校验冷盘 payload 全量 SHA-256（兼容重定位与换盘符）
just cold-storage-verify-payload
just cold-storage-verify-payload '20261209T093848Z-main-4741e73-78bd3a27'

# 4. 冲突安全恢复：先暂存校验 SHA-256，同名异哈希拒绝覆盖，完成后双端写恢复回执
just cold-storage-restore '20261209T093848Z-main-4741e73-78bd3a27' 'research/.cache/toned-2126-samecol'

# 5. 运行冷存工具链单元测试
just cold-storage-test
```

`cold-storage-check` 不访问 N 盘，检查批次 ID、元数据哈希、路径边界、重复文件路径、捕获提交一致性及清单数量／字节数。`cold-storage-check-mounted` 额外检查两端索引和元数据字节一致；全量 payload 哈希校验使用 `cold-storage-verify-payload`（或单批 `verify.py --root '<批次冷目录>'`）。

## 持续归档与版本控制

Git 管理源码、公式规范、模型参数定义、归档约定和小型清单；冷盘保存大型冻结输入、历史输出和研究夹具。`catalog.json` 是可持续更新的批次目录，两端保存相同副本。它通过稳定的 `archiveId`、批次相对路径和 manifest SHA-256 找到文件，不依赖软链。盘符或仓库位置改变时更新目录中的位置提示，历史 manifest 内捕获的原路径仍保留。

代码提交与数据版本是两条独立轴：`captureCommit` 是归档时源码状态，不能证明每个被忽略缓存都在该提交下生成。分支名会移动，完整 commit 与文件哈希才是固定依据。方案、语料、成本表、候选路线、认知参数、参考方案和生产辅序发生变化，都可能产生新的数据版本。

### 每次新增批次

1. 创建只读计划（`plan.json`），明确数据所有者、文件范围、源路径和目标根；暂停相关写入任务。区分 `backup`（保留源）与 `move`（校验后删除源），并按上述三层规则区分归档项与可重建跳过项。
2. 默认先提交本次相关源码和配置，再冻结输入；记录 capture branch、完整 commit、相关文件 blob/hash。若归档未提交状态，必须额外保存完整差异和未跟踪输入的内容与哈希，不能只标记 dirty。记录生成来源无法确认的部分，不以当前 commit 填补。
3. 新批次使用 UTC 秒级时间戳、分支安全片段、commit 短哈希和随机后缀，例如 `20261209T093848Z-main-4741e73-78bd3a27`。已有批次 ID 保持不变；同一天同一 commit 可有多批，不覆盖旧目录。
4. 每批保留 `manifest.json`、`plan.json`、`README.md`、`verify.py`、追加式 `operations.jsonl`、`cleanup-receipt.json` 和 `completion.json`。按原始相对路径保存 `payload/`。先复制到本批次独立临时目录（`archives/<archiveId>.staging/`），核对源文件未变化及目标 SHA-256 完整，再原子重命名发布；中断时保留未完成状态，不能作为成功归档收录。
5. `move` 只有全部计划文件验证成功后才进入删除阶段；删除前再次双端核对源与冷副本的身份，变更文件保留。逐文件记结果；删除部分失败时记录部分完成，不能宣称完整迁移。
6. 新增 `catalog.json` 条目，记录 `metadataSha256`、文件数、字节数、模式、捕获提交与来源摘要。两端元数据校验一致后提交、推送 Git；记录最终文档 commit。记录该提交的发布回执单独保存于 `research/scratch/cold-storage-operations/` 与冷盘 `operations/`，不放进它自身的 Git 提交，避免哈希自引用。
7. 按需恢复优先使用 `just cold-storage-restore`（暂存目录验哈希后再迁入工作目录；遇到同名不同哈希文件先报告冲突，不覆盖，并写独立恢复回执，不改历史 manifest）。

manifest 一经成功发布就冻结。以后补充来源说明、目录重定位、空目录处理或更正，新增带时间和前序回执哈希的补充记录，再更新 `catalog.json`；不重写历史事实。

### 数据身份与复用边界

新批次逐组注明用途：冻结模型输入、公共语料、方案快照、评分夹具、实验结果、校验回执或历史成品。需要精确重算时，保存以下依赖身份；不适用的字段可空，未知来源明确标未知：

- 模型版本、实现 commit／源码哈希、冻结运动／错误率表哈希，以及外部依赖版本；
- 方案状态哈希、`toneKeysByTone`／`shapeKeysByMeaning` 语义及生产策略；
- 语料源哈希、筛选／截取规则、轨道与候选池合同；
- 认知参数、轨道权重、归一参考方案与其状态；
- 生成命令、随机种子（适用时）和对应输入输出哈希。

同一路径在不同时期可以指向不同哈希。catalog 可以同时收录多个版本；查找时按路径、文件哈希和口径选择，不能直接取“日期最新”的文件用于历史复现。已有相同哈希时可复用已验证批次，但必须明确引用 archiveId、文件路径和哈希；在实现依赖闭包校验前，每批继续自包含，不采用增量链或跨批删除。将来只有实测重复占用值得优化时，再考虑独立内容寻址对象库。

冷盘上的单份 payload 是归档；移除热副本后并不构成两份独立备份。Git 中的清单和 SHA-256 可识别缺失或损坏，但无法重建丢失的字节。不可重建的模型表、独有输入和关键实验结果应另有独立介质副本；普通可重算缓存按重算代价选择。

## 参考项目

- `D:\qq+wx-clean\TencentMediaBackupClean.ps1` 与其 README：独立 run ID，`plan.csv`、`results.csv`、`operations.jsonl`，复制校验与源删除分阶段；当前已观察到冷盘批次 `M:\data bak\qq file receive\21.qq 微信 资料备份\VisibleMedia\Runs\20261127_134318_a3540de0`。脚本默认值中的 `1？` 路径是占位，不能作为实际地址。
- `E:\MCP\Projects\event-logger\docs\youtube-summary-pipeline\storage-generations.md`、`ops\windows\youtube-summary\archive-storage-generation.ps1`：generation、仓库 commit、payload hash、独立校验与 cutover 回执。
- `N:\event-logger\catalog\README.md`：`archives/`、`catalog/`、`operations/`、`snapshots/` 的职责分离；冷盘不作运行依赖，不建立 junction／软链，冻结证据不原地改写。

本项目采用与 `N:\event-logger` 一致的 `archives/` + `operations/` 职责分离（索引 `README.md` 与 `catalog.json` 保持在根目录以与仓库 `docs/cold-storage/` 对称），所有新旧批次统一收拢在 `archives/` 与 `batches/` 下管理。
