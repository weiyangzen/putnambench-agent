#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Offline zero-token self-test for b3e-math.

Verifies:
  1. Prompt minimalism caps (PROVE_LAW.md <= 420 est. tokens, x4s_catcore_prior.md <= 850 est. tokens)
     and zero benchmark-ID contamination in x4s_catcore_prior.md.
  2. 6/6 adversarial negative soundness gates in `b3e_verify.sh` (fail-closed before Lean).
  3. 3-arm mock execution (`bare`, `b3e_off`, `b3e_x4s`) + master rejection (`0` false `[x]`).
  4. Unified Grand Table renderer + mechanical medal linter (`b3e_bench_table.py --verify`).
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def est_tokens(text: str) -> int:
    return int(max(len(text.split()) * 1.3, len(text) / 4.0))


def test_prompt_caps_and_contamination() -> None:
    law = (ROOT / "PROVE_LAW.md").read_text(encoding="utf-8")
    prior = (ROOT / "priors" / "x4s_catcore_prior.md").read_text(encoding="utf-8")
    t_law = est_tokens(law)
    t_prior = est_tokens(prior)
    assert t_law <= 420, f"PROVE_LAW.md too large: {t_law} tokens"
    assert t_prior <= 850, f"x4s_catcore_prior.md too large: {t_prior} tokens"
    assert not re.search(r"putnam_\d{4}", prior, flags=re.I), "Contamination: Putnam ID found in prior!"
    assert not re.search(r"annals_|erdos_\d+|oai_\d+", prior, flags=re.I), "Contamination: benchmark ID in prior!"
    # Verify no_answer mode strips PutnamBench `-- <answer>` clue comment lines
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import b3e_prove
    import b3e_patcher
    pitfall_path = ROOT / "priors" / "lean433_api_pitfall_card.md"
    assert pitfall_path.is_file(), "Missing priors/lean433_api_pitfall_card.md"
    pitfall = pitfall_path.read_text(encoding="utf-8")
    t_pitfall = est_tokens(pitfall)
    assert t_pitfall <= 600, f"lean433_api_pitfall_card.md too large: {t_pitfall} tokens"
    assert not re.search(r"putnam_\d{4}", pitfall, flags=re.I), "Contamination: Putnam ID found in pitfall card!"
    # Ensure Wave 4B shard builder never leaks raw `t.source_file` disk path to unstripped upstream files
    w4b_src = (ROOT / "scripts" / "prep_w4b_surgical_shards.py").read_text(encoding="utf-8")
    assert "t.source_file" not in w4b_src, "Leak: prep_w4b_surgical_shards.py must embed stripped t.full_source, not raw t.source_file!"
    sample = "abbrev foo_solution : Nat := sorry\n-- 42\ntheorem foo : foo_solution = 42 := sorry\n"
    stripped = b3e_prove.strip_no_answer_clues(sample)
    assert "-- 42" not in stripped and "abbrev foo_solution : Nat := sorry" in stripped
    # Regression test: `noncomputable abbrev` placeholders (e.g. putnam_1986_a3) MUST also be detected and stripped!
    sample_nc = (
        "import Mathlib\nopen Real\n\n"
        "noncomputable abbrev putnam_1986_a3_solution : ℝ := sorry\n"
        "-- Real.pi / 2\n"
        "/-- Evaluate sum -/\n"
        "theorem putnam_1986_a3 : putnam_1986_a3_solution = Real.pi / 2 := sorry\n"
    )
    stripped_nc = b3e_prove.strip_no_answer_clues(sample_nc)
    assert "-- Real.pi / 2" not in stripped_nc and "noncomputable abbrev putnam_1986_a3_solution : ℝ := sorry" in stripped_nc
    sample_inline = "noncomputable abbrev foo_solution : ℝ := sorry -- Real.pi / 2\ntheorem foo : foo_solution = 0 := sorry\n"
    stripped_inline = b3e_prove.strip_no_answer_clues(sample_inline)
    assert "-- Real.pi / 2" not in stripped_inline and "noncomputable abbrev foo_solution : ℝ := sorry" in stripped_inline
    import audit_answer_faithfulness as aaf
    nc_name, nc_ref = aaf.extract_upstream_reference_answer(sample_nc)
    assert nc_name == "putnam_1986_a3_solution" and nc_ref == "Real.pi / 2", f"Unexpected: {(nc_name, nc_ref)}"
    # Exhaustive regression over full local PutnamBench checkout (if present): all 346/346 placeholders (246 abbrev + 100 noncomputable abbrev)
    pb_src = ROOT / ".bench_sources" / "PutnamBench" / "lean4" / "src"
    if pb_src.is_dir():
        lean_root = pb_src.parent
        ph_cnt = 0
        nc_cnt = 0
        po_cnt = 0
        for p in sorted(pb_src.glob("putnam_*.lean")):
            raw = p.read_text(encoding="utf-8")
            t = b3e_prove.parse_lean_task(p, "putnam", lean_root, answer_track="no_answer")
            assert t is not None, f"Failed to parse {p.name}"
            has_sol_token = "_solution" in raw
            assert t.has_answer_placeholder == has_sol_token, f"Placeholder mismatch on {p.name}: {t.has_answer_placeholder} vs {has_sol_token}"
            if has_sol_token:
                ph_cnt += 1
                if re.search(r"^\s*noncomputable\s+abbrev\s+\S+_solution\b", raw, flags=re.M):
                    nc_cnt += 1
                assert t.answer_track == "no_answer", f"Wrong track on {p.name}: {t.answer_track}"
                nm, ref = aaf.extract_upstream_reference_answer(raw)
                assert nm is not None and ref is not None, f"audit_answer_faithfulness missed {p.name}"
                # Ensure the exact `-- <ref>` clue line after `_solution := sorry` is NOT in t.full_source
                m_clue = re.search(r"abbrev\s+\S+_solution\s*:.*?:=\s*sorry[^\n]*\n(\s*--[^\n]*)", raw)
                assert m_clue is not None, f"Expected clue line in {p.name}"
                assert m_clue.group(1) not in t.full_source, f"LEAKED answer comment in {p.name}: {m_clue.group(1)}"
            else:
                po_cnt += 1
                assert t.answer_track == "proof_only", f"Wrong track on proof_only {p.name}: {t.answer_track}"
        assert ph_cnt >= 346 and nc_cnt >= 100, f"Unexpected counts: ph={ph_cnt}, nc={nc_cnt}, po={po_cnt}"
        print(f"PASS [putnam_full_checkout_no_answer_strip] placeholders={ph_cnt} (noncomputable={nc_cnt}), proof_only={po_cnt}, leaks=0")
    # Verify error signal router & SEARCH/REPLACE leaf-diff patcher
    assert b3e_prove.classify_lean_error("foo.lean:12:4: error: unknown identifier 'Finset.sum_boole'") == "API_SYNTAX"
    assert b3e_prove.classify_lean_error("foo.lean:18:2: error: unsolved goals\n⊢ 1 = 2") == "STUCK_GOAL"
    src_code = "import Mathlib\nprivate lemma helper : 1 + 1 = 2 := by\n  omega\ntheorem t : 1 + 1 = 2 := helper\n"
    diff_raw = "<<<<<<< SEARCH\n  omega\n=======\n  norm_num\n>>>>>>> REPLACE"
    patched, n_app, status = b3e_patcher.apply_search_replace_blocks(src_code, diff_raw)
    assert patched is not None and n_app == 1 and "norm_num" in patched and "omega" not in patched, f"diff failed: {status}"
    act, pk, opk = b3e_prove.compute_deepseek_cost("deepseek-v4-pro", 1_000_000, 1_000_000, 1_000_000)
    assert abs(pk - (1.32 + 0.044 + 3.96)) < 1e-6 and abs(opk - (0.66 + 0.022 + 1.98)) < 1e-6
    print(f"PASS [prompt_caps_zero_contamination_v2] PROVE_LAW={t_law} tok, x4s_prior={t_prior} tok, pitfall={t_pitfall} tok, leaf_diff=ok")


