# `b3e-math` Docs

本目录保存多榜通用极简证明 Harness（`b3e-math`）的架构蓝图与榜单交付操作手册。

| 文档 | 用途 |
|---|---|
| [Agent_Blueprint.md](Agent_Blueprint.md) | `b3ehive v3.3` 极简数学核、3-Arm 消融、`raisin-lean` 双核与 `x4s/CatCore` 防污染架构 |
| [Leaderboard_Runbook.md](Leaderboard_Runbook.md) | PutnamBench (`no_answer` + 成本 Pareto)、Lean-Eval 与双核复验操作手册 |

核心入口：[`../scripts/b3e_prove.py`](../scripts/b3e_prove.py)、[`../scripts/b3e_verify.sh`](../scripts/b3e_verify.sh)、[`../scripts/b3e_bench_table.py`](../scripts/b3e_bench_table.py)（兼容旧入口 [`../scripts/putnam_loop.py`](../scripts/putnam_loop.py)）。
