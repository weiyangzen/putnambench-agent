<!-- SPDX-License-Identifier: LicenseRef-MITNC-1.0 -->
# PutnamBench (`lean-nosolution` / `no_answer`) Leaderboard Submission & Compliance Plan

## 1. Upstream Official Rules Snapshot (Audited 2026-12-24)

Directly audited from `trishullab/PutnamBench` (`README.md`, `docs/leaderboard.html`, `docs/results.json`, `lean4/README.md`, `lean4/lake-manifest.json`):

| Field | Exact Upstream Requirement / Pinned Value |
| :--- | :--- |
| **Target Track** | `lean-nosolution` (**Lean no answer** — 672 problems: 246 `answer_placeholder` + 426 `proof_only`) |
| **Featured Ranking** | `★ Lean — all 672 solved (cheapest first)` (requires 672/672 verified proofs + transparent cost accounting) |
| **Benchmark Commit** | `5fb50bbcdc24954889e571005dee91c199384360` |
| **Lean Toolchain** | `leanprover/lean4:v4.33.1` |
| **Mathlib Commit** | `0df444a360eaa60ab8c11dca51a86af692955474` (`v4.33.1`) |
| **Zero Public Proof Leakage** | **MANDATORY**: *"Do not include proofs as confirmation in any public setting."* All generated `.lean` proofs remain strictly gitignored (`runs/`, `.bench_sources/`) and are packaged ONLY into a private tarball emailed to `george.tsoukalas@utexas.edu` for independent maintainer verification. |
| **Accompanying Writeup** | Preprint / technical report documenting methodology, exact model cascade, cost accounting, benchmark commit, zero statement edits, and answer-faithfulness review procedure. |
| **Open-Data Classification** | `PARTIAL` (💙): 100% open-source `b3e-math` harness (`PROVE_LAW.md`, `priors/x4s_catcore_prior.md`, `scripts/*`, `tools/ExportKernelCompat.lean`, `raisin-lean` dual-kernel checker) + open-weight Tier-1/Tier-3 (`DeepSeek V4.1 Flash`) + commercial API Tier-2/Tier-4 (`Gemini Neon`, `Gemini Carbon`), with full per-tier cost & model disclosure. |
| **Answer-Clue Stripping** | For all 246 `answer_placeholder` files, the `-- <answer>` comment immediately below `abbrev <tid>_solution : <Type> := sorry` MUST be stripped before prover input (`strip_no_answer_clues()` in `scripts/b3e_prove.py`, regression-tested in `scripts/self_test.py`). |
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

## 4. Private Submission Bundle Checklist (Primary Submission: `v3.6` 6-Pillar Mode-A, Completed 2026-12-25 — Ready for `george.tsoukalas@utexas.edu`)

- [x] `git -C PutnamBench status --porcelain` is empty (`bench_clean_before=true`, `bench_clean_after=true`, **0 statement edits**).
- [x] Zero generated `.lean` proofs committed or pushed to any public repo (`git ls-files '*.lean'` empty of Putnam proofs; `runs/` and `.bench_sources/` gitignored).
- [x] All **`672 / 672` (`100.0%`)** solved proofs passed independent Master `b3e_verify.sh` (exact `statement_header_sha256`, strictly standard axioms `{propext, Classical.choice, Quot.sound}` only, `rejected = []`) + freestanding Ring-0 **`raisin-lean v0.8.2 --strict-axioms --stats`**: **`275 / 672` (`40.92%`) `RAISIN_LEAN_OK`**, `394 capacity_limit`, `3 parse_limit`, **`0 kernel_rejected`**.
- [x] `scripts/audit_answer_faithfulness.py` + full manual semantic review executed over **all `246 / 246`** `answer_placeholder` proofs: `134` exact normalized matches, `112` manually confirmed mathematically equivalent closed forms, **`0` trivialization flags**. (Manual audit caught 1 `W3_V4PRO_REPL` condition restatement on `putnam_1962_a2`, which was immediately replaced with an explicit closed-form family and Master-reverified.)
- [x] Exact full-campaign cost accounting compiled in `runs/putnam672_v34_sweep/cost_summary.json` across all DeepSeek calls + all 73 Gemini subagent transcripts:
  - **DeepSeek (`317 / 672` closed = `47.2%`; `258 / 672 = 38.4%` zero-Gemini solo)**: **`$31.79`** actual (`93.02%` KV-cache hit; `W1 Flash: 182`, `W2 Flash+NGP 3+1+1: 65`, `W3 V4 Pro/Closer: 11`, `W4 Flash Closer: 59`).
  - **Gemini (`355 / 672` closed: `Neon 321`, `Carbon 34 [5.1%]`)**: **`$259.71` Standard Paid** | **`$129.85` Batch 0.5×**.
  - **Full `672 / 672` `v3.6` Combined Total**: **`$291.50` Standard+Off-Peak (`$0.4338/prob`)** | **`$161.64` Batch+Off-Peak (`$0.2405/prob`)** — **14.2×–25.6× cheaper** than the prior `672/672` `lean-nosolution` entry (`Midas Prover`, `$6.17/prob`, `$4,144.29`), and **`-20.0%` Std / `-16.1%` Batch** cheaper than our v1.0 hybrid baseline (`$364.05` Std / `$192.76` Batch, `runs/putnam672_hybrid/putnam672_b3e_math_private_bundle.tar.gz`).
