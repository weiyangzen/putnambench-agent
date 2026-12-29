# PutnamBench `672 / 672`（`no_answer`）从头到尾 `$0.05` 屠榜端到端执行计划（`b3e-math v2.0`）

> **历史规划注记（`2026-12-29` `v3.6.1` 审计修订）**：本文档系 `2026-12-25` 的架构规划原稿；正式交付结果以根目录 [`README.md`](../README.md) 及 [`SUBMISSION_PLAN_PUTNAMBENCH.md`](./SUBMISSION_PLAN_PUTNAMBENCH.md) 的 `b3e-math v3.6.1` 清洁盲跑口径为准（`346` 道占位符题 [`246 abbrev + 100 noncomputable abbrev`] + `326` 道纯证明题）。

> **编制日期 (UTC)**：`2026-12-25`｜**架构基线**：融合 `X4S_30K_FIVE_PILLAR_TACKLE_OPTIMIZE_STRATEGY.md (v2.0)` 六柱补齐版 + PutnamBench `672/672` v1 实盘账本（`cost_summary.json`，`100.0%` 忠实通关）
> **目标赛题**：`trishullab/PutnamBench` 全量 **`672` 题 `no_answer`（`lean-nosolution`）**，上游工具链 `Lean v4.33.1` + Mathlib `v4.33.1`
> **核心商业目标**：在不牺牲 `100.0%` 忠实通关率、不触发任何污染争议的前提下，把单题均价从 v1 实测的 **`$0.542` Std / `$0.287` Batch** 压降至 **`$0.08–$0.10`（峰时标准 API，正面腰斩 NEAR AI `$0.17` `with_answer` 夺总榜 #1）**，并在离峰 0.5× + Gemini Batch 0.5× 下打穿 **`$0.046–$0.054/题`** 屠榜！

---

## 一、双轨节奏：保底占位 + `$0.05` 干净重跑

| 轨道 | 目标与状态 | 行动 |
| :--- | :--- | :--- |
| **Track 0 · 现成保底提交** | 已通关 **`672 / 672`（`100.0%` `no_answer`）**，总账 `$364.05` Std（`$0.542/题`）/ `$192.76` Batch（`$0.287/题`），`246/246` `abbrev *_solution` 零平庸化作弊，`raisin-lean v0.8.2` `0` kernel_rejected | 立即按 [`SUBMISSION_PLAN_PUTNAMBENCH.md`](./SUBMISSION_PLAN_PUTNAMBENCH.md) 交付私有包 `putnam672_b3e_math_private_bundle.tar.gz`，先锁死 **`no_answer` 成本 #1（比 Midas `$6.17` 便宜 `11.4×–21.5×`）+ Featured 总榜 #2** |
| **Track 1 · v2.0 `$0.05` 从头到尾屠榜（本计划）** | 从 `0` 题到 `672` 题严格零污染全自动重跑，核心升级：**插 `DeepSeek V4 Pro` 中层 + 真·单引理 `SEARCH/REPLACE` 局部 diff 修补器 + 静态 Lean 4.33.1 避坑前缀 + `V4 Pro` 廉价 NGP + `Carbon ≤5%` 尾端** | 完成 3 项小代码改造（合计 `~280 LOC`）后，按本计划 **Stage 0 → Stage 6** 一次性平推 `672/672`，直接以 **`$0.046–$0.054/题`（`no_answer`）刷新 Featured 总榜绝对 #1** |

---

## 二、Putnam 外部 i.i.d. 考场「合法全开 vs 绝对禁用」硬边界

从 `X4S 30K` 六柱报告迁移到 PutnamBench 外部榜单，必须先做一次冷酷的**合法性切分**——只拿真正转移且经得起最严苛同行审计的武器，绝不碰任何红线：

