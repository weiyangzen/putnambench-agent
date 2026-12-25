#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Mode-A (100% Pure Public API, Zero Contamination) PutnamBench 672 $0.05 Cascade Runner (v2.2).

Empirically calibrated from live Mode-A telemetry (v2.0 -> v2.1 -> v2.2):
  - Deleted `thinking=disabled` initial generation (0/15 pass, emitted `sorry`) and
    `thinking=disabled` patching (failed to close even 1-error drafts!).
  - Stage 1: R0 deterministic Lean tactics ($0.000, proof-only tasks).
  - Stage 2A: `deepseek-flash` (thinking=enabled, `b3e_off`, max_tokens=49152, static Lean 4.33.1
              pitfall prefix) -> if 1..12 errors, immediately harvest with `Flash` THINKING
              single-lemma `SEARCH/REPLACE` leaf-diff (`<=3` rounds, ~$0.002/round)!
  - Stage 2B: `deepseek-flash` (`b3e_x4s` error relay, max_tokens=49152) -> if 1..12 errors,
              harvest with `Flash` THINKING leaf-diff (`<=2` rounds)!
  - Stage 3A (Surgical V4 Pro Diff): If Flash left a near-compiling draft (`1..4` errors),
              run `deepseek-v4-pro` THINKING as a single-lemma `SEARCH/REPLACE` diff patcher
              (`1` round, ~$0.010 off-peak) BEFORE ever paying ~$0.06 for full regeneration!
  - Stage 3B (Full V4 Pro Deep-Think): ONLY for unsolved problems -> `deepseek-v4-pro`
              (thinking=enabled, max_tokens=65536, `b3e_x4s`, carrying Gate-4B / error feedback).
  - Stage 4 (Final Leaf-Diff Harvest): `Flash` THINKING leaf-diff (`<=3` rounds) + 1 optional
              `V4 Pro` THINKING leaf-diff round if `1..3` errors remain!
  - Stage 5: Exports tiny unsolved tail (`<=5%` target) to `tail_for_carbon.json` for R4 Carbon High.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import b3e_patcher as patcher  # noqa: E402
import b3e_prove as bp  # noqa: E402

ROOT = bp.ROOT

OUTPUT_CONTRACT = (
    "\n\n## Output Contract\n"
    "Return ONE complete self-contained Lean 4.33.1 file inside ```lean ... ``` preserving all imports, "
    "theorem header, and (if present) `_solution` abbrev type verbatim with ZERO `sorry`/`admit`/`axiom`/`native_decide`.\n"
    "CRITICAL `no_answer` RULE: When `abbrev <name>_solution` is present, fill it with an EXPLICIT closed-form mathematical value "
    "(for `: Prop`, strictly `True` or `False`; for numbers/sets/functions, explicit closed formulas). "
    "NEVER restate the theorem condition, NEVER copy quantifiers/sums/integrals/averages from the statement, and NEVER use `Classical.choose`/`Classical.epsilon`.\n"
    "DECOMPOSITION RULE: If the proof exceeds ~100 lines, split it into independent `private lemma` leaves (each 30-110 lines with explicit signatures) plus a <50 line final theorem assembly.\n"
    "If still incomplete or blocked, also include a concise `NEXT_MD:` block (<=5 lines: blocker, failed approach, exact next step)."
)


def build_static_systems() -> dict[str, str]:
    law = bp.PROVE_LAW_PATH.read_text(encoding="utf-8").strip()
    pitfall = bp.PITFALL_CARD_PATH.read_text(encoding="utf-8").strip()
    x4s = bp.X4S_PRIOR_PATH.read_text(encoding="utf-8").strip()
    return {
        "off": f"{law}\n\n{pitfall}{OUTPUT_CONTRACT}".strip(),
        "x4s": f"{law}\n\n{pitfall}\n\n{x4s}{OUTPUT_CONTRACT}".strip(),
    }


def make_r0_candidate(task: bp.MathTask) -> str | None:
    if task.has_answer_placeholder:
        return None
    m = re.search(rf"\btheorem\s+{re.escape(task.theorem)}\b", task.full_source)
    if not m:
        return None
    suffix = task.full_source[m.start() :]
    sorrys = list(re.finditer(r"\bsorry\b", suffix))
    if not sorrys:
        return None
    last = sorrys[-1]
    pos = m.start() + last.start()
    before = task.full_source[:pos]
    tactic = (
        "intros; first | rfl | trivial | tauto | decide | omega | ring | norm_num "
        "| linarith | nlinarith | positivity | simp | aesop | grind"
    )
    body = tactic if re.search(r":=\s*by\s*$", before) else f"(by {tactic})"
    return before + body + task.full_source[pos + len(last.group(0)) :]


