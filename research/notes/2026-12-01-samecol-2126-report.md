# 21×26 带调双拼「4～7 列同列同韵」严格同口径探索报告（`M <= 18/21`, `D <= 2`）

- **实验分支**：`research/toned-2126-samecol-v52`（独立 worktree：`D:\C2D\Desktop\Code\Lua\inputMethod\shuangpin-layout-benchmark-samecol-2126`，未 push）
- **对标基准**：生产方案 **冰雪鹮道**（`T2126-V52-M4-ec60a3637a99`，见 `D:\C2D\Documents\rime-snow-pinyin\config\snow-zhudao-mapping.json` 与 `snow_huandao.schema.yaml`）
- **核心结论**：在严格保持与生产冰雪鹮道 100% 一致的 21×26 键位域、声调三排结构、辅码配置（`shapeKeysByMeaning = AEUIO`、`toneKeysByTone = IEUAO`、`toneDigitsByShapeMeaning = 42310`，词辅序 `21/12/23`）、且记忆账本与普通声母位移均不升（`M_lower <= 18`、`M_guard <= 21`、`D <= 2`）的条件下：
  1. **全部 8 个 4～7 列同列同韵几何族在 CKT v5.2、加倍认知成本 CKT v5.2 以及不依赖误差表的 CKT v5.1 上均大幅反超生产冰雪鹮道**；其中 **满 7 列标准指法同列 `qaz7`（`QAZ/WSX/EDC/RFV/TGB/YHN/UJM`）** 经 Stage 5 冷启动跨盆地突破与 16,464 合并拓扑穷举后，以 **CKT v5.2 = `8.560795`** 刷新全场总冠军纪录（领先冰雪鹮道 **`-0.080138`**，加倍成本 **`8.167050`** 领先 `-0.067439`，CKT v5.1 = **`8.550198`** 领先 `-0.078475`），且记忆保守值更低（`M = 18/19 < 18/21`、`D = 2`、`wy = 0`、`zero = 1`），左小指 `9.89% < 10.08%`、单字 SFB `5.50% < 5.68%`，同时自动满足 `wsx6`、`wsx5`、`wsx4`。另在冷启动独立谷底中发现两套超低记忆量 7 列精品：`qaz7_m17_zero2_dbl`（`8.564056`, 加倍 `8.162625`, **`M = 17/20`**）与 `qaz7_m16_zero1_5single`（`8.566720`, 加倍 `8.165647`, **`M = 16/19`**，5 列单根）。
  2. **6 列 `vsplit6` / 5 列 `vsplit5`（`WSZ/EDX/RFC/TGB/YHN/UJM`）** 达到 CKT v5.2 = **`8.573456`**（`-0.067477`），并在**加倍认知成本上以 `8.160071`（领先 `-0.074418`）取得全场最低**。
  3. **严格全人体工学帕累托占优解**：`wsz4_strict_ergo`（附带第 5 列 `UJN`，实际为 **5 列视觉同列 `WSZ/EDX/RFC/YHB/UJN`**）采用零小指翘舌声母 `k→R, l→S | zh→K, ch→V, sh→L, Ø→P`，在 **CKT v5.2 = `8.639332`（`-0.00160`）**、**CKT v5.1 = `8.626699`（`-0.00197`）**、**记忆量 `M = 17/19 < 18/21`** 以及 **全部五项人体工学指标**（左小指 `8.49%` vs `10.08%`、右小指 `3.89%` vs `5.09%`、最低主行 `36.00%` vs `35.19%`、最大单指 `26.69%` vs `26.95%`、单字异键同指 `3.96%` vs `5.68%`）上**同时全面优于生产冰雪鹮道**。

---

## 1. 评测口径、硬约束与硬件加速