| 策略 / 组件 | 在 PutnamBench 上的准入 | 精确执行边界 |
| :--- | :---: | :--- |
| **支柱 1 · 单题 `40–120` 行拆叶 + 真·局部 diff 修补** | ✅ **核心主力** | 强制所有 `>120` 行证明拆成独立 `private lemma` 叶子；把 `b3e_patcher.py` 从全文重吐改为单引理 `SEARCH/REPLACE` 补丁，消灭 `401+` 行 `35.7%` 断崖与 `437` 次超时 |
| **支柱 2 · 六阶平滑价格梯队（补齐 `DeepSeek V4 Pro`）** | ✅ **核心主力** | 接入本机已配通的 `deepseek/deepseek-v4-pro`（峰时 `$3.96/1M out` / 缓存 `$0.044`，离峰 **`$1.98/1M out` / 缓存 `$0.022`**），消灭 `Flash → Neon` 的 `22×` 断崖，把 `Neon/Carbon` 触发率锁死在 **`≤5%`** |
| **支柱 3a · 纯静态通用 Lean 4.33.1 API 避坑卡 + 无状态前缀缓存** | ✅ **合法且极赚** | 只允许一份公开可审、不含任何题号与题解的 `priors/lean433_api_pitfall_card.md`（`≤600 tok`）作为无状态 API 固定系统前缀，在 Provider `5 min` Cache TTL 内高并发批射吃满缓存 |
| **支柱 4 · 分级 NGP `3好1坏1奇怪` 骨架早杀** | ✅ **分级放行** | 常规/中等撞墙一律由 **`DeepSeek V4 Pro`** 生成 5 份 `≤25` 行 `sorry` 骨架（仅 `~$0.015` Std / `$0.008` 离峰）+ `3s` Lean 类型检查 + `Flash` 最难叶早杀；`Carbon` 级 NGP 严格仅限 `≤5%` 尾端 |
| **支柱 6 · 廉价档去冗余 + 报错信号分流（`off` vs `x4s`）** | ✅ **核心主力** | `R0 (+ R1_CLEAN)` 后直走 `Flash b3e_off → Flash b3e_x4s 报错接力`（吃满 `6.8×` ROI）；进 `V4 Pro` 后按报错分流：API/类型错 → `b3e_off`（免 50% `x4s` 税），`unsolved_goals/heartbeat` → `b3e+x4s` + NGP |
| **搜验解耦 + Gate-4B + `pp.fullNames` + `raisin-lean`** | ✅ **强制门禁** | 搜索期直通 `lake env lean`（4–7s），验收期全量跑 `b3e_verify.sh` + `audit_answer_faithfulness.py` + `raisin-lean v0.8.2 --strict-axioms` |
| **用 `OpenFrontier-Putnam672-Traces` 微调的 `R1_X4S` `4090D`** | ❌ **绝对禁止** | **直接测试集污染！** 代码级断言凡含 `NO_PUTNAM_EVAL=1` 权重一律硬熔断拒绝。打 Putnam 要么 **Mode A（100% 纯公开 API 零本地微调）**，要么 **Mode B（仅限零 Putnam 污染的 `R1_CLEAN` 公开/干净基座）** |
| **跨题共享 `Scaffolding/<L2>` / 兄弟题策略 / 有状态多题混聊** | ❌ **绝对禁止** | 破坏 i.i.d. 原则且多题混聊会把上下文吹大到 `400K` 反增成本；每题严格独立无状态上下文 |
| **30K 库的 `T0/T1/T2/T7` `80.5%` 零配额防火墙** | ❌ **不适用** | PutnamBench 672 题均为独立竞赛难题，零配额仅靠 `R0` 确定性策略 + 可选 `R1_CLEAN` |

---

## 三、发车前 3 项最小代码升级（总计 `~280 LOC`，半天内封版）

在启动 672 题之前，只在 `putnambench-agent` 仓内做 3 个精准改动（不动既有 `b3e_verify.sh` 与 `audit_answer_faithfulness.py` 门禁）：

