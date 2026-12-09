# 2026-12-09 历史探索大文件工作树精简记录

- 基准提交（完整历史保留，未改写 Git 历史）：`19b15b69c8c45a108c08a0288422820da86db68d`
- 精简文件数：**151** 个（均为 2026-11 历史探索原始分数/搜索大文件）
- 释放工作树空间：**635.46 MiB**（666,330,541 字节）
- 完整逐文件 SHA-256 与来源提交清单：`research/notes/2026-12-09-historical-bulk-compaction.json`

## 保留边界与验证

- 保留全部 `research/notes/*.md`、`*.csv` 文档与 `2026-11-22-history-integration.json` 中的全部 `preservedArchivePaths`；
- 保留核心测试与 12 月活跃发布工具的全部直接及传递依赖；
- 精简后验证通过：`cold-storage-check`、`cold-storage-test` (3/3)、`research-history-check`、`research-history-node-test` (71/71)、`research-history-python-test` (24/24)、`main-code-ckt-legacy-test` (10/10)、`readme/ui/v61/qr` (20/20)、`sync_keymap_link_colors.js --check`。

## 按需恢复

所有精简文件均完整保留在 Git 提交历史中，可按需单文件无损恢复：

```powershell
git checkout 19b15b69c8c45a108c08a0288422820da86db68d -- <path>
```