### 1.1 硬约束（与冰雪鹮道 100% 同口径）
- **键位域（21×26）**：首码 21 键 `BCDFGHJKLMNPQRSTVWXYZ`（避开五辅键 `AEUIO`）；次码覆盖全部 26 键，声调三排与冰雪鹮道完全一致：上排 `QWERTYUIOP`（10 键）为二／三声，中排 `ASDFGHJKL`（9 键）为四声，下排 `ZXCVBNM`（7 键）为一／轻声。
- **辅码与语义不变量**：`shapeKeysByMeaning = AEUIO`（折横撇竖点）、`toneKeysByTone = IEUAO`（一二三四轻声）、配对不变量 `toneDigitsByShapeMeaning = 42310`，词辅序固定为冰雪鹮道的 `word2 = 21`、`word3 = 12`、`word4 = 23`（单字 2 码形辅）。
- **误差表与基线**：直接使用主仓库原始精确误差表 `error-profile-all-roles.json`（SHA-256 `4a1b9a67327915c2dd74ec6251867d80c7ac410a71c3e247d0f30c7e1fcbd70c`）与 `a7_CKT_R11.html` 语料载荷，1,407 个带调音节与生产 `snow-zhudao-mapping.json` 100% 一致，冰雪鹮道基线复现为 CKT v5.2 = `8.640932204`、加倍成本 = `8.234488645`、CKT v5.1 = `8.628672875`（Python/C++/JS 三方误差 `< 1.3e-13`）。
- **记忆量与声母位移预算**（严格按 `tools/toned_memory_audit.js` 精确 `M-T1` 账本，不引入任何同列折扣）：`M_lower <= 18`、`M_guard <= 21`、`D <= 2`、`F = 0`。
- **8 个 4～7 列同列同韵几何族**：
  - 7 列（QWERTY 物理上限）：`qaz7`（`QAZ/WSX/EDC/RFV/TGB/YHN/UJM`）、`wsz7`（`WSZ/EDX/RFC/TGV/YHB/UJN/IKM`）
  - 6 列：`wsx6`（`WSX/EDC/RFV/TGB/YHN/UJM`）、`vsplit6`（`WSZ/EDX/RFC/TGB/YHN/UJM`）
  - 5 列：`vsplit5`（`WSZ/EDX/RFC/TGB/YHN`）、`wsx5`（`WSX/EDC/RFV/TGB/YHN`）
  - 4 列：`wsx4`（`WSX/EDC/TGB/YHN`）、`wsz4`（`WSZ/EDX/RFC/YHB`）

### 1.2 本机配置与友好调度
- **硬件**：AMD Ryzen 9 7945HX（16C/32T）、31.2 GB RAM、NVIDIA GeForce RTX 4060 Laptop GPU（8 GB VRAM，Ada Lovelace `sm_89`）。
- **资源友好策略**：CPU 限制 10 线程并设置 `BELOW_NORMAL_PRIORITY_CLASS`，GPU 批处理显存占用极低并按温度阈值自动休眠退让。
- **双引擎加速架构**：
  - **OpenMP C++ 精确全量引擎**（`tools/samecol_2126_fast_cpu.cpp`）：完整复现 21×26 共享词池与 120 候选 6 槽软分页平衡（`balanced()`），代际标记哈希表零清零复用，10 线程吞吐 **`139.3 次精确全量评测/秒`**，与独立 JS 引擎误差 `0.00e+00`。
  - **RTX 4060 CUDA QAP 同排重标核**（`tools/samecol_2126_gpu_qap.cu`）：构建 230 态（`10² + 9² + 7²`）精确一元（单字＋三字词）与对称二次（二字词）矩阵，并嵌入 21×26 独有的 `word2 ↔ word3/word4` 跨词长首键重叠偏置（相关系数 `r = 0.9943`），单次 GPU 穷举约百万级置换并在 Top-K 上送回 C++ 精确全量复核。

---

## 2. 分阶段探索历程

