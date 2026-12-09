# 本地研究材料冷存索引

冷盘根目录：`N:\shuangpin_layout_benchmark`。首批沿用 `日期-捕获分支-捕获提交短哈希` 命名；新批次使用下述秒级 UTC 时间与随机后缀。`payload/` 下保持仓库原始相对路径。

| 批次 | 捕获分支与提交 | 说明 |
| --- | --- | --- |
| [2026-11-28-main-fe5e46a](2026-11-28-main-fe5e46a/README.md) | main · fe5e46ac6f9fd367129b783d2209712929618c4d | 11 组研究缓存；572 文件；5,958,227,600 字节 |
| [20261209T093848Z-main-4741e73-78bd3a27](batches/20261209T093848Z-main-4741e73-78bd3a27/README.md) | main · 4741e73ee92fe7ec90a6556182afd9d8497c9440 | 8 组精简历史与校验材料；88 文件；319,028,038 字节（同步清理 2.85 GiB 可重建缓存与 3 个闲置 worktree） |

每批两端均保存相同的 README、manifest、校验程序和清理回执。manifest 的 `sourceRelative` 对应冷盘批次的 `coldRelative`；其中包含各批材料相关的历史时期、完整 commit 和分支谱系。缓存精确版本由逐文件 SHA-256 标识，不以目录日期代替生成来源。

冷盘内的这些材料没有进入 Git。运行依赖它们的历史实验、报告或测试之前，请按批次说明恢复所需目录。不要使用 `git clean -fdx` 清理研究工作区。

## 目录职责与维护入口

| 职责 | 仓库端 | 冷盘端 |
| --- | --- | --- |
| 可变总索引／规则 | `docs/cold-storage/{README.md,catalog.json}` | 根目录 `{README.md,catalog.json}` |
| 新批次清单和说明 | `docs/cold-storage/batches/<archiveId>/` | `archives/<archiveId>/`，与 payload 同目录 |
| 首批兼容路径 | `docs/cold-storage/2026-11-28-main-fe5e46a/` | `2026-11-28-main-fe5e46a/` |
| 大型数据 | 不提交；当前使用的数据仍在原工作路径 | 批次内 `payload/<sourceRelative>` |
| 维护／发布回执 | 小型关键回执可随批次提交；本机发布回执在忽略目录 `research/scratch/cold-storage-operations/` | `operations/`，引用 archiveId 和元数据哈希 |

只在实际产生新批次时创建 `batches/` 和 `archives/`，不预建空目录。路径由 catalog 的 `metadataRelative` 与 `archiveRelative` 分别解析，不要求两端父目录同名。现有首批原址和全部 hash-bound 元数据保持不变；没有备份需求时也不预建 `snapshots/` 或内容寻址对象库。

`.gitattributes` 为本目录关闭 Git 换行转换，避免 Windows checkout 改变哈希绑定的元数据字节。所有机器生成文件应明确使用 UTF-8；已冻结文件按原字节保存。

在仓库根运行：

```powershell
just cold-storage-check
just cold-storage-check-mounted
# 更换冷盘位置后：
just cold-storage-check-mounted 'X:/shuangpin_layout_benchmark'
```

第一项不访问 N 盘，检查批次 ID、元数据哈希、路径边界、重复文件路径、捕获提交的一致性及清单数量／字节数。第二项还检查两端索引和元数据一致；不会扫描大型 payload，也不验证 commit 对象是否存在。全量数据校验继续使用各批次的校验入口，例如首批 `verify.py --root '<批次冷目录>'`。

## 持续归档与版本控制

Git 管理源码、公式规范、模型参数定义、归档约定和小型清单；冷盘保存大型冻结输入、历史输出和研究夹具。`catalog.json` 是可持续更新的批次目录，两端保存相同副本。它通过稳定的 `archiveId`、批次相对路径和 manifest SHA-256 找到文件，不依赖软链。盘符或仓库位置改变时更新目录中的位置提示，历史 manifest 内捕获的原路径仍保留。

代码提交与数据版本是两条独立轴：`captureCommit` 是归档时源码状态，不能证明每个被忽略缓存都在该提交下生成。分支名会移动，完整 commit 与文件哈希才是固定依据。方案、语料、成本表、候选路线、认知参数、参考方案和生产辅序发生变化，都可能产生新的数据版本。

### 每次新增批次

1. 创建只读计划，明确数据所有者、文件范围、源路径和目标根；暂停相关写入任务。区分 `backup`（保留源）与 `move`（校验后删除源）。
2. 默认先提交本次相关源码和配置，再冻结输入；记录 capture branch、完整 commit、相关文件 blob/hash。若归档未提交状态，必须额外保存完整差异和未跟踪输入的内容与哈希，不能只标记 dirty。记录生成来源无法确认的部分，不以当前 commit 填补。
3. 新批次使用 UTC 秒级时间戳、分支安全片段、commit 短哈希和随机后缀，例如 `20261128T010203Z-main-0dfe0af-a1b2c3d4`。现有批次 ID 保持不变；同一天同一 commit 可有多批，不覆盖旧目录。
4. 每批保留 manifest、操作计划、逐文件哈希、追加式操作日志、校验结果、删除回执和恢复说明。按原始相对路径保存 payload。先复制到本批次独立临时位置，核对源文件未变化及目标完整性，再发布已验证状态；中断时保留未完成状态，不能作为成功归档收录。
5. `move` 只有全部计划文件验证成功后才进入删除阶段；删除前再次核对源与冷副本的身份，变更文件保留。逐文件记结果；删除部分失败时记录部分完成，不能宣称完整迁移。
6. 新增 catalog 条目，记录 manifest hash、文件数、字节数、模式、捕获提交与校验回执。两端元数据校验一致后提交、推送 Git；记录最终文档 commit。记录该提交的发布回执单独保存，不放进它自身的 Git 提交，避免哈希自引用。
7. 按需恢复到暂存目录，验哈希后再放入工作目录；遇到同名不同哈希文件先报告冲突，不覆盖。恢复事件写新回执，不改历史 manifest。

manifest 一经成功发布就冻结。以后补充来源说明、空目录处理或更正，新增带时间和前序回执哈希的补充记录，再更新 catalog；不重写历史事实。首批是旧格式，已有可变 README、completion 回执；本次 catalog 为这些文件建立哈希基线，后续从此基线追加。

### 数据身份与复用边界

新批次逐组注明用途：冻结模型输入、公共语料、方案快照、评分夹具、实验结果或临时运行数据。需要精确重算时，保存以下依赖身份；不适用的字段可空，未知来源明确标未知：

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

本项目保留首批物理目录原址，新批次按 `batches/`／`archives/` 约定落盘；不照搬数据库轮换工具。