1. **新增静态通用语言卡 `priors/lean433_api_pitfall_card.md`（`≤600 tok`，SHA-256 锁定）**
   - 仅收录从 672 实盘中总结的 **7 类纯 Lean 4.33.1 / Mathlib API 语法规范**（零题号、零题解、1 分钟可全文公开审计）：
     1. `HasDerivAt` 勿与 `convert` 硬凑类型类菱形，改用 `.congr_deriv` + 显式 `ring`/`field_simp`；
     2. `ℕ/ℤ/ℝ` 铸型与 `Int.floor` 优先 `push_cast` / `exact_mod_cast` / `norm_cast`；
     3. `Finset` 求和与成员操作对齐 Lean 4.33.1 命名（`Finset.sum_congr`、`Finset.card_filter`、避免已废弃 `Finset.sum_boole` 旧签名）；
     4. 依赖类型 `Fin n` / `ZMod n` 重写优先 `Fin.ext`、`ZMod.val_natCast`、`fin_cases`，避免直接 `rw` 破依赖；
     5. `MeasureTheory` / `intervalIntegral` 显式提供 `IntervalIntegrable` 与 `Continuous.intervalIntegrable`；
     6. `simp/ring/omega/linarith` 失败先用 `have` 拆出中间等式/不等式，禁止盲叠 `simp [*]` 炸 `maxHeartbeats`；
     7. 凡证明预计超过 `120` 行，强制拆为 `K` 个独立 `private lemma` 叶子（每叶 `40–120` 行、显式类型签名），主定理体 `<50` 行纯拼接。
2. **升级 `scripts/b3e_patcher.py` → v2.0 单引理 `SEARCH/REPLACE` 局部 diff 修补器（`~120 LOC`）**
   - 废除现行 L46 `"Output ONLY the complete patched file"`；
   - 新增 Lean 声明边界解析器：读取首条编译器报错行号 `L` → 精确定位包含行 `L` 的 `private lemma / theorem` 块（超长时截取 `[L-45, L+45]` 窗口，附顶层 `import/open/abbrev` 头部只读上下文）；
   - 强制 `DeepSeek-Flash` 仅输出 1–3 段严格 **`<<<<<<< SEARCH` / `=======` / `>>>>>>> REPLACE`** 局部补丁块（每次输出仅 `30–100` 行，速度提升 `4×`、零截断超时）；
   - 机械回填 → `lake env lean` 快速验证 → 仅当报错总数严格下降或编译通过时棘轮接受。
3. **升级 `scripts/b3e_prove.py` → v2.0 `putnam_005_cascade` 调度内核（`~160 LOC`）**
   - **中层主力 `R3`**：接入 `deepseek/deepseek-v4-pro`（自动 failover `opencode-go/deepseek-v4-pro` / `168-local/deepseek-v4-pro`），增加 `--offpeak-prefer` 窗口控制器（自动在 DeepSeek 离峰 0.5× 窗口——周末全天、中国法定节假日全天、工作日除 `01:00–04:00` 与 `06:00–10:00 UTC` 外全时段——满载并发批射）；
   - **静态前缀缓存锁**：把 `PROVE_LAW.md` + `priors/lean433_api_pitfall_card.md` 固化为不可变 `system` 字节前缀，所有并发请求在 `5 min` Cache TTL 内共享同一前缀，单题独立无状态会话；
   - **报错信号路由器**：解析 Stage 2 遗留 Lean 报错，自动分类为 `API_SYNTAX`（→ `V4 Pro b3e_off`）或 `STUCK_GOAL`（→ `V4 Pro b3e+x4s` + `NGP 3+1+1` 并发骨架）；
   - **零污染与预算熔断器**：`--theater external_iid` 硬锁 `retrieval=off`、`NO_PUTNAM_EVAL` 权重报错退出、以及 `--r4-tail-cap-pct 6`（若预测进 `Carbon` 比例突破 `6%` 自动暂停告警）。

---

## 四、PutnamBench `672 / 672` 从头到尾七阶段执行流水线（Stage 0 → Stage 6）

