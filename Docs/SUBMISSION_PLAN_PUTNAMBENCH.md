<!-- SPDX-License-Identifier: LicenseRef-MITNC-1.0 -->
# PutnamBench (`lean-nosolution` / `no_answer`) Leaderboard Submission & Compliance Plan

## 1. Upstream Official Rules Snapshot (Audited 2026-12-24)

Directly audited from `trishullab/PutnamBench` (`README.md`, `docs/leaderboard.html`, `docs/results.json`, `lean4/README.md`, `lean4/lake-manifest.json`):

| Field | Exact Upstream Requirement / Pinned Value |
| :--- | :--- |
| **Target Track** | `lean-nosolution` (**Lean no answer** — 672 problems: 346 `answer_placeholder` [`246 abbrev` + `100 noncomputable abbrev`] + 326 `proof_only`) |
| **Featured Ranking** | `★ Lean — all 672 solved (cheapest first)` (requires 672/672 verified proofs + transparent cost accounting) |
| **Benchmark Commit** | `5fb50bbcdc24954889e571005dee91c199384360` |
| **Lean Toolchain** | `leanprover/lean4:v4.33.1` |
| **Mathlib Commit** | `0df444a360eaa60ab8c11dca51a86af692955474` (`v4.33.1`) |
| **Zero Public Proof Leakage** | **MANDATORY**: *"Do not include proofs as confirmation in any public setting."* All generated `.lean` proofs remain strictly gitignored (`runs/`, `.bench_sources/`) and are packaged ONLY into a private tarball emailed to `george.tsoukalas@utexas.edu` for independent maintainer verification. |
| **Accompanying Writeup** | Preprint / technical report documenting methodology, exact model cascade, cost accounting, benchmark commit, zero statement edits, and answer-faithfulness review procedure. |
| **Open-Data Classification** | `PARTIAL` (💙): 100% open-source `b3e-math` harness (`PROVE_LAW.md`, `priors/x4s_catcore_prior.md`, `scripts/*`, `tools/ExportKernelCompat.lean`, `raisin-lean` dual-kernel checker) + open-weight Tier-1/Tier-3 (`DeepSeek V4.1 Flash`) + commercial API Tier-2/Tier-4 (`Gemini Neon`, `Gemini Carbon`), with full per-tier cost & model disclosure. |
| **Answer-Clue Stripping** | For all 346 `answer_placeholder` files (`246 abbrev` + `100 noncomputable abbrev`), the `-- <answer>` comment immediately below or inline after `... abbrev <tid>_solution : <Type> := sorry` MUST be stripped before prover input (`strip_no_answer_clues()` in `scripts/b3e_prove.py`, exhaustively regression-tested over all 672 files in `scripts/self_test.py`, plus physical `--materialize-blind-bench` support). |
| **Answer-Faithfulness Review** | Mandatory for `lean-nosolution` (Leaderboard Note #2): verify that every inferred `abbrev <tid>_solution` states an explicit, faithful mathematical answer (zero trivializing tautologies such as `Classical.choose`, `Classical.epsilon`, or restating the theorem predicate) via `scripts/audit_answer_faithfulness.py` + human spot-review of any non-syntactic equivalences. |
| **Statement & Axiom Soundness** | Zero unapproved mutations to problem statements/imports/`_solution` types (`statement_header_sha256` checked against upstream `src/*.lean`). Only standard Lean axioms `{propext, Classical.choice, Quot.sound}` permitted (zero `sorry`, `admit`, `axiom`, `unsafe`, `partial`, `implemented_by`, `native_decide`, `Lean.ofReduceBool`, `Lean.trustCompiler`). |
| **Independent Dual-Kernel Post-Audit** | After Lean 4.33.1 compilation, every solved proof undergoes independent post-verification by our freestanding Ring-0 Lean kernel **`raisin-lean --strict-axioms --stats`** via `tools/ExportKernelCompat.lean` (with any static capacity/BigNat-parse limit transparently logged without hiding strict-axiom Lean 4.33.1 proof validity). |

---

## 2. Why `x4s Tree v2 + CatCore` Is Foundational Mathematical Domain Knowledge (100% `no_answer` Compliant)

A key design question for leaderboard reviewers is whether injecting `priors/x4s_catcore_prior.md` compromises the `no_answer` ("blind / zero-hint") condition. Below is our explicit, auditable compliance proof:

1. **Zero Benchmark Solutions, Zero Problem Hints, Zero Retrieval**:
   - `priors/x4s_catcore_prior.md` is a **static, single-file, 792-token text** frozen before any PutnamBench run (`SHA-256 = 2652bcbe8a16cfbcbdcc44b6379fc9add13d01a31544dbfd26a1e4379356ecb8`, pinned verbatim in every run's `manifest.json`).
   - It contains **zero** Putnam problem identifiers, **zero** years, **zero** numerical/symbolic answers, **zero** Mathlib lemma indices, and **zero** worked examples.
   - `retrieval_enabled = false` throughout the entire campaign — no external proof corpus, solution database, or web search is ever queried.
   - Every `abbrev <tid>_solution : <Type> := sorry` has its upstream `-- <answer>` comment programmatically stripped before prompt assembly (`strip_no_answer_clues()`), audited over all 672 prompts with zero leaks.

2. **Strictly Universal Mathematical Foundations (Polya / Bourbaki / Mac Lane Level)**:
   - **`x4s Tree v2` L1-1 Compass**: A 4-branch high-level mathematical classification (`Discrete/Combinatorial`, `Continuous/Analytic`, `Algebraic/Relational`, `Geometric/Metric`) — textbook undergraduate mathematics taxonomy.
   - **`CatCore` 12 Structural Functors**: Standard universal constructions from basic category theory and modern algebra/analysis (homomorphism/factorization, adjunction/duality, universal property, monovariant/invariant, exactness, compactness/completeness, quotient/symmetry).
   - **8 Proof Moves**: Classic problem-solving heuristics from George Pólya's *How to Solve It* (1945) — extreme principle, invariant/monovariant, pullback transport, pigeonhole/counting bijection, induction/strong descent, telescoping/differencing, symmetry/involution, compactness/local-to-global.

3. **Methodological Equivalence to Standard System Prompting**:
   - Giving a theorem prover a 792-token checklist of universal mathematical structures is functionally identical to telling a human contestant or LLM *"look for invariants, symmetries, extremal elements, or algebraic factorizations"* — general mathematical pedagogy, **not** problem answers or benchmark-specific engineering.
   - It provides **zero information** about what value fills any `abbrev <tid>_solution` hole; the model must still independently derive the answer from the raw theorem statement and prove it from scratch in Lean 4.33.1.

4. **Controlled Empirical Ablation Transparency**:
   - Rather than hiding prompt engineering, we publish our controlled 60-problem 3-arm ablation (`bare` vs `b3e_off` [no prior] vs `b3e_x4s` [with `x4s_catcore`]) across all three model families (`DeepSeek`, `Neon`, `Carbon`) with exact McNemar p-values, explicitly separating the closed-loop verifier gain (`bare -> b3e_off`, `+43.3pp` on Neon, `p < 0.0001`) from the structural prior effect (`b3e_off -> b3e_x4s`, `+3.3pp` on Neon with `-9.1%` output tokens and `+8/-6` orthogonal complementarity).

---

## 3. Hybrid Priority Cascade Architecture (`DeepSeek V4.1 Flash → Neon → Carbon`, Crossing `off` ↔ `x4s`)

Designed from our 60-problem controlled ablation to maximize solve rate toward **672/672 (100%)** at minimum USD cost:

1. **Fast Direct Lean 4.33.1 During Search, `raisin-lean` Dual-Kernel Post-Audit**:
   - Worker search uses a single-pass isolated `lake env lean` call (inline `#print axioms` + statement immutability + forbidden tokens + head/tail 5,000-char diagnostics, `~3.5s` per remote verify on `sansha-56`), avoiding unnecessary export/replay overhead on intermediate failing drafts.
   - Once solved, **Master** independently re-verifies every accepted `.lean` file end-to-end with `Lean 4.33.1 + ExportKernelCompat.lean + raisin-lean --strict-axioms --stats`.
2. **Tier 1 — Ultra-Low-Cost Broad Sweep (`DeepSeek V4.1 Flash`, `off` ↔ `x4s`, ~`$0.008–$0.015`/prob)**:
   - Runs on 100% of open tasks (`timeout=240s`): Attempt 1 uses concise `b3e_off`; Attempt 2 switches to `b3e_x4s` with exact head+tail Lean diagnostics. Clears easy/medium problems at `< 2 cents/prob`.
3. **Tier 2 — Primary Frontier Solver (`Gemini Neon XHigh`, `b3e_x4s`, ≤2 attempts)**:
   - Runs ONLY on Tier-1-unsolved tasks (`Neon` proved higher paired solve rate `70.7% vs 65.9%` at `25%` lower token price than `Carbon`). Capped at ≤2 attempts to capture complete mathematical proofs & 95%+ compiled Lean skeletons without wasting expensive tokens on syntax polish.
4. **Tier 3 — Ultra-Cheap Lean Syntax & Tactic Patcher (`DeepSeek V4.1 Flash`, ~`$0.008`/turn, up to 5 rounds)**:
   - Takes near-compiling `candidate.lean` files from Tier 2 + full head/tail Lean error output + `NEXT.md` and applies targeted tactic/API fixes without rewriting the mathematical proof. Converts the majority of 1–5 error near-misses for `< $0.05/problem`.
5. **Tier 4 — Heterogeneous Tail Closure (`Neon b3e_off` ↔ `Carbon b3e_off` ↔ `Carbon b3e_x4s` + `b3e-math tree` Lemma Decomposition)**:
   - Runs ONLY on the stubborn ~5–10% hard tail: decomposes long proofs into ≤5 typed `lemma ... := by sorry` leaves first, crosses `off` vs `x4s` and `Neon` vs `Carbon` to break single-model deadlocks, and finishes with Tier-3 patch polish until closed.

---

## 4. Private Submission Bundle Checklist (Primary Submission: `v3.6.1` Clean Blind 6-Pillar Mode-A, Completed 2026-12-29 — Ready for `george.tsoukalas@utexas.edu`)

- [x] `git -C PutnamBench status --porcelain` is empty (`bench_clean_before=true`, `bench_clean_after=true`, **0 statement edits**).
- [x] Zero generated `.lean` proofs committed or pushed to any public repo (`git ls-files '*.lean'` contains only `tools/ExportKernelCompat.lean`; `runs/` and `.bench_sources/` gitignored).
- [x] All **`672 / 672` (`100.0%`)** solved proofs passed independent Master `b3e_verify.sh` (exact `statement_header_sha256`, strictly standard axioms `{propext, Classical.choice, Quot.sound}` only, 0 forbidden tokens / metaprogramming / residual `-- <ref>` answer comments). On the `526` kept `v3.6` proofs verified on our `raisin-lean v0.8.2` host, **`243 / 526`** additionally passed freestanding Ring-0 dual-kernel replay (`280 capacity_limit`, `3 parse_limit`, **`0 kernel_rejected`**; the `146` `v3.6.1` rerun proofs passed official Lean `v4.33.1` Master verification on Linux with `raisin_lean_status="binary_unavailable"`).
- [x] `scripts/audit_answer_faithfulness.py` + full manual semantic review executed over **all `346 / 346`** `answer_placeholder` proofs (`246 abbrev` + `100 noncomputable abbrev`): `175` exact normalized matches, `171` manually confirmed mathematically equivalent closed forms (with `reviewer_note` annotations on key non-obvious equivalences), **`0` trivialization flags**.
- [x] Full-672 forensic cleanliness audit (`scripts/audit_no_answer_cleanliness.py` → `full_672_cleanliness_audit.json`, `overall_clean_pass=true`):
  - **`326` `proof_only`**: 0 `_solution` declarations and 0 upstream answer comments.
  - **`200` kept plain `abbrev` (`v3.6`)**: 0 entries in `v3.6` W4B surgical shards, 0 leaks in all `48` `v3.6` W4A embedded shards, and 0 `.bench_sources/.../src` reads across all `48` `v3.6` W4A transcripts (`2,274` tool calls scanned).
  - **`146` clean blind rerun (`v3.6.1`: `100 noncomputable abbrev` + `46` W4B plain `abbrev`)**: 100% of prior artifacts discarded and re-solved from scratch with `0` leaks across `988` prompt files, `292` bundled prompt snapshots (`146 × {prompt_source.lean, prompt_user.md}`), `28` shards, and `1,511` tool calls across `29` rerun subagent transcripts.
- [x] Transparent dual cost accounting compiled in `runs/putnam672_v361_clean_blind/cost_summary.json` across all DeepSeek calls + all `73` `v3.6` and `29` `v3.6.1` Gemini transcripts:
  - **Model contribution across clean `672/672`**: DeepSeek V4 Flash/Pro **`332 / 672` (`49.4%`; `279 / 672 = 41.5%` zero-Gemini solo)**, Gemini 4 Neon **`324 / 672` (`48.2%`; 0 Carbon calls on the 146 blind rerun)**, Gemini 4 Carbon **`16 / 672` (`2.4%`)**.
  - **Attributed Clean `672 / 672` Total** (`526` kept + `146` clean blind rerun): **`$297.67` Standard+Off-Peak (`$0.4430/prob`; Standard Peak `$301.21` / `$0.4482/prob`)** | **`$165.59` Batch+Off-Peak (`$0.2464/prob`)**.
  - **Cumulative Unsubtracted Upper Bound** (100% of original `v3.6` `$291.50` + 100% of `v3.6.1` 146-task rerun `$118.55` without subtracting replaced tasks): **`$410.05` Standard+Off-Peak (`$0.6102/prob`)** | **`$226.19` Batch+Off-Peak (`$0.3366/prob`)**.
- [x] Private archive `runs/putnam672_v361_clean_blind/putnam672_v361_clean_blind_private_bundle.tar.gz` built (`2.13 MiB`, `1,645` files, `SHA-256: 7e0477221f0ee28f47cefc86401158f775eb6fc554b66488254df8451819bd00`, `shasum -a 256 -c SHA256SUMS` 100% PASS) containing `proofs/<tid>.lean` (`672/672`), `master_receipts/*.json` (`672/672`), consistent `manifest.json`, `answer_faithfulness_report.json` (`346/346`), `full_672_cleanliness_audit.json`, `blind_rerun_146_prompts/` (`292` prompt snapshots + SHA-256 ledger), `cost_summary.json`, `results_entry.json`, and `SHA256SUMS`.

### Populated `docs/results.json` Entry (`runs/putnam672_v361_clean_blind/results_entry.json`)

```json
{
  "Zenkit Labs (b3e-math v3.6.1)": {
    "link": "https://github.com/weiyangzen/putnambench-agent",
    "date-added": "2026-12-29",
    "open-data": "PARTIAL",
    "num-solved": {
      "lean-nosolution": 672
    },
    "size": 0,
    "condensed-compute-budget": "Mean $0.44/problem Standard Paid ($297.67 attributed clean 672; Batch/Off-Peak 0.5x mean $0.25/problem, $165.59; $410.05 cumulative incl. v3.6.1 blind rerun)",
    "note": "Zenkit Labs (led by Weiyang Wang / weiyangzen): 672/672 (100.0%) Lean problems solved in strict no-answer mode (346 answer-placeholder [246 abbrev + 100 noncomputable abbrev], 326 proof-only) on PutnamBench commit 5fb50bbcdc24954889e571005dee91c199384360 (Lean v4.33.1, Mathlib 0df444a360eaa60ab8c11dca51a86af692955474) with ZERO statement or formalization edits (bench_clean_after=true). Following maintainer review of v3.6 catching missed `-- <answer>` stripping on the 100 `noncomputable abbrev` declarations (and our self-audit catching 46 additional plain `abbrev` tasks whose W4B shard brief printed raw file paths), we patched all stripping/shard/verifier bugs with exhaustive 346/346 regression tests and re-solved all 146 potentially exposed problems completely from scratch in strict blind mode (v3.6.1; 0 leaks across 988 prompt snapshots, 28 shards, and 1,511 rerun subagent tool calls; 0/200 raw source reads across all 48 kept v3.6 W4A transcripts). Strictly standard Lean axioms {propext, Classical.choice, Quot.sound} across all 672 proofs (0 sorry/admit/axiom/native_decide/metaprogramming). Uses the open-source b3e-math v3.6.1 6-pillar closed-loop harness (PROVE_LAW sha256=73d9bb5359a2, Lean 4.33.1 pitfall card sha256=7f0a89e8ef03, static 792-token universal mathematics prior x4s_catcore_prior.md sha256=2652bcbe8a16 with zero benchmark IDs or retrieval) across pure public APIs (DeepSeek V4 Flash/Pro closed 332/672 [49.4%, 279/672 zero-Gemini solo]; Gemini 4 Neon closed 324/672 [48.2%]; Gemini 4 Carbon invoked on only 16/672 [2.4%]). Automated + full manual answer-faithfulness audit over all 346/346 placeholders (175 exact normalized matches, 171 verified equivalent closed forms, 0 trivializations; 243/526 kept v3.6 proofs also dual-kernel verified by raisin-lean v0.8.2 with 0 kernel_rejected). Agent harness code is public; the complete 672-proof bundle (including all 146 stripped prompt snapshots and full 672-task cleanliness audit) was shared privately with PutnamBench maintainers."
  }
}
```
