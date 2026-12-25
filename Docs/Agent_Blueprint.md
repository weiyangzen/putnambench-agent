# `b3e-math` Agent Blueprint

## 目标

以 **`b3ehive v3.3`** 极限精简数学核（`PROVE_LAW.md` ~375 tokens）为调度中枢，支持 **PutnamBench（首选） / Lean-Eval / ArXivLean / FATE** 多榜统一评测；通过 **单模型家族独立跑道（Neon / Carbon / DeepSeek）× 三路受控闭环（`bare` / `b3e_off` / `b3e_x4s`）** 客观衡量 Harness 与 `x4s v2 + CatCore` 静态范畴先验的真实增益，并由 Master 独占 **`Lean 4 + raisin-lean`** 双内核终审（仅 Master 写 `[x]`）。

## 核心流水线

```text
Frozen Benchmark Slice (SHA-256 pinned, read-only checkout)
  -> Arm Selector:
       bare    : statement only (B3_LOOP=null, B3_PRIOR=off)
       b3e_off : PROVE_LAW.md + single -> relay -> tree (B3_PRIOR=off)
       b3e_x4s : PROVE_LAW.md + priors/x4s_catcore_prior.md + single -> relay -> tree
  -> Single-Family Model Runner (neon | carbon | deepseek | codex | subagent | external)
  -> Worker Provisional Verification -> [_]
  -> Master-Only `scripts/b3e_verify.sh`:
       1. Forbidden-token gate (sorry/admit/axiom/unsafe/partial/implemented_by/native_decide)
       2. Imports + Theorem Header + `_solution` Abbrev Type immutability gate
       3. Isolated `lake env lean -o` (reusing benchmark `.lake` read-only) + `#print axioms`
       4. `tools/ExportKernelCompat.lean` -> `raisin-lean --strict-axioms --stats`
       5. Git clean before/after -> signed receipt -> [x]
  -> `scripts/b3e_bench_table.py --verify` (ONE unified Grand Table + per-column 🏅 🥈 🥉 + McNemar p)
```

## 防污染铁律

1. 公平对刷模式默认 **`retrieval_enabled = false`**，不检索 `awesome_theorems` / `ai4math` / `math4s-lean4-vault`。
2. [`priors/x4s_catcore_prior.md`](../priors/x4s_catcore_prior.md) 是静态公开、SHA-256 锁定、零题号零题解的 ~760 token 结构灵感文件，外部评审可 1 分钟全文审计。
3. 严禁修改 benchmark 仓内任何字节；严禁将 PutnamBench 生成的证明文本推送至公开仓库。