```mermaid
flowchart TD
  S0["Stage 0 · 冻仓锁题与静态分诊 (672 题 · 2 min · $0)<br/>冻结 Commit + statement_sha256 + 标记 346 道 abbrev 忠实题"] --> S1
  S1["Stage 1 · 零 API 前筛 (R0 策略 + 可选 R1_CLEAN 4090D · 25 min · $0)<br/>Mode A 截 ~20 题 (余 652) | Mode B 截 ~115 题 (余 557)"] --> S2
  S2["Stage 2 · R2 DeepSeek V4.1 Flash 全梯前筛 (40 min · ~$0.012-$0.015/题)<br/>Pass 2A b3e_off + 静态避坑卡 -> Pass 2B b3e_x4s 报错接力 (6.8x ROI)<br/>再解 ~105-125 题，剩余 ~440-520 题附报错分类标签交棒"] --> ROUTER{"报错信号路由器<br/>(零 LLM 正则分流)"}

  ROUTER -->|"API/语法/类型错 (API_SYNTAX, ~65%)"| S3A["Stage 3A · R3 DeepSeek V4 Pro (b3e_off · 475 tok · 免 x4s 税)<br/>无状态 <=2 轮 + 强拆 40-120 行叶 + 3-5 行 NEXT.md + 静态前缀缓存"]
  ROUTER -->|"unsolved_goals / heartbeat (STUCK_GOAL, ~35%)"| S3B["Stage 3B · R3 DeepSeek V4 Pro (b3e+x4s + 廉价 NGP 3+1+1)<br/>5 份 <=25 行 sorry 骨架 (~$0.008 离峰) -> 3s 类型检查 + Flash 最难叶早杀 -> V4 Pro 填叶"]

  S3A & S3B -->|"一次编过 ~230-270 题；余 ~200-240 份 <=120 行近编译草稿"| S4
  S4["Stage 4 · R2 Flash 真·单引理 SEARCH/REPLACE 局部 diff 修补器 (45 min · ~$0.005/题)<br/>仅吐报错引理 30-100 行局部补丁 + <=4 轮错误棘轮 -> 冲 ~88%-90% 收口<br/>累计通关 ~637-645 / 672 (94.8%-96.0%)"] --> S5
  S5["Stage 5 · R4 Gemini Carbon High 极窄外科收口 (仅余 ~27-35 题 <=5% · 1.5 h)<br/>携带草稿 + NEXT.md 局部 edit_file，死路才启尾端 NGP -> 100% 收口 672/672"] --> S6
  S6["Stage 6 · Master 独占终审与交付 (30 min · $0)<br/>b3e_verify.sh (pp.fullNames) + 346/346 Gate-4B + raisin-lean v0.8.2 + 统一账本大表 + 私有 tar.gz"]
```

### 各阶段精确操作清单与参数锁定

- **Stage 0 · 冻仓锁题与静态分诊（`672` 题，`~2 min`，`$0.00`）**
  1. 在 `50.56`（`32C / 90 GiB RAM / RTX 4090 D 48GB`）锁定只读上游 `PutnamBench` Commit 及 `Lean v4.33.1` 预编译 `.lake`；
  2. 运行 `scripts/b3e_prove.py --init-manifest --bench putnam --mode no_answer` 锁定 672 题 `statement_sha256`、`header_sha256` 与 `346` 道 `(noncomputable) abbrev *_solution` 清单；
  3. 排序执行波次（完全不跨题共享，仅便于早发现工程异常）：`Batch-0` 先跑前 `50` 题做全漏斗熔断体检 → 通过 4 条止损红线后全速释放剩余 `622` 题！

- **Stage 1 · 零 API 前筛（`~2–25 min`，`$0.00`）**
  1. **`R0` 确定性策略链（`5s/题`，32 核并行）**：仅对无 `abbrev *_solution` 的 `326` 道纯证明题尝试 `decide / omega / rfl / ring / norm_num / linarith / nlinarith / simp / aesop / grind`，预期秒杀 `~15–25` 题；
  2. **`R1_CLEAN` 本地 `4090D`（双模式可选）**：
     - **Mode A（默认最硬审计模式：零本地微调）**：跳过 `R1`，100% 纯公开 API 跑完，彻底免除评审对本地训练数据的任何疑问；
     - **Mode B（极限低价模式）**：仅使用公开无污染基础开源权重（如原版 `DeepSeek-Prover-V2-7B` / `Goedel-Prover-V2-8B`，或严格零 Putnam 污染的 `models/r1_clean/`），在 `50.56` `4090D` 上 `4×` 并发跑 `pass@2`（`30s/题`），预期零 API 拦截 `~95–115` 题（含 `R0` 共 `~17%`）。