- [x] Private archive `runs/putnam672_v34_sweep/putnam672_v36_6pillar_private_bundle.tar.gz` built (`1.93 MiB`, `sha256=c2ce3ed0cdfa20526e7081538bd0ec67c0a09b61b7138acbbd66b5628cc0a067`) containing `proofs/<tid>.lean` (`672/672`), `manifest.json`, `master_receipts/*.json` (`672/672`), `answer_faithfulness_report.json`, `cost_summary.json`, `pass_o1_bloat_report.json`, and 7 distilled domain API cards (`0` Putnam IDs).

### Populated `docs/results.json` Entry (`runs/putnam672_v34_sweep/results_entry.json`)

```json
{
  "Zenkit Labs (b3e-math v3.6)": {
    "link": "https://github.com/weiyangzen/putnambench-agent",
    "date-added": "2026-12-25",
    "open-data": "PARTIAL",
    "num-solved": {
      "lean-nosolution": 672
    },
    "size": 0,
    "condensed-compute-budget": "Mean $0.43/problem Standard Paid (total $291.50; Batch/Off-Peak 0.5x mean $0.24/problem, total $161.64)",
    "note": "Zenkit Labs (led by Weiyang Wang / weiyangzen): 672/672 (100.0%) Lean problems solved in no-answer mode (246 answer-placeholder, 426 proof-only) on PutnamBench commit 5fb50bbcdc24954889e571005dee91c199384360 (Lean v4.33.1, Mathlib 0df444a360eaa60ab8c11dca51a86af692955474) with ZERO statement or formalization edits (bench_clean_after=true). All upstream `-- <answer>` comments were programmatically stripped before prover input; zero external proof retrieval; strictly standard Lean axioms {propext, Classical.choice, Quot.sound} across all 672 proofs. Uses the open-source b3e-math v3.6 6-pillar closed-loop harness (PROVE_LAW sha256=73d9bb5359a2, Lean 4.33.1 pitfall card sha256=65c6767b9035, and static 792-token universal mathematics taxonomy x4s_catcore_prior.md sha256=2652bcbe8a16 containing zero benchmark IDs or answers) with domain pre-clustering (7 Mathlib domains x Easy->Hard bands), per-batch generic Mathlib v4.33.1 API distillation, and parallel 4-branch orthogonal skeleton early-kill across pure public APIs (DeepSeek V4 Flash/Pro -> Gemini 4 Neon -> DeepSeek Flash closer -> Gemini 4 Carbon surgical closer; DeepSeek closed 317/672 [47.2%, 258/672 zero-Gemini solo] for $31.79; Carbon invoked on only 34/672 [5.1%]). Independently post-audited by freestanding Ring-0 Lean kernel raisin-lean v0.8.2 --strict-axioms (275/672 dual-kernel RAISIN_LEAN_OK; 394 capacity_limit, 3 parse_limit, 0 kernel_rejected) and automated + full manual answer-faithfulness review over all 246/246 placeholders (134 exact normalized matches, 112 manually verified equivalent closed forms, 0 trivializations). Agent harness code is public; the 672-proof verification bundle was shared privately with PutnamBench maintainers."
  }
}
```
