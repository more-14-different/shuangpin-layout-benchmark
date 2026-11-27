# 2026 年 11 月研究缓存冷存

本批次将 11 组低频研究缓存从工作仓库转移到 N 盘，保留原始字节与相对目录结构。迁移前工作树干净，分支为 `main`，提交为 `fe5e46ac6f9fd367129b783d2209712929618c4d`。迁移说明的提交会晚于这个捕获提交。

- 热盘仓库：`D:\C2D\Desktop\Code\Lua\inputMethod\shuangpin-layout-benchmark`
- 冷盘批次：`N:\shuangpin_layout_benchmark\2026-11-28-main-fe5e46a`
- 两端清单：仓库 `docs/cold-storage/2026-11-28-main-fe5e46a/` 与冷盘批次根目录。
- 路径对应：仓库 `<sourceRelative>` 对应冷盘 `payload/<sourceRelative>`。所有材料原来都在 `research/.cache/`。
- `manifest.json`：逐文件大小、SHA-256、原始修改时间、冷热盘路径，以及各组历史锚点、完整提交哈希、包含分支和捕获时分支 tip。
- `cleanup-receipt.json`：删除前校验与清理完成记录；区分已迁冷盘的文件和可重建的 release 编译中间产物。
- `verify.py`：独立校验冷存或恢复后的全部材料；需要 Python 3.11 或更新版本。
- `completion.json`：完成后的空间统计、保留程序校验结果与残留空目录说明。

迁移完成：572 个文件、5,958,227,600 字节均通过冷热两端 SHA-256 校验，原文件副本已移除；另清理 3,401 个 release 中间文件，约 1.08 GiB。27 个保留的 release 程序哈希不变。统计时本地文件逻辑大小约 5.68 GiB，压缩后的磁盘占用约 3.62 GiB（后续 Git 提交会带来少量变化）。此前残留的三个原目录及空子目录现已逐个验证为空，并以非递归命令逐项删除；完成时间与路径见 completion.json。

这些缓存被 Git 忽略。下表提交是相关源码或发布记录的历史锚点，并非每个缓存文件的精确生成提交；分支表示包含该历史提交的谱系，不证明文件最初在哪个分支生成。共享缓存可能包含后续多轮计算。原始文件身份以 SHA-256 为准。

| 原目录（位于 research/.cache） | 历史时期 | 相关提交 | 包含分支 |
| --- | --- | --- | --- |
| f19-v52-audit | 2026-11-19 起，共享审计网格 | 82dbcb9 | research/cr-frontier-gpu-anneal |
| um40-r11-publication-20261120 | 2026-11-20 UM40 发布 | 7053508 | research/cr-frontier-gpu-anneal |
| u7e-pinky-r11-20261121 | 2026-11-21 U7E 发布 | d29b7f5 | research/cr-frontier-gpu-anneal |
| untoned-frontiers-r11 | 2026-11-20 起，无调前沿发布 | e135c86 | research/untoned-cr7e-v52-20261119 |
| u7e-pinky-aux-final-20261121 | 2026-11-21 最终稳健辅码 | e5256af | research/untoned-cr7e-v52-20261119 |
| cr-production5-r11-20261117 | 2026-11-17 五个 CR 前沿 | e50b926 | research/cr-frontier-gpu-anneal |
| ckt-v52-publication-20261118 | 2026-11-18 CKT v5.2 发布 | 71ffbc1 | research/cr-frontier-gpu-anneal |
| cr-lan-f19-r11-20261117 | 2026-11-17 Lan f19 发布 | efa7c61 | research/cr-frontier-gpu-anneal |
| untoned-cr7e-far-v52-20261120 | 2026-11-20 远邻搜索与 U7X 发布 | d1c64de | research/untoned-cr7e-v52-20261119 |
| R11_integrated_replay | 2026-10-02 R11 发布谱系，后续复用 | 5de6c66 | main |
| untoned-2126-anneal-100k-20261115 | 2026-11-15 十万次退火；11-21 压缩归档 | b031079 | research/untoned-production-v51-descent-20261114 |

## 校验与恢复

冷盘并非 Git 远端，`git checkout` 不会恢复这些文件。离线时依赖这些缓存的历史复现、报告生成和部分测试无法直接运行。尤其 `R11_integrated_replay` 包含被多个研究脚本导入的 Python 模块，`f19-v52-audit` 的网格被后续审计直接读取。

在仓库根目录校验冷存：

```powershell
python -X utf8 docs/cold-storage/2026-11-28-main-fe5e46a/verify.py
```

若冷盘换了盘符，使用 `--root '<新的批次根目录>'`。恢复时先确认本地目标没有新产生的同名文件，避免覆盖新结果。按需复制一组，或恢复全部 payload：

```powershell
robocopy 'N:\shuangpin_layout_benchmark\2026-11-28-main-fe5e46a\payload' 'D:\C2D\Desktop\Code\Lua\inputMethod\shuangpin-layout-benchmark' /E /COPY:DAT /DCOPY:DAT /R:1 /W:1
# robocopy 返回值 0–7 为非失败，8 及以上为失败。
python -X utf8 docs/cold-storage/2026-11-28-main-fe5e46a/verify.py --restored-root '.'
```

恢复全部后校验全部文件；仅恢复单组时可依据 manifest 中对应组逐文件验证。复现实验时以相关完整提交及源码为参照，当前捕获提交包含整合后的历史代码；不要只凭目录日期假定某次 checkout 就能直接重建全部环境。上游词库和外部依赖仍需对应工作流要求的版本。

## 可重建产物与保留材料

本轮清理 release 的 `deps`、`build`、`.fingerprint`、`incremental`，不归档这些编译中间产物。顶层 `.exe`、`.dll`、`.pdb` 等现成程序保留，包含可能已无对应源码的历史临时程序。下次 Cargo 编译会重建依赖；按需使用 `cargo build --locked --release --manifest-path research/ckt-v4-core/Cargo.toml --bin <程序名>`，CUDA 程序仍需相应 feature 和工具链。

源码、测试、正式研究记录、种子、里程碑、Git 历史、当前 `a7_CKT_R11.html`、常用语料和 `main-code-ckt` 缓存继续留在热盘。此前已经清除 debug 构建并对研究缓存启用 NTFS 压缩。
