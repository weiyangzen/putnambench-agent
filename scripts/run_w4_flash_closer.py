#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""50-Worker Ultra-Cheap DeepSeek Flash Surgical Closer (`$0.005-$0.018/task`, flat 24/7 pricing)
for all 0-sorry near-complete Wave 4 Neon drafts!

Step 1 ($0): For any unsolved task whose `w4_cand.lean` exists & has 0 sorrys, run 1 fast `b3e_verify.sh`
             check first (catches post-attempt patched files for $0 and captures exact fresh diagnostics).
Step 2 (50 workers): Run surgical `deepseek-flash` Lean-REPL (`patch_and_check` ONLY, NO rewriting,
             NO `sorry`, `include_x4s=False`, domain Lean 4.33.1 API card attached) to close all
             residual syntax/tactic/heartbeat nits before escalating ONLY the tiny remaining tail to
             Gemini Carbon High!
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import b3e_patcher as patcher  # noqa: E402
import b3e_prove as bp  # noqa: E402
import b3e_repl_agent as ra  # noqa: E402
import run_putnam672_v34_sweep as sw  # noqa: E402

CLOSER_CARD = (
    "## SURGICAL CLOSER MODE (CRITICAL — READ CAREFULLY)\n"
    "The existing `candidate.lean` ALREADY contains a complete 0-sorry mathematical proof written by a frontier prover, "
    "with ONLY local Lean 4.33.1 / Mathlib v4.33.1 syntax, coercion, tactic, or heartbeat errors!\n"
    "1. NEVER rewrite the proof from scratch and NEVER introduce `sorry` or `admit`!\n"
    "2. Use `patch_and_check` (1-4 targeted SEARCH/REPLACE edits per turn) to fix ONLY the reported error lines.\n"
    "3. If a lemma hits `maxHeartbeats`, split the slow step into a small `private lemma` or replace `simp`/`ring` with `simp only [...]` / `linear_combination` / `norm_num`.\n"
    "4. Use `search_mathlib` (70ms) if an identifier name changed in Lean 4.33.1.\n"
    "5. Preserve all `import`s, `abbrev *_solution` (never trivialize!), and exact `theorem` header verbatim."
)


