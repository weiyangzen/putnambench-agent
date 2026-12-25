#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""b3e-math Unified Grand Table Renderer & Mechanical Medal Linter.

Strictly enforces:
  - ONE unified Markdown table (rows = Model Track x Arm [+ optional self-reported reference anchors],
    columns = all comparable numeric metrics).
  - Independent per-column competition ranking (1, 1, 3) with 🏅 / 🥈 / 🥉 directly in each metric cell.
  - Exact paired McNemar p-value for bare vs b3e_off vs b3e_x4s ablations.
  - `--verify` fail-closed lint mode.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
from pathlib import Path

MEDALS = {1: "🏅", 2: "🥈", 3: "🥉"}

# Official self-reported PutnamBench / Lean-Eval reference anchors (clearly labeled Ref; never mixed without tag)
REFERENCE_ANCHORS = {
    "putnam_no_answer": [
        {
            "label": "[Ref, no_answer] Midas Prover (Official Self-Reported, 2026-09)",
            "solved": 672,
            "eligible": 672,
            "mean_cost_usd": 6.17,
            "cost_per_solved_usd": 6.17,
            "total_cost_usd": 4146.24,
            "median_wall_s": 1860.0,
            "dual_kernel_pct": None,
            "prompt_tok": None,
            "harness_loc": None,
        },
        {
            "label": "[Ref, no_answer] Enumerate-Conjecture-Prove (Official, 2026-06)",
            "solved": 17,
            "eligible": 672,
            "mean_cost_usd": None,
            "cost_per_solved_usd": None,
            "total_cost_usd": None,
            "median_wall_s": None,
            "dual_kernel_pct": None,
            "prompt_tok": None,
            "harness_loc": None,
        },
    ],
    "putnam_with_answer": [
        {
            "label": "[Ref, with_answer] Humanfia / Humanize (Official Self-Reported, 2026-08)",
            "solved": 672,
            "eligible": 672,
            "mean_cost_usd": 44.50,
            "cost_per_solved_usd": 44.50,
            "total_cost_usd": 29904.00,
            "median_wall_s": None,
            "dual_kernel_pct": None,
            "prompt_tok": None,
            "harness_loc": None,
        },
        {
            "label": "[Ref, with_answer] NEAR AI w/ DeepSeek V4 (Official Self-Reported, 2026-09)",
            "solved": 672,
            "eligible": 672,
            "mean_cost_usd": 0.17,
            "cost_per_solved_usd": 0.17,
            "total_cost_usd": 114.24,
            "median_wall_s": None,
            "dual_kernel_pct": None,
            "prompt_tok": None,
            "harness_loc": None,
        },
        {
            "label": "[Ref, with_answer] Forall / Astrio (Official Self-Reported, 2026-09)",
            "solved": 672,
            "eligible": 672,
            "mean_cost_usd": 3.52,
            "cost_per_solved_usd": 3.52,
            "total_cost_usd": 2365.44,
            "median_wall_s": None,
            "dual_kernel_pct": None,
            "prompt_tok": None,
            "harness_loc": None,
        },
    ],
}
REFERENCE_ANCHORS["putnam_all"] = REFERENCE_ANCHORS["putnam_no_answer"] + REFERENCE_ANCHORS["putnam_with_answer"]

COLUMNS = [
    ("Attempted", "meta", "str"),
    ("Solved ↑", "max", "int"),
    ("Solve Rate (%) ↑", "max", "pct"),
    ("Mean Cost (USD) ↓", "min", "usd"),
    ("Cost/Solved (USD) ↓", "min", "usd"),
    ("Total Cost (USD) ↓", "min", "usd"),
    ("Mean Tokens (k) ↓", "min", "f1"),
    ("Dual-Kernel (%) ↑", "max", "pct"),
    ("Prompt Overhead (tok) ↓", "min", "int"),
    ("Harness LOC ↓", "min", "int"),
]


