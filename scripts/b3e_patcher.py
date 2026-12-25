#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Tier-3/Stage-4 Ultra-Cheap Lean Leaf-Diff Tactic Patcher (`b3e-math v2.0`).

Upgraded from full-file regeneration to true single-lemma `SEARCH/REPLACE` local diff
patching (fixing the 401+ LOC 35.7% cliff and runner timeouts):
  - Parses exact Lean 4.33.1 compiler error line numbers.
  - Locates the failing `private lemma` / `theorem` span (or +/-50 line window) and sends
    ONLY the read-only file header (imports/open/abbrev + earlier helper signatures) plus
    the failing slice(s) — never forcing the cheap model to re-emit a 500-line file.
  - Accepts strict `<<<<<<< SEARCH / ======= / >>>>>>> REPLACE` blocks (with graceful
    fallback if the model emits a complete ```lean ... ``` file on short files).
  - Supports direct `deepseek_api` (zero 8.5k opencode prompt bloat + automatic static
    prefix cache hits) as well as legacy `opencode`.
  - Enforces strict monotonic ratchet: only updates `candidate.lean` when error count
    strictly drops or verification passes with strict axioms.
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
import b3e_prove as bp  # noqa: E402

LEAF_DIFF_SYSTEM_PROMPT = (
    "You are a surgical Lean 4.33.1 / Mathlib v4.33.1 compiler-error patcher.\n"
    "RULES:\n"
    "1. Preserve ALL `import` lines, `abbrev ..._solution : <Type>` signature (if present), and the EXACT `theorem` header verbatim.\n"
    "2. ZERO `sorry`, `admit`, `axiom`, `unsafe`, `partial`, `implemented_by`, `native_decide`.\n"
    "3. Keep the valid mathematical structure intact. Fix ONLY the reported Lean 4.33.1 errors.\n"
    "4. Output ONLY 1 to 4 exact patch blocks in this exact format (NO line numbers in SEARCH or REPLACE!):\n"
    "<<<<<<< SEARCH\n"
    "<exact verbatim lines from the file>\n"
    "=======\n"
    "<corrected replacement lines>\n"
    ">>>>>>> REPLACE\n"
    "Every SEARCH block must match verbatim lines from the shown code (include 2-3 unchanged context lines so each match is unique).\n"
)


LEAN_ERR_RE = re.compile(r":(\d+):\d+:\s*error(?:\([^)]*\))?:")


def count_lean_errors(v_rec: dict) -> int:
    blob = (v_rec.get("lean_stdout") or "") + "\n" + (v_rec.get("lean_stderr") or "")
    n = len(LEAN_ERR_RE.findall(blob))
    if n == 0 and not v_rec.get("passed"):
        return 999
    return n


def extract_error_lines(err_blob: str) -> list[int]:
    nums = [int(m) for m in LEAN_ERR_RE.findall(err_blob)]
    seen: set[int] = set()
    ordered: list[int] = []
    for n in nums:
        if n not in seen:
            seen.add(n)
            ordered.append(n)
    return ordered


def numbered_slice(lines: list[str], start_1idx: int, end_1idx: int) -> str:
    s = max(1, start_1idx)
    e = min(len(lines), end_1idx)
    return "\n".join(f"{i:4d}: {lines[i - 1]}" for i in range(s, e + 1))


DECL_START_RE = re.compile(
    r"^(?:@\[[^\]]+\]\s*)*(?:private\s+|protected\s+)?(?:noncomputable\s+)?"
    r"(?:lemma|theorem|def|abbrev|structure|inductive|instance|example)\b"
)


def parse_decl_spans(lines: list[str]) -> list[tuple[int, int, str]]:
    """Return list of (start_1idx, end_1idx, header_line) for top-level Lean declarations."""
    starts: list[tuple[int, str]] = []
    for idx, ln in enumerate(lines, start=1):
        if DECL_START_RE.match(ln):
            starts.append((idx, ln.strip()))
    if not starts:
        return [(1, len(lines), lines[0].strip() if lines else "")]
    spans: list[tuple[int, int, str]] = []
    for k, (st, hdr) in enumerate(starts):
        en = (starts[k + 1][0] - 1) if (k + 1 < len(starts)) else len(lines)
        spans.append((st, en, hdr))
    return spans