def add_usage(acc: dict, meta: dict) -> None:
    acc["cost_usd"] = round(acc.get("cost_usd", 0.0) + float(meta.get("cost_usd") or 0.0), 6)
    acc["peak_usd"] = round(acc.get("peak_usd", 0.0) + float(meta.get("peak_usd") or meta.get("cost_usd") or 0.0), 6)
    acc["offpeak_usd"] = round(acc.get("offpeak_usd", 0.0) + float(meta.get("offpeak_usd") or meta.get("cost_usd") or 0.0), 6)
    acc["tokens"] = int(acc.get("tokens", 0) + int(meta.get("tokens") or 0))
    acc["cache_hit_tokens"] = int(acc.get("cache_hit_tokens", 0) + int(meta.get("cache_hit_tokens") or 0))
    acc["cache_miss_tokens"] = int(acc.get("cache_miss_tokens", 0) + int(meta.get("cache_miss_tokens") or 0))
    acc["completion_tokens"] = int(acc.get("completion_tokens", 0) + int(meta.get("completion_tokens") or 0))


def verify_cand(task: bp.MathTask, cand_path: Path, out_json: Path, args: argparse.Namespace) -> dict:
    return bp.run_verifier(
        task, cand_path, out_json, 180,
        args.raisin_lean, False,
        verify_host=args.verify_host,
        remote_bench_lean_root=args.remote_bench_lean_root,
        fast_worker=True,
    )


def run_leaf_diff_rounds(
    task: bp.MathTask,
    tdir: Path,
    tag: str,
    model: str,
    max_rounds: int,
    max_tokens: int,
    best_code: str,
    best_err_n: int,
    err_blob: str,
    acc: dict,
    args: argparse.Namespace,
    max_reasoning_tokens: int = 10000,
) -> tuple[bool, str, int, str]:
    """Run THINKING single-lemma SEARCH/REPLACE leaf-diff rounds with SSE spiral breaker & monotonic ratchet."""
    sys_p = patcher.build_patch_system_prompt("leaf-diff")
    next_md = (tdir / "NEXT.md").read_text(encoding="utf-8") if (tdir / "NEXT.md").is_file() else ""
    cand_path = tdir / "candidate.lean"
    no_progress = 0

    for r in range(1, max_rounds + 1):
        rdir = tdir / f"{tag}_r{r:02d}"
        rdir.mkdir(parents=True, exist_ok=True)
        user_p, _ = patcher.build_patch_user_prompt(task, best_code, err_blob, next_md, r, "leaf-diff")
        meta = bp.run_agent(
            args.runner, model, "", user_p, rdir,
            timeout_s=args.patch_timeout,
            system_prompt=sys_p,
            max_tokens=max_tokens,
            max_reasoning_tokens=max_reasoning_tokens,
        )
        add_usage(acc, meta)
        raw = meta.get("raw", "")
        (rdir / "candidate.raw").write_text(raw, encoding="utf-8")
        if meta.get("spiral_cut"):
            # Stop immediately on reasoning spiral — don't waste another round hitting the same brick wall!
            break
        new_code, n_app, status = patcher.apply_search_replace_blocks(best_code, raw)
        if not new_code:
            fb_code, fb_extr = bp.extract_lean_candidate(raw, task)
            if fb_code and len(fb_code.splitlines()) >= max(10, int(0.6 * len(best_code.splitlines()))):
                new_code, status = fb_code, f"fallback_full:{fb_extr}"
        if not new_code:
            no_progress += 1
            if no_progress >= 2:
                break
            continue
        cpath = rdir / "candidate.lean"
        cpath.write_text(new_code, encoding="utf-8")
        vr = verify_cand(task, cpath, rdir / "verify.json", args)
        new_err = 0 if vr.get("passed") else patcher.count_lean_errors(vr)
        if vr.get("passed"):
            cand_path.write_text(new_code, encoding="utf-8")
            (tdir / "worker_verify.json").write_text(json.dumps(vr, indent=2) + "\n", encoding="utf-8")
            return True, new_code, 0, ""
        if vr.get("validation") == "lean_compile_fail" and new_err < best_err_n:
            best_code = new_code
            best_err_n = new_err
            cand_path.write_text(new_code, encoding="utf-8")
            err_blob = ((vr.get("lean_stdout") or "") + "\n" + (vr.get("lean_stderr") or "")).strip()
            no_progress = 0
        elif vr.get("validation") == "lean_compile_fail" and new_err == best_err_n:
            err_blob = ((vr.get("lean_stdout") or "") + "\n" + (vr.get("lean_stderr") or "")).strip()
            no_progress += 1
            if no_progress >= 2:
                break
        else:
            no_progress += 1
            if no_progress >= 2:
                break
    return False, best_code, best_err_n, err_blob


