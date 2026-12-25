# Zenkit Labs — `b3e-math` v3.6 (`672/672` PutnamBench `lean-nosolution`)

**Organization**: **Zenkit Labs** · **Leader & CEO**: Weiyang Wang ([`@weiyangzen`](https://github.com/weiyangzen))

Ultra-minimal, zero-contamination Lean 4 theorem-proving harness distilled from **`b3ehive v3.3`**, paired with freestanding Ring-0 **`raisin-lean v0.8.2`** independent dual-kernel post-verification and a static 792-token universal mathematics structural prior (**`x4s Tree v2 + CatCore`**).

> **Zero-Leakage & Integrity Guarantee**: `b3e-math` never mutates any benchmark repository checkout (`bench_clean_before=true`, `bench_clean_after=true`), never commits or publishes generated PutnamBench `.lean` proofs, and disables all external proof-corpus retrieval (`retrieval_enabled=false`). Only workers write provisional `[_]` results; only the independent Master verifier (`scripts/b3e_verify.sh`) promotes proofs to authoritative `[x]`.

---

## PutnamBench (`lean-nosolution` / `no_answer`) Official Evaluation Summary

Evaluated on **PutnamBench commit [`5fb50bbcdc24954889e571005dee91c199384360`](https://github.com/trishullab/PutnamBench/commit/5fb50bbcdc24954889e571005dee91c199384360)** (`leanprover/lean4:v4.33.1`, Mathlib `0df444a360eaa60ab8c11dca51a86af692955474`) across all **672 problems** (**246** `answer_placeholder` + **426** `proof_only`) with **ZERO statement or formalization edits** and **100% pure public APIs (Mode-A, zero local weights)**.

### Unified Benchmark Grand Table (Per-Column Independent `🏅 🥈 🥉` Ranking)

| System / Run | Track | Master Solved (`↑`) | Solve Rate (`% ↑`) | Zero-Gemini Solo Rate (`% ↑`) | Expensive Carbon Tail (`% ↓`) | Mean Cost / Prob (`USD ↓`) | Total Campaign Cost (`USD ↓`) | Ring-0 `raisin-lean` Dual-Kernel (`↑`) | `no_answer` Answer Faithfulness (`↑`) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Zenkit Labs (`b3e-math v3.6`, Batch + Off-Peak)** | `lean-nosolution` | 🏅 672 | 🏅 100.0% | 🥈 38.4% | 🥈 5.1% | 🥈 `$0.2405` | 🥈 `$161.64` | 🥉 275/672 | 🏅 246/246 (0 flags) |
| **Zenkit Labs (`b3e-math v3.6`, Standard + Off-Peak)** | `lean-nosolution` | 🏅 672 | 🏅 100.0% | 🥈 38.4% | 🥈 5.1% | `$0.4338` | `$291.50` | 🥉 275/672 | 🏅 246/246 (0 flags) |
| Zenkit Labs (`b3e-math v1.0`, Batch) | `lean-nosolution` | 🏅 672 | 🏅 100.0% | 18.0% | 14.4% | 🥉 `$0.2868` | 🥉 `$192.76` | 🏅 291/672 | 🏅 246/246 (0 flags) |
| Zenkit Labs (`b3e-math v1.0`, Standard) | `lean-nosolution` | 🏅 672 | 🏅 100.0% | 18.0% | 14.4% | `$0.5417` | `$364.05` | 🏅 291/672 | 🏅 246/246 (0 flags) |
| NEAR AI (`DeepSeek V4 Flash+Pro`, published ref) | `lean-wsolution` | 🏅 672 | 🏅 100.0% | 🏅 100.0% | 🏅 0.0% | 🏅 `$0.1700` | 🏅 `$114.24` | — | — |
| Midas Prover (`lean-nosolution`, published ref) | `lean-nosolution` | 🏅 672 | 🏅 100.0% | — | — | `$6.1700` | `$4,144.29` | — | Audited (2 edits) |

*Note on published references: `NEAR AI` evaluates on the `lean-wsolution` (`with_answer`) track (2 fixed formalizations); `Midas Prover` is the prior `672/672` `lean-nosolution` entry (`$6.17/prob`, `$4,144.29` total, 2 compatibility edits). On the `lean-nosolution` track, `b3e-math v3.6` reduces total cost by **14.2× (Standard)** to **25.6× (Batch+Off-Peak)** with **zero statement edits**.*

---

## 6-Pillar Mode-A Architecture (`v3.6`)

1. **Static Statement-Only Pre-Clustering × Easy→Hard Curriculum (`run_putnam672_v34_sweep.py`)**:
   - Classifies all 672 statements statically from pure theorem signatures (stripping `import`/`open`/docstrings) into **7 Mathlib domains** (`C4_Analysis_Deriv: 270`, `C7_NumberTheory: 152`, `C6_Comb_Finset: 114`, `C2_Geometry_Metric: 37`, `C1_Measure_Integral: 36`, `C3_Linear_Matrix: 32`, `C5_Algebra_Poly: 31`) × **3 difficulty bands** (`Band 1: A1–B2 [220]` → `Band 2: A3–B4 [229]` → `Band 3: A5–B6 [223]`), dispatched in **50-problem micro-batches** at 50 concurrent API workers to maximize 5-minute KV-cache prefix sharing (`93.02%` DeepSeek cache hit).
2. **Pillar 1 — Atomic Leaf Decomposition & Anti-Regression Ratchet (`b3e_repl_agent.py`)**:
   - Direct HTTPS native tool-calling Lean-REPL (`search_mathlib`, `write_and_check`, `patch_and_check`, `lean_probe`), mechanical `MONOLITH_ALERT` (>150 LOC with 0 helper lemmas), single-lemma `SEARCH/REPLACE` patching with auto-revert ratchet, and SSE 1:1 reasoning-token spiral circuit breaker.
3. **Pillar 2 — Structured Cross-Wave Handoff Ledger**:
   - Every stalled wave persists a strict 4-line `NEXT.md` + `rejected.jsonl` dead-end log and best compiling skeleton, preventing downstream waves from repeating failed proof routes.
4. **Pillar 3 — Per-Batch Zero-Contamination Mathlib v4.33.1 API Distillation**:
   - Every 50 problems, distills 7 domain-specific Lean 4.33.1 working Mathlib identifier & closing-tactic cards + confirmed dead-name blacklists (mechanically asserted `0` Putnam problem IDs and `0` proof bodies).
5. **Pillar 4 — Parallel 4-Branch Orthogonal NGP `3 Good + 1 Bad + 1 Weird-but-Principled` + 3s Lean Early-Kill**:
   - On Wave-1 stalled tasks, spawns 4 parallel orthogonal proof-architect branches (`GOOD_1_DIRECT`, `GOOD_2_EXTREMAL`, `GOOD_3_ANALYTIC`, `WEIRD_CATCORE`) sharing one cached prompt prefix and immediately typechecking all 4 skeletons in parallel on Lean 4.33.1 (**300/332 = 90.4%** yielded 0-error Lean skeletons for `$3.55` total).
6. **Pillar 5 — Local Mathlib v4.33.1 Library Indexing & Bloat Audit**:
   - Instant (~78ms, `$0`) domain-weighted keyword search over 215,441 declarations extracted strictly from the benchmark's own installed Mathlib v4.33.1 package, plus post-solve Pass O1 bloat audit (`--waves opt`).
7. **Pillar 6 — Price-First Escalation & Surgical Closer Cascade**:
   - `W1 DeepSeek Flash REPL` (**182** solved) → `W2 DeepSeek Flash + NGP 3+1+1` (**+65**) → `W3 DeepSeek V4 Pro Off-Peak + Closer` (**+11**, stopped before Peak surcharge) → `W4A Gemini 4 Neon (XHigh/High)` (**+247**) → `W4 DeepSeek Flash Surgical Closer` (**+59** for `$2.33`) → `W4B Gemini 4 Neon High Surgical` (**+74/74 = 100%**) → `W4B Gemini 4 Carbon High` (**+34/34 = 100%**, only `5.1%` of benchmark).
   - **Total DeepSeek contribution**: **317 / 672 (47.2%)** closed (**258 / 672 = 38.4%** zero-Gemini solo) for **`$31.79`** actual spend (`$0.100` per DeepSeek-closed proof).

---

## `no_answer` Compliance, Zero Contamination & Dual-Kernel Audit

- **Answer-Clue Stripping**: Every `-- <answer>` comment below `abbrev <tid>_solution : <Type> := sorry` (all 246 placeholder problems) is programmatically stripped before prover input (`strip_no_answer_clues()` in `scripts/b3e_prove.py`, regression-tested in `scripts/self_test.py`).
- **Why `x4s Tree v2 + CatCore` Is Pure Foundational Mathematics (100% `no_answer` Compliant)**:
  - `priors/x4s_catcore_prior.md` is a frozen, static **792-token** prompt (`SHA-256: 2652bcbe8a16cfbcbdcc44b6379fc9add13d01a31544dbfd26a1e4379356ecb8`) containing strictly universal textbook mathematics taxonomy and proof moves (Pólya's heuristics + standard category-theoretic structural patterns: factorization, duality, invariants, extremal principle, symmetry/involution).
  - Contains **zero** Putnam IDs, **zero** answers, **zero** worked examples, and **zero** retrieval (`retrieval_enabled=false`). See [`Docs/SUBMISSION_PLAN_PUTNAMBENCH.md`](Docs/SUBMISSION_PLAN_PUTNAMBENCH.md) for the full compliance proof.
- **246 / 246 Answer-Faithfulness Review (Leaderboard Note #2)**:
  - Audited via [`scripts/audit_answer_faithfulness.py`](scripts/audit_answer_faithfulness.py) plus full manual line-by-line inspection of all 112 non-syntactic equivalences (`134` exact normalized matches + `112` manually confirmed mathematically equivalent closed forms, **`0` trivializations** — zero `Classical.choose`/`Classical.epsilon`, zero condition restatements). During audit, one `W3_V4PRO_REPL` condition restatement (`putnam_1962_a2`) was caught and replaced with an explicit closed-form family verified under Master. For `putnam_1974_b1`, the solver produced the exact intended regular-pentagon parameterization.
- **Independent Master + Ring-0 `raisin-lean` Dual-Kernel Verification**:
  - Every one of the **672 / 672** proofs passed independent Master verification (`scripts/b3e_verify.sh`): immutable statement/import/`abbrev`-type SHA-256 check, forbidden-token gate (`sorry`/`admit`/`axiom`/`unsafe`/`partial`/`implemented_by`/`native_decide`), isolated `lake env lean` (Lean `v4.33.1`), strict standard axioms `{propext, Classical.choice, Quot.sound}`, and freestanding Ring-0 **`raisin-lean v0.8.2 --strict-axioms --stats`** replay via [`tools/ExportKernelCompat.lean`](tools/ExportKernelCompat.lean) (**275 / 672 `RAISIN_LEAN_OK`**, `394 capacity_limit`, `3 parse_limit`, **`0 kernel_rejected`**).
- **Private Verification Bundle**: All 672 verified `.lean` proofs, 672 Master/Raisin JSON receipts, `manifest.json`, `cost_summary.json`, and `answer_faithfulness_report.json` are archived privately in `putnam672_v36_6pillar_private_bundle.tar.gz` (`1.93 MiB`, `SHA-256: c2ce3ed0cdfa20526e7081538bd0ec67c0a09b61b7138acbbd66b5628cc0a067`) and shared privately with the PutnamBench maintainers (`george.tsoukalas@utexas.edu`).

---

## Core Repository Map

| Component | Path | Role |
| :--- | :--- | :--- |
| **Ultra-Minimal Proof Law** | [`PROVE_LAW.md`](PROVE_LAW.md) | `~380` tok — distilled `b3ehive v3.3` gates, states (`[ ]`/`[_]`/`[x]`), ratchet & handoff |
| **Lean 4.33.1 Pitfall Card** | [`priors/lean433_api_pitfall_card.md`](priors/lean433_api_pitfall_card.md) | `~498` tok — generic Lean 4.33.1 syntax/API pitfalls (`∑ x ∈ s`, computable `abbrev`, leaf sizing) |
| **Static Structural Prior** | [`priors/x4s_catcore_prior.md`](priors/x4s_catcore_prior.md) | `~792` tok — frozen universal mathematics compass & proof moves (`zero` benchmark IDs) |
| **Direct-API Lean-REPL + NGP** | [`scripts/b3e_repl_agent.py`](scripts/b3e_repl_agent.py) | Direct HTTPS DeepSeek REPL, 4-way parallel NGP `3+1+1` early-kill, SSE spiral breaker, local Mathlib index |
| **6-Pillar Sweep Driver** | [`scripts/run_putnam672_v34_sweep.py`](scripts/run_putnam672_v34_sweep.py) | 7-domain × 3-band Easy→Hard 50-task micro-batch orchestrator + Pillar-3 API card distillation |
| **Wave 4 Shards & Closers** | [`scripts/w4_check.py`](scripts/w4_check.py), [`scripts/run_w4_flash_closer.py`](scripts/run_w4_flash_closer.py), [`scripts/prep_w4_shards.py`](scripts/prep_w4_shards.py), [`scripts/prep_w4b_surgical_shards.py`](scripts/prep_w4b_surgical_shards.py) | Parallel batch verifier, 50-worker DeepSeek Flash closer, and surgical Neon/Carbon shard builders |
| **Dual-Kernel Master Verifier** | [`scripts/b3e_verify.sh`](scripts/b3e_verify.sh) + [`tools/ExportKernelCompat.lean`](tools/ExportKernelCompat.lean) | Zero-trust Lean 4.33.1 + `#print axioms` + Ring-0 `raisin-lean --strict-axioms` acceptance |
| **Post-Audits & Accounting** | [`scripts/audit_answer_faithfulness.py`](scripts/audit_answer_faithfulness.py), [`scripts/backfill_subagent_costs.py`](scripts/backfill_subagent_costs.py), [`scripts/self_test.py`](scripts/self_test.py) | Gate-4B placeholder faithfulness checker, transcript token/USD auditor, offline adversarial self-test |

---

## Reproduction & Verification

```bash
# 1. Offline zero-token self-test (prompt caps, 6/6 adversarial kills, answer stripping, Grand Table lint)
python3 scripts/self_test.py

# 2. Run 50-worker Wave 1 + Wave 2 (6-Pillar pre-clustered Easy->Hard DeepSeek Flash + NGP 3+1+1)
python3 scripts/run_putnam672_v34_sweep.py \
  --bench-root .bench_sources/PutnamBench \
  --run-name putnam672_v34_sweep --waves 1,2 --workers 50 --resume

# 3. Run Wave 3 (DeepSeek V4 Pro Off-Peak) & Wave 4 Flash Surgical Closer
python3 scripts/run_putnam672_v34_sweep.py --run-name putnam672_v34_sweep --waves 3 --workers 50 --resume
python3 scripts/run_w4_flash_closer.py --run-dir runs/putnam672_v34_sweep --workers 50

# 4. Authoritative Master-only acceptance + Ring-0 raisin-lean dual-kernel replay
python3 scripts/b3e_prove.py --accept-run runs/putnam672_v34_sweep --workers 22

# 5. Master post-audit of all 246 no_answer placeholders
python3 scripts/audit_answer_faithfulness.py --run-dir runs/putnam672_v34_sweep
```

## License

**MIT + No Claude (`MITNC-1.0`, `LicenseRef-MITNC-1.0`)** — see [`LICENSE`](LICENSE).
