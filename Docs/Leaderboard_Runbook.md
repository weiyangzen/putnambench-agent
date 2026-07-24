# PutnamBench Leaderboard Runbook

## 1. Pin the evaluation

Record these fields in every run manifest:

```text
PutnamBench commit
Lean toolchain and Mathlib revision
problem IDs
answer track: with_answer | no_answer
proposal count and attempts
model and reasoning effort
timeout, wall time, and cost budget
per-problem pass set
```

## 2. Local smoke test

```bash
cd /Users/wangweiyang/GitHub/putnambench-agent
python3 scripts/putnam_loop.py \
  --putnam-root ../PutnamBench \
  --theorems putnam_1988_b1 putnam_2000_b2 putnam_2010_a4 \
  --answer-track no_answer --dry-run
```

## 3. Exercise the b3ehive contract without model spend

```bash
python3 scripts/putnam_loop.py \
  --putnam-root ../PutnamBench \
  --theorems putnam_1988_b1 \
  --answer-track no_answer \
  --runner mock --run-model \
  --budget-workers 2 --proposal-count 2 --attempts 1
```

Expected result: proposals remain provisional and master rejects the run because
the mock runner has no proof body.

## 4. Real local evaluation

```bash
CODEX_MODEL=gpt-5.6-sol CODEX_REASONING_EFFORT=high \
python3 scripts/putnam_loop.py \
  --putnam-root ../PutnamBench \
  --theorems putnam_1988_b1 putnam_2000_b2 \
  --answer-track no_answer \
  --runner codex --run-model \
  --budget-workers 3 --proposal-count 3 \
  --attempts 2 --timeout-seconds 900
```

The command prints `RUN_DIR`. Candidate proof text stays inside that private run.

## 5. Master recheck

```bash
python3 scripts/putnam_loop.py \
  --putnam-root ../PutnamBench \
  --accept-run RUN_DIR
```

Only fresh independent Lean passes become `[x]`. The shadow score is:

```text
master_accepted / eligible
```

Report per-problem pass IDs and failure classes; do not report only an aggregate.

## 6. Official handoff boundary

The upstream README requests private contact before leaderboard additions and asks
for a preprint or publication. It also asks researchers not to publish formal
proofs of benchmark problems to reduce contamination. Therefore this repository
produces a private evaluation bundle, not an automatic public leaderboard commit.

Freeze the manifest, write the preprint/publication, and contact
`george.tsoukalas@utexas.edu` privately before requesting a leaderboard entry.