def build_focused_context(code: str, err_blob: str, full_threshold: int = 150) -> tuple[str, bool]:
    """Return (formatted_code_context, is_sliced).

    If file <= full_threshold lines, return full numbered file.
    Otherwise return:
      - Read-only preamble (imports/open/abbrev) + 1-line signatures of earlier helpers
      - Exact failing declaration slice(s) covering the first 2 distinct error lines
        (each slice capped to +/-55 lines around the error line if a single decl is huge).
    """
    lines = code.splitlines()
    if len(lines) <= full_threshold:
        return numbered_slice(lines, 1, len(lines)), False

    err_lines = extract_error_lines(err_blob)
    spans = parse_decl_spans(lines)
    first_decl_line = spans[0][0] if spans else 1

    # Always include preamble before first decl (imports, open, namespace, set_option)
    header_parts: list[str] = []
    if first_decl_line > 1:
        header_parts.append(numbered_slice(lines, 1, min(first_decl_line - 1, 40)))

    # Select windows covering first 2 distinct error lines (or tail if no line numbers parsed)
    target_windows: list[tuple[int, int]] = []
    if not err_lines:
        target_windows.append((max(1, len(lines) - 120), len(lines)))
    else:
        for el in err_lines[:2]:
            matched = None
            for st, en, _ in spans:
                if st <= el <= en:
                    matched = (st, en)
                    break
            if matched is None:
                w = (max(1, el - 45), min(len(lines), el + 45))
            else:
                st, en = matched
                if (en - st + 1) > 130:
                    # Include declaration header (first 8 lines) + local window around error
                    w = (max(st, el - 50), min(en, el + 50))
                    if w[0] > st + 10:
                        target_windows.append((st, min(en, st + 8)))
                else:
                    w = (st, en)
            target_windows.append(w)

    # Merge overlapping/adjacent windows
    target_windows.sort()
    merged: list[tuple[int, int]] = []
    for s, e in target_windows:
        if merged and s <= merged[-1][1] + 5:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))

    # Build concise signature map of earlier declarations not already inside merged windows
    sig_lines: list[str] = []
    max_target_line = merged[-1][1] if merged else len(lines)
    for st, en, hdr in spans:
        if st >= max_target_line:
            continue
        if any(ws <= st <= we for ws, we in merged):
            continue
        # Capture up to 2 lines of signature for type visibility
        sig = " ".join(l.strip() for l in lines[st - 1 : min(en, st + 1)])[:180]
        sig_lines.append(f"  -- L{st}: {sig}")

    out: list[str] = []
    if header_parts:
        out.append("-- === FILE HEADER (READ-ONLY CONTEXT) ===")
        out.extend(header_parts)
    if sig_lines:
        out.append("-- === EARLIER DECLARATIONS (SIGNATURES ONLY) ===")
        out.extend(sig_lines[:40])
    for idx, (s, e) in enumerate(merged, start=1):
        out.append(f"-- === EDITABLE FAILING SLICE {idx} (lines {s}..{e} of {len(lines)}) ===")
        out.append(numbered_slice(lines, s, e))
    return "\n".join(out), True


SEARCH_REPLACE_RE = re.compile(
    r"<{5,}\s*SEARCH\s*\n(.*?)\n={5,}\s*\n(.*?)\n>{5,}\s*REPLACE",
    flags=re.S,
)


def apply_search_replace_blocks(code: str, raw: str) -> tuple[str | None, int, str]:
    """Apply SEARCH/REPLACE diff blocks to `code`. Returns (new_code, applied_count, status)."""
    blocks = SEARCH_REPLACE_RE.findall(raw)
    if not blocks:
        return None, 0, "no_diff_blocks"

    updated = code
    applied = 0
    for search_txt, replace_txt in blocks:
        # Strip accidental line-number prefixes like `  42: ` if the model copied them
        if re.search(r"^\s*\d+:\s", search_txt, flags=re.M):
            search_txt = re.sub(r"^\s*\d+:\s?", "", search_txt, flags=re.M)
            replace_txt = re.sub(r"^\s*\d+:\s?", "", replace_txt, flags=re.M)

        if search_txt in updated:
            updated = updated.replace(search_txt, replace_txt, 1)
            applied += 1
            continue

        # Fallback: match by stripped lines ignoring leading/trailing whitespace differences
        s_lines = [l.rstrip() for l in search_txt.splitlines()]
        u_lines = updated.splitlines()
        found_idx = -1
        if s_lines:
            for i in range(0, len(u_lines) - len(s_lines) + 1):
                if all(u_lines[i + k].rstrip() == s_lines[k] for k in range(len(s_lines))):
                    found_idx = i
                    break
            if found_idx < 0:
                s_strip = [l.strip() for l in s_lines]
                for i in range(0, len(u_lines) - len(s_lines) + 1):
                    if all(u_lines[i + k].strip() == s_strip[k] for k in range(len(s_lines))):
                        found_idx = i
                        break
        if found_idx >= 0:
            r_lines = replace_txt.splitlines()
            new_u = u_lines[:found_idx] + r_lines + u_lines[found_idx + len(s_lines) :]
            updated = "\n".join(new_u) + ("\n" if updated.endswith("\n") else "")
            applied += 1

    if applied == 0:
        return None, 0, "diff_search_not_found"
    if not updated.endswith("\n"):
        updated += "\n"
    return updated, applied, f"diff_applied_{applied}_of_{len(blocks)}"