def run_stage1_r0(task: bp.MathTask, tdir: Path, args: argparse.Namespace) -> dict:
    rec_path = tdir / "stage1_r0.json"
    if args.resume and rec_path.is_file():
        return json.loads(rec_path.read_text(encoding="utf-8"))
    cand = make_r0_candidate(task)
    if not cand:
        res = {"task_id": task.task_id, "stage": "S1_R0", "passed": False, "skipped": True, "cost_usd": 0.0, "peak_usd": 0.0, "offpeak_usd": 0.0}
        rec_path.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
        return res
    sdir = tdir / "stage1_r0"
    sdir.mkdir(parents=True, exist_ok=True)
    cpath = sdir / "candidate.lean"
    cpath.write_text(cand, encoding="utf-8")
    vr = verify_cand(task, cpath, sdir / "verify.json", args)
    passed = bool(vr.get("passed"))
    if passed:
        (tdir / "candidate.lean").write_text(cand, encoding="utf-8")
        (tdir / "worker_verify.json").write_text(json.dumps(vr, indent=2) + "\n", encoding="utf-8")
        print(f"[S1 R0 PASS] {task.task_id} ($0.000)", flush=True)
    res = {"task_id": task.task_id, "stage": "S1_R0", "passed": passed, "validation": vr.get("validation"), "cost_usd": 0.0, "peak_usd": 0.0, "offpeak_usd": 0.0}
    rec_path.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    return res


def run_stage2_flash_and_diff(task: bp.MathTask, tdir: Path, sys_prompts: dict[str, str], args: argparse.Namespace) -> dict:
    """Stage 2: Flash b3e_off (+ immediate thinking leaf-diff!) -> Flash b3e_x4s relay (+ leaf-diff!)."""
    rec_path = tdir / "stage2_flash.json"
    if args.resume and rec_path.is_file():
        return json.loads(rec_path.read_text(encoding="utf-8"))

    acc: dict = {
        "task_id": task.task_id, "stage": "S2_FLASH", "passed": False,
        "cost_usd": 0.0, "peak_usd": 0.0, "offpeak_usd": 0.0, "tokens": 0,
        "cache_hit_tokens": 0, "cache_miss_tokens": 0, "completion_tokens": 0,
    }
    cand_path = tdir / "candidate.lean"
    best_code = ""
    best_err_n = 999
    last_err_blob = ""
    last_validation = ""

    for p_idx, (arm_key, label, diff_rounds) in enumerate(
        [("off", "2A_off", 3), ("x4s", "2B_x4s", 2)], start=1
    ):
        # If 2A already got down to 1..3 errors after Flash leaf-diff, don't waste 2B regenerating from scratch — let 3A V4 Pro surgical diff close it!
        if p_idx == 2 and best_code and 1 <= best_err_n <= 3:
            break

        pdir = tdir / f"stage2_{label}"
        pdir.mkdir(parents=True, exist_ok=True)
        parts = [
            f"Target: `{task.task_id}` (`theorem {task.theorem}`, track=`{task.answer_track}`, Stage 2 {label}).",
            f"## Source File (READ-ONLY STATEMENT)\n```lean\n{task.full_source}\n```",
        ]
        if p_idx == 2 and last_err_blob:
            parts.append(f"## Previous Attempt Diagnostic ({last_validation})\n```\n{last_err_blob[:3000]}\n```")
            if best_code and len(best_code) < 12000:
                parts.append(f"## Previous Best Candidate ({best_err_n} errors)\n```lean\n{best_code}\n```")

        meta = bp.run_agent(
            args.runner, args.flash_model, "", "\n\n".join(parts), pdir,
            timeout_s=args.flash_timeout, system_prompt=sys_prompts[arm_key],
            max_tokens=49152, max_reasoning_tokens=args.flash_max_reasoning,
        )
        add_usage(acc, meta)
        raw = meta.get("raw", "")
        (pdir / "candidate.raw").write_text(raw, encoding="utf-8")
        nm = bp.extract_next_md(raw)
        if nm:
            (tdir / "NEXT.md").write_text(nm + "\n", encoding="utf-8")
        if meta.get("spiral_cut"):
            last_validation = "NO_SOLUTION: reasoning_spiral_cut"
            if not last_err_blob:
                last_err_blob = last_validation
            # Don't waste a 2nd Flash pass if 2A already spiraled into empty thinking — escalate straight to V4 Pro!
            break
        cand_code, extr = bp.extract_lean_candidate(raw, task)
        if not cand_code:
            last_validation = extr
            if not last_err_blob:
                last_err_blob = extr
            continue

        cpath = pdir / "candidate.lean"
        cpath.write_text(cand_code, encoding="utf-8")
        vr = verify_cand(task, cpath, pdir / "verify.json", args)
        last_validation = str(vr.get("validation") or "")
        err_blob = ((vr.get("lean_stdout") or "") + "\n" + (vr.get("lean_stderr") or "")).strip() or last_validation
        if vr.get("passed"):
            cand_path.write_text(cand_code, encoding="utf-8")
            (tdir / "worker_verify.json").write_text(json.dumps(vr, indent=2) + "\n", encoding="utf-8")
            acc.update({"passed": True, "solved_in": label, "best_errors": 0})
            rec_path.write_text(json.dumps(acc, indent=2) + "\n", encoding="utf-8")
            print(f"[S2 FLASH PASS] {task.task_id} ({label}) cost=${acc['cost_usd']:.5f} hit={acc['cache_hit_tokens']}", flush=True)
            return acc

        if vr.get("validation") == "lean_compile_fail":
            err_n = patcher.count_lean_errors(vr)
            if err_n <= best_err_n or not best_code:
                best_err_n = err_n
                best_code = cand_code
                last_err_blob = err_blob
                cand_path.write_text(cand_code, encoding="utf-8")
            # Immediate Flash THINKING single-lemma leaf-diff harvest while errors are fresh (1..12 errors)!
            if 1 <= best_err_n <= 12:
                ok, best_code, best_err_n, last_err_blob = run_leaf_diff_rounds(
                    task, tdir, f"s2_{label}_diff", args.flash_model, diff_rounds, 20480,
                    best_code, best_err_n, last_err_blob, acc, args,
                )
                if ok:
                    acc.update({"passed": True, "solved_in": f"{label}_leaf_diff", "best_errors": 0})
                    rec_path.write_text(json.dumps(acc, indent=2) + "\n", encoding="utf-8")
                    print(f"[S2 DIFF PASS] {task.task_id} ({label}+diff) cost=${acc['cost_usd']:.5f}", flush=True)
                    return acc
        else:
            # Preserve Gate-4B or structural rejection message so next stage fixes the exact issue!
            last_err_blob = f"VERIFIER_REJECTION: {last_validation}\n{err_blob}"

    acc["best_errors"] = best_err_n
    acc["last_validation"] = last_validation
    acc["error_class"] = bp.classify_lean_error(last_err_blob)
    acc["last_error_excerpt"] = last_err_blob[:2500]
    rec_path.write_text(json.dumps(acc, indent=2) + "\n", encoding="utf-8")
    print(f"[S2 FLASH MISS] {task.task_id} errs={best_err_n} val={last_validation} cost=${acc['cost_usd']:.5f} -> S3 V4Pro", flush=True)
    return acc