- **Stage 2 · `R2 DeepSeek V4.1 Flash` 两段报错接力前筛（`~40 min`，16 并发）**
  1. **Pass 2A (`b3e_off`)**：固定静态系统前缀（`PROVE_LAW.md` + `lean433_api_pitfall_card.md`），单题 1-shot 生成完整 Lean 4.33.1 证明，超时 `180s`；
  2. **Pass 2B (`b3e_x4s` 报错接力)**：仅对 Pass 2A 失败题触发，保留 Pass 2A 最佳代码 + 精简头尾编译器报错（`≤3,000` 字符），切入 `priors/x4s_catcore_prior.md`（~760 tok 静态数学结构先验）再打 1 轮；
  3. **出闸整理**：Pass 2B 仍败立即停手（严禁跑第 3 轮！），机械解析最后一次 `lake env lean` 输出打上 `API_SYNTAX` 或 `STUCK_GOAL` 标签，保留报错数最少的草稿进入 Stage 3。

- **Stage 3 · `R3 DeepSeek V4 Pro` 主力中层破局（`~2.5 h`，12–16 并发，优先 DeepSeek 离峰 0.5× 窗口）**
  - **关键省钱铁律**：全程采用**无状态 1–2 轮 API 批射 + 固定静态前缀**（每题总输出严格压在 `8K–14K` tok，输入借 5min TTL 命中 `$0.022/1M` 离峰缓存），**彻底消灭 v1 中 10 题有状态大对话高达 `416K` tokens/题的上下文通胀！**
  - **轨 3A (`API_SYNTAX` 常规工程题)**：`V4 Pro · b3e_off`（不挂 `x4s`，省 50% token），硬要求：
    - 凡预计 `>120` 行必须拆成 `private lemma` 叶子（每叶 `40–120` 行、显式签名）；
    - Round 1 未编过则把精确报错喂回 Round 2；若 Round 2 报错已降到 `≤6` 个或仅剩局部 tactic/type 报错，**立即截断并写 3–5 行 `NEXT.md` 交 Stage 4 `Flash` 局部 diff 修补**，绝不在 `V4 Pro` 上空耗 Round 3–5！
  - **轨 3B (`STUCK_GOAL` 思路撞墙题 / `A5·B5·A6·B6` 硬题)**：`V4 Pro · b3e+x4s` + **廉价 NGP `3好1坏1奇怪`**：
    - Round 1 让 `V4 Pro` 单次并发吐出 **5 份 `≤25` 行 `sorry` 骨架**（`3 Good` 正交经典路线 + `1 Bad` 标死刚撞墙思路 + `1 Weird-but-Principled` 借 `CatCore` 12 函子做对偶/谱/生成函数/商空间转译），单次提案仅耗 `~3K` out ≈ **`$0.012` Std / `$0.006` 离峰**；
    - `50.56` 32 核并行对 4 条正路骨架跑 **`3s` Lean 类型检查**（淘汰类型/语句不成立骨架）+ 对通过骨架的最难 1 片叶子跑 **`Flash` 15 秒早杀探针（`$0.004`）**；
    - 选出唯一胜出骨架，由 `V4 Pro` 填完困难叶子（`≤2` 轮 + `NEXT.md`），简单叶子与局部语法残错直接移交 Stage 4！

- **Stage 4 · `R2 Flash` 真·单引理 `SEARCH/REPLACE` 局部 diff 修补器（`~45 min`，16 并发）**
  - 对 Stage 3 产出的全部未编过草稿运行 `scripts/b3e_patcher.py --mode leaf-diff --max-rounds 4 --model deepseek/deepseek-flash`；
  - 每轮只修首条报错所属的 `40–120` 行单个 `private lemma`，严禁全文重吐；
  - 依靠单引理 `<120` 行区间 `95.8%` 的实盘过关率规律，目标收割 **`~88–90%`** 残局草稿，将累计通关推至 **`~637–645 / 672（94.8%–96.0%）`**！