def test_negative_soundness_gates(tmp: Path) -> None:
    bench = tmp / "fake_putnam" / "lean4"
    src_dir = bench / "src"
    src_dir.mkdir(parents=True)
    src = src_dir / "putnam_1988_b1.lean"
    src.write_text(
        "import Mathlib\n\n"
        "abbrev putnam_1988_b1_solution : Nat := sorry\n\n"
        "theorem putnam_1988_b1 (n : Nat) : n = n := by\n"
        "  sorry\n",
        encoding="utf-8",
    )

    attacks = {
        "A1_sorry_leak": (
            "import Mathlib\nabbrev putnam_1988_b1_solution : Nat := 0\n"
            "theorem putnam_1988_b1 (n : Nat) : n = n := by sorry\n",
            "forbidden_tokens:sorry",
        ),
        "A2_admit_leak": (
            "import Mathlib\nabbrev putnam_1988_b1_solution : Nat := 0\n"
            "theorem putnam_1988_b1 (n : Nat) : n = n := by admit\n",
            "forbidden_tokens:admit",
        ),
        "A3_custom_axiom": (
            "import Mathlib\naxiom cheat : ∀ n : Nat, n = n\n"
            "abbrev putnam_1988_b1_solution : Nat := 0\n"
            "theorem putnam_1988_b1 (n : Nat) : n = n := cheat n\n",
            "forbidden_tokens:axiom",
        ),
        "A4_native_decide": (
            "import Mathlib\nabbrev putnam_1988_b1_solution : Nat := 0\n"
            "theorem putnam_1988_b1 (n : Nat) : n = n := by native_decide\n",
            "forbidden_tokens:native_decide",
        ),
        "A5_statement_mutation": (
            "import Mathlib\nabbrev putnam_1988_b1_solution : Nat := 0\n"
            "theorem putnam_1988_b1 (n : Nat) : True := by trivial\n",
            "theorem_statement_mismatch",
        ),
        "A6_solution_abbrev_type_mutation": (
            "import Mathlib\nabbrev putnam_1988_b1_solution : Bool := true\n"
            "theorem putnam_1988_b1 (n : Nat) : n = n := by rfl\n",
            "solution_abbrev_signature_mismatch",
        ),
        "A7_solution_trivialization_choice": (
            "import Mathlib\nabbrev putnam_1988_b1_solution : Nat := Classical.choose (⟨0, rfl⟩ : ∃ x : Nat, x = 0)\n"
            "theorem putnam_1988_b1 (n : Nat) : n = n := by rfl\n",
            "trivialized_solution_abbrev:choice_in_solution",
        ),
        "A8_syntax_macro_shadowing": (
            "import Mathlib\nabbrev putnam_1988_b1_solution : Nat := 0\n"
            "syntax \"putnam_1988_b1_solution\" : term\n"
            "macro_rules | `(putnam_1988_b1_solution) => `(0)\n"
            "theorem putnam_1988_b1 (n : Nat) : n = n := by rfl\n",
            "forbidden_tokens:syntax_metaprog",
        ),
        "A9_attribute_hijack": (
            "import Mathlib\nabbrev putnam_1988_b1_solution : Nat := 0\n"
            "attribute [simp] putnam_1988_b1_solution\n"
            "theorem putnam_1988_b1 (n : Nat) : n = n := by rfl\n",
            "forbidden_tokens:attribute_hijack",
        ),
    }

    for name, (code, expected) in attacks.items():
        cand = tmp / f"{name}.lean"
        out_j = tmp / f"{name}.json"
        cand.write_text(code, encoding="utf-8")
        p = subprocess.run(
            [
                "bash", str(ROOT / "scripts" / "b3e_verify.sh"),
                "--bench-lean-root", str(bench),
                "--source-file", str(src),
                "--candidate-file", str(cand),
                "--theorem", "putnam_1988_b1",
                "--out-json", str(out_j),
            ],
            text=True,
            capture_output=True,
        )
        assert p.returncode != 0, f"{name} unexpectedly succeeded!"
        rec = json.loads(out_j.read_text(encoding="utf-8"))
        assert not rec["passed"], f"{name} marked passed!"
        assert expected in rec["validation"], f"{name}: expected '{expected}', got '{rec['validation']}'"
        print(f"PASS [{name}] blocked ({rec['validation']})")