| 阶段 | Git Commit | 方法与规模 | 关键进展（CKT v5.2，冰雪鹮道 = `8.640932`） |
| :--- | :--- | :--- | :--- |
| **Stage 0** | `71c80a6` | 1,407 音节全量校准生产 `snow-zhudao-mapping.json` + 模板导出 | 基线核验误差 `8.88e-15`，确认鹮道原布局 0 列同列同韵 |
| **Stage 0.5** | `3b88fff` | 编写并编译 OpenMP C++ 精确引擎与 RTX 4060 CUDA QAP 核 | C++ `139.3 eval/s`（误差 `0.00e+00`），GPU QAP 单位置换误差 `1.07e-14` |
| **Stage 1** | `1915615` | **GPU 穷举 21.38 亿同排重标置换**（覆盖鹮道本尊 + 24 个历史 21×26 拓扑） | 纯重标将差距缩至 `vsplit5 = 8.6930`、`vsplit6 = 8.7009`、`wsz7 = 8.7405`、`qaz7 = 8.7497` |
| **Stage 2A** | `0107506` | **13,618 个全结构 `D <= 2` 声母穷举初筛** + 3,612 个 AEO 扫掠 + GPU 重标 | 揭示 21×26 中 `zero-Y` 移入主行可领先静态 `Y` 约 `0.088` 分 |
| **Stage 2B** | `3181f6f` | **18,296 个「`zero-Y` 入主行 / 链式轮换」声母穷举** + AEO 扫掠 | 发掘 `M = 17/20, wy = 1` 及 `rp = 2.68%～3.93%` 多样化强声母池 |
| **Stage 2C** | `edba23f` | 核心 4 族（`wsx4/wsz4/vsplit5/vsplit6`）24 链×3 轮粗细交替退火 + GPU 重标 | `wsz4 = 8.6594`（`+0.0185`）、`vsplit6 = 8.6622`（`+0.0212`，`sfb = 5.13%`） |
| **Stage 2D** | `2ab6d1a` | 高列数 4 族（`wsx5/wsx6/wsz7/qaz7`）粗细交替退火 + GPU 重标 | **重大突破**：满 7 列 `qaz7` 发现 `k→R, p→S \| zh→K, ch→V, sh→P`，以 **`8.6213`（`-0.0196`）** 率先反超鹮道且 `M = 17/19` |
| **Stage 3A** | `79bb40f` | 全部 8 族深度耦合突破（穷举双根同步迁移 + 根韵×合并键耦合 + 跨族 GPU 迁移 + ILS） | **全部 8 个 4～7 列族全面大胜**：`qaz7 = 8.5656`（`-0.0754`）、`vsplit6 = 8.5735`（`-0.0675`，加倍 `8.1601`）、`wsz4 = 8.5736`、`wsz7 = 8.5852` |
| **Stage 3B** | `2b4f7d0` | 严格全人体工学独立赛道（32 组低右小指声母 + 耦合闭环） | 发现零小指声母 `k→R, l→S \| zh→K, ch→V, sh→L`，`wsz4` 以 **`8.6393`（`-0.0016`）** 实现全指标全面占优 |
| **Stage 4** | `deb8e6e` | 终版打包 + 16 候选独立原生 JS 全量复核 + Python/Node 自动化测试 | 全部 16 候选通过 JS 核验（`maxScoreDiff = 1.24e-13`，`maxErgoDiff = 5.55e-17`） |
| **Stage 5** | 本提交 | `qaz7` 极限下探：20,274 声母穷举 + 100% 穷举 16,464 合并拓扑 + 32 链 100% 随机冷启动 + 跨盆地协同 + 6 算子不动点收敛 + 18 候选 JS 复核 | **再破纪录**：新冷启动谷底将 `qaz7` 从 `8.5656` 压至 **`8.560795`（`-0.08014`）**，另得 `M=17/20`（`8.5641`）与 `M=16/19`（`8.5667`）；全部 18 候选 JS 误差 `< 1.3e-13` |

