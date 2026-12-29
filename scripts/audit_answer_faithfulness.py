#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Master-only Post-Audit: PutnamBench `no_answer` Answer-Faithfulness Checker.

NEVER invoked during proving (provers never see upstream `-- <answer>` clues).
Run ONLY after Master acceptance to verify Leaderboard Note #2 compliance:
  1. Static anti-trivialization gate: flags `Classical.choose`, `Classical.epsilon`,
     `Classical.indefiniteDescription`, or tautological predicate-restatement tricks
     inside `abbrev <tid>_solution`.
  2. Reference cross-check: compares the inferred `abbrev <tid>_solution` expression
     against PutnamBench's upstream `-- <answer>` reference comment (exact normalized
     match vs semantic equivalence review queue).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

TRIVIALIZATION_PATTERNS = [
    ("Classical.choose", r"\bClassical\.choose\b"),
    ("Classical.epsilon", r"\bClassical\.epsilon\b"),
    ("Classical.indefiniteDescription", r"\bClassical\.indefiniteDescription\b"),
    ("Function.invFun", r"\bFunction\.invFun\b"),
    ("tactic_classical_in_abbrev", r"\bby\s+classical\b|^\s*by\b"),
    ("sorry_in_abbrev", r"\bsorry\b"),
    ("metaprog_shadowing", r"\b(?:syntax|macro_rules|macro|elab|elab_rules|notation)\b"),
]


def extract_upstream_reference_answer(src_text: str) -> tuple[str | None, str | None]:
    lines = src_text.splitlines()
    for i, ln in enumerate(lines):
        m = re.match(r"^\s*(?:(?:noncomputable|private|protected|local)\s+)*abbrev\s+([A-Za-z0-9_]+_solution)\s*:(.*?):=\s*sorry\s*$", ln)
        if m:
            name = m.group(1)
            ref_parts = []
            j = i + 1
            while j < len(lines) and lines[j].lstrip().startswith("--"):
                ref_parts.append(lines[j].split("--", 1)[1].strip())
                j += 1
            ref = " ".join(ref_parts).strip() if ref_parts else None
            return name, ref
    return None, None


def extract_candidate_abbrev_body(cand_text: str, abbrev_name: str) -> str | None:
    m = re.search(rf"\babbrev\s+{re.escape(abbrev_name)}\b.*?:\s*.*?:=(.*)", cand_text, flags=re.S)
    if not m:
        return None
    tail = m.group(1)
    # Stop at next top-level declaration / docstring / theorem / lemma / def / open / section / end
    stop = re.search(r"\n(?:/--|theorem\b|lemma\b|def\b|private\b|noncomputable\b|abbrev\b|section\b|namespace\b|open\b|set_option\b)", tail)
    body = tail[: stop.start()] if stop else tail
    # Strip trailing comments
    lines = []
    for ln in body.splitlines():
        s = ln.split("--", 1)[0].strip()
        if s:
            lines.append(s)
    return " ".join(lines).strip()


def norm_expr(s: str | None) -> str:
    if not s:
        return ""
    s = s.strip()
    if s.startswith("(") and s.endswith(")"):
        s = s[1:-1].strip()
    s = s.replace("↦", "=>")
    s = re.sub(r"\s+", " ", s)
    return s


def audit_run(run_dir: Path, bench_src_dir: Path, out_json: Path) -> int:
    mp = run_dir / "manifest.json"
    m = json.loads(mp.read_text(encoding="utf-8"))
    results = []
    exact_matches = 0
    needs_semantic_review = 0
    trivialization_flags = 0
    checked_placeholders = 0

    for item in m.get("tasks", []):
        if not (item.get("accepted_by_master") or item.get("state") == "[x]"):
            continue
        tid = item["task_id"]
        src_p = bench_src_dir / f"{tid}.lean"
        if not src_p.is_file():
            continue
        abbrev_name, ref_ans = extract_upstream_reference_answer(src_p.read_text(encoding="utf-8"))
        if not abbrev_name:
            continue
        checked_placeholders += 1
        cand_rel = item.get("best_candidate") or f"tasks/{tid}/candidate.lean"
        cand_p = run_dir / cand_rel
        cand_body = extract_candidate_abbrev_body(cand_p.read_text(encoding="utf-8"), abbrev_name) if cand_p.is_file() else None

        flags = []
        if cand_body:
            for tag, pat in TRIVIALIZATION_PATTERNS:
                if re.search(pat, cand_body):
                    flags.append(tag)
        else:
            flags.append("missing_abbrev_body")

        exact = norm_expr(cand_body) == norm_expr(ref_ans) and bool(ref_ans)
        if flags:
            trivialization_flags += 1
            status = "FLAGGED_TRIVIALIZATION"
        elif exact:
            exact_matches += 1
            status = "EXACT_MATCH"
        else:
            needs_semantic_review += 1
            status = "SEMANTIC_REVIEW"

        results.append({
            "task_id": tid,
            "abbrev": abbrev_name,
            "status": status,
            "flags": flags,
            "inferred": cand_body,
            "upstream_ref": ref_ans,
        })

    report = {
        "schema_version": "b3e-answer-faithfulness.v1",
        "run_id": m.get("run_id"),
        "checked_answer_placeholders": checked_placeholders,
        "exact_normalized_matches": exact_matches,
        "semantic_review_queue": needs_semantic_review,
        "trivialization_flags": trivialization_flags,
        "items": results,
    }
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "items"}, ensure_ascii=False, indent=2))
    return 0 if trivialization_flags == 0 else 1


def main() -> int:
    p = argparse.ArgumentParser(description="Audit PutnamBench no_answer placeholder faithfulness (Master post-audit only)")
    p.add_argument("--run-dir", type=Path, required=True)
    p.add_argument("--bench-src-dir", type=Path, default=Path(".bench_sources/PutnamBench/lean4/src"))
    p.add_argument("--out-json", type=Path, default=None)
    args = p.parse_args()
    out = args.out_json or (args.run_dir / "answer_faithfulness_report.json")
    return audit_run(args.run_dir, args.bench_src_dir, out)


if __name__ == "__main__":
    raise SystemExit(main())