def build_patch_system_prompt(mode: str) -> str:
    pitfall = bp.PITFALL_CARD_PATH.read_text(encoding="utf-8").strip() if bp.PITFALL_CARD_PATH.is_file() else ""
    if mode == "leaf-diff":
        return (LEAF_DIFF_SYSTEM_PROMPT + ("\n" + pitfall if pitfall else "")).strip()
    return (
        "You are a Lean 4.33.1 Mathlib surgical tactic/API patcher.\n"
        "Preserve ALL `import` lines, `abbrev ..._solution : <Type>` signature, and the EXACT `theorem` header verbatim.\n"
        "ZERO `sorry`, `admit`, `axiom`, `unsafe`, `partial`, `implemented_by`, `native_decide`.\n"
        "Output ONLY the complete patched file inside one ```lean ... ``` block.\n"
        + ("\n" + pitfall if pitfall else "")
    ).strip()


def prioritize_errors_first(err_text: str, limit: int = 5500) -> str:
    """Place actual Lean `error:` blocks BEFORE `warning:` blocks so warnings never truncate real errors."""
    lines = err_text.splitlines()
    err_blocks: list[str] = []
    other_lines: list[str] = []
    in_err = False
    for ln in lines:
        if LEAN_ERR_RE.search(ln):
            in_err = True
            err_blocks.append(ln)
        elif re.search(r":\d+:\d+:\s*(?:warning|info)(?:\([^)]*\))?:", ln):
            in_err = False
            other_lines.append(ln)
        elif in_err:
            err_blocks.append(ln)
        else:
            other_lines.append(ln)
    if err_blocks:
        body = "\n".join(err_blocks)
        return body[:limit]
    return err_text.strip()[:limit]


def build_patch_user_prompt(
    task: bp.MathTask,
    code: str,
    err_text: str,
    next_md: str,
    round_no: int,
    mode: str,
) -> tuple[str, bool]:
    parts = [f"Target theorem: `{task.theorem}` (repair round {round_no}, mode={mode})."]
    if next_md.strip():
        parts.append("\n## Existing Handoff Notes (`NEXT.md`)\n" + next_md.strip()[:1500])
    parts.append("\n## Exact Lean 4.33.1 Compiler Errors\n```\n" + prioritize_errors_first(err_text, 5500) + "\n```")
    if mode == "leaf-diff":
        ctx, is_sliced = build_focused_context(code, err_text)
        parts.append(
            "\n## Focused `candidate.lean` Context (line numbers for reference ONLY — DO NOT put line numbers in SEARCH/REPLACE blocks)\n"
            "```lean\n" + ctx + "\n```\n\n"
            "Emit ONLY 1-4 exact `<<<<<<< SEARCH / ======= / >>>>>>> REPLACE` blocks to fix the errors above."
        )
        return "\n".join(parts), is_sliced
    parts.append(
        "\n## Current `candidate.lean` (line numbers for reference ONLY; DO NOT include line numbers in output)\n"
        "```lean\n" + numbered_slice(code.splitlines(), 1, len(code.splitlines())) + "\n```"
    )
    return "\n".join(parts), False