---

## 3. 终版决赛方案总表（全部经独立原生 JS 复核）

| 方案 ID | 列数／几何族 | CKT v5.2 | vs 冰雪鹮道 | 加倍成本 | CKT v5.1 | `M` / `D` / `wy` | 左小指 | 右小指 | 最低主行 | 最大单指 | 单字 SFB |
| :--- | :--- | ---: | ---: | ---: | ---: | :--- | ---: | ---: | ---: | ---: | ---: |
| `baseline_huandao` | 0 列（生产冰雪鹮道） | `8.640932` | `0.00000` | `8.234489` | `8.628673` | `18/21, D=2, wy=2` | `10.08%` | `5.09%` | `35.19%` | `26.95%` | `5.68%` |
| **`qaz7_best_v52`** | **7 列** `qaz7`（兼 `wsx6/5/4`） | **`8.560795`** | **`-0.08014`** | **`8.167050`** | **`8.550198`** | **`18/19, D=2, wy=0`** | **`9.89%`** | `7.47%` | `34.42%` | `28.02%` | **`5.50%`** |
| **`qaz7_m17_zero2_dbl`** | **7 列** `qaz7`（低 `M`＋低加倍） | **`8.564056`** | **`-0.07688`** | **`8.162625`** | **`8.553164`** | **`17/20, D=2, wy=0`** | **`10.00%`** | `7.49%` | `34.57%` | `27.73%` | **`5.45%`** |
| **`qaz7_m16_zero1_5single`** | **7 列** `qaz7`（超低 `M`＋5 单根列） | **`8.566720`** | **`-0.07421`** | **`8.165647`** | **`8.555827`** | **`16/19, D=2, wy=0`** | **`10.00%`** | `7.49%` | `34.56%` | `27.60%` | **`5.48%`** |
| **`vsplit6_best_v52`** | **6 列** `vsplit6`（兼 `vsplit5`） | **`8.573456`** | **`-0.06748`** | **`8.160071`** | **`8.558966`** | **`18/19, D=2, wy=0`** | `12.67%` | `7.48%` | `34.61%` | **`26.66%`** | `6.33%` |
| **`wsz4_best_v52`** | **5 列** `wsz4+UJN` | **`8.573613`** | **`-0.06732`** | **`8.180789`** | **`8.562610`** | **`18/19, D=2, wy=0`** | `11.92%` | `7.47%` | `34.57%` | **`26.83%`** | **`4.55%`** |
| **`wsz7_best_v52`** | **7 列** `wsz7` | **`8.585153`** | **`-0.05578`** | **`8.192085`** | **`8.574363`** | **`18/19, D=2, wy=0`** | `11.91%` | `7.47%` | `34.55%` | **`26.84%`** | **`4.88%`** |
| **`wsz4_strict_ergo`** | **5 列** `wsz4+UJN`（全工学占优） | **`8.639332`** | **`-0.00160`** | `8.263275` | **`8.626699`** | **`17/19, D=2, wy=0`** | **`8.49%`** | **`3.89%`** | **`36.00%`** | **`26.69%`** | **`3.96%`** |
| `wsx4_strict_ergo` | 4 列 `wsx4`（全工学占优） | `8.641666` | `+0.00073` | `8.263977` | `8.630508` | `18/19, D=2, wy=0` | **`9.42%`** | **`3.39%`** | **`35.91%`** | **`26.88%`** | **`4.30%`** |
| `wsz7_strict_ergo` | 7 列 `wsz7`（全工学占优） | `8.645846` | `+0.00491` | `8.259601` | `8.634495` | `18/19, D=2, wy=0` | **`9.74%`** | **`4.14%`** | **`35.99%`** | **`26.81%`** | **`5.27%`** |
| `vsplit5_strict_ergo` | 5 列 `vsplit5`（全工学占优） | `8.648194` | `+0.00726` | `8.257571` | `8.635067` | `18/19, D=2, wy=0` | **`9.95%`** | **`4.15%`** | **`36.00%`** | **`26.12%`** | **`5.44%`** |
| `qaz7_strict_ergo` | 7 列 `qaz7`（全工学占优） | `8.653839` | `+0.01291` | `8.295045` | `8.643544` | **`16/19, D=2, wy=0`** | **`9.94%`** | **`4.13%`** | **`35.87%`** | **`26.93%`** | **`4.73%`** |

