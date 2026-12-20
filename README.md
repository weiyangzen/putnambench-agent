# PutnamBench shadow harness

This directory is a local, non-submission harness for testing a theorem-proving
agent against a pinned PutnamBench checkout. It does not modify PutnamBench and
does not publish proofs. The upstream project asks researchers to contact the
maintainers before writing formal proofs for benchmark problems and to submit
leaderboard results privately with a preprint or publication.

## What the harness does

1. Selects a small, explicit task list from `PutnamBench/lean4/src`.
2. Creates an isolated run directory with the exact source statement, an
   `awesome_theorems` retrieval digest, b3ehive route/estimator records, and a
   terse Spring-and-Autumn prompt.
3. Optionally calls a local Codex runner with `gpt-5.6-sol` and high reasoning.
4. Writes a candidate proof only inside the run directory.
5. Runs Lean in a separate checkout and records pass/fail, diagnostics, timing,
   and a content hash. A worker result is provisional (`[_]`); only a later
   master review may mark it `[x]`.

The first test should use `--limit 3 --dry-run`. Use `--run-model` only after
you have checked the task list and accepted the contamination policy.

## Setup

```bash
cd /Users/wangweiyang/GitHub/putnambench-agent
python3 -m venv .venv
. .venv/bin/activate
```

The harness expects these sibling directories (the defaults match this machine):

```text
../PutnamBench       # pinned benchmark checkout
../awesome_theorems  # theorem retrieval source
../b3ehive           # route/validation skill source
```

If the benchmark is not present:

```bash
git clone https://github.com/trishullab/PutnamBench.git ../PutnamBench
```

The runner uses the benchmark's own Lean toolchain and `lake build`; install
Lean/elan before a real run. The current upstream checkout records Mathlib
`v4.27.0` in `lean4/lakefile.lean`.

## Smoke test

```bash
python3 scripts/putnam_loop.py \
  --putnam-root ../PutnamBench \
  --theorems putnam_1988_b1 putnam_2000_b2 putnam_2010_a4 \
  --limit 3 --dry-run
```

The command prints the run directory. Inspect `manifest.json`, `tasks/*.json`,
and `prompts/*.md`; no model or Lean process is started by `--dry-run`.

Run the orchestration contract without spending model tokens:

```bash
python3 scripts/putnam_loop.py \
  --putnam-root ../PutnamBench \
  --theorems putnam_1988_b1 \
  --answer-track no_answer \
  --runner mock --run-model \
  --budget-workers 2 --proposal-count 2 --attempts 1
```

This produces proposal receipts and a master rejection because the mock runner
has no proof body. That rejection is expected: it demonstrates that `[x]` is
not inferred from a worker's existence.

To run Codex after inspection:

```bash
CODEX_MODEL=gpt-5.6-sol CODEX_REASONING_EFFORT=high \
python3 scripts/putnam_loop.py \
  --putnam-root ../PutnamBench \
  --theorems putnam_1988_b1 putnam_2000_b2 \
  --answer-track no_answer \
  --run-model --runner codex \
  --budget-workers 3 --proposal-count 3 --attempts 2 \
  --timeout-seconds 900
```

The command template is intentionally explicit. It uses `codex exec` with a
candidate-only output directory. If the model emits Markdown around Lean code,
the verifier marks the attempt invalid rather than silently repairing it.

Before a real run, verify the pinned toolchain:

```bash
cd ../PutnamBench/lean4
lake --version
lake env lean --version
```

After the model run, perform the master-only independent recheck. Replace
`RUN_DIR` with the path printed by the runner:

```bash
cd /Users/wangweiyang/GitHub/putnambench-agent
python3 scripts/putnam_loop.py \
  --putnam-root ../PutnamBench \
  --accept-run RUN_DIR
```

Only tasks with a fresh independent Lean pass become `[x]`; failed or missing
receipts remain `[ ]`. The run manifest records both worker evidence (`[_]`) and
master evidence, plus the per-track shadow score.

## Closed-loop stages

```text
intake -> retrieve -> decompose -> propose -> compile -> validate -> repair
       -> independent recheck -> aggregate shadow score
```

The target score is `solved / eligible` for each track, plus cost, wall time,
attempt count, and failure class. Never compare a run with different task sets,
toolchains, answer tracks, or budgets without recording the difference.

## Official leaderboard handoff

The harness only produces a private evaluation bundle. Before any public or
leaderboard request, freeze the PutnamBench commit, Lean/Mathlib versions,
problem IDs, answer track, sampling/attempt policy, model, reasoning setting,
compute/cost budget, and per-problem pass set. Then contact
`george.tsoukalas@utexas.edu` privately and include the requested preprint or
publication. Do not add generated proofs to the public PutnamBench repository.

## License

**MIT + No Claude (`MITNC-1.0`, `LicenseRef-MITNC-1.0`)** — see [`LICENSE`](LICENSE). Excludes Anthropic, PBC, Claude, Claude Code, and associated crawlers/proxies.