def patch_one_task(run_dir: Path, tid: str, args: argparse.Namespace) -> dict:
    tdir = run_dir / "tasks" / tid
    cand_path = tdir / "candidate.lean"
    src_path = Path(args.bench_root) / "lean4" / "src" / f"{tid}.lean"
    lean_root = Path(args.bench_root) / "lean4"
    if not cand_path.is_file() or not src_path.is_file():
        return {"task_id": tid, "passed": False, "reason": "missing_candidate_or_source", "cost_usd": 0.0, "rounds": 0}

    task = bp.parse_lean_task(src_path, "putnam", lean_root, "no_answer")
    if task is None:
        return {"task_id": tid, "passed": False, "reason": "parse_task_fail", "cost_usd": 0.0, "rounds": 0}

    patch_dir = tdir / "tier3_patch"
    patch_dir.mkdir(parents=True, exist_ok=True)
    next_md = (tdir / "NEXT.md").read_text(encoding="utf-8") if (tdir / "NEXT.md").is_file() else ""

    best_code = cand_path.read_text(encoding="utf-8")
    v0 = bp.run_verifier(
        task, cand_path, patch_dir / "init_verify.json", 180,
        "raisin-lean", False,
        verify_host=args.verify_host,
        remote_bench_lean_root=args.remote_bench_lean_root,
        fast_worker=True,
    )
    if v0.get("passed"):
        return {
            "task_id": tid, "passed": True, "reason": "already_passed",
            "cost_usd": 0.0, "peak_usd": 0.0, "offpeak_usd": 0.0, "rounds": 0,
            "errors_before": 0, "errors_after": 0, "tokens": 0,
        }

    init_err_n = count_lean_errors(v0)
    best_err_n = init_err_n
    err_text = ((v0.get("lean_stdout") or "") + "\n" + (v0.get("lean_stderr") or "")).strip() or str(v0.get("validation"))
    total_cost = 0.0
    total_peak = 0.0
    total_offpeak = 0.0
    total_tokens = 0
    total_cache_hit = 0
    total_cache_miss = 0
    started = time.monotonic()
    history = []
    sys_prompt = build_patch_system_prompt(args.mode)

    for r in range(1, args.max_rounds + 1):
        rdir = patch_dir / f"round_{r:02d}"
        rdir.mkdir(parents=True, exist_ok=True)
        user_prompt, is_sliced = build_patch_user_prompt(task, best_code, err_text, next_md, r, args.mode)
        (rdir / "prompt.md").write_text(f"=== SYSTEM ===\n{sys_prompt}\n\n=== USER ===\n{user_prompt}\n", encoding="utf-8")
        # Smart hybrid patching: fast zero-thinking diff on rounds 1-2 (~$0.0008-$0.0025, 5-10s),
        # escalating to deep-thinking leaf-diff on rounds 3+ (max_tokens=32768) if subtle math gap persists!
        if getattr(args, "effort", "auto") == "auto":
            round_effort = "none" if r <= 2 else ""
            round_max_tok = 6144 if round_effort == "none" else 32768
        else:
            round_effort = args.effort
            round_max_tok = 6144 if round_effort == "none" else 32768
        run_meta = bp.run_agent(
            args.runner, args.model, round_effort, user_prompt, rdir,
            timeout_s=args.timeout_seconds,
            system_prompt=sys_prompt,
            max_tokens=round_max_tok,
        )
        total_cost += float(run_meta.get("cost_usd") or 0.0)
        total_peak += float(run_meta.get("peak_usd") or run_meta.get("cost_usd") or 0.0)
        total_offpeak += float(run_meta.get("offpeak_usd") or run_meta.get("cost_usd") or 0.0)
        total_tokens += int(run_meta.get("tokens") or 0)
        total_cache_hit += int(run_meta.get("cache_hit_tokens") or 0)
        total_cache_miss += int(run_meta.get("cache_miss_tokens") or 0)
        raw = run_meta.get("raw", "")
        (rdir / "candidate.raw").write_text(raw, encoding="utf-8")

        new_code: str | None = None
        extr = ""
        if args.mode == "leaf-diff":
            new_code, n_app, extr = apply_search_replace_blocks(best_code, raw)
            if new_code is None:
                # Graceful fallback if model emitted a full Lean file instead of diff blocks
                fb_code, fb_extr = bp.extract_lean_candidate(raw, task)
                if fb_code and len(fb_code.splitlines()) >= max(10, int(0.6 * len(best_code.splitlines()))):
                    new_code, extr = fb_code, f"fallback_full:{fb_extr}"
        else:
            new_code, extr = bp.extract_lean_candidate(raw, task)

        if not new_code:
            history.append({"round": r, "sliced": is_sliced, "extraction": extr, "passed": False, "cost_usd": run_meta.get("cost_usd", 0.0)})
            continue

        new_cand = rdir / "candidate.lean"
        new_cand.write_text(new_code, encoding="utf-8")
        vr = bp.run_verifier(
            task, new_cand, rdir / "verify.json", 180,
            "raisin-lean", False,
            verify_host=args.verify_host,
            remote_bench_lean_root=args.remote_bench_lean_root,
            fast_worker=True,
        )
        new_err_n = 0 if vr.get("passed") else count_lean_errors(vr)
        history.append({
            "round": r, "sliced": is_sliced, "extraction": extr,
            "passed": bool(vr.get("passed")), "validation": vr.get("validation"),
            "errors": new_err_n, "cost_usd": run_meta.get("cost_usd", 0.0),
        })
        if vr.get("passed"):
            cand_path.write_text(new_code, encoding="utf-8")
            (tdir / "worker_verify.json").write_text(json.dumps(vr, indent=2) + "\n", encoding="utf-8")
            res = {
                "task_id": tid, "passed": True, "reason": "patched_pass",
                "runner": args.runner, "model": args.model, "mode": args.mode,
                "rounds": r, "errors_before": init_err_n, "errors_after": 0,
                "cost_usd": round(total_cost, 6), "peak_usd": round(total_peak, 6),
                "offpeak_usd": round(total_offpeak, 6), "tokens": total_tokens,
                "cache_hit_tokens": total_cache_hit, "cache_miss_tokens": total_cache_miss,
                "wall_seconds": round(time.monotonic() - started, 2), "history": history,
            }
            (patch_dir / "patch_result.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
            print(f"[PATCH PASS] {tid} r={r} mode={args.mode} cost=${total_cost:.5f} errs={init_err_n}->0", flush=True)
            return res

        # Ratchet: accept intermediate improvement if error count strictly decreased & header valid
        if vr.get("validation") == "lean_compile_fail" and new_err_n < best_err_n:
            best_code = new_code
            best_err_n = new_err_n
            cand_path.write_text(new_code, encoding="utf-8")
            err_text = ((vr.get("lean_stdout") or "") + "\n" + (vr.get("lean_stderr") or "")).strip()
        elif vr.get("validation") == "lean_compile_fail" and new_err_n == best_err_n:
            err_text = ((vr.get("lean_stdout") or "") + "\n" + (vr.get("lean_stderr") or "")).strip()

    res = {
        "task_id": tid, "passed": False, "reason": "max_rounds_exhausted",
        "runner": args.runner, "model": args.model, "mode": args.mode,
        "rounds": args.max_rounds, "errors_before": init_err_n, "errors_after": best_err_n,
        "cost_usd": round(total_cost, 6), "peak_usd": round(total_peak, 6),
        "offpeak_usd": round(total_offpeak, 6), "tokens": total_tokens,
        "cache_hit_tokens": total_cache_hit, "cache_miss_tokens": total_cache_miss,
        "wall_seconds": round(time.monotonic() - started, 2), "history": history,
    }
    (patch_dir / "patch_result.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(f"[PATCH FAIL] {tid} r={args.max_rounds} mode={args.mode} cost=${total_cost:.5f} errs={init_err_n}->{best_err_n}", flush=True)
    return res


def main() -> int:
    p = argparse.ArgumentParser(description="b3e-math v2.0 single-lemma SEARCH/REPLACE Lean error patcher")
    p.add_argument("--run-dir", type=Path, required=True)
    p.add_argument("--tasks", nargs="+", required=True)
    p.add_argument("--bench-root", type=Path, default=Path(".bench_sources/PutnamBench"))
    p.add_argument("--runner", choices=["deepseek_api", "opencode", "mock"], default="deepseek_api")
    p.add_argument("--model", default="deepseek-flash")
    p.add_argument("--mode", choices=["leaf-diff", "full"], default="leaf-diff")
    p.add_argument("--effort", choices=["auto", "none", "low", "medium", "high"], default="auto")
    p.add_argument("--max-rounds", type=int, default=4)
    p.add_argument("--timeout-seconds", type=int, default=180)
    p.add_argument("--workers", type=int, default=12)
    p.add_argument("--verify-host", default="sansha-56")
    p.add_argument("--remote-bench-lean-root", default="/home/sansha-2/external/Github/PutnamBench/lean4")
    args = p.parse_args()

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(patch_one_task, args.run_dir, tid, args) for tid in args.tasks]
        results = [f.result() for f in futs]

    passed = [r["task_id"] for r in results if r["passed"]]
    tot_cost = sum(float(r.get("cost_usd") or 0.0) for r in results)
    tot_peak = sum(float(r.get("peak_usd") or 0.0) for r in results)
    tot_offpeak = sum(float(r.get("offpeak_usd") or 0.0) for r in results)
    summary = {
        "runner": args.runner,
        "model": args.model,
        "mode": args.mode,
        "attempted": len(results),
        "passed_count": len(passed),
        "passed": passed,
        "failed": [r["task_id"] for r in results if not r["passed"]],
        "total_cost_usd": round(tot_cost, 6),
        "total_peak_usd": round(tot_peak, 6),
        "total_offpeak_usd": round(tot_offpeak, 6),
        "results": results,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
