# Zenkit Labs — `b3e-math` v3.6.1 (`672/672` PutnamBench `lean-nosolution`, Clean Blind Audited)

**Organization**: **Zenkit Labs** · **Leader & CEO**: Weiyang Wang ([`@weiyangzen`](https://github.com/weiyangzen))

Ultra-minimal, zero-contamination Lean 4 theorem-proving harness distilled from **`b3ehive v3.3`**, paired with strict independent Master verification (`scripts/b3e_verify.sh`), exhaustive `346/346` answer-faithfulness + full-672 cleanliness auditing (`scripts/audit_answer_faithfulness.py`, `scripts/audit_no_answer_cleanliness.py`), and a static 792-token universal mathematics structural prior (**`x4s Tree v2 + CatCore`**).

> **Zero-Leakage & Integrity Guarantee**: `b3e-math` never mutates any benchmark repository checkout (`bench_clean_before=true`, `bench_clean_after=true`), never commits or publishes generated PutnamBench `.lean` proofs, and disables all external proof-corpus retrieval (`retrieval_enabled=false`). Only workers write provisional `[_]` results; only the independent Master verifier (`scripts/b3e_verify.sh`) promotes proofs to authoritative `[x]`.

> **`v3.6.1` Forensic Remediation Note (2026-12-29)**: Following PutnamBench maintainer review of `v3.6` catching missed `-- <answer>` stripping on the `100` `noncomputable abbrev` placeholders (and our own full-run self-audit catching `46` additional plain `abbrev` tasks whose `v3.6` Wave 4B shard brief printed raw disk paths), we fixed every stripping, shard-embedding, and anti-trivialization gate with exhaustive `346/346` regression tests (`scripts/self_test.py`), discarded 100% of prior artifacts for all `146` affected problems, and cleanly re-solved all **`146 / 146`** from scratch in strict blind `no_answer` mode (verified with `0` leaks across `988` prompt files, `292` bundled prompt snapshots, `28` shards, and `1,511` rerun subagent tool calls, plus `0/200` raw source reads across all `48` kept `v3.6` Wave 4A transcripts).

---

## PutnamBench (`lean-nosolution` / `no_answer`) Official Evaluation Summary

Evaluated on **PutnamBench commit [`5fb50bbcdc24954889e571005dee91c199384360`](https://github.com/trishullab/PutnamBench/commit/5fb50bbcdc24954889e571005dee91c199384360)** (`leanprover/lean4:v4.33.1`, Mathlib `0df444a360eaa60ab8c11dca51a86af692955474`) across all **672 problems** (**346** `answer_placeholder` [`246 abbrev` + `100 noncomputable abbrev`] + **326** `proof_only`) with **ZERO statement or formalization edits** and **100% pure public APIs (Mode-A, zero local weights)**.

### Unified Benchmark Grand Table (Per-Column Independent `🏅 🥈 🥉` Ranking)

| System / Run | Track | Master Solved (`↑`) | Solve Rate (`% ↑`) | Zero-Gemini Solo Rate (`% ↑`) | Expensive Carbon Tail (`% ↓`) | Mean Cost / Prob (`USD ↓`) | Total Campaign Cost (`USD ↓`) | Statement Edits (`↓`) | `no_answer` Faithfulness Audited (`↑`) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Zenkit Labs (`b3e-math v3.6.1`, Batch + Off-Peak, Attributed Clean 672)** | `lean-nosolution` | 🏅 672 | 🏅 100.0% | 🥈 41.5% | 🥈 2.4% | 🥈 `$0.2464` | 🥈 `$165.59` | 🏅 0 | 🏅 346/346 (0 flags) |
| **Zenkit Labs (`b3e-math v3.6.1`, Standard + Off-Peak, Attributed Clean 672)** | `lean-nosolution` | 🏅 672 | 🏅 100.0% | 🥈 41.5% | 🥈 2.4% | `$0.4430` | `$297.67` | 🏅 0 | 🏅 346/346 (0 flags) |
| Zenkit Labs (`b3e-math v3.6.1`, Batch + Off-Peak, Cumulative Unsubtracted) | `lean-nosolution` | 🏅 672 | 🏅 100.0% | 🥈 41.5% | 🥈 2.4% | 🥉 `$0.3366` | 🥉 `$226.19` | 🏅 0 | 🏅 346/346 (0 flags) |
| Zenkit Labs (`b3e-math v3.6.1`, Standard + Off-Peak, Cumulative Unsubtracted) | `lean-nosolution` | 🏅 672 | 🏅 100.0% | 🥈 41.5% | 🥈 2.4% | `$0.6102` | `$410.05` | 🏅 0 | 🏅 346/346 (0 flags) |
| NEAR AI (`DeepSeek V4 Flash+Pro`, published ref) | `lean-wsolution` | 🏅 672 | 🏅 100.0% | 🏅 100.0% | 🏅 0.0% | 🏅 `$0.1700` | 🏅 `$114.24` | 2 | — |
| Midas Prover (`lean-nosolution`, published ref) | `lean-nosolution` | 🏅 672 | 🏅 100.0% | — | — | `$6.1700` | `$4,144.29` | 2 | Audited |

*Cost transparency note: **Attributed Clean 672** sums exact DeepSeek + Gemini transcript spend on the `526` verified-clean kept tasks from `v3.6` (`$22.97` DeepSeek + `$156.15` Std / `$78.08` Batch Gemini) plus 100% of the `146`-task clean blind rerun (`$10.55` DeepSeek + `$108.00` Std / `$54.00` Batch Gemini, including 3 post-audit clean reproofs; Standard Peak attributed total is `$301.21` / `$0.4482/prob`). **Cumulative Unsubtracted** conservatively sums 100% of original `v3.6` spend (`$291.50` Std / `$161.64` Batch) plus 100% of the `146`-task `v3.6.1` blind rerun (`$118.55` Std / `$64.55` Batch) without subtracting the replaced `146` tasks. Even under the conservative unsubtracted upper bound, `b3e-math v3.6.1` reduces `lean-nosolution` cost by **10.1×–18.3×** (or **13.9×–25.0×** attributed) relative to Midas Prover (`$4,144.29`) with **zero statement edits**.*

---

## 6-Pillar Mode-A Architecture (`v3.6.1`)

1. **Static Statement-Only Pre-Clustering × Easy→Hard Curriculum (`run_putnam672_v34_sweep.py`)**:
   - Classifies all 672 statements statically from pure theorem signatures (stripping `import`/`open`/docstrings) into **7 Mathlib domains** (`C4_Analysis_Deriv: 270`, `C7_NumberTheory: 152`, `C6_Comb_Finset: 114`, `C2_Geometry_Metric: 37`, `C1_Measure_Integral: 36`, `C3_Linear_Matrix: 32`, `C5_Algebra_Poly: 31`) × **3 difficulty bands** (`Band 1: A1–B2 [220]` → `Band 2: A3–B4 [229]` → `Band 3: A5–B6 [223]`), dispatched in **50-problem micro-batches** at 50 concurrent API workers to maximize 5-minute KV-cache prefix sharing (`93.0%+` DeepSeek cache hit).
2. **Pillar 1 — Atomic Leaf Decomposition & Anti-Regression Ratchet (`b3e_repl_agent.py`)**:
   - Direct HTTPS native tool-calling Lean-REPL (`search_mathlib`, `write_and_check`, `patch_and_check`, `lean_probe`), per-task stripped prompt snapshotting (`prompt_source.lean` + `prompt_user.md`), mechanical `MONOLITH_ALERT` (>150 LOC with 0 helper lemmas), single-lemma `SEARCH/REPLACE` patching with auto-revert ratchet, and SSE 1:1 reasoning-token spiral circuit breaker.
3. **Pillar 2 — Structured Cross-Wave Handoff Ledger**:
   - Every stalled wave persists a strict 4-line `NEXT.md` + `rejected.jsonl` dead-end log and best compiling skeleton, preventing downstream waves from repeating failed proof routes.
4. **Pillar 3 — Per-Batch Zero-Contamination Mathlib v4.33.1 API Distillation**:
   - Every 50 problems, distills 7 domain-specific Lean 4.33.1 working Mathlib identifier & closing-tactic cards + confirmed dead-name blacklists (mechanically asserted `0` Putnam problem IDs and `0` proof bodies).
5. **Pillar 4 — Parallel 4-Branch Orthogonal NGP `3 Good + 1 Bad + 1 Weird-but-Principled` + 3s Lean Early-Kill**:
   - On Wave-1 stalled tasks, spawns 4 parallel orthogonal proof-architect branches (`GOOD_1_DIRECT`, `GOOD_2_EXTREMAL`, `GOOD_3_ANALYTIC`, `WEIRD_CATCORE`) sharing one cached prompt prefix and immediately typechecking all 4 skeletons in parallel on Lean 4.33.1.
6. **Pillar 5 — Local Mathlib v4.33.1 Library Indexing & Bloat Audit**:
   - Instant (~78ms, `$0`) domain-weighted keyword search over 215,441 declarations extracted strictly from the benchmark's own installed Mathlib v4.33.1 package, plus post-solve Pass O1 bloat audit (`--waves opt`).
7. **Pillar 6 — Price-First Escalation & Surgical Closer Cascade (Final Clean `672/672` Breakdown)**:
   - **DeepSeek V4 Flash/Pro (`332 / 672 = 49.4%` total; `279 / 672 = 41.5%` zero-Gemini solo)**: `W1_FLASH_REPL` (`163` kept + `23` rerun), `W2_FLASH_X4S_GLOBAL` (`56` kept + `18` rerun), `W3_V4PRO_REPL/CLOSER` (`10` kept + `9` rerun), `W4_FLASH_CLOSER` (`53` kept).
   - **Gemini 4 Neon (`324 / 672 = 48.2%`)**: `228` kept (`v3.6` W4A/W4B) + `96` clean blind rerun (`v3.6.1` W4/W4B/W4C; **0 Carbon calls needed** on the entire 146-task blind rerun!).
   - **Gemini 4 Carbon (`16 / 672 = 2.4%`)**: strictly limited to `16` hard `proof_only` tail problems from `v3.6`.

---

## `no_answer` Compliance, Zero Contamination & Master Audit

- **Answer-Clue Stripping (`346 / 346`) & Physical Blind Materialization**:
  - Every `-- <answer>` comment below `(noncomputable|private|protected|local)* abbrev <tid>_solution : <Type> := sorry` (including inline trailing comments) across all **346** placeholder problems (`246 abbrev` + `100 noncomputable abbrev`) is programmatically stripped before prover input (`strip_no_answer_clues()` in `scripts/b3e_prove.py`, exhaustively regression-tested against all 672 files in `scripts/self_test.py`).
  - Additionally supports `python3 scripts/b3e_prove.py --materialize-blind-bench <DIR>` to physically materialize a zero-clue copy of PutnamBench on disk with all 346 upstream answer comments removed prior to running any agent.
- **Why `x4s Tree v2 + CatCore` Is Pure Foundational Mathematics (100% `no_answer` Compliant)**:
  - `priors/x4s_catcore_prior.md` is a frozen, static **792-token** prompt (`SHA-256: 2652bcbe8a16cfbcbdcc44b6379fc9add13d01a31544dbfd26a1e4379356ecb8`) containing strictly universal textbook mathematics taxonomy and proof moves (Pólya's heuristics + standard category-theoretic structural patterns: factorization, duality, invariants, extremal principle, symmetry/involution).
  - Contains **zero** Putnam IDs, **zero** answers, **zero** worked examples, and **zero** retrieval (`retrieval_enabled=false`). See [`Docs/SUBMISSION_PLAN_PUTNAMBENCH.md`](Docs/SUBMISSION_PLAN_PUTNAMBENCH.md) for the full compliance proof.
- **`346 / 346` Answer-Faithfulness Review (Leaderboard Note #2)**:
  - Audited via [`scripts/audit_answer_faithfulness.py`](scripts/audit_answer_faithfulness.py) plus full manual line-by-line inspection of all `171` non-syntactic equivalences (`175` exact normalized matches + `171` manually confirmed mathematically equivalent closed forms, **`0` trivializations** — zero `Classical.choose`/`Classical.epsilon`, zero `syntax`/`macro_rules`/`notation` shadowing, zero condition restatements). During post-rerun self-audit, 3 suboptimal answers (`putnam_2024_a5` macro shadowing, `putnam_1962_a2` integral restatement, `putnam_1976_a4` identity second root) were proactively caught, the verifier hardened (`A8`/`A9` negative regression tests), and all 3 were re-proved blind from scratch under Master verification.
- **Independent Master & Full-672 Cleanliness Verification**:
  - Every one of the **672 / 672** proofs passed independent Master verification (`scripts/b3e_verify.sh`): immutable statement/import/`abbrev`-type SHA-256 check, forbidden-token gate (`sorry`/`admit`/`axiom`/`unsafe`/`partial`/`implemented_by`/`native_decide`/`syntax`/`macro_rules`/`attribute` hijacking), isolated `lake env lean` (Lean `v4.33.1`), strictly standard axioms `{propext, Classical.choice, Quot.sound}`, and `0` residual `-- <ref>` answer comments across all 672 final `.lean` files.
  - On the `526` kept `v3.6` proofs verified on a host with our freestanding Ring-0 kernel **`raisin-lean v0.8.2 --strict-axioms --stats`**, **`243 / 526`** additionally passed independent dual-kernel replay (`280 capacity_limit`, `3 parse_limit`, **`0 kernel_rejected`**; the `146` `v3.6.1` rerun proofs were Master-verified on an official Lean `v4.33.1` Linux host without `raisin-lean` installed, transparently logged as `raisin_lean_status: "binary_unavailable"`).
  - Full-672 forensic cleanliness audit (`scripts/audit_no_answer_cleanliness.py` → `full_672_cleanliness_audit.json`): `overall_clean_pass=true` (`0` manifest/receipt mismatches, `0` leaks across `988` prompt files, `292` bundled prompt snapshots, `28` rerun shards, and `1,511` rerun subagent tool calls; `0/200` kept plain `abbrev` raw source reads across all `48` `v3.6` W4A transcripts and `2,274` tool calls).
- **Private Verification Bundle**: All 672 verified `.lean` proofs, 672 Master JSON receipts, consistent `manifest.json`, `cost_summary.json`, `answer_faithfulness_report.json` (`346/346`), `full_672_cleanliness_audit.json`, all `292` stripped prompt snapshots (`146 × {prompt_source.lean, prompt_user.md}` + SHA-256 ledger), and `SHA256SUMS` (`1,644` files verified) are archived privately in `putnam672_v361_clean_blind_private_bundle.tar.gz` (`2.13 MiB`, `SHA-256: 7e0477221f0ee28f47cefc86401158f775eb6fc554b66488254df8451819bd00`) and shared strictly privately with the PutnamBench maintainers (`george.tsoukalas@utexas.edu`).

---

## Core Repository Map

| Component | Path | Role |
| :--- | :--- | :--- |
| **Ultra-Minimal Proof Law** | [`PROVE_LAW.md`](PROVE_LAW.md) | `~380` tok (`sha256: 73d9bb5359a2`) — distilled `b3ehive v3.3` gates, states (`[ ]`/`[_]`/`[x]`), ratchet & handoff |
| **Lean 4.33.1 Pitfall Card** | [`priors/lean433_api_pitfall_card.md`](priors/lean433_api_pitfall_card.md) | `~498` tok (`sha256: 7f0a89e8ef03`) — generic Lean 4.33.1 syntax/API pitfalls (`∑ x ∈ s`, computable `abbrev`, leaf sizing) |
| **Static Structural Prior** | [`priors/x4s_catcore_prior.md`](priors/x4s_catcore_prior.md) | `~792` tok (`sha256: 2652bcbe8a16`) — frozen universal mathematics compass & proof moves (`zero` benchmark IDs) |
| **Direct-API Lean-REPL + NGP** | [`scripts/b3e_repl_agent.py`](scripts/b3e_repl_agent.py) | Direct HTTPS DeepSeek REPL, stripped prompt snapshotting, 4-way parallel NGP `3+1+1` early-kill, local Mathlib index |
| **6-Pillar Sweep Driver** | [`scripts/run_putnam672_v34_sweep.py`](scripts/run_putnam672_v34_sweep.py) | 7-domain × 3-band Easy→Hard 50-task micro-batch orchestrator + Pillar-3 API card distillation |
| **Wave 4 Shards & Closers** | [`scripts/w4_check.py`](scripts/w4_check.py), [`scripts/run_w4_flash_closer.py`](scripts/run_w4_flash_closer.py), [`scripts/prep_w4_shards.py`](scripts/prep_w4_shards.py), [`scripts/prep_w4b_surgical_shards.py`](scripts/prep_w4b_surgical_shards.py) | Parallel batch verifier, 50-worker DeepSeek Flash closer, and strictly-stripped surgical Neon/Carbon shard builders |
| **Master Verifier** | [`scripts/b3e_verify.sh`](scripts/b3e_verify.sh) + [`tools/ExportKernelCompat.lean`](tools/ExportKernelCompat.lean) | Zero-trust Lean 4.33.1 + `#print axioms` + anti-metaprogramming/anti-restatement + optional Ring-0 `raisin-lean` |
| **Post-Audits & Accounting** | [`scripts/audit_answer_faithfulness.py`](scripts/audit_answer_faithfulness.py), [`scripts/audit_no_answer_cleanliness.py`](scripts/audit_no_answer_cleanliness.py), [`scripts/backfill_subagent_costs.py`](scripts/backfill_subagent_costs.py), [`scripts/self_test.py`](scripts/self_test.py) | `346/346` Gate-4B faithfulness checker, full-672 cleanliness auditor, transcript USD auditor, 9-gate offline self-test |

---

## Reproduction & Verification

```bash
# 1. Offline zero-token self-test (346/346 stripping, blind bench materializer, 9/9 adversarial kills, Grand Table lint)
python3 scripts/self_test.py

# 2. (Optional) Physically materialize a zero-clue PutnamBench checkout on disk (0 `-- <answer>` comments on disk)
python3 scripts/b3e_prove.py --bench-root .bench_sources/PutnamBench --materialize-blind-bench /tmp/putnam_blind_src

# 3. Run 50-worker Wave 1 + Wave 2 (6-Pillar pre-clustered Easy->Hard DeepSeek Flash + NGP 3+1+1)
python3 scripts/run_putnam672_v34_sweep.py \
  --bench-root .bench_sources/PutnamBench \
  --run-name putnam672_v361_clean_blind --waves 1,2 --workers 50 --resume

# 4. Authoritative Master-only acceptance + 346/346 faithfulness + full-672 cleanliness audit
python3 scripts/b3e_prove.py --accept-run runs/putnam672_v361_clean_blind --workers 22
python3 scripts/audit_answer_faithfulness.py --run-dir runs/putnam672_v361_clean_blind
python3 scripts/audit_no_answer_cleanliness.py --bundle-dir runs/putnam672_v361_clean_blind
```

## License

**MIT + No Claude (`MITNC-1.0`, `LicenseRef-MITNC-1.0`)** — see [`LICENSE`](LICENSE).
