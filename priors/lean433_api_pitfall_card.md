<!-- SPDX-License-Identifier: LicenseRef-MITNC-1.0 | static Lean 4.33.1 / Mathlib API card | zero benchmark IDs -->
# Lean 4.33.1 & Mathlib Pitfall Card

## 1. High-Frequency Lean 4.33.1 API Rules
1. **Big Operators (`∑`, `∏`, `⋃`, `⋂`)**: Lean 4.33.1 REMOVED `in` syntax! ALWAYS write `∑ x ∈ s, f x` and `∏ x ∈ s, f x` (NEVER `∑ x in s, ...` — `in` causes `unexpected token 'in'; expected ','`).
2. **`HasDerivAt`**: Never force `convert` across typeclass diamonds; finish with `.congr_deriv (by ring)` or `field_simp`.
3. **Casts & Floors (`ℕ/ℤ/ℝ`, `Int.floor`)**: Use `push_cast`, `norm_cast`, `exact_mod_cast`, `Int.floor_le`, `Int.lt_floor_add_one`.
4. **`Finset` & Dependent `Fin n` / `ZMod n`**: Use `Finset.sum_congr`, `Finset.card_filter`, `Finset.sum_range_succ` (not `Finset.sum_boole`); use `Fin.ext`, `ZMod.val_natCast`, `fin_cases`, `omega` rather than raw `rw`.
5. **Integrals (`intervalIntegral`)**: Prove `IntervalIntegrable` explicitly (`Continuous.intervalIntegrable`) before linearity/FTC.
6. **Heartbeat Hygiene**: Never run bare `simp [*]` on large contexts; isolate intermediate algebra into short `have` steps before `ring`/`omega`/`linarith`/`nlinarith`/`positivity`.
7. **Axioms**: Zero `sorry`/`admit`/`axiom`/`unsafe`/`partial`/`implemented_by`/`native_decide`.

## 2. Mandatory Leaf Decomposition (`<=120` LOC per Lemma)
- If a proof exceeds ~100 lines, split into self-contained `private lemma` leaves (each 30–110 lines, explicit signatures) + a concise (<50 line) final `theorem` assembly.

## 3. Faithful & Computable `abbrev *_solution` Rule
- Fill `abbrev <name>_solution` with an explicit closed-form value (`True`/`False` for `: Prop`, explicit numbers/formulas/sets). Never copy the theorem predicate or use `Classical.choose`/`Classical.epsilon`/`by classical exact if ...`.
- If the source `abbrev *_solution` is NOT marked `noncomputable`, write a computable expression (avoid noncomputable reals/classical defs inside computable `ℕ/ℤ/ℚ/Bool` answers).
