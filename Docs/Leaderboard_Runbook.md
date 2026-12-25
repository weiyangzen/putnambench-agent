# `b3e-math` Multi-Benchmark Leaderboard Runbook (2026-12-24)

## 1. 先跑离线自测（0 Token 消耗）

```bash
python3 scripts/self_test.py
```

确认全部通过：`PROVE_LAW.md` 与 `x4s_catcore_prior.md` token 上限及零污染检查、6/6 负例对抗门禁、三路 Mock 闭环与统一大表奖牌校验。

## 2. 主战场一：PutnamBench（`no_answer` 优先 + 成本 Pareto）

- 上游工具链已更新至 **`leanprover/lean4:v4.33.1`** + Mathlib `v4.33.1`。
- `with_answer` 轨已被 5 家刷满 `672/672`，官方首页主榜已切换为 **全解最低均价**（参考锚点：`NEAR AI` `0.17 USD/题`、`Forall` `3.52 USD/题`、`Humanfia` `44.50 USD/题`）。
- **`no_answer` 轨（含 346 道需自推答案题 + 326 道纯证明题）** 仅 3 条官方记录（参考锚点：`Midas Prover` `672/672` @ `6.17 USD/题`, `PARTIAL`），尚无全开源（`FULL`）`672/672`！
- **交付边界**：严格不公开证明文本；冻结 Commit、工具链、题单、成本、双核收据与预印本后，私信 `george.tsoukalas@utexas.edu`。

## 3. 主战场二：Lean-Eval（公开自动评测榜）

- 冻结 `v1` 共 `128` 题（#1 `Forge` `109`，#2 `Humanifa` `103`，剩余 `14` 题全网零解），工具链需对齐 `supported-toolchains.json`（`v4.36.0` / `v4.37.0` / `v4.38.0-rc2`）。
- 通过 `https://lean-lang.org/eval/submit/`（安装 `LeanEval Source Reader` 与 `lean-eval-bot`）公开提交，由官方 `comparator` 自动记分。

## 4. `raisin-lean` 双核独立认证

- 将 `50.249` 上通过 25/25 对抗测试的静态 ELF64 `raisin-lean` 部署至 `50.56`（AMD Zen 4 AVX-512，原生兼容）：
  `RAISIN_LEAN_BIN=~/bin/raisin-lean`
- `scripts/b3e_verify.sh` 自动通过 `tools/ExportKernelCompat.lean` 导出单定理安全闭包并运行 `raisin-lean --strict-axioms --stats`。
- 加上 `--require-raisin-lean` 可将双核验证升级为强制 `[x]` 门禁。

## 5. 统一大表报告规则

所有三路对刷（`bare` / `b3e_off` / `b3e_x4s` × `neon` / `carbon` / `deepseek`）及官方自报 `[Ref]` 锚点，**必须统一通过**：

```bash
python3 scripts/b3e_bench_table.py --runs <RUN_DIRS...> --reference-track putnam_no_answer --verify
```

渲染为**单一统一大表 + 逐列独立 `🏅 🥈 🥉` 奖牌 + Exact McNemar 配对检验**。