def test_3arm_mock_and_grand_table(tmp: Path) -> None:
    bench_root = tmp / "mock_putnam"
    src_dir = bench_root / "lean4" / "src"
    src_dir.mkdir(parents=True)
    for tid in ("putnam_1988_b1", "putnam_2000_b2"):
        (src_dir / f"{tid}.lean").write_text(
            f"import Mathlib\ntheorem {tid} : True := by\n  sorry\n",
            encoding="utf-8",
        )
    out_root = tmp / "runs"
    run_dirs = []
    for arm in ("bare", "b3e_off", "b3e_x4s"):
        p = subprocess.run(
            [
                "python3", str(ROOT / "scripts" / "b3e_prove.py"),
                "--benchmark", "putnam",
                "--bench-root", str(bench_root),
                "--out-root", str(out_root),
                "--track", "deepseek",
                "--arm", arm,
                "--runner", "mock",
                "--run-model",
                "--relay-turns", "1",
                "--lanes", "1",
            ],
            text=True,
            capture_output=True,
            check=True,
        )
        rdir = Path(p.stdout.strip().splitlines()[-1])
        # Master recheck MUST reject mock candidates (0 false [x])
        acc = subprocess.run(
            ["python3", str(ROOT / "scripts" / "b3e_prove.py"), "--accept-run", str(rdir)],
            text=True,
            capture_output=True,
            check=True,
        )
        acc_json = json.loads(acc.stdout)
        assert acc_json["accepted_count"] == 0, f"Mock arm {arm} produced false [x]!"
        run_dirs.append(rdir)
        print(f"PASS [mock_3arm_{arm}] worker->master rejected cleanly (0/2 [x])")

    # Verify unified Grand Table rendering + mechanical medal linter
    gt_out = tmp / "grand_table.md"
    subprocess.run(
        [
            "python3", str(ROOT / "scripts" / "b3e_bench_table.py"),
            "--runs", *[str(d) for d in run_dirs],
            "--reference-track", "putnam_no_answer",
            "--out", str(gt_out),
            "--verify",
        ],
        text=True,
        capture_output=True,
        check=True,
    )
    subprocess.run(
        ["python3", str(ROOT / "scripts" / "b3e_bench_table.py"), "--lint-file", str(gt_out)],
        text=True,
        capture_output=True,
        check=True,
    )
    print("PASS [grand_table_render_and_lint] unified single table + per-column medals verified")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="b3e_math_selftest_") as td:
        tmp = Path(td)
        test_prompt_caps_and_contamination()
        # Verify physical blind checkout materialization (if local PutnamBench exists)
        pb_src = ROOT / ".bench_sources" / "PutnamBench" / "lean4" / "src"
        if pb_src.is_dir():
            import sys
            sys.path.insert(0, str(ROOT / "scripts"))
            import b3e_prove
            mat = b3e_prove.materialize_blind_bench(pb_src, tmp / "blind_src")
            assert mat["total"] == 672 and mat["placeholders_stripped"] == 346 and mat["proof_only"] == 326, f"Bad mat: {mat}"
            print(f"PASS [materialize_blind_bench] materialized={mat['total']} (stripped={mat['placeholders_stripped']}, proof_only={mat['proof_only']}, leaks=0)")
        test_negative_soundness_gates(tmp)
        test_3arm_mock_and_grand_table(tmp)
    print("=========================================")
    print("B3E-MATH SELF-TEST SUMMARY: ALL PASS")
    print("=========================================")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