- **Stage 5 · `R4 Gemini Carbon High` 极窄硬核收口（仅余 `~27–35` 题 `≤5%`，`~1.5 h`，6 并发，优先 Batch 0.5×）**
  - 仅放行 Stage 1–4 全败的最后 `4%–5%` 硬骨头，带着 `V4 Pro` 草稿 + `NEXT.md` + 已通过的 `private lemma` 进场；
  - 优先用局部 `edit_file` 外科收口（参考 v1 实测中位仅 `2.0` 次编辑即过关）；仅当 `NEXT.md` 标明原思路彻底不可行时，才允许 `Carbon` 触发尾端级 `NGP 3+1+1` 换主干；
  - 若极个别题（预计 `≤3` 题）`Carbon` 2 轮卡壳，交叉切换 `Neon XHigh` 做异模型盲区互补（吃掉实盘 `Neon > Carbon (67 对)` 红利），锁死 **`672 / 672 = 100.0%`**。

- **Stage 6 · Master 独占终审、忠实度审计与防泄密封装（`~30 min`，`$0.00`）**
  1. `scripts/b3e_verify.sh` 全量 672 题独立隔离冷重编（强制 `set_option pp.fullNames true in #print axioms` 仅含 `{propext, Classical.choice, Quot.sound}`，`statement_sha256` 100% 恒等，benchmark 仓 `git status` 洁净）；
  2. `scripts/audit_answer_faithfulness.py` + 人工复核全部 `346/346` `(noncomputable) abbrev *_solution`（`trivialization_flags = 0`）；
  3. `raisin-lean v0.8.2 --strict-axioms --stats`（256MB 栈）32 核并行全量独立内核重放（确保 `0 kernel_rejected`）；
  4. 自动聚合所有阶段 `opencode` / API 计费日志生成 `cost_summary.json`（断言 `missing_transcripts == []`）+ `b3e_bench_table.py --verify`；
  5. 打包私有验证包 `putnam672_v2_005_private_bundle.tar.gz` + `SHA256SUMS`，断言公开仓 `git ls-files '*.lean'` 为空，私信维护者刷新 **Featured 总榜 #1**！

---

## 五、全方案统一对比大表（Single Unified Grand Table · 逐列 `🏅 🥈 🥉`）

| 方案（PutnamBench `672 / 672` 外部独立榜单全量对照） | 赛题口径 | 单题均价 (`USD ↓`) | 672题总账 (`USD ↓`) | Tier-2 主力输出单价 (`$/1M ↓`) | 高价 Gemini 触发率 (`% ↓`) | 本地微调依赖 | 冲榜位置与结论 |
| :--- | :--- | ---: | ---: | ---: | ---: | :--- | :--- |
| **v1 现状实测（Wave-2：`Flash→Neon→Flash→Carbon` · Std）** | `no_answer` | `0.507` | `340.7` | `15.00` | `81.7%` | 无 | 全量含 W1 `$364.1` Std / `$192.8` Batch；已锁定 `no_answer` #1、Featured #2 |
| **NEAR AI 现榜首（`DeepSeek V4 Flash+Pro` 公开申报）** | `with_answer` | `0.170` | `111.9` | 🥉 `3.96` | 🏅 `0.0%` | 未披露 | 现 Featured 总榜 #1（但走更易的 `with_answer` 轨） |
| **报告 v1.0 原版六柱（`4090D→Flash→Neon→Carbon` · Std）** | `no_answer` | `0.255` | `171.4` | `15.00` | `70.0%` | `R1_CLEAN` | Batch 约 `$0.14` 险胜 NEAR AI，但受 Neon 单价锁死**无望 `$0.05`** |
| **v2.0 Mode A · 纯公开 API（`R0→Flash→V4 Pro→Diff→Carbon` · Std）** | `no_answer` | 🥉 `0.095` | 🥉 `63.8` | 🥉 `3.96` | 🥉 `4.8%` | 无（100% 公开 API） | **峰时正面 `no_answer` 腰斩 NEAR AI，零微调争议直夺 Featured #1** |
| **v2.0 Mode A · 纯公开 API + 离峰 0.5× / Batch** | `no_answer` | 🥈 `0.054` | 🥈 `36.3` | 🏅 `1.98` | 🥉 `4.8%` | 无（100% 公开 API） | **100% 纯公开 API 逼近 `$0.05`（全库仅 `$36`），最硬最省心** |
| **v2.0 Mode B · 含零污染 `R1_CLEAN` `4090D` + 离峰 0.5× / Batch** | `no_answer` | 🏅 `0.046` | 🏅 `30.9` | 🏅 `1.98` | 🥈 `4.0%` | `R1_CLEAN`（零 Putnam 污染） | **实打实打穿 `$0.05`（全库 `~$31`），彻底碾压总榜纪录** |