def run_stage3_v4pro(task: bp.MathTask, tdir: Path, s2_rec: dict, sys_prompts: dict[str, str], args: argparse.Namespace) -> dict:
    """Stage 3:
      - 3A (Surgical V4 Pro Diff ~$0.010): if Flash left 1..5 localized errors, patch ONLY the failing lemma!
      - 3B (Full V4 Pro Deep-Think ~$0.05): if still unsolved, run full V4 Pro (b3e_x4s) + Stage 4 leaf-diff harvest!
    """
    rec_path = tdir / "stage3_v4pro.json"
    if args.resume and rec_path.is_file():
        return json.loads(rec_path.read_text(encoding="utf-8"))

    acc: dict = {
        "task_id": task.task_id, "stage": "S3_V4PRO", "passed": False,
        "cost_usd": 0.0, "peak_usd": 0.0, "offpeak_usd": 0.0, "tokens": 0,
        "cache_hit_tokens": 0, "cache_miss_tokens": 0, "completion_tokens": 0,
    }
    cand_path = tdir / "candidate.lean"
    best_code = cand_path.read_text(encoding="utf-8") if cand_path.is_file() else ""
    best_err_n = int(s2_rec.get("best_errors", 999))
    err_blob = str(s2_rec.get("last_error_excerpt") or "")

    # 3A: Surgical V4 Pro thinking leaf-diff on 1..5 error Flash drafts (~$0.008-$0.015 vs $0.06 full rewrite!)
    if best_code and 1 <= best_err_n <= 5:
        ok, best_code, best_err_n, err_blob = run_leaf_diff_rounds(
            task, tdir, "s3a_v4pro_surgical_diff", args.pro_model, 1, 24576,
            best_code, best_err_n, err_blob, acc, args,
        )
        if ok:
            acc.update({"passed": True, "solved_in": "S3A_v4pro_surgical_diff", "best_errors": 0})
            rec_path.write_text(json.dumps(acc, indent=2) + "\n", encoding="utf-8")
            print(f"[S3A SURGICAL PASS] {task.task_id} cost=${acc['cost_usd']:.5f} comp={acc['completion_tokens']}", flush=True)
            return acc
        # If surgical diff reduced errors to 1..2, give Flash 1 quick cheap follow-up!
        if 1 <= best_err_n <= 2:
            ok, best_code, best_err_n, err_blob = run_leaf_diff_rounds(
                task, tdir, "s3a_flash_followup", args.flash_model, 1, 16384,
                best_code, best_err_n, err_blob, acc, args,
            )
            if ok:
                acc.update({"passed": True, "solved_in": "S3A_v4pro_plus_flash_diff", "best_errors": 0})
                rec_path.write_text(json.dumps(acc, indent=2) + "\n", encoding="utf-8")
                print(f"[S3A FOLLOWUP PASS] {task.task_id} cost=${acc['cost_usd']:.5f}", flush=True)
                return acc

    # 3B: Full V4 Pro deep-think (b3e_off if pure API_SYNTAX else b3e_x4s)
    arm_key = "off" if (s2_rec.get("error_class") == "API_SYNTAX" and best_err_n <= 8) else "x4s"
    pdir = tdir / f"stage3b_v4pro_{arm_key}"
    pdir.mkdir(parents=True, exist_ok=True)
    parts = [
        f"Target: `{task.task_id}` (`theorem {task.theorem}`, track=`{task.answer_track}`, Stage 3B V4 Pro {arm_key}).",
        f"## Source File (READ-ONLY STATEMENT)\n```lean\n{task.full_source}\n```",
    ]
    if err_blob:
        parts.append(f"## Prior Failure Diagnostic (avoid repeating failed route or verifier violation)\n```\n{err_blob[:3000]}\n```")
    if best_code and best_err_n <= 10 and len(best_code) < 12000:
        parts.append(f"## Prior Best Draft ({best_err_n} errors)\n```lean\n{best_code}\n```")

    meta = bp.run_agent(
        args.runner, args.pro_model, "", "\n\n".join(parts), pdir,
        timeout_s=args.pro_timeout, system_prompt=sys_prompts[arm_key],
        max_tokens=65536, max_reasoning_tokens=args.pro_max_reasoning,
    )
    add_usage(acc, meta)
    raw = meta.get("raw", "")
    (pdir / "candidate.raw").write_text(raw, encoding="utf-8")
    nm = bp.extract_next_md(raw)
    if nm:
        (tdir / "NEXT.md").write_text(nm + "\n", encoding="utf-8")
    cand_code, extr = bp.extract_lean_candidate(raw, task)
    if cand_code:
        cpath = pdir / "candidate.lean"
        cpath.write_text(cand_code, encoding="utf-8")
        vr = verify_cand(task, cpath, pdir / "verify.json", args)
        if vr.get("passed"):
            cand_path.write_text(cand_code, encoding="utf-8")
            (tdir / "worker_verify.json").write_text(json.dumps(vr, indent=2) + "\n", encoding="utf-8")
            acc.update({"passed": True, "solved_in": f"S3B_v4pro_{arm_key}", "best_errors": 0})
            rec_path.write_text(json.dumps(acc, indent=2) + "\n", encoding="utf-8")
            print(f"[S3B V4PRO PASS] {task.task_id} ({arm_key}) cost=${acc['cost_usd']:.5f} comp={acc['completion_tokens']}", flush=True)
            return acc
        if vr.get("validation") == "lean_compile_fail":
            err_n = patcher.count_lean_errors(vr)
            new_err_blob = ((vr.get("lean_stdout") or "") + "\n" + (vr.get("lean_stderr") or "")).strip()
            if err_n <= best_err_n or not best_code:
                best_err_n = err_n
                best_code = cand_code
                err_blob = new_err_blob
                cand_path.write_text(cand_code, encoding="utf-8")
        else:
            err_blob = f"VERIFIER_REJECTION: {vr.get('validation')}\n{(vr.get('lean_stdout') or '')[:1500]}"

    acc["best_errors"] = best_err_n
    acc["last_error_excerpt"] = err_blob[:2500]
    rec_path.write_text(json.dumps(acc, indent=2) + "\n", encoding="utf-8")
    print(f"[S3B V4PRO HANDOFF] {task.task_id} errs={best_err_n} cost=${acc['cost_usd']:.5f} -> S4 diff", flush=True)
    return acc


