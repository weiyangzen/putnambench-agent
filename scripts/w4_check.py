#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Ultra-fast batch Lean 4.33.1 verifier + Mathlib v4.33.1 index lookup for Wave 4 (Neon/Carbon) subagents."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import b3e_patcher as patcher  # noqa: E402
import b3e_prove as bp  # noqa: E402
import b3e_repl_agent as ra  # noqa: E402


def verify_one(
    task: bp.MathTask,
    cand_path: Path,
    run_dir: Path,
    stage: str,
    verify_host: str,
    remote_lean_root: str,
) -> str:
    if not cand_path.is_file():
        return f"FAIL {task.task_id}: candidate file not found at {cand_path}"
    code = cand_path.read_text(encoding="utf-8")
    if re.search(r"^\s*#(?:check|print|eval|reduce|synth)\b", code, flags=re.M):
        return f"FAIL {task.task_id}: REJECTED (#check/#print/#eval forbidden in candidate.lean)"
    if f"theorem {task.theorem}" not in code:
        return f"FAIL {task.task_id}: REJECTED (missing exact `theorem {task.theorem}`)"

    tdir = run_dir / "tasks" / task.task_id
    sdir = tdir / stage
    sdir.mkdir(parents=True, exist_ok=True)

    has_sorry = bool(re.search(r"\b(?:sorry|admit)\b", code))
    if has_sorry:
        rc, blob = ra.run_remote_lean_raw(code, verify_host, remote_lean_root, task.bench_lean_root, f"w4_{task.task_id}", timeout_s=60)
        err_n = len(patcher.LEAN_ERR_RE.findall(blob))
        sr_lines = [i + 1 for i, ln in enumerate(code.splitlines()) if re.search(r"\b(?:sorry|admit)\b", ln)]
        if rc == 0 and err_n == 0:
            (tdir / "candidate.lean").write_text(code, encoding="utf-8")
            return f"SKELETON_OK {task.task_id}: 0 compile errors, {len(sr_lines)} sorrys at lines {sr_lines[:6]} (must eliminate all sorrys to PASS)"
        pri = patcher.prioritize_errors_first(blob, 2200)
        snip = ra.format_code_around_errors(code, pri)
        return f"FAIL {task.task_id} ({max(1, err_n)} errs, {len(sr_lines)} sorrys):\n{pri}\n{snip}"

    vpath = sdir / "verify.json"
    vr = bp.run_verifier(
        task, cand_path, vpath, 150, "raisin-lean", False,
        verify_host=verify_host, remote_bench_lean_root=remote_lean_root, fast_worker=True,
    )
    if vr.get("passed"):
        (tdir / "candidate.lean").write_text(code, encoding="utf-8")
        (tdir / "worker_verify.json").write_text(json.dumps(vr, indent=2) + "\n", encoding="utf-8")
        rec = {
            "task_id": task.task_id, "stage": stage, "passed": True,
            "loc": len(code.splitlines()), "best_errors": 0, "best_sorry_count": 0,
            "cost_usd": 0.0, "offpeak_usd": 0.0, "peak_usd": 0.0, "tokens": 0,
        }
        (tdir / f"{stage}.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
        return f"PASS {task.task_id} (loc={len(code.splitlines())}, all strict gates + axioms verified!)"

    val = str(vr.get("validation") or "verify_fail")
    blob = ((vr.get("lean_stdout") or "") + "\n" + (vr.get("lean_stderr") or "")).strip()
    if val != "lean_compile_fail":
        return f"FAIL {task.task_id} (VERIFIER_REJECTED={val}):\n{blob[:1600]}"

    err_n = patcher.count_lean_errors(vr)
    pri = patcher.prioritize_errors_first(blob, 2200)
    snip = ra.format_code_around_errors(code, pri)
    # Save best 0-sorry candidate if few errors (enables cheap Flash Closer!)
    rec_p = tdir / f"{stage}.json"
    prev_err = 999
    if rec_p.is_file():
        try:
            prev_err = int(json.loads(rec_p.read_text(encoding="utf-8")).get("best_errors", 999))
        except Exception:
            pass
    if err_n <= prev_err:
        (tdir / "candidate.lean").write_text(code, encoding="utf-8")
        rec = {
            "task_id": task.task_id, "stage": stage, "passed": False,
            "loc": len(code.splitlines()), "best_errors": err_n, "best_sorry_count": 0,
            "best_feedback": pri[:2000], "cost_usd": 0.0, "offpeak_usd": 0.0, "peak_usd": 0.0, "tokens": 0,
        }
        rec_p.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
    return f"FAIL {task.task_id} ({err_n} compile errs, 0 sorrys):\n{pri}\n{snip}"


def main() -> int:
    p = argparse.ArgumentParser(description="Fast parallel Lean 4.33.1 batch verifier & Mathlib lookup for Wave 4")
    p.add_argument("--run-dir", type=Path, default=bp.ROOT / "runs" / "putnam672_v34_sweep")
    p.add_argument("--stage", default="W4_NEON_XHIGH")
    p.add_argument("--verify-host", default="sansha-56")
    p.add_argument("--remote-bench-lean-root", default="/home/sansha-2/external/Github/PutnamBench/lean4")
    p.add_argument("--search", default="", help="Search Mathlib v4.33.1 local index instead of verifying")
    p.add_argument("--domain", default="", help="Optional domain hint for --search")
    p.add_argument("--probe", default="", help="Run a tiny Lean 4.33.1 #check snippet on sansha-56")
    p.add_argument("items", nargs="*", help="Task IDs (checks tasks/<tid>/w4_cand.lean or candidate.lean) or tid=/path/to/file.lean")
    args = p.parse_args()

    if args.search:
        print(ra.search_mathlib_local(args.search, max_results=12, domain_hint=args.domain))
        return 0
    if args.probe:
        snip = args.probe if "import " in args.probe else "import Mathlib\n" + args.probe
        rc, out = ra.run_remote_lean_raw(snip, args.verify_host, args.remote_bench_lean_root, str(bp.ROOT / ".bench_sources/PutnamBench/lean4"), "w4_probe", timeout_s=45)
        print(f"PROBE rc={rc}:\n{out[:2500]}")
        return 0
    if not args.items:
        print("Usage: w4_check.py [--stage W4_NEON_XHIGH] tid1 tid2 ... | --search 'query' | --probe '#check ...'")
        return 2

    sel = argparse.Namespace(
        benchmark="putnam", bench_root=bp.ROOT / ".bench_sources" / "PutnamBench",
        answer_track="no_answer", only_placeholders=False, slice_file=None, theorems=[], limit=0,
    )
    by_id = {t.task_id: t for t in bp.select_tasks(sel)}

    jobs: list[tuple[bp.MathTask, Path]] = []
    for it in args.items:
        if "=" in it:
            tid, fpath = it.split("=", 1)
            cpath = Path(fpath)
        else:
            tid = it
            w4c = args.run_dir / "tasks" / tid / "w4_cand.lean"
            cpath = w4c if w4c.is_file() else (args.run_dir / "tasks" / tid / "candidate.lean")
        if tid not in by_id:
            print(f"ERROR: unknown task_id `{tid}`")
            continue
        jobs.append((by_id[tid], cpath))

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, max(1, len(jobs)))) as ex:
        futs = [ex.submit(verify_one, t, cp, args.run_dir, args.stage, args.verify_host, args.remote_bench_lean_root) for t, cp in jobs]
        for f in futs:
            print("=" * 60)
            print(f.result())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