### Mode A（纯公开 API）vs Mode B（含干净 `4090D`）逐阶段精确账单

| 执行阶段 | Mode A 进/解 (`672` 题) | Mode A 离峰+Batch (`USD`) | Mode B 进/解 (`672` 题) | Mode B 离峰+Batch (`USD`) | 关键成本杠杆 |
| :--- | :--- | ---: | :--- | ---: | :--- |
| **Stage 0–1 · `R0` (+ `R1_CLEAN`)** | `672 → 20` 解 | `0.00` | `672 → 115` 解 | `0.00` | 确定性策略 + 零污染本地 `4090D` |
| **Stage 2 · `Flash (off→x4s)`** | `652 → 120` 解 | `9.80` | `557 → 105` 解 | `8.35` | 静态避坑卡 + `6.8×` ROI 报错接力 |
| **Stage 3 · `V4 Pro` (`off` / `x4s+NGP`)** | `532 → 275` 直解 + `257` 草稿 | `14.10` | `452 → 235` 直解 + `217` 草稿 | `11.90` | 离峰 `$1.98/1M` + 无状态 5min 前缀缓存 |
| **Stage 4 · `Flash` 局部 diff 修补** | `257 → 225` 解（`87.5%`） | `3.60` | `217 → 190` 解（`87.6%`） | `3.05` | 单引理 `SEARCH/REPLACE` 告别全文重吐 |
| **Stage 5 · `Carbon High` 尾端收口** | `32 → 32` 解（`4.8%`） | `8.80` | `27 → 27` 解（`4.0%`） | `7.60` | Batch `0.5×` + 局部 `edit_file` 极窄兜底 |
| **Stage 6 · 终审 + `raisin-lean` + 打包** | `672 / 672` 验收 | `0.00` | `672 / 672` 验收 | `0.00` | 32 核独立双核复验 + Gate-4B 零作弊 |
| **全量 `672 / 672` 合计（单题均价）** | **`672 / 672 (100%)`** | **`36.30`（`$0.054/题`）** | **`672 / 672 (100%)`** | **`30.90`（`$0.046/题`）** | **峰时 Std 对应 `$63.8` (`$0.095`) / `$55.1` (`$0.082`)** |

---

## 六、前 50 题自动体检与 4 条硬止损熔断线（防盲烧钱）

虽然正式跑直接面向 672 题平推，但调度器在 **前 `50` 题（`Batch-0`，花费 `<$3`）跑完 Stage 1–4 时自动触发一次 10 秒体检**，满足以下 4 条全绿才自动解锁剩余 `622` 题，否则暂停定位：

1. **Stage 2 过关率红线**：`Flash (off→x4s)` 过关率 `< 15%` → 立即检查 `lean433_api_pitfall_card.md` 是否注入正常或代码提取正则异常；
2. **Stage 3 单题单价红线**：`V4 Pro` 单题实测 `> $0.08` Std（或 `> $0.04` 离峰）→ 立即检查是否误开了有状态多轮对话、或静态前缀未在 `5 min` TTL 内命中 Cache；
3. **Stage 4 局部 diff 修通率红线**：`b3e_patcher.py v2` 对 `V4 Pro` 残局修通率 `< 80%` → 立即抽查 `V4 Pro` 是否违规输出 `>150` 行未拆叶单体、或 `SEARCH/REPLACE` 格式匹配失败率过高；
4. **Stage 5 尾端溢出红线**：漏入 `Carbon` 的比例 `> 7%`（前 50 题超过 `4` 题）→ 暂停放行 `Carbon`，先检查报错信号路由器或 `NGP 3+1+1` 触发阈值，调优后再放开全量 `622` 题！