---

## 4. 核心科学发现与机理分析

1. **为什么 21×26 同列同韵能够大幅反超不限同列的生产冰雪鹮道？**
   - 生产冰雪鹮道在声母上消耗了 `wy = 2`（`W→P, Y→L`），使 `M_guard` 触及上限 `21`，同时将 `rules`（多根韵组数）锁死在 `<= 5`，且 `ch` 与 `s` 合键、`zero-W` 与 `p` 合键。
   - 本次探索在严格 `D = 2, wy = 0`（`W/Y` 零位移！）下发现两套黄金声母重构：
     - **极速声母族（`k→R, p→S | zh→K, ch→V, sh→P, Ø→C`）**：`kr`/`ps` 互补归并一次性在右手腾出 `K`、`P`，叠加 21×26 原生空首键 `V`，使**三个翘舌声母全部拥有独立无重码键位**，且释放出 2 个 `M_guard` 预算（`M_guard = 19`）与 `rules <= 7` 的自由度，使 7 列 `qaz7` 的 CKT v5.2 直接暴降至 **`8.565553`**（领先 `-0.0754`）。
     - **零小指全工学声母族（`k→R, l→S | zh→K, ch→V, sh→L, Ø→P/C`）**：改由 `l→S` 腾出右手主行键 `L` 承接高频 `sh`，彻底消除右小指压力（`rp` 由 `7.46%` 骤降至 `3.39%～4.14%`，比鹮道 `5.09%` 还低 1% 以上），主行率跃升至 `36.0%`，单字异键同指压至 `3.96%`，并在 `wsz4`（实际 5 列视觉同列）上依然以 **`8.639332`** 反超冰雪鹮道。
2. **满 7 列 `qaz7` 的结构之美**：
   - 21×26 中五个不作首键的辅码键 `{A, E, U, I, O}` 具有天然的 `word2 ↔ word4` 零跨词长碰撞优势。`qaz7` 的 7 组完整指法同列 `QAZ`（含 `A`）、`EDC`（含 `E`）、`UJM`（含 `U`）与列外 `IKN`（含 `I`）、`OLM`（含 `O`）恰好让全部 5 个零碰撞键承接高频韵母（`a/ong`、`ao`、`ai/u/v`、`an`、`e/ei`），因此**即使解锁 `QAZ` 退化到 6 列、5 列或 4 列，优化器依然自动收敛回满 7 列 `qaz7`**——说明满 7 列同列同韵不仅记忆量极低，在 21×26 中本身就是极强的人体工学与速度吸引子。

---

## 5. 代表方案完整键位图

> 约定：`键[声母 | 韵根]`，`Ø` 表示统一零声母 `A/E/O`；辅码统一为 `AEUIO ↔ IEUAO`（`42310`），词辅序 `21/12/23`。

### 5.1 全场总冠军（满 7 列指法同列，6 算子精确不动点）：`qaz7_best_v52`（CKT v5.2 = `8.560795`, 加倍 = `8.167050`, v51 = `8.550198`, `M = 18/19, D = 2, wy = 0, zero = 1`）
- **声母**：`k→C, p→S`；`zh→K, ch→V, sh→P, Ø→R`；`W/Y` 及其他 16 个声母全部归位。
- **7 组完整同列韵**：`QAZ: a/ong` | `WSX: ao/eng` | `EDC: en/n` | `RFV: i` | `TGB: ng/ou` | `YHN: u` | `UJM: ai/ang/er`
- **其余 3 组韵**：`PHM: o/v` | `IKN: an` | `OLV: e/ei`

