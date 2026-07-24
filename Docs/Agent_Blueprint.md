# PutnamBench Agent Blueprint

## 目标

在不修改 PutnamBench checkout、不公开题目证明的前提下，运行可重复的
Lean theorem-proving evaluation。每个候选都必须经过独立 Lean 编译；worker
只能产生 `[_]`，master 才能产生 `[x]`。

## 组件路由

```text
PutnamBench source
  -> intake / answer-track split
  -> awesome_theorems retrieval digest
  -> 春秋 terse prompt rendering
  -> gpt-5.6-sol + high reasoning
  -> b3ehive compete (all-valid proposal union)
  -> isolated Lean workspace
  -> lake env lean
  -> retry with compiler feedback
  -> master fresh recheck
  -> shadow score
```

### `awesome_theorems`

只提供可检索的形式化模式和定理背景。Putnam ID 命中、文本相似或外部 theorem
anchor 均不计作证明证据。

### `b3ehive`

运行边界由 `EstimatorPolicy`、`RouteDecision`、`LooperLog` 和三态 checklist
约束。默认 route 为高推理、强 Lean validator、候选隔离、master-only acceptance。

### 春秋 skill

只压缩自然语言提示；Lean、JSON、命令、路径、状态标记和验证证据保持原文精度。

### GPT route

默认使用 `gpt-5.6-sol` 与 `model_reasoning_effort=high`。每个 proposal 拥有
独立工作区；模型可编译 scratch，但不得把 scratch 编译结果直接当作 master 证据。

## 状态机

```text
[ ] -> [_] -> [x]
 |      |      |
 +------+-失败-+
```

- `[ ]`: 未产生可接受候选，或上游/验证失败。
- `[_]`: worker 产生候选和自测 receipt；仍未接收。
- `[x]`: master 在相同 benchmark commit 上创建新隔离副本并重新编译通过。

## 任务 DAG

每个任务至少包含：

1. exact theorem statement 与 SHA-256；
2. `with_answer` / `no_answer` track；
3. retrieval digest；
4. structural obligations；
5. proposal/attempt receipts；
6. compiler stdout/stderr、耗时和候选 hash；
7. master receipt；
8. failure class 与下一次 route。

## 硬门

- benchmark checkout 不可被 harness 改写；
- theorem statement、假设、docstring、imports 不可变；
- 禁止 `sorry`、`admit`、`axiom`、`unsafe` 和外部 oracle；
- answer track 必须显式记录；
- 不同 commit、toolchain、预算或题目集不可直接比较；
- 没有独立 master receipt 不得写 `[x]`。