def load_run_row(manifest_path: Path) -> dict:
    m = json.loads(manifest_path.read_text(encoding="utf-8"))
    run_dir = manifest_path.parent
    tasks = m.get("tasks", [])
    eligible = len(tasks)
    tasks_dir = run_dir / "tasks"
    if tasks_dir.is_dir():
        attempted_ids = [
            t["task_id"] for t in tasks
            if (tasks_dir / t["task_id"] / "candidate.lean").is_file()
            or (tasks_dir / t["task_id"] / "worker_meta.json").is_file()
            or (tasks_dir / t["task_id"] / "task_result.json").is_file()
            or t.get("attempts")
        ]
    else:
        attempted_ids = [t["task_id"] for t in tasks]
    att_set = set(attempted_ids)
    attempted = len(attempted_ids)
    accepted_ids = [t["task_id"] for t in tasks if t.get("accepted_by_master") or t.get("state") == "[x]"]
    solved = len(accepted_ids)
    dual_ok = sum(1 for t in tasks if t.get("dual_kernel_verified"))
    tu = m.get("transcript_usage")
    if tu is not None:
        total_cost = float(tu.get("total_cost_usd", 0.0))
        total_tok = float(tu.get("total_tokens", 0.0))
    else:
        costs = [float(t.get("cost_usd", 0.0)) for t in tasks if t.get("cost_usd") is not None]
        toks = [float(t.get("tokens", 0.0)) for t in tasks if t.get("tokens") is not None]
        total_cost = sum(costs) if costs else None
        total_tok = sum(toks) if toks else None

    track = m.get("model_track") or m.get("model", "unknown")
    arm = m.get("arm", "unknown")
    status_suffix = "" if attempted == eligible else f" [paused {attempted}/{eligible}]"
    label = f"{track} · {arm} ({m.get('run_id', run_dir.name)}){status_suffix}"

    if attempted == 0:
        return {
            "label": label,
            "track": track,
            "arm": arm,
            "attempted_str": f"0/{eligible}",
            "attempted": 0,
            "solved": None,
            "eligible": eligible,
            "solve_rate": None,
            "mean_cost_usd": None,
            "cost_per_solved_usd": None,
            "total_cost_usd": None,
            "mean_tokens_k": None,
            "dual_kernel_pct": None,
            "prompt_tok": m.get("prompt_overhead_tokens"),
            "harness_loc": m.get("harness_loc"),
            "accepted_set": set(),
            "task_set": set(),
        }

    mean_cost = (total_cost / attempted) if (total_cost is not None and attempted > 0) else None
    cost_per_solved = (total_cost / solved) if (total_cost is not None and solved > 0) else None
    mean_tok_k = (total_tok / attempted / 1000.0) if (total_tok is not None and attempted > 0) else None
    dual_pct = (100.0 * dual_ok / solved) if solved > 0 else 0.0
    return {
        "label": label,
        "track": track,
        "arm": arm,
        "attempted_str": f"{attempted}/{eligible}",
        "attempted": attempted,
        "solved": solved,
        "eligible": eligible,
        "solve_rate": 100.0 * solved / attempted,
        "mean_cost_usd": mean_cost,
        "cost_per_solved_usd": cost_per_solved,
        "total_cost_usd": total_cost,
        "mean_tokens_k": mean_tok_k,
        "dual_kernel_pct": dual_pct,
        "prompt_tok": m.get("prompt_overhead_tokens"),
        "harness_loc": m.get("harness_loc"),
        "accepted_set": set(accepted_ids),
        "task_set": att_set,
    }


def fmt_val(v: float | int | str | None, kind: str) -> str:
    if v is None:
        return "—"
    if kind == "str":
        return f"`{v}`"
    if kind == "int":
        return f"`{int(round(v))}`"
    if kind == "pct":
        return f"`{v:.1f}%`"
    if kind == "usd":
        return f"`{v:.2f}`"
    return f"`{v:.1f}`"


def row_values(r: dict) -> list[float | int | str | None]:
    sr = r.get("solve_rate")
    if sr is None and r.get("eligible") and r.get("solved") is not None:
        sr = 100.0 * r["solved"] / r["eligible"]
    att_s = r.get("attempted_str") or (f"{r['eligible']}/{r['eligible']}" if r.get("eligible") else "—")
    return [
        att_s,
        r.get("solved"),
        sr,
        r.get("mean_cost_usd"),
        r.get("cost_per_solved_usd"),
        r.get("total_cost_usd"),
        r.get("mean_tokens_k"),
        r.get("dual_kernel_pct"),
        r.get("prompt_tok"),
        r.get("harness_loc"),
    ]


def display_rounded(v: float | int, kind: str) -> float:
    if kind == "int":
        return float(int(round(v)))
    if kind in ("pct", "f1"):
        return round(float(v), 1)
    if kind == "usd":
        return round(float(v), 2)
    return round(float(v), 4)