```text
上排(2/3声): Q[q|a ong]  W[W|ao eng]  E[-|en n]  R[r/Ø|i]  T[t|ng ou]  Y[Y|u]  U[-|ai ang er]  I[-|an]  O[-|e ei]  P[sh|o v]
中排(4声)  : A[-|a ong]  S[p/s|ao eng]  D[d|en n]  F[f|i]  G[g|ng ou]  H[h|u o v]  J[j|ai ang er]  K[zh|an]  L[l|e ei]
下排(1/5声): Z[z|a ong]  X[x|ao eng]  C[c/k|en n]  V[ch|i e ei]  B[b|ng ou]  N[n|u an]  M[m|ai ang er o v]
```

### 5.1b 超低记忆量 7 列精品：`qaz7_m16_zero1_5single`（CKT v5.2 = `8.566720`, 加倍 = `8.165647`, `M = 16/19, D = 2, wy = 0`；拆 `zero-O→N` 得 `qaz7_m17_zero2_dbl` = `8.564056`, 加倍 = `8.162625`, `M = 17/20`）
- **声母**：`k→C, p→S`；`zh→K, ch→V, sh→P, Ø→R`（`m17` 版将 `zero-O` 改至 `N`）。
- **7 组完整同列韵（含 5 列单根！）**：`QAZ: a/ong` | `WSX: ao/eng` | `EDC: ang` | `RFV: i` | `TGB: ou` | `YHN: u` | `UJM: an`
- **其余 3 组韵**：`IKN: en/ng/o/v` | `OLM: e/ei/er` | `PHB: ai/n`

```text
上排(2/3声): Q[q|a ong]  W[W|ao eng]  E[-|ang]  R[r/Ø|i]  T[t|ou]  Y[Y|u]  U[-|an]  I[-|en ng o v]  O[-|e ei er]  P[sh|ai n]
中排(4声)  : A[-|a ong]  S[p/s|ao eng]  D[d|ang]  F[f|i]  G[g|ou]  H[h|u ai n]  J[j|an]  K[zh|en ng o v]  L[l|e ei er]
下排(1/5声): Z[z|a ong]  X[x|ao eng]  C[c/k|ang]  V[ch|i]  B[b|ou ai n]  N[n|u en ng o v]  M[m|an e ei er]
```

### 5.2 加倍成本总冠军（6 列 V 型分指）：`vsplit6_best_v52`（CKT v5.2 = `8.573456`, 加倍 = `8.160071`, v5.1 = `8.558966`, `M = 18/19, D = 2, wy = 0`）
- **声母**：同 `qaz7_best_v52`（`k→R, p→S | zh→K, ch→V, sh→P, Ø→C`）。
- **6 组完整同列韵**：`WSZ: a/ong` | `EDX: en/ou` | `RFC: i` | `TGB: n/o` | `YHN: ang/er` | `UJM: ai/u/v`
- **其余 4 组韵**：`QKC: ao` | `PHM: eng/ng` | `ILN: an` | `OAV: e/ei`

```text
上排(2/3声): Q[q|ao]  W[W|a ong]  E[-|en ou]  R[k/r|i]  T[t|n o]  Y[Y|ang er]  U[-|ai u v]  I[-|an]  O[-|e ei]  P[sh|eng ng]
中排(4声)  : A[-|e ei]  S[p/s|a ong]  D[d|en ou]  F[f|i]  G[g|n o]  H[h|ang er eng ng]  J[j|ai u v]  K[zh|ao]  L[l|an]
下排(1/5声): Z[z|a ong]  X[x|en ou]  C[c/Ø|i ao]  V[ch|e ei]  B[b|n o]  N[n|ang er an]  M[m|ai u v eng ng]
```

