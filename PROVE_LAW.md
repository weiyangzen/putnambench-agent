<!-- SPDX-License-Identifier: LicenseRef-MITNC-1.0 -->
# b3e-math law v1 (b3ehive v3.3 minimal math kernel)

## Hard Gates
1. Marks: `[ ]` open, `[_]` worker candidate, `[x]` master-only. Workers never write `[x]`.
2. Target theorem, imports, types, and benchmark files are READ-ONLY. Any edit = fail.
3. Forbidden: `sorry`, `admit`, `axiom`, `unsafe`, `partial`, `implemented_by`, `native_decide`, or axioms outside `{propext, Classical.choice, Quot.sound}`.
4. Master accepts only after fresh replay: `statement_sha256` -> `comparator` / isolated `lake env lean` -> `ExportKernelCompat` + `raisin-lean --strict-axioms` -> signed receipt.

## Lease & Shapes
Lease `(max_cost_usd, max_wall_s, max_attempts)` before spending; never exceed.
- `single`: one fresh worker closes the theorem in short budget.
- `relay`: same-family or paired fresh empty sessions sharing ONLY the git worktree, `NEXT.md` (<=10 lines: goal, open sorrys, blocker), and `rejected.jsonl`.
- `tree`: compile a skeleton with <=5 typed `lemma ... := by sorry` leaves first; run <=3 diverse `lanes` per leaf; merge only kernel-verified leaves.

## Ratchet & Stalls
- Keep only edits that strictly reduce compiling `sorry` count or close the goal; else revert.
- Log failed strategies in `rejected.jsonl` (tag + Lean error); never repeat without new evidence.
- 2 stalls -> `replan_obligation` (switch mechanism or escalate `single -> relay -> tree`).
- 3rd stall -> `pause` with exact blocker; if unprovable under budget, emit `NO_SOLUTION: <blocker>`.