def main() -> int:
    p = argparse.ArgumentParser(description="50-worker DeepSeek Flash surgical closer for Wave 4 0-sorry drafts")
    p.add_argument("--run-dir", type=Path, default=bp.ROOT / "runs" / "putnam672_v34_sweep")
    p.add_argument("--workers", type=int, default=50)
    p.add_argument("--max-turns", type=int, default=14)
    p.add_argument("--budget", type=float, default=0.024)
    p.add_argument("--turn-timeout", type=int, default=150)
    p.add_argument("--flash-model", default="deepseek-flash")
    p.add_argument("--raisin-lean", default="raisin-lean")
    p.add_argument("--verify-host", default="sansha-56")
    p.add_argument("--remote-bench-lean-root", default="/home/sansha-2/external/Github/PutnamBench/lean4")
    p.add_argument("--stage", default="W4_FLASH_CLOSER")
    p.add_argument("--exclude-shards", default="", help="Comma-separated shard IDs still running to skip safely")
    p.add_argument("--resume", action="store_true", default=True)
    p.add_argument("--no-resume", dest="resume", action="store_false")
    args = p.parse_args()

    sel = argparse.Namespace(
        benchmark="putnam", bench_root=bp.ROOT / ".bench_sources" / "PutnamBench",
        answer_track="no_answer", only_placeholders=False, slice_file=None, theorems=[], limit=0,
    )
    all_tasks = bp.select_tasks(sel)
    task_domains = {t.task_id: sw.classify_domain(t) for t in all_tasks}
    run_dir = args.run_dir.resolve()

    # Refresh 7 domain Lean 4.33.1 API cards from ALL verified passes so far!
    domain_cards = sw.distill_domain_lean433_api_cards(run_dir, task_domains, f"{args.stage}_start")

    excluded_tids: set[str] = set()
    if args.exclude_shards.strip():
        ex_set = {s.strip() for s in args.exclude_shards.split(",") if s.strip()}
        mp = run_dir / "w4_neon_shards" / "shards_manifest.json"
        if mp.is_file():
            for entry in json.loads(mp.read_text(encoding="utf-8")):
                if entry["shard_id"] in ex_set:
                    excluded_tids.update(entry["task_ids"])

    # Select unsolved tasks that have a 0-sorry `w4_cand.lean` (or `candidate.lean` with 0 sorrys)
    ordered = sw.order_clustered_easy_to_hard(all_tasks, task_domains, band_filter=None)
    targets: list[tuple[bp.MathTask, Path]] = []
    for t in ordered:
        if t.task_id in excluded_tids:
            continue
        tdir = run_dir / "tasks" / t.task_id
        if sw.is_task_solved(tdir)[0]:
            continue
        if args.resume and (tdir / f"{args.stage}.json").is_file():
            continue
        w4c = tdir / "w4_cand.lean"
        cand = tdir / "candidate.lean"
        chosen = None
        for pth in (w4c, cand):
            if pth.is_file():
                txt = pth.read_text(encoding="utf-8", errors="ignore")
                if f"theorem {t.theorem}" in txt and not re.search(r"\b(?:sorry|admit)\b", txt):
                    chosen = pth
                    break
        if chosen is not None:
            targets.append((t, chosen))

    print(f"=== {args.stage}: {len(targets)} unsolved 0-sorry drafts queued (workers={args.workers}) ===", flush=True)
    if not targets:
        return 0

    ra.search_mathlib_local("Finset.sum_congr", 1)
    lock = threading.Lock()
    done_ctr = [0]
    passed_free = [0]
    passed_flash = [0]

    def close_one(item: tuple[bp.MathTask, Path]) -> None:
        t, src_cand = item
        tdir = run_dir / "tasks" / t.task_id
        dom = task_domains[t.task_id]
        code = src_cand.read_text(encoding="utf-8")

        # Step 1 ($0): Fresh strict verification of `w4_cand.lean` first!
        cdir = tdir / args.stage
        cdir.mkdir(parents=True, exist_ok=True)
        pre_cand = cdir / "precheck.lean"
        pre_cand.write_text(code, encoding="utf-8")
        with ra._LEAN_SEM:
            vr = bp.run_verifier(
                t, pre_cand, cdir / "precheck_verify.json", 150, args.raisin_lean, False,
                verify_host=args.verify_host, remote_bench_lean_root=args.remote_bench_lean_root, fast_worker=True,
            )
        if vr.get("passed"):
            (tdir / "candidate.lean").write_text(code, encoding="utf-8")
            (tdir / "worker_verify.json").write_text(json.dumps(vr, indent=2) + "\n", encoding="utf-8")
            rec = {
                "task_id": t.task_id, "stage": args.stage, "passed": True, "free_precheck": True,
                "turns_used": 0, "best_errors": 0, "best_sorry_count": 0,
                "cost_usd": 0.0, "offpeak_usd": 0.0, "peak_usd": 0.0, "tokens": 0,
                "cache_hit_tokens": 0, "cache_miss_tokens": 0,
            }
            (tdir / f"{args.stage}.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
            print(f"[{args.stage} FREE PASS] {t.task_id} ($0.00000)", flush=True)
            with lock:
                passed_free[0] += 1
                done_ctr[0] += 1
            return

        blob = ((vr.get("lean_stdout") or "") + "\n" + (vr.get("lean_stderr") or "")).strip()
        err_n = patcher.count_lean_errors(vr)
        pri = patcher.prioritize_errors_first(blob, 3200)
        snip = ra.format_code_around_errors(code, pri)
        seed_fb = f"COMPILE_FAIL ({err_n} errors, 0 sorrys):\n{pri}\n\n{snip}"
        (tdir / "candidate.lean").write_text(code, encoding="utf-8")

        extra_card = CLOSER_CARD + ("\n\n" + domain_cards.get(dom, "") if domain_cards.get(dom) else "")
        res = ra.run_repl_session(
            t, tdir, args.stage, args.flash_model,
            include_x4s=False, max_turns=args.max_turns, max_budget_offpeak=args.budget,
            max_reasoning_per_turn=6500, seed_code=code, seed_feedback=seed_fb,
            args=args, extra_system_card=extra_card, ngp_311=False, domain_hint=dom,
        )
        with lock:
            if res.get("passed"):
                passed_flash[0] += 1
            done_ctr[0] += 1
            if done_ctr[0] % 20 == 0 or done_ctr[0] == len(targets):
                snap = sw.write_live_snapshot(run_dir, all_tasks, task_domains, f"{args.stage}_{done_ctr[0]}/{len(targets)}")
                print(
                    f"[{args.stage} {done_ctr[0]}/{len(targets)}] free={passed_free[0]} flash={passed_flash[0]} "
                    f"TOTAL_SOLVED={snap['solved']}/{snap['total_tasks']} ({snap['solve_rate_pct']}%) "
                    f"deepseek_usd=${snap['total_offpeak_usd']:.2f}",
                    flush=True,
                )

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        list(ex.map(close_one, targets))

    sw.distill_domain_lean433_api_cards(run_dir, task_domains, f"{args.stage}_done")
    snap = sw.write_live_snapshot(run_dir, all_tasks, task_domains, f"{args.stage}_DONE")
    print(f"=== {args.stage} COMPLETE (free={passed_free[0]}, flash={passed_flash[0]}): {json.dumps(snap)} ===", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