### 5.3 严格全人体工学全面占优冠军（5 列视觉同列）：`wsz4_strict_ergo`（CKT v5.2 = `8.639332`, v5.1 = `8.626699`, `M = 17/19, D = 2, wy = 0`）
- **声母**：`k→R, l→S`；`zh→K, ch→V, sh→L, Ø→P`；`W/Y` 及其他 16 个声母全部归位。
- **5 组完整同列韵**：`WSZ: ao/eng` | `EDX: en/er/ou` | `RFC: n` | `YHB: ng/o` | `UJN: ang`
- **其余 5 组韵**：`TFV: i` | `PKM: ai/u/v` | `QGC: a/ong` | `OAN: an` | `ILM: e/ei`

```text
上排(2/3声): Q[q|a ong]  W[W|ao eng]  E[-|en er ou]  R[k/r|n]  T[t|i]  Y[Y|ng o]  U[-|ang]  I[-|e ei]  O[-|an]  P[p/Ø|ai u v]
中排(4声)  : A[-|an]  S[l/s|ao eng]  D[d|en er ou]  F[f|n i]  G[g|a ong]  H[h|ng o]  J[j|ang]  K[zh|ai u v]  L[sh|e ei]
下排(1/5声): Z[z|ao eng]  X[x|en er ou]  C[c|n a ong]  V[ch|i]  B[b|ng o]  N[n|ang an]  M[m|ai u v e ei]
```

### 5.4 满 7 列视觉同列全人体工学参考解：`wsz7_strict_ergo`（CKT v5.2 = `8.645846`, `M = 18/19, D = 2, wy = 0`, `lp = 9.74%`, `rp = 4.14%`, `home = 35.99%`, `sfb = 5.27%`）
- **声母**：`k→R, l→S`；`zh→K, ch→V, sh→L, Ø→C`。
- **7 组完整同列韵**：`WSZ: a/ong` | `EDX: en/ou` | `RFC: ao/n` | `TGV: i` | `YHB: ng/o` | `UJN: ang/er` | `IKM: ai/u/v`
- **其余 3 组韵**：`QFC: eng` | `OAN: an` | `PLM: e/ei`

```text
上排(2/3声): Q[q|eng]  W[W|a ong]  E[-|en ou]  R[k/r|ao n]  T[t|i]  Y[Y|ng o]  U[-|ang er]  I[-|ai u v]  O[-|an]  P[p|e ei]
中排(4声)  : A[-|an]  S[l/s|a ong]  D[d|en ou]  F[f|ao n eng]  G[g|i]  H[h|ng o]  J[j|ang er]  K[zh|ai u v]  L[sh|e ei]
下排(1/5声): Z[z|a ong]  X[x|en ou]  C[c/Ø|ao n eng]  V[ch|i]  B[b|ng o]  N[n|ang er an]  M[m|ai u v e ei]
```

---

## 6. 独立复核与测试证据

- 终版候选包：`research/notes/2026-12-01-samecol-2126-finalists-bundle.json`
- 独立原生 JS 复核报告：`research/notes/2026-12-01-samecol-2126-js-verification.json`
  - 全部 18 个方案通过 `tools/auxiliary_semantics.js`、`tools/toned_memory_audit.js`、`tools/explore_toned_2126.js`、`tools/score_toned_2121_ckt_v51.js`（v5.2 & v5.1）与 `tools/score_snow_jiandao_toned_benchmark.js` 独立复核。
  - 最大误差：`maxScoreDiff = 1.24e-13`、`maxDoubleDiff = 1.10e-13`、`maxV51Diff = 8.70e-14`、`maxErgoDiff = 5.55e-17`。
- 自动化回归测试：
  - `python -X utf8 -m unittest discover -s tests -p test_samecol_2126.py -v`：4/4 通过。
  - `node --test tests/ckt-v52.test.mjs`：7/7 通过。