def render_grand_table(rows: list[dict]) -> str:
    matrix = [row_values(r) for r in rows]
    rank_maps = []
    for ci, (_, direction, kind) in enumerate(COLUMNS):
        if direction == "meta":
            rank_maps.append({})
            continue
        vals = [display_rounded(m[ci], kind) for m in matrix if m[ci] is not None]
        svals = sorted(vals, reverse=(direction == "max"))
        rmap: dict[float, int] = {}
        for idx, v in enumerate(svals, 1):
            if v not in rmap:
                rmap[v] = idx
        rank_maps.append(rmap)

    lines = [
        "| System / Track × Arm | " + " | ".join(c[0] for c in COLUMNS) + " |",
        "| :--- | " + " | ".join("---:" for _ in COLUMNS) + " |",
    ]
    for r, vals in zip(rows, matrix):
        cells = []
        for ci, v in enumerate(vals):
            if v is None:
                cells.append("—")
            else:
                direction, kind = COLUMNS[ci][1], COLUMNS[ci][2]
                if direction == "meta":
                    cells.append(fmt_val(v, kind))
                else:
                    rk = rank_maps[ci][display_rounded(v, kind)]
                    medal = MEDALS.get(rk, "")
                    s = fmt_val(v, kind)
                    cells.append(f"{medal} {s}".strip())
        lines.append(f"| **{r['label']}** | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def mcnemar_exact_p(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / (2 ** n)
    return min(1.0, 2.0 * tail)


def paired_ablation_notes(rows: list[dict]) -> str:
    by_track: dict[str, dict[str, dict]] = {}
    for r in rows:
        if r.get("track") and r.get("arm"):
            by_track.setdefault(r["track"], {})[r["arm"]] = r
    out = []
    for track, arms in sorted(by_track.items()):
        pairs = [("bare", "b3e_off"), ("b3e_off", "b3e_x4s"), ("bare", "b3e_x4s")]
        for a, b in pairs:
            if a in arms and b in arms:
                common = arms[a]["task_set"] & arms[b]["task_set"]
                if not common:
                    continue
                sa = arms[a]["accepted_set"] & common
                sb = arms[b]["accepted_set"] & common
                only_a = len(sa - sb)
                only_b = len(sb - sa)
                p = mcnemar_exact_p(only_a, only_b)
                out.append(f"- `{track}` paired `{a}` -> `{b}` (n={len(common)}): +{only_b}/-{only_a} (net {only_b - only_a:+d}, exact McNemar p={p:.4f})")
    return "\n".join(out)


def verify_markdown_table(md_text: str) -> list[str]:
    errors = []
    table_lines = [l.strip() for l in md_text.splitlines() if l.strip().startswith("|")]
    if len(table_lines) < 3:
        return ["no markdown table found"]
    headers = [c.strip() for c in table_lines[0].strip("|").split("|")]
    data_rows = []
    for line in table_lines[2:]:
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != len(headers):
            errors.append(f"column mismatch: {line}")
            continue
        data_rows.append(cells)

    for ci in range(1, len(headers)):
        hdr = headers[ci]
        if "↑" in hdr:
            rev = True
        elif "↓" in hdr:
            rev = False
        else:
            continue
        parsed: list[tuple[int, float, str]] = []
        for ri, row in enumerate(data_rows):
            cell = row[ci]
            if cell in {"—", "-", ""}:
                continue
            m = re.search(r"(-?\d+(?:\.\d+)?)", cell)
            if not m:
                continue
            val = float(m.group(1))
            medal = "🏅" if "🏅" in cell else ("🥈" if "🥈" in cell else ("🥉" if "🥉" in cell else ""))
            parsed.append((ri, val, medal))
        svals = sorted([p[1] for p in parsed], reverse=rev)
        rmap: dict[float, int] = {}
        for idx, v in enumerate(svals, 1):
            if v not in rmap:
                rmap[v] = idx
        for ri, val, got in parsed:
            exp = MEDALS.get(rmap[val], "")
            if got != exp:
                errors.append(f"col '{hdr}' row {ri+1} ({data_rows[ri][0]}): val={val} expected medal '{exp}', got '{got}'")
    return errors


def main() -> int:
    p = argparse.ArgumentParser(description="Render & verify single unified Grand Table for b3e-math runs")
    p.add_argument("--runs", nargs="*", type=Path, default=[], help="Paths to run dirs or manifest.json files")
    p.add_argument("--reference-track", choices=["none", "putnam_no_answer", "putnam_with_answer", "putnam_all"], default="none")
    p.add_argument("--out", type=Path, default=None)
    p.add_argument("--verify", action="store_true", help="Mechanically verify every column medal")
    p.add_argument("--lint-file", type=Path, default=None, help="Verify an existing Markdown Grand Table file")
    args = p.parse_args()

    if args.lint_file:
        errs = verify_markdown_table(args.lint_file.read_text(encoding="utf-8"))
        if errs:
            print("GRAND_TABLE_LINT_FAIL:\n" + "\n".join(errs), file=sys.stderr)
            return 1
        print(f"GRAND_TABLE_LINT_OK: {args.lint_file}")
        return 0

    rows = []
    for rp in args.runs:
        mp = rp / "manifest.json" if rp.is_dir() else rp
        rows.append(load_run_row(mp))
    if args.reference_track != "none":
        rows.extend(REFERENCE_ANCHORS[args.reference_track])
    if not rows:
        raise SystemExit("No runs or reference tracks provided.")

    md = render_grand_table(rows)
    notes = paired_ablation_notes(rows)
    full = md + ("\n\n### Paired Ablation Tests (Exact McNemar)\n" + notes if notes else "") + "\n"

    if args.verify:
        errs = verify_markdown_table(md)
        if errs:
            print("GRAND_TABLE_VERIFY_FAIL:\n" + "\n".join(errs), file=sys.stderr)
            return 1

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(full, encoding="utf-8")
    print(full)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