def run_stage4_final_diff(task: bp.MathTask, tdir: Path, s3_rec: dict, args: argparse.Namespace) -> dict:
    """Stage 4: Flash THINKING leaf-diff (`<=3` rounds) + 1 final V4 Pro THINKING leaf-diff if 1..3 errors remain."""
    rec_path = tdir / "stage4_patch.json"
    if args.resume and rec_path.is_file():
        return json.loads(rec_path.read_text(encoding="utf-8"))
    cand_path = tdir / "candidate.lean"
    acc: dict = {
        "task_id": task.task_id, "stage": "S4_PATCH", "passed": False,
        "cost_usd": 0.0, "peak_usd": 0.0, "offpeak_usd": 0.0, "tokens": 0,
        "cache_hit_tokens": 0, "cache_miss_tokens": 0, "completion_tokens": 0,
    }
    if not cand_path.is_file():
        acc["reason"] = "no_candidate"
        rec_path.write_text(json.dumps(acc, indent=2) + "\n", encoding="utf-8")
        return acc

    best_code = cand_path.read_text(encoding="utf-8")
    best_err_n = int(s3_rec.get("best_errors", 999))
    err_blob = str(s3_rec.get("last_error_excerpt") or "")
    if best_err_n == 999 or not err_blob:
        v0 = verify_cand(task, cand_path, tdir / "s4_init_verify.json", args)
        if v0.get("passed"):
            acc.update({"passed": True, "reason": "already_passed"})
            rec_path.write_text(json.dumps(acc, indent=2) + "\n", encoding="utf-8")
            return acc
        best_err_n = patcher.count_lean_errors(v0)
        err_blob = ((v0.get("lean_stdout") or "") + "\n" + (v0.get("lean_stderr") or "")).strip()

    if best_err_n <= 15:
        ok, best_code, best_err_n, err_blob = run_leaf_diff_rounds(
            task, tdir, "s4_flash_diff", args.flash_model, 3, 24576,
            best_code, best_err_n, err_blob, acc, args,
        )
        if ok:
            acc.update({"passed": True, "solved_in": "S4_flash_leaf_diff", "best_errors": 0})
            rec_path.write_text(json.dumps(acc, indent=2) + "\n", encoding="utf-8")
            print(f"[S4 FLASH DIFF PASS] {task.task_id} cost=${acc['cost_usd']:.5f}", flush=True)
            return acc

    if 1 <= best_err_n <= 4:
        ok, best_code, best_err_n, err_blob = run_leaf_diff_rounds(
            task, tdir, "s4_v4pro_diff", args.pro_model, 1, 24576,
            best_code, best_err_n, err_blob, acc, args,
        )
        if ok:
            acc.update({"passed": True, "solved_in": "S4_v4pro_leaf_diff", "best_errors": 0})
            rec_path.write_text(json.dumps(acc, indent=2) + "\n", encoding="utf-8")
            print(f"[S4 V4PRO DIFF PASS] {task.task_id} cost=${acc['cost_usd']:.5f}", flush=True)
            return acc

    acc["best_errors"] = best_err_n
    rec_path.write_text(json.dumps(acc, indent=2) + "\n", encoding="utf-8")
    print(f"[S4 TAIL -> CARBON] {task.task_id} errs={best_err_n} cost=${acc['cost_usd']:.5f}", flush=True)
    return acc


