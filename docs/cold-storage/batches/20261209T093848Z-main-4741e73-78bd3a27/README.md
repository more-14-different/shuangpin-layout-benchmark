# 2026 年 12 月精简研究归档与工作区清理

本批次按精简归档策略，将历史发布成品、`samecol-2126` 旁路 worktree 编译缓存、12 月 7–8 日五组 R11 发布校验回执/截图/配置及旧维护临时文件转移至冷盘，并同步清理可重建的 R11 暂存产物、三个已完结或已推送的闲置 worktree 目录以及已并入 `main` 的 34 个本地旧分支。

- 批次 ID：`20261209T093848Z-main-4741e73-78bd3a27`
- 捕获分支与提交：`main` · `4741e73ee92fe7ec90a6556182afd9d8497c9440`
- 模式与范围：`move`（精简归档，跳过可重建的大体积 `payload.json`/`payload.gz`、复制的 `*.dict.yaml`、中间态 `*.html` 与 `__pycache__`）
- 热盘仓库：`D:\C2D\Desktop\Code\Lua\inputMethod\shuangpin-layout-benchmark`
- 冷盘批次：`N:\shuangpin_layout_benchmark\archives\20261209T093848Z-main-4741e73-78bd3a27`
- 两端清单：仓库 `docs/cold-storage/batches/20261209T093848Z-main-4741e73-78bd3a27/` 与冷盘批次根目录（逐文件 SHA-256 一致）。
- 归档总量：**88 个文件，319,028,038 字节（304.25 MiB）**。

## 归档分组与谱系

以下相关提交与分支为追踪源码/报告的历史锚点，不代表每个忽略缓存均在对应提交精确生成；文件精确身份以 `manifest.json` 中的逐文件 SHA-256 为准。

| 相对路径 | 文件数 | 大小 | 历史时期与用途 | 相关提交 | 包含分支 |
| --- | ---: | ---: | --- | --- | --- |
| `old_publication` | 23 | 222.25 MiB | 2026-09-10 to 2026-12-02; frozen Sep publications, QQ group origin records, and pre-compaction 67-scheme R11 HTML | `94168d4` | `main` |
| `research/.cache/toned-2126-samecol` | 7 | 15.41 MiB | 2026-12-01; toned 21x26 same-column compiled CPU/GPU DLLs and template tables from sibling worktree shuangpin-layout-benchmark-samecol-2126 | `8df464b` | `research/toned-2126-samecol-v52` |
| `research/.cache/qaz7-er-r11` | 17 | 20.37 MiB | 2026-12-07; qaz7 er-regrouped R11 publication verification artifacts (slim archive: receipts, screenshots, scores, fixtures) | `a5dee27` | `main` |
| `research/.cache/wsx4-m15-policy-r11` | 12 | 20.01 MiB | 2026-12-07; wsx4 M15 robust auxiliary R11 publication verification artifacts (slim archive) | `4749c2f` | `main` |
| `research/.cache/ckt61-pair-merge-v7` | 4 | 2.24 MiB | 2026-12-08; CKT 6.1 pair-merge v7 R11 score refresh verification artifacts (slim archive) | `0e05109` | `main` |
| `research/.cache/wsx4-nv-qr-r11` | 17 | 20.31 MiB | 2026-12-08; WSX4 n/v QR R11 publication verification artifacts (slim archive) | `80cb619` | `main` |
| `research/.cache/final-m2-d2-cgx-r11` | 3 | 0.19 MiB | 2026-12-08; FINAL_M2_D2_CGX R11 publication browser receipt and keymap screenshot | `73616aa` | `main` |
| `research/scratch` | 5 | 3.48 MiB | 2026-11-27 to 2026-11-28; prior disk cleanup audit JSONs, migration scripts, and prod-2121 scratch tools zip | `ecaae45` | `main` |

## 跳过的可重建产物与工作区清理

1. **主仓 `research/.cache/` 可重建暂存产物（28 文件，2.85 GiB）**：跳过 `payload.json`、`payload.gz`、中间阶段 `before.html`/`candidate.html`、上游字典临时副本（`base.dict.yaml`/`ext.dict.yaml`/`tencent.dict.yaml`）及 `__pycache__`。全部文件均在删除前记录 SHA-256 与分类于 `cleanup-receipt.json`。
2. **三个闲置/孤立旁路 worktree（释放约 3.68 GiB）**：
   - `shuangpin-layout-benchmark-integration-20261122`（相对 `integrate/research-history-20261122` 零未提交修改，已并入 `main`）；
   - `shuangpin-layout-benchmark-samecol-2121`（相对 `research/toned-2121-samecol-v52` 零未提交修改，已推送 `origin`，本地分支保留，同时解除并清理失效路径的锁定 worktree 元数据）；
   - `shuangpin-layout-benchmark-samecol-2126`（相对 `research/toned-2126-samecol-v52` 零未提交修改，已推送 `origin`，本地分支保留；其 `research/.cache/toned-2126-samecol/` 已先归档入本批次）。
3. **本地 Git 卫生**：使用安全 `git branch -d` 删除 34 个已并入 `main` 的本地旧分支（保留 `main`、`research/toned-2121-samecol-v52`、`research/toned-2126-samecol-v52`），删除已完全合入 `justfile` 的冗余 `stash@{0}`，清理 4 个无 `.idx` 的孤立 pack 垃圾文件并执行 `git gc`；**未改写任何 Git 提交历史**。
4. **热盘保留项**：当前 `a7_CKT_R11.html`、`research/ckt-v4-core/target/release/`（27 个预编译 release 程序）、全部 Git 追踪的 `research/notes/`、`research/scratch/cold-storage-operations/` 与 `tools/ckt_v4_upstream_role_tables.json` 均保留在热盘。

## 校验与恢复

在仓库根目录校验冷盘本批次全部 payload：

```powershell
python -X utf8 docs/cold-storage/batches/20261209T093848Z-main-4741e73-78bd3a27/verify.py
```

若冷盘盘符变化，传入 `--root '<新批次根目录>'`。按需恢复到仓库根目录（先确认目标路径无同名冲突）：

```powershell
robocopy 'N:\shuangpin_layout_benchmark\archives\20261209T093848Z-main-4741e73-78bd3a27\payload' 'D:\C2D\Desktop\Code\Lua\inputMethod\shuangpin-layout-benchmark' /E /COPY:DAT /DCOPY:DAT /R:1 /W:1
python -X utf8 docs/cold-storage/batches/20261209T093848Z-main-4741e73-78bd3a27/verify.py --restored-root '.'
```