def process_one_problem(task: bp.MathTask, run_dir: Path, sys_prompts: dict[str, str], args: argparse.Namespace) -> dict:
    tdir = run_dir / "tasks" / task.task_id
    tdir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()

    s1 = run_stage1_r0(task, tdir, args)
    if s1.get("passed"):
        return finalize_task(task, tdir, "S1_R0", True, [s1], started)

    s2 = run_stage2_flash_and_diff(task, tdir, sys_prompts, args)
    if s2.get("passed"):
        return finalize_task(task, tdir, "S2_FLASH_DIFF", True, [s1, s2], started)

    s3 = run_stage3_v4pro(task, tdir, s2, sys_prompts, args)
    if s3.get("passed"):
        return finalize_task(task, tdir, s3.get("solved_in", "S3_V4PRO"), True, [s1, s2, s3], started)

    s4 = run_stage4_final_diff(task, tdir, s3, args)
    if s4.get("passed"):
        return finalize_task(task, tdir, s4.get("solved_in", "S4_DIFF"), True, [s1, s2, s3, s4], started)

    return finalize_task(task, tdir, "TAIL_FOR_CARBON", False, [s1, s2, s3, s4], started)


def finalize_task(task: bp.MathTask, tdir: Path, solved_stage: str, passed: bool, stages: list[dict], started: float) -> dict:
    tot_cost = sum(float(s.get("cost_usd") or 0.0) for s in stages)
    tot_peak = sum(float(s.get("peak_usd") or s.get("cost_usd") or 0.0) for s in stages)
    tot_offpeak = sum(float(s.get("offpeak_usd") or s.get("cost_usd") or 0.0) for s in stages)
    tot_tok = sum(int(s.get("tokens") or 0) for s in stages)
    tot_hit = sum(int(s.get("cache_hit_tokens") or 0) for s in stages)
    tot_miss = sum(int(s.get("cache_miss_tokens") or 0) for s in stages)
    cand = tdir / "candidate.lean"
    rec = {
        "task_id": task.task_id,
        "theorem": task.theorem,
        "benchmark": task.benchmark,
        "track": task.answer_track,
        "source_file": task.source_file,
        "bench_lean_root": task.bench_lean_root,
        "statement_sha256": bp.sha256_text(task.statement),
        "state": "[_]" if passed else "[ ]",
        "accepted_by_master": False,
        "dual_kernel_verified": False,
        "worker_passed": passed,
        "solved_stage": solved_stage,
        "best_candidate": f"tasks/{task.task_id}/candidate.lean" if cand.is_file() else None,
        "candidate_loc": len(cand.read_text(encoding="utf-8").splitlines()) if cand.is_file() else 0,
        "wall_seconds": round(time.monotonic() - started, 2),
        "cost_usd": round(tot_cost, 6),
        "peak_usd": round(tot_peak, 6),
        "offpeak_usd": round(tot_offpeak, 6),
        "tokens": tot_tok,
        "cache_hit_tokens": tot_hit,
        "cache_miss_tokens": tot_miss,
        "stages": {
            s.get("stage", f"s{i}"): {
                "passed": s.get("passed"),
                "cost_usd": s.get("cost_usd", 0.0),
                "peak_usd": s.get("peak_usd", 0.0),
                "offpeak_usd": s.get("offpeak_usd", 0.0),
            }
            for i, s in enumerate(stages)
        },
    }
    (tdir / "task_result.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
    return rec


def summarize(results: list[dict], run_dir: Path) -> dict:
    n = len(results)
    solved = [r for r in results if r["worker_passed"]]
    tail = [r for r in results if not r["worker_passed"]]
    by_stage: dict[str, int] = {}
    for r in results:
        by_stage[r["solved_stage"]] = by_stage.get(r["solved_stage"], 0) + 1

    tot_actual = sum(r["cost_usd"] for r in results)
    tot_peak = sum(r["peak_usd"] for r in results)
    tot_offpeak = sum(r["offpeak_usd"] for r in results)
    tot_hit = sum(r["cache_hit_tokens"] for r in results)
    tot_miss = sum(r["cache_miss_tokens"] for r in results)
    cache_pct = round(100.0 * tot_hit / max(1, tot_hit + tot_miss), 2)
    tail_pct = round(100.0 * len(tail) / max(1, n), 2)

    summary = {
        "schema_version": "b3e-putnam-v2.2-005.v1",
        "theater": "external_iid",
        "mode": "Mode_A_Pure_Public_API_FlashFirst_ThinkingLeafDiff",
        "retrieval_enabled": False,
        "local_weights": None,
        "total_tasks": n,
        "solved_stage1_to_4": len(solved),
        "solve_rate_stage1_to_4_pct": round(100.0 * len(solved) / max(1, n), 2),
        "tail_for_carbon_count": len(tail),
        "tail_for_carbon_pct": tail_pct,
        "stage_breakdown": by_stage,
        "total_actual_usd": round(tot_actual, 5),
        "total_peak_usd": round(tot_peak, 5),
        "total_offpeak_usd": round(tot_offpeak, 5),
        "mean_actual_usd_per_prob": round(tot_actual / max(1, n), 5),
        "mean_peak_usd_per_prob": round(tot_peak / max(1, n), 5),
        "mean_offpeak_usd_per_prob": round(tot_offpeak / max(1, n), 5),
        "projected_with_carbon_batch_usd_per_prob": round((tot_offpeak + len(tail) * 0.28) / max(1, n), 5),
        "projected_with_carbon_std_usd_per_prob": round((tot_peak + len(tail) * 0.56) / max(1, n), 5),
        "prompt_cache_hit_pct": cache_pct,
    }
    (run_dir / "live_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    tail_payload = [
        {
            "task_id": r["task_id"],
            "theorem": r["theorem"],
            "best_candidate": r["best_candidate"],
            "candidate_loc": r["candidate_loc"],
            "cost_so_far_usd": r["cost_usd"],
        }
        for r in tail
    ]
    (run_dir / "tail_for_carbon.json").write_text(json.dumps(tail_payload, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    p = argparse.ArgumentParser(description="Mode-A Pure Public API PutnamBench $0.05 Cascade Runner (v2.2)")
    p.add_argument("--bench-root", type=Path, default=ROOT / ".bench_sources" / "PutnamBench")
    p.add_argument("--out-root", type=Path, default=ROOT / "runs")
    p.add_argument("--run-name", default="putnam672_v22_005_modeA")
    p.add_argument("--slice-file", type=Path, default=None)
    p.add_argument("--theorems", nargs="*", default=[])
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--runner", choices=["deepseek_api", "opencode", "mock"], default="deepseek_api")
    p.add_argument("--flash-model", default="deepseek-flash")
    p.add_argument("--pro-model", default="deepseek-v4-pro")
    p.add_argument("--flash-timeout", type=int, default=240)
    p.add_argument("--pro-timeout", type=int, default=360)
    p.add_argument("--patch-timeout", type=int, default=180)
    p.add_argument("--flash-max-reasoning", type=int, default=26000)
    p.add_argument("--pro-max-reasoning", type=int, default=36000)
    p.add_argument("--workers", type=int, default=12)
    p.add_argument("--raisin-lean", default="raisin-lean")
    p.add_argument("--verify-host", default="sansha-56")
    p.add_argument("--remote-bench-lean-root", default="/home/sansha-2/external/Github/PutnamBench/lean4")
    p.add_argument("--resume", action="store_true", default=True)
    p.add_argument("--no-resume", dest="resume", action="store_false")
    args = p.parse_args()

    sel_ns = argparse.Namespace(
        benchmark="putnam",
        bench_root=args.bench_root,
        answer_track="no_answer",
        only_placeholders=False,
        slice_file=args.slice_file,
        theorems=args.theorems,
        limit=args.limit,
    )
    tasks = bp.select_tasks(sel_ns)
    if not tasks:
        raise SystemExit("No PutnamBench tasks selected.")

    run_dir = (args.out_root / args.run_name).resolve()
    (run_dir / "tasks").mkdir(parents=True, exist_ok=True)
    sys_prompts = build_static_systems()

    manifest_path = run_dir / "manifest.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        manifest = {
            "schema_version": "b3e-math-run.v1",
            "run_id": args.run_name,
            "authoritative_state": "[ ]",
            "benchmark": "putnam",
            "benchmark_revision": bp.git_revision(args.bench_root),
            "lean_toolchain": bp.read_toolchain(Path(tasks[0].bench_lean_root)),
            "answer_track": "no_answer",
            "model_track": "deepseek_v4_pro_modeA_v2.2_cascade",
            "arm": "b3e_v2.2_005_modeA",
            "theater": "external_iid",
            "runner": args.runner,
            "model": "R0 -> Flash(off+thinkDiff -> x4s+thinkDiff) -> V4Pro(surgicalDiff -> full) -> Diff -> Carbon(tail)",
            "prove_law_sha256": bp.sha256_text(bp.PROVE_LAW_PATH.read_text(encoding="utf-8")),
            "pitfall_card_sha256": bp.sha256_text(bp.PITFALL_CARD_PATH.read_text(encoding="utf-8")),
            "x4s_prior_sha256": bp.sha256_text(bp.X4S_PRIOR_PATH.read_text(encoding="utf-8")),
            "master_only_acceptance": True,
            "retrieval_enabled": False,
            "local_weights": None,
            "tasks": [],
        }
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    print(
        f"=== LAUNCH b3e-math v2.2 Mode-A ({len(tasks)} tasks, workers={args.workers}, "
        f"offpeak_now={bp.is_deepseek_offpeak_utc()}) ===",
        flush=True,
    )

    results: list[dict] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(process_one_problem, t, run_dir, sys_prompts, args) for t in tasks]
        for f in concurrent.futures.as_completed(futs):
            results.append(f.result())

    existing_by_id = {t["task_id"]: t for t in manifest.get("tasks", [])}
    for r in results:
        existing_by_id[r["task_id"]] = r
    manifest["tasks"] = sorted(existing_by_id.values(), key=lambda x: x["task_id"])
    solved_n = sum(1 for r in manifest["tasks"] if r.get("worker_passed"))
    manifest["authoritative_state"] = "[_]" if solved_n else "[ ]"
    manifest["worker_shadow_summary"] = {
        "worker_passed": solved_n,
        "eligible": len(manifest["tasks"]),
        "note": "Provisional [_] only. Run b3e_prove.py --accept-run for authoritative master [x] acceptance.",
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    summary = summarize(results, run_dir)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
