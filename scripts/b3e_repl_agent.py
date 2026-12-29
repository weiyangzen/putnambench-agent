#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""b3e-math v3.0: Ultra-Minimal Direct-API Lean 4.33.1 REPL Agent (Mode-A Pure Public API).

Why v3.0 replaces single-shot stateless calls:
  - Single-shot stateless reasoning models (`deepseek-v4-pro` without Lean tools) scored 0/12 by
    burning 36K-65K thinking tokens trying to simulate Mathlib4 in their heads ($0.072/miss).
  - Direct HTTPS native tool-calling to `api.deepseek.com` with ONLY 3 tiny tools (`write_and_check`,
    `patch_and_check`, `lean_probe`) eliminates `opencode`'s 8.5K-token prompt bloat, achieves
    92%-97% multi-turn KV-cache hits ($0.003/1M Flash, $0.022/1M V4 Pro off-peak), and lets the
    real Lean 4.33.1 compiler act as the external thinking loop!

Cascade (Mode-A 100% Pure Public API, strict external_iid, zero contamination):
  - Stage 1: R0 deterministic Lean tactics ($0.000, proof-only tasks)
  - Stage 2: `deepseek-flash` Lean-REPL Agent (<=10 turns, hard budget cap $0.022, ~$0.004-$0.015 avg)
  - Stage 3: `deepseek-v4-pro` Lean-REPL Agent (<=12 turns, inherits best draft + x4s CatCore prior,
             hard budget cap $0.085 off-peak)
  - Stage 4: `deepseek-flash` Lean-REPL Closer (<=6 turns, $0.010 cap) if V4 Pro leaves 1..8 errors
  - Stage 5: Exports tiny remaining tail (`tail_for_carbon.json`) for R4 Gemini Carbon High.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import b3e_patcher as patcher  # noqa: E402
import b3e_prove as bp  # noqa: E402

ROOT = bp.ROOT
MATHLIB_INDEX_PATH = ROOT / "priors" / "mathlib_v433_index.txt"
_MATHLIB_LINES: list[tuple[str, str]] | None = None
_LEAN_SEM = threading.Semaphore(int(os.getenv("B3_LEAN_CONCURRENCY", "28")))  # Concurrent Lean compiles backing API workers


DOMAIN_MATHLIB_HINTS = {
    "C1_Measure_Integral": ("measuretheory", "integral", "volume", "integrable"),
    "C2_Geometry_Metric": ("euclideanspace", "innerproduct", "metric", "convex", "affine"),
    "C3_Linear_Matrix": ("matrix", "linearmap", "submodule", "basis", "finrank"),
    "C4_Analysis_Deriv": ("hasderiv", "deriv", "continuous", "filter", "tendsto", "real."),
    "C5_Algebra_Poly": ("polynomial", "ring", "field", "group", "ideal", "complex."),
    "C6_Comb_Finset": ("finset", "fintype", "simplegraph", "multiset", "equiv"),
    "C7_NumberTheory": ("nat.", "int.", "zmod", "prime", "padic", "rat."),
}


def search_mathlib_local(query: str, max_results: int = 12, domain_hint: str = "") -> str:
    """Instant (~30ms, $0) full-index domain-weighted search over benchmark's 215K Mathlib v4.33.1 declarations (Pillar 5)."""
    global _MATHLIB_LINES
    if _MATHLIB_LINES is None:
        if MATHLIB_INDEX_PATH.is_file():
            raw_lines = MATHLIB_INDEX_PATH.read_text(encoding="utf-8", errors="ignore").splitlines()
            _MATHLIB_LINES = [(ln.lower(), ln) for ln in raw_lines if ln]
        else:
            _MATHLIB_LINES = []
    if not _MATHLIB_LINES:
        return "MATHLIB_INDEX_UNAVAILABLE: use lean_probe instead."
    toks = [t.lower() for t in re.split(r"[\s,]+", query.strip()) if t]
    if not toks:
        return "Empty query."
    dom_kws = DOMAIN_MATHLIB_HINTS.get(domain_hint, ())
    scored: list[tuple[int, str]] = []
    q_low = query.strip().lower()
    want_ag = any(k in q_low for k in ("scheme", "sheaf", "algebraicgeometry", "weierstrass", "category"))
    for low, ln in _MATHLIB_LINES:
        if all(t in low for t in toks):
            head = low.split(" ", 2)[1] if " " in low else low
            score = 0
            if q_low in head:
                score += 12
            if dom_kws and any(dk in low for dk in dom_kws):
                score += 8
            if ln.startswith(("theorem ", "lemma ")):
                score += 2
            if not want_ag and ("[mathlib.algebraicgeometry." in low or "[mathlib.categorytheory." in low):
                score -= 5
            scored.append((-score, ln))
    scored.sort(key=lambda x: x[0])
    hits = [ln for _, ln in scored[:max_results]]
    if not hits:
        return f"No Mathlib v4.33.1 declarations matching {toks}. Try shorter/broader keywords."
    return f"Found {len(hits)} Mathlib v4.33.1 declarations:\n" + "\n".join(hits)


TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "search_mathlib",
            "description": (
                "Instant (5ms) search over Mathlib v4.33.1 theorem/lemma/def names and type signatures from the "
                "benchmark's installed Mathlib package. Use space-separated keywords, e.g. 'volume_ball' or 'HasDerivAt comp' or 'Finset sum_range'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Space-separated keywords to match against Mathlib v4.33.1 declarations."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_and_check",
            "description": (
                "Write the complete candidate.lean file and immediately compile it with Lean 4.33.1 + Mathlib. "
                "You may include temporary `sorry` leaves in an early skeleton to typecheck your structure first; "
                "when 0 errors and 0 sorrys remain, full strict verification runs automatically."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "Complete Lean 4.33.1 file contents."},
                },
                "required": ["code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "patch_and_check",
            "description": (
                "Apply 1 to 4 exact verbatim SEARCH/REPLACE edits to the current candidate.lean and immediately "
                "compile with Lean 4.33.1. Much faster and cheaper than rewriting the full file!"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "edits": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "search": {"type": "string", "description": "Exact verbatim substring from current candidate.lean (include 1-2 context lines)."},
                                "replace": {"type": "string", "description": "Replacement text."},
                            },
                            "required": ["search", "replace"],
                        },
                        "minItems": 1,
                        "maxItems": 4,
                    },
                },
                "required": ["edits"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lean_probe",
            "description": (
                "Run a tiny Lean 4.33.1 scratch snippet (with `import Mathlib`) such as `#check @Finset.sum_congr`, "
                "`#print ...`, or a 5-line `example ... := by exact?` to check exact Mathlib v4.33.1 names/types."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "snippet": {"type": "string", "description": "Small Lean 4.33.1 snippet (imports optional; `import Mathlib` added automatically if missing)."},
                },
                "required": ["snippet"],
            },
        },
    },
]

REPL_SYSTEM_RULES = """\
You are an elite Lean 4.33.1 / Mathlib v4.33.1 interactive theorem prover.

## Interactive Workflow (CRITICAL FOR SPEED & ACCURACY)
1. You have live Lean 4.33.1 tools: `search_mathlib` (instant 5ms lookup of exact Mathlib v4.33.1 lemma names & signatures, max 4 calls), `write_and_check`, `patch_and_check`, and `lean_probe` (max 2 calls).
2. **WRITE CODE EARLY**: Call `search_mathlib` at most 1-2 times before calling `write_and_check` by Turn 2! Never spend multiple turns searching without writing a compiling `candidate.lean` proof or typed `sorry` skeleton.
3. **NEVER simulate Mathlib in `<think>` for thousands of tokens!** Keep each reasoning step short and concrete (<1,500 tokens), call `write_and_check` early, and fix errors surgically with `patch_and_check`.
4. Prefer `patch_and_check` over `write_and_check` once `candidate.lean` exists — never re-emit long files when fixing 1-3 lines.
5. Preserve ALL `import` lines, `abbrev *_solution : <Type>` signature, and the exact `theorem` header verbatim.
6. Final verified file MUST have ZERO `sorry`, `admit`, `axiom`, `unsafe`, `partial`, `implemented_by`, `native_decide`, and ONLY standard axioms `{propext, Classical.choice, Quot.sound}`.
7. If `abbrev <name>_solution` is present, fill it with an EXPLICIT closed-form mathematical object (`True`/`False` for `: Prop`, explicit numbers/formulas/sets) — NEVER restate the theorem condition or use `Classical.choose`/`Classical.epsilon`/`by classical exact if ...`.
8. For proofs >100 lines, decompose into independent `private lemma` leaves (30-110 lines each).
9. Once any tool returns `SOLVED_VERIFIED`, immediately reply `DONE`.
"""


BARE_REPL_SYSTEM_RULES = """\
You are a Lean 4.33.1 / Mathlib v4.33.1 theorem prover.
Use `write_and_check` and `patch_and_check` (and `search_mathlib` / `lean_probe` if needed) to write a complete, self-contained Lean 4.33.1 proof.
Preserve ALL `import` lines, `(noncomputable) abbrev *_solution : <Type>` signature, and the exact `theorem` header verbatim.
If `abbrev <name>_solution` is present, fill it with an explicit closed-form mathematical value (never `Classical.choose`/`Classical.epsilon` or restating the theorem predicate).
Final file must have ZERO `sorry`, `admit`, `axiom`, `unsafe`, `partial`, `implemented_by`, `native_decide`, and standard axioms only. Once verified, reply `DONE`.
"""


def build_repl_system(include_x4s: bool, extra_system_card: str = "", bare_mode: bool = False) -> str:
    if bare_mode:
        return BARE_REPL_SYSTEM_RULES.strip()
    pitfall = bp.PITFALL_CARD_PATH.read_text(encoding="utf-8").strip()
    parts = [REPL_SYSTEM_RULES.strip(), pitfall]
    if extra_system_card.strip():
        parts.append(extra_system_card.strip())
    if include_x4s:
        parts.append(bp.X4S_PRIOR_PATH.read_text(encoding="utf-8").strip())
    return "\n\n".join(parts)


def run_remote_lean_raw(code: str, verify_host: str, remote_lean_root: str, local_lean_root: str, tag: str, timeout_s: int = 60) -> tuple[int, str]:
    """Run plain `lake env lean` (allowing `sorry` warnings for skeletons or `#check` probes)."""
    with _LEAN_SEM:
        if verify_host:
            remote_tmp = f"/tmp/b3e_repl_{tag}_{abs(hash(code)) % 1000000}.lean"
            cm_slot = abs(hash(tag)) % 6
            r_elan = os.getenv("B3_REMOTE_ELAN_HOME", "").strip()
            elan_prefix = f'export ELAN_HOME="{r_elan}" PATH="{r_elan}/bin:$HOME/.elan/bin:$HOME/bin:$PATH"' if r_elan else 'export PATH="$HOME/.elan/bin:$HOME/bin:$PATH"'
            cmd = [
                "ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15",
                "-o", "ControlMaster=auto", "-o", "ControlPersist=300",
                "-o", f"ControlPath=/tmp/b3e_cm_{cm_slot}",
                verify_host,
                f'{elan_prefix} && cat > {remote_tmp} && cd {remote_lean_root} && timeout {timeout_s} lake env lean {remote_tmp}; rc=$?; rm -f {remote_tmp}; exit $rc',
            ]
            for att in range(3):
                try:
                    p = subprocess.run(cmd, input=code, text=True, capture_output=True, timeout=timeout_s + 20)
                    if p.returncode != 255:
                        return p.returncode, ((p.stdout or "") + "\n" + (p.stderr or "")).strip()
                except subprocess.TimeoutExpired:
                    return 124, f"Lean compile timed out after {timeout_s}s"
                time.sleep(1.5 * (att + 1))
            return 255, "SSH transport error"
        with tempfile.NamedTemporaryFile("w", suffix=".lean", delete=False, encoding="utf-8") as tf:
            tf.write(code)
            tmp_p = Path(tf.name)
        try:
            p = subprocess.run(["lake", "env", "lean", str(tmp_p)], cwd=local_lean_root, text=True, capture_output=True, timeout=timeout_s + 10)
            return p.returncode, ((p.stdout or "") + "\n" + (p.stderr or "")).strip()
        except subprocess.TimeoutExpired:
            return 124, f"Lean compile timed out after {timeout_s}s"
        finally:
            try:
                tmp_p.unlink(missing_ok=True)
            except OSError:
                pass


def format_code_around_errors(code: str, err_blob: str) -> str:
    """Return concise numbered lines around first 2 error lines so model can patch verbatim."""
    lines = code.splitlines()
    err_lines = patcher.extract_error_lines(err_blob)
    if not err_lines:
        return ""
    windows: list[tuple[int, int]] = []
    for el in err_lines[:2]:
        windows.append((max(1, el - 8), min(len(lines), el + 8)))
    windows.sort()
    merged: list[tuple[int, int]] = []
    for s, e in windows:
        if merged and s <= merged[-1][1] + 2:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    chunks = [f"--- lines {s}..{e} ---\n" + patcher.numbered_slice(lines, s, e) for s, e in merged]
    return "\n".join(chunks)


def check_candidate_code(
    task: bp.MathTask,
    code: str,
    tdir: Path,
    turn_idx: int,
    args: argparse.Namespace,
) -> tuple[bool, int, str, bool]:
    """Check candidate code. Returns (solved_verified, err_count, tool_feedback_text, is_skeleton_ok)."""
    if re.search(r"^\s*#(?:check|print|eval|reduce|synth)\b", code, flags=re.M):
        return False, 999, "REJECTED: Do NOT put `#check`/`#print`/`#eval` inside candidate.lean! Use `search_mathlib` (or `lean_probe`) for lookups, and write an actual proof in `write_and_check`.", False
    if f"theorem {task.theorem}" not in code:
        return False, 999, f"ERROR: Missing exact `theorem {task.theorem}` declaration. Keep original file header & theorem verbatim.", False

    has_sorry = bool(re.search(r"\b(?:sorry|admit)\b", code))
    if has_sorry:
        n_decomps = len(re.findall(r"^\s*(?:private\s+)?lemma\b|\bhave\s+[A-Za-z0-9_']+", code, flags=re.M))
        if n_decomps < 2:
            return False, 999, "REJECTED: Do NOT submit a trivial `theorem ... := by sorry` stub! Write a complete proof (preferred) or a genuine decomposition with >=2 typed `private lemma` / `have` steps.", False
        rc, blob = run_remote_lean_raw(code, args.verify_host, args.remote_bench_lean_root, task.bench_lean_root, f"{task.task_id}_t{turn_idx}", timeout_s=60)
        err_n = len(patcher.LEAN_ERR_RE.findall(blob))
        sorry_lines = [i + 1 for i, ln in enumerate(code.splitlines()) if re.search(r"\b(?:sorry|admit)\b", ln)]
        if rc == 0 and err_n == 0:
            return (
                False,
                len(sorry_lines),
                f"SKELETON_TYPECHECKS (0 compile errors, {len(sorry_lines)} remaining `sorry` at lines {sorry_lines[:8]}). "
                "Now replace each `sorry` leaf using `patch_and_check`!",
                True,
            )
        pri = patcher.prioritize_errors_first(blob, 3200)
        snip = format_code_around_errors(code, pri)
        return (
            False,
            max(1, err_n),
            f"COMPILE_FAIL ({max(1, err_n)} errors, {len(sorry_lines)} sorrys at lines {sorry_lines[:6]}):\n{pri}\n\n{snip}",
            False,
        )

    # Zero sorry/admit -> run FULL strict b3e_verify.sh (header immutability + Gate-4B + Lean + strict axioms)!
    cpath = tdir / f"turn_{turn_idx:02d}.lean"
    vpath = tdir / f"turn_{turn_idx:02d}_verify.json"
    cpath.write_text(code, encoding="utf-8")
    with _LEAN_SEM:
        vr = bp.run_verifier(
            task, cpath, vpath, 150,
            args.raisin_lean, False,
            verify_host=args.verify_host,
            remote_bench_lean_root=args.remote_bench_lean_root,
            fast_worker=True,
        )
    if vr.get("passed"):
        (tdir / "candidate.lean").write_text(code, encoding="utf-8")
        (tdir / "worker_verify.json").write_text(json.dumps(vr, indent=2) + "\n", encoding="utf-8")
        return True, 0, "SOLVED_VERIFIED! All strict gates & axioms passed. Reply DONE.", False

    val = str(vr.get("validation") or "verify_fail")
    blob = ((vr.get("lean_stdout") or "") + "\n" + (vr.get("lean_stderr") or "")).strip()
    if val != "lean_compile_fail":
        return False, 999, f"VERIFIER_REJECTED ({val}):\n{blob[:2000]}\nFix this violation without altering theorem header or trivializing `_solution`.", False

    err_n = patcher.count_lean_errors(vr)
    pri = patcher.prioritize_errors_first(blob, 3200)
    snip = format_code_around_errors(code, pri)
    loc = len(code.splitlines())
    n_lemmas = len(re.findall(r"^\s*(?:private\s+)?lemma\b", code, flags=re.M))
    mono_note = ""
    if loc > 150 and n_lemmas == 0:
        mono_note = f"\nPILLAR-1 MONOLITH ALERT ({loc} LOC, 0 helper lemmas): decompose into 2-4 clean `private lemma` leaves (<=110 LOC each) so each leaf compiles & patches cleanly!"
    return False, err_n, f"COMPILE_FAIL ({err_n} errors):\n{pri}\n\n{snip}{mono_note}", False


def deepseek_chat_turn_stream(
    api_key: str,
    model: str,
    messages: list[dict],
    tools: list[dict],
    max_tokens: int,
    max_reasoning_tokens: int,
    timeout_s: int,
    reasoning_effort: str = "",
) -> tuple[dict, dict, bool]:
    """One streaming tool-capable DeepSeek API turn with live 1:1 reasoning spiral circuit breaker.

    Returns (assistant_message_dict, usage_meta_dict, spiral_cut).
    """
    api_model = model.split("/")[-1].strip()
    body: dict = {
        "model": api_model,
        "messages": messages,
        "stream": True,
        "stream_options": {"include_usage": True},
        "max_tokens": max_tokens,
    }
    if reasoning_effort:
        body["reasoning_effort"] = reasoning_effort
    if tools:
        body["tools"] = tools
    payload = json.dumps(body).encode("utf-8")

    base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").strip().rstrip("/")
    chat_url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"

    t0 = time.monotonic()
    last_err = ""
    for try_idx in range(4):
        req = urllib.request.Request(
            chat_url,
            data=payload,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        )
        try:
            r_parts: list[str] = []
            c_parts: list[str] = []
            tc_acc: dict[int, dict] = {}
            r_chunks = 0
            out_chunks = 0
            usage: dict = {}
            spiral_cut = False

            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                for raw_ln in resp:
                    if (time.monotonic() - t0) >= timeout_s:
                        spiral_cut = (out_chunks == 0)
                        break
                    ln = raw_ln.decode("utf-8", "replace").strip()
                    if not ln.startswith("data:"):
                        continue
                    data_s = ln[5:].strip()
                    if data_s == "[DONE]":
                        break
                    try:
                        obj = json.loads(data_s)
                    except json.JSONDecodeError:
                        continue
                    if obj.get("usage"):
                        usage = obj["usage"]
                    choices = obj.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    rc = delta.get("reasoning_content")
                    if rc:
                        r_parts.append(rc)
                        r_chunks += 1
                    ct = delta.get("content")
                    if ct:
                        c_parts.append(ct)
                        out_chunks += 1
                    for tc in (delta.get("tool_calls") or []):
                        out_chunks += 1
                        idx = int(tc.get("index", 0))
                        slot = tc_acc.setdefault(idx, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
                        if tc.get("id"):
                            slot["id"] = tc["id"]
                        fn = tc.get("function") or {}
                        if fn.get("name"):
                            slot["function"]["name"] += fn["name"]
                        if fn.get("arguments"):
                            slot["function"]["arguments"] += fn["arguments"]

                    # Per-turn reasoning breaker: ONLY cut if neither content nor tool_call has started!
                    if out_chunks == 0 and max_reasoning_tokens > 0 and r_chunks >= max_reasoning_tokens:
                        spiral_cut = True
                        break

            reasoning = "".join(r_parts)
            content = "".join(c_parts)
            tool_calls = [tc_acc[i] for i in sorted(tc_acc.keys())] if tc_acc else []
            msg: dict = {"role": "assistant", "content": content or None}
            if reasoning:
                msg["reasoning_content"] = reasoning
            if tool_calls:
                msg["tool_calls"] = tool_calls

            if not usage:
                p_est = sum(bp.est_tokens(str(m.get("content") or "")) for m in messages) + 350
                c_hit = int(p_est * 0.85)
                c_miss = max(0, p_est - c_hit)
                comp = r_chunks + out_chunks
                reas = r_chunks
                tot = p_est + comp
            else:
                c_hit = int(usage.get("prompt_cache_hit_tokens") or (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
                p_tot = int(usage.get("prompt_tokens") or 0)
                c_miss = int(usage.get("prompt_cache_miss_tokens") if usage.get("prompt_cache_miss_tokens") is not None else max(0, p_tot - c_hit))
                comp = int(usage.get("completion_tokens") or (r_chunks + out_chunks))
                reas = int((usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or r_chunks)
                tot = int(usage.get("total_tokens") or (p_tot + comp))

            act, pk, opk = bp.compute_deepseek_cost(api_model, c_miss, c_hit, comp)
            meta = {
                "model": api_model, "seconds": round(time.monotonic() - t0, 2),
                "cost_usd": act, "peak_usd": pk, "offpeak_usd": opk,
                "tokens": tot, "cache_hit_tokens": c_hit, "cache_miss_tokens": c_miss,
                "completion_tokens": comp, "reasoning_tokens": reas, "spiral_cut": spiral_cut,
            }
            return msg, meta, spiral_cut
        except urllib.error.HTTPError as exc:
            last_err = f"HTTP_{exc.code}: {exc.read().decode('utf-8', 'replace')[:300]}"
            if exc.code in (429, 500, 502, 503, 504) and try_idx < 3:
                time.sleep(2.0 * (try_idx + 1))
                continue
            break
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {exc}"
            if try_idx < 3:
                time.sleep(2.0 * (try_idx + 1))
                continue
            break
    return {"role": "assistant", "content": f"API_ERROR: {last_err}"}, {
        "model": api_model, "seconds": round(time.monotonic() - t0, 2),
        "cost_usd": 0.0, "peak_usd": 0.0, "offpeak_usd": 0.0, "tokens": 0,
        "cache_hit_tokens": 0, "cache_miss_tokens": 0, "completion_tokens": 0,
        "reasoning_tokens": 0, "spiral_cut": False, "error": last_err,
    }, False


NGP_BRANCH_SYSTEM = (
    "You are a fast Lean 4.33.1 / Mathlib v4.33.1 proof architect running ONE branch of NGP `3 Good + 1 Bad + 1 Weird-but-Principled`.\n"
    "SPEED RULE (CRITICAL): Keep `<think>` BRIEF (<1,800 tokens)! Do NOT try to mentally verify every tactic — "
    "the real Lean 4.33.1 compiler will test your skeleton in 3 seconds right after you output it.\n"
    "Output EXACTLY:\n"
    "BAD_APPROACH: <1-2 concise lines stating why the prior failed route stalled and must NOT be repeated>\n"
    "```lean\n"
    "<complete concise 18-45 line Lean 4.33.1 file preserving exact imports, explicit closed-form `abbrev *_solution` if present, "
    "exact `theorem` header, with 2-4 cleanly typed `private lemma ... := by sorry` leaves (or full proof if short) + main theorem closing cleanly from those leaves>\n"
    "```\n"
    "ZERO `#check`/`#print`/`#eval`."
)

NGP_BRANCH_MANDATES: list[tuple[str, str]] = [
    ("GOOD_1_DIRECT", "Assigned Branch = `GOOD_1` (Direct algebraic / structural decomposition into 2-4 independent `private lemma` leaves)."),
    ("GOOD_2_EXTREMAL", "Assigned Branch = `GOOD_2` (Induction, extremal element, invariant, parity/mod, or proof by contradiction)."),
    ("GOOD_3_ANALYTIC", "Assigned Branch = `GOOD_3` (Analytic/geometric/bounding/pigeonhole/coordinate reduction using core Mathlib theorems)."),
    ("WEIRD_CATCORE", "Assigned Branch = `WEIRD_CATCORE` (Orthogonal cross-domain `CatCore` pullback `F01..F12`: duality, generating function, spectral/linear-operator view, quotient/homomorphism, or symmetry involution)."),
]


def parse_ngp_single_branch(raw: str) -> tuple[str, str]:
    bad = ""
    bm = re.search(r"BAD_APPROACH:\s*(.*?)(?=```|$)", raw, flags=re.S | re.I)
    if bm:
        bad = " ".join(bm.group(1).strip().splitlines()[:2])[:320]
    m = re.search(r"```(?:lean4|lean)?\s*\n(.*?)```", raw, flags=re.S | re.I)
    code = (m.group(1).strip() + "\n") if m else ""
    return bad, code


def run_ngp_311_skeleton_fork(
    task: bp.MathTask,
    tdir: Path,
    tag: str,
    model: str,
    prior_failure: str,
    extra_system_card: str,
    args: argparse.Namespace,
    weird_model: str = "",
    reasoning_effort: str = "",
) -> dict:
    """REAL Parallel 4-Branch Pillar-4 NGP `3 Good + 1 Bad + 1 Weird-but-Principled` + 3s Lean early-kill!

    All 4 orthogonal branches share the exact same `(system, problem, domain card, x4s, prior failure)` prefix
    for ~95% DeepSeek KV-cache sharing while running in parallel and immediately typechecking on `sansha-56`.
    """
    rec_path = tdir / f"{tag}_ngp311.json"
    if args.resume and rec_path.is_file():
        return json.loads(rec_path.read_text(encoding="utf-8"))

    ndir = tdir / f"{tag}_ngp311"
    ndir.mkdir(parents=True, exist_ok=True)
    api_key = bp.load_deepseek_api_key()
    pitfall = bp.PITFALL_CARD_PATH.read_text(encoding="utf-8").strip()
    x4s = bp.X4S_PRIOR_PATH.read_text(encoding="utf-8").strip()
    sys_p = "\n\n".join(p for p in (NGP_BRANCH_SYSTEM, pitfall, extra_system_card.strip(), x4s) if p)
    next_txt = (tdir / "NEXT.md").read_text(encoding="utf-8").strip()[:800] if (tdir / "NEXT.md").is_file() else ""
    rej_txt = "\n".join((tdir / "rejected.jsonl").read_text(encoding="utf-8").splitlines()[-3:])[:800] if (tdir / "rejected.jsonl").is_file() else ""
    extra_ctx = ""
    if next_txt:
        extra_ctx += f"\n\n## Handoff Notes (`NEXT.md`)\n{next_txt}"
    if rej_txt:
        extra_ctx += f"\n\n## Rejected Ledger (`rejected.jsonl`)\n```\n{rej_txt}\n```"
    shared_user = (
        f"Target: `{task.task_id}` (`theorem {task.theorem}`, track=`{task.answer_track}`).\n\n"
        f"## Source File (READ-ONLY STATEMENT)\n```lean\n{task.full_source}\n```\n\n"
        f"## Prior Failed Attempt (`1 Bad` Dead-End Context)\n```\n{prior_failure[:1500]}\n```{extra_ctx}"
    )
    (ndir / "prompt_user.md").write_text(shared_user, encoding="utf-8")
    (ndir / "prompt_source.lean").write_text(task.full_source, encoding="utf-8")

    def run_one_branch(idx_item: tuple[int, tuple[str, str]]) -> dict:
        idx, (lbl, mandate) = idx_item
        # Heterogeneous Pillar-2+4: if weird_model provided (Wave 3), Flash runs GOOD_1/GOOD_2 and Pro runs GOOD_3/WEIRD!
        b_model = weird_model if (weird_model and idx >= 2) else model
        msgs = [
            {"role": "system", "content": sys_p},
            {"role": "user", "content": shared_user},
            {"role": "user", "content": f"{mandate}\nKeep `<think>` under 1,800 tokens and emit `BAD_APPROACH:` + the single Lean 4.33.1 skeleton NOW!"},
        ]
        msg, meta, sp_cut = deepseek_chat_turn_stream(
            api_key, b_model, msgs, tools=[], max_tokens=6144, max_reasoning_tokens=5500, timeout_s=90,
            reasoning_effort=reasoning_effort,
        )
        raw = str(msg.get("content") or "")
        (ndir / f"{lbl}.raw").write_text(raw, encoding="utf-8")
        bad_note, code = parse_ngp_single_branch(raw)
        out = {
            "label": lbl, "model": b_model, "bad_note": bad_note, "ok": False, "solved": False,
            "sorrys": 999, "loc": len(code.splitlines()) if code else 0, "code": code,
            "spiral_cut": sp_cut, "meta": meta,
        }
        if not code or re.search(r"^\s*#(?:check|print|eval|reduce)\b", code, flags=re.M) or f"theorem {task.theorem}" not in code:
            return out
        sorrys = len(re.findall(r"\b(?:sorry|admit)\b", code))
        if sorrys == 0:
            cpath = ndir / f"{lbl}.lean"
            cpath.write_text(code, encoding="utf-8")
            with _LEAN_SEM:
                vr = bp.run_verifier(task, cpath, ndir / f"{lbl}_verify.json", 120, args.raisin_lean, False, verify_host=args.verify_host, remote_bench_lean_root=args.remote_bench_lean_root, fast_worker=True)
            out["ok"] = bool(vr.get("passed"))
            out["solved"] = bool(vr.get("passed"))
            out["sorrys"] = 0
            out["vr"] = vr
            return out
        n_decomps = len(re.findall(r"^\s*(?:private\s+)?lemma\b|\bhave\s+[A-Za-z0-9_']+", code, flags=re.M))
        if n_decomps < 2:
            return out
        rc, blob = run_remote_lean_raw(code, args.verify_host, args.remote_bench_lean_root, task.bench_lean_root, f"{task.task_id}_ngp_{lbl}", timeout_s=45)
        err_n = len(patcher.LEAN_ERR_RE.findall(blob))
        out["ok"] = (rc == 0 and err_n == 0)
        out["sorrys"] = sorrys
        out["compile_errs"] = err_n
        return out

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        checked = list(ex.map(run_one_branch, list(enumerate(NGP_BRANCH_MANDATES))))

    tot_cost = round(sum(float(x["meta"]["cost_usd"]) for x in checked), 6)
    tot_off = round(sum(float(x["meta"]["offpeak_usd"]) for x in checked), 6)
    tot_pk = round(sum(float(x["meta"]["peak_usd"]) for x in checked), 6)
    tot_tok = sum(int(x["meta"]["tokens"]) for x in checked)
    tot_hit = sum(int(x["meta"]["cache_hit_tokens"]) for x in checked)
    tot_miss = sum(int(x["meta"]["cache_miss_tokens"]) for x in checked)
    bad_note = next((x["bad_note"] for x in checked if x["bad_note"]), "")
    proposed_n = sum(1 for x in checked if x["code"])
    api_errs = [x["meta"].get("error", "") for x in checked if x["meta"].get("error")]

    for item in checked:
        if item.get("solved"):
            (tdir / "candidate.lean").write_text(item["code"], encoding="utf-8")
            (tdir / "worker_verify.json").write_text(json.dumps(item["vr"], indent=2) + "\n", encoding="utf-8")
            res = {
                "task_id": task.task_id, "stage": f"{tag}_ngp311", "passed": True, "winning_label": item["label"],
                "bad_note": bad_note, "proposed": proposed_n, "valid_skeletons": sum(1 for x in checked if x["ok"]),
                "cost_usd": tot_cost, "offpeak_usd": tot_off, "peak_usd": tot_pk,
                "tokens": tot_tok, "cache_hit_tokens": tot_hit, "cache_miss_tokens": tot_miss,
            }
            rec_path.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
            print(f"[PILLAR-4 NGP INSTANT PASS] {task.task_id} ({item['label']}) offpeak=${tot_off:.5f}", flush=True)
            return res

    valid = [x for x in checked if x["ok"]]
    chosen_code = ""
    chosen_label = ""
    if valid:
        valid.sort(key=lambda x: x["sorrys"] * 100 + x["loc"] - (15 if "WEIRD" in x["label"] else 0))
        chosen_code = valid[0]["code"]
        chosen_label = valid[0]["label"]
        (ndir / "chosen_skeleton.lean").write_text(chosen_code, encoding="utf-8")

    res = {
        "task_id": task.task_id, "stage": f"{tag}_ngp311", "passed": False,
        "bad_note": bad_note, "proposed": proposed_n, "valid_skeletons": len(valid),
        "chosen_label": chosen_label, "chosen_skeleton": chosen_code,
        "branch_status": [{k: x[k] for k in ("label", "ok", "sorrys", "loc", "spiral_cut")} for x in checked],
        "api_error": "; ".join(api_errs),
        "cost_usd": tot_cost, "offpeak_usd": tot_off, "peak_usd": tot_pk,
        "tokens": tot_tok, "cache_hit_tokens": tot_hit, "cache_miss_tokens": tot_miss,
    }
    rec_path.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    return res


def write_handoff_ledger(tdir: Path, stage_name: str, best_err_n: int, best_sorry_n: int, best_feedback: str, bad_note: str = "") -> None:
    """Pillar 2: Write strict 4-line NEXT.md + append rejected.jsonl for cross-wave handoff."""
    cand = tdir / "candidate.lean"
    loc = len(cand.read_text(encoding="utf-8").splitlines()) if cand.is_file() else 0
    err_lines = [l.strip() for l in (best_feedback or "").splitlines() if "error" in l.lower() or "REJECTED" in l][:3]
    err_summary = " | ".join(err_lines)[:260] or "stalled / no compiling candidate"
    next_lines = [
        f"- Last wave: `{stage_name}` (candidate={loc} LOC, errors={best_err_n}, sorrys={best_sorry_n})",
        f"- Exact blocker: {err_summary}",
        f"- Forbidden dead-end (`1 Bad`): {bad_note or 'Do NOT repeat the failing tactic/approach above.'}",
        "- Next action: Fix the exact error with `patch_and_check` if <=6 errors, else switch to an orthogonal CatCore/NGP route.",
    ]
    (tdir / "NEXT.md").write_text("\n".join(next_lines) + "\n", encoding="utf-8")
    rej = {"wave": stage_name, "loc": loc, "errors": best_err_n, "sorrys": best_sorry_n, "blocker": err_summary, "bad_note": bad_note}
    with (tdir / "rejected.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rej, ensure_ascii=False) + "\n")


NGP_311_OPENING = (
    "## NGP `3 Good + 1 Bad + 1 Weird-but-Principled` Opening Protocol\n"
    "A prior direct attempt stalled. On Turn 1, respect the `1 Bad` forbidden dead-end below, "
    "compare 3 classical routes + 1 cross-domain `CatCore` route (`F01..F12`), and either fill the "
    "Lean-verified skeleton provided above OR immediately call `write_and_check` with a fresh orthogonal decomposition!"
)


def run_repl_session(
    task: bp.MathTask,
    tdir: Path,
    stage_name: str,
    model: str,
    include_x4s: bool,
    max_turns: int,
    max_budget_offpeak: float,
    max_reasoning_per_turn: int,
    seed_code: str,
    seed_feedback: str,
    args: argparse.Namespace,
    extra_system_card: str = "",
    ngp_311: bool = False,
    domain_hint: str = "",
    reasoning_effort: str = "",
    bare_mode: bool = False,
) -> dict:
    """Run one multi-turn interactive Lean-REPL agent session on `task`."""
    rec_path = tdir / f"{stage_name}.json"
    if args.resume and rec_path.is_file():
        return json.loads(rec_path.read_text(encoding="utf-8"))

    sdir = tdir / stage_name
    sdir.mkdir(parents=True, exist_ok=True)
    api_key = bp.load_deepseek_api_key()
    sys_prompt = build_repl_system(include_x4s=include_x4s, extra_system_card=extra_system_card, bare_mode=bare_mode)

    user_parts = [
        f"Prove `{task.task_id}` (`theorem {task.theorem}`, track=`{task.answer_track}`).",
        f"## Source File (READ-ONLY STATEMENT)\n```lean\n{task.full_source}\n```",
    ]
    if seed_code and len(seed_code) < 14000:
        sr_cnt = len(re.findall(r"\b(?:sorry|admit)\b", seed_code))
        if sr_cnt > 0 and "SKELETON_TYPECHECKS" in (seed_feedback or ""):
            user_parts.append(
                f"## Existing Compiling Skeleton in `candidate.lean` (0 compile errors, ONLY {sr_cnt} remaining `sorry`!)\n"
                "IMPORTANT: DO NOT rewrite from scratch unless the mathematical approach is impossible. "
                "Use `patch_and_check` to fill each remaining `sorry` leaf one by one!\n"
                f"```lean\n{seed_code}\n```"
            )
        else:
            user_parts.append(
                "## Existing Draft in `candidate.lean` (prefer `patch_and_check` if only a few errors remain; or `write_and_check` to start fresh)\n"
                f"```lean\n{seed_code}\n```"
            )
    if seed_feedback:
        user_parts.append(f"## Latest Compiler / Verifier Diagnostic\n```\n{seed_feedback[:2500]}\n```")
    next_md_p = tdir / "NEXT.md"
    if next_md_p.is_file():
        user_parts.append(f"## Handoff Notes (`NEXT.md`)\n{next_md_p.read_text(encoding='utf-8').strip()[:1200]}")
    rej_p = tdir / "rejected.jsonl"
    if rej_p.is_file():
        tail_rej = "\n".join(rej_p.read_text(encoding="utf-8").splitlines()[-4:])
        if tail_rej.strip():
            user_parts.append(f"## Rejected Ledger (`rejected.jsonl` — DO NOT REPEAT)\n```\n{tail_rej[:1200]}\n```")
    if ngp_311:
        user_parts.append(NGP_311_OPENING)
    else:
        user_parts.append("Start NOW by calling `write_and_check` (or `patch_and_check` if fixing the existing draft) after brief planning.")

    user_content = "\n\n".join(user_parts)
    (sdir / "prompt_user.md").write_text(user_content, encoding="utf-8")
    (sdir / "prompt_source.lean").write_text(task.full_source, encoding="utf-8")
    messages: list[dict] = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": user_content},
    ]

    cur_code = seed_code
    cur_err_n = 999
    cur_skel_ok = bool(seed_code and "SKELETON_TYPECHECKS" in (seed_feedback or ""))
    best_code = seed_code
    best_err_n = 999
    best_sorry_n = len(re.findall(r"\b(?:sorry|admit)\b", seed_code)) if cur_skel_ok else 999
    best_feedback = seed_feedback
    probes_used = 0
    max_probes = 2
    searches_used = 0
    max_searches = 6
    acc = {
        "task_id": task.task_id, "stage": stage_name, "model": model, "passed": False,
        "reasoning_effort": reasoning_effort or "default", "bare_mode": bare_mode, "include_x4s": include_x4s,
        "answer_track": task.answer_track, "has_answer_placeholder": task.has_answer_placeholder,
        "prompt_source_sha256": bp.sha256_text(task.full_source),
        "prompt_user_sha256": bp.sha256_text(user_content),
        "turns_used": 0, "cost_usd": 0.0, "peak_usd": 0.0, "offpeak_usd": 0.0,
        "tokens": 0, "cache_hit_tokens": 0, "cache_miss_tokens": 0,
        "completion_tokens": 0, "reasoning_tokens": 0, "turn_log": [],
    }
    spiral_streak = 0

    for turn in range(1, max_turns + 1):
        if acc["offpeak_usd"] >= max_budget_offpeak:
            break
        # Keep TOOLS_SCHEMA constant across turns for 95%+ KV-Cache hit rate!
        # Give Turn 1 extra reasoning room (2x) so hard proofs don't spiral-cut before writing line 1!
        turn_reas_cap = int(max_reasoning_per_turn * 2.0) if turn == 1 else max_reasoning_per_turn
        msg, meta, spiral_cut = deepseek_chat_turn_stream(
            api_key, model, messages, TOOLS_SCHEMA,
            max_tokens=20480,
            max_reasoning_tokens=turn_reas_cap,
            timeout_s=args.turn_timeout,
            reasoning_effort=reasoning_effort,
        )
        acc["turns_used"] = turn
        acc["cost_usd"] = round(acc["cost_usd"] + meta["cost_usd"], 6)
        acc["peak_usd"] = round(acc["peak_usd"] + meta["peak_usd"], 6)
        acc["offpeak_usd"] = round(acc["offpeak_usd"] + meta["offpeak_usd"], 6)
        acc["tokens"] += meta["tokens"]
        acc["cache_hit_tokens"] += meta["cache_hit_tokens"]
        acc["cache_miss_tokens"] += meta["cache_miss_tokens"]
        acc["completion_tokens"] += meta["completion_tokens"]
        acc["reasoning_tokens"] += meta["reasoning_tokens"]

        if meta.get("error"):
            acc["turn_log"].append({"turn": turn, "error": meta["error"]})
            break

        if spiral_cut:
            spiral_streak += 1
            acc["turn_log"].append({"turn": turn, "spiral_cut": True, "cost": meta["offpeak_usd"], "reas": meta["reasoning_tokens"]})
            if spiral_streak >= 2:
                break
            # Nudge the model to stop thinking in circles and emit a concrete tool call!
            messages.append({"role": "user", "content": "STOP long internal reasoning! Immediately call `write_and_check` with a concise <=50-line typed `sorry` skeleton (or `patch_and_check` / `lean_probe`) NOW."})
            continue
        spiral_streak = 0

        messages.append(msg)
        tcs = msg.get("tool_calls") or []
        if not tcs:
            # Check if model put a full ```lean ... ``` block directly in text
            txt = str(msg.get("content") or "")
            cand, _ = bp.extract_lean_candidate(txt, task)
            if cand:
                cur_code = cand
                solved, err_n, fb, skel_ok = check_candidate_code(task, cur_code, sdir, turn, args)
                acc["turn_log"].append({"turn": turn, "tool": "inline_lean", "solved": solved, "errs": err_n, "cost": meta["offpeak_usd"]})
                if solved:
                    (tdir / "candidate.lean").write_text(cur_code, encoding="utf-8")
                    (tdir / "worker_verify.json").write_text((sdir / "worker_verify.json").read_text(encoding="utf-8"), encoding="utf-8")
                    acc.update({"passed": True, "best_errors": 0})
                    rec_path.write_text(json.dumps(acc, indent=2) + "\n", encoding="utf-8")
                    print(f"[{stage_name} PASS] {task.task_id} turns={turn} offpeak=${acc['offpeak_usd']:.5f} hit={acc['cache_hit_tokens']}/{acc['cache_hit_tokens']+acc['cache_miss_tokens']}", flush=True)
                    return acc
                if not re.search(r"\b(?:sorry|admit)\b", cur_code) and err_n < best_err_n:
                    best_err_n, best_code, best_feedback = err_n, cur_code, fb
                    (tdir / "candidate.lean").write_text(best_code, encoding="utf-8")
                messages.append({"role": "user", "content": fb + "\nUse `patch_and_check` or `write_and_check` next."})
                continue
            acc["turn_log"].append({"turn": turn, "tool": "text_only", "cost": meta["offpeak_usd"]})
            messages.append({"role": "user", "content": "Please call `write_and_check`, `patch_and_check`, or `lean_probe` directly."})
            continue

        solved_now = False
        for tc in tcs:
            fn_name = (tc.get("function") or {}).get("name", "")
            raw_args = (tc.get("function") or {}).get("arguments", "{}")
            try:
                fargs = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            except json.JSONDecodeError:
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": "ERROR: Invalid JSON arguments. Retry cleanly."})
                continue

            if fn_name == "search_mathlib":
                if searches_used >= max_searches or (turn >= 3 and not cur_code):
                    messages.append({
                        "role": "tool", "tool_call_id": tc["id"],
                        "content": f"SEARCH_QUOTA_PAUSED ({searches_used}/{max_searches} used, has_code={bool(cur_code)}). Call `write_and_check` (or `patch_and_check`) NOW!",
                    })
                    continue
                searches_used += 1
                q = str(fargs.get("query") or "")
                res_txt = search_mathlib_local(q, max_results=10, domain_hint=domain_hint)
                rem_s = max_searches - searches_used
                if rem_s == 0:
                    res_txt += "\n(Search quota reached — call `write_and_check` or `patch_and_check` next!)"
                acc["turn_log"].append({"turn": turn, "tool": "search_mathlib", "q": q[:40], "cost": meta["offpeak_usd"]})
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": res_txt})
                continue

            if fn_name == "lean_probe":
                if probes_used >= max_probes or (turn >= 3 and not cur_code):
                    messages.append({"role": "tool", "tool_call_id": tc["id"], "content": "PROBE_QUOTA_PAUSED. Call `write_and_check` or `patch_and_check` NOW!"})
                    continue
                probes_used += 1
                snip = str(fargs.get("snippet") or "").strip()
                if "import " not in snip:
                    snip = "import Mathlib\n" + snip
                rc, out = run_remote_lean_raw(snip, args.verify_host, args.remote_bench_lean_root, task.bench_lean_root, f"{task.task_id}_p{turn}", timeout_s=45)
                rem = max_probes - probes_used
                tool_out = f"PROBE rc={rc} (probes remaining: {rem}):\n{out[:2500] or '(no output)'}"
                if rem == 0:
                    tool_out += "\nNo probes left — call `write_and_check` or `patch_and_check` on your next turn!"
                acc["turn_log"].append({"turn": turn, "tool": "lean_probe", "rc": rc, "cost": meta["offpeak_usd"]})
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": tool_out})
                continue

            if fn_name == "write_and_check":
                code = str(fargs.get("code") or "")
                if not code.endswith("\n"):
                    code += "\n"
                solved, err_n, fb, skel_ok = check_candidate_code(task, code, sdir, turn, args)
                cur_code = code
                cur_err_n = 0 if skel_ok else err_n
                cur_skel_ok = skel_ok
                acc["turn_log"].append({"turn": turn, "tool": "write_and_check", "solved": solved, "errs": err_n, "skel": skel_ok, "loc": len(cur_code.splitlines()), "cost": meta["offpeak_usd"]})
                if solved:
                    (tdir / "candidate.lean").write_text(cur_code, encoding="utf-8")
                    (tdir / "worker_verify.json").write_text((sdir / "worker_verify.json").read_text(encoding="utf-8"), encoding="utf-8")
                    solved_now = True
                elif not re.search(r"\b(?:sorry|admit)\b", cur_code) and err_n <= best_err_n:
                    best_err_n, best_code, best_feedback = err_n, cur_code, fb
                    (tdir / "candidate.lean").write_text(best_code, encoding="utf-8")
                elif skel_ok and err_n < best_sorry_n and best_err_n == 999:
                    best_sorry_n, best_code, best_feedback = err_n, cur_code, fb
                    (tdir / "candidate.lean").write_text(best_code, encoding="utf-8")
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": fb})
                continue

            if fn_name == "patch_and_check":
                if not cur_code:
                    messages.append({"role": "tool", "tool_call_id": tc["id"], "content": "ERROR: No candidate.lean exists yet. Call `write_and_check` first."})
                    continue
                edits = fargs.get("edits") or []
                updated = cur_code
                applied = 0
                failed_snips: list[str] = []
                for ed in edits:
                    s_txt = str(ed.get("search") or "")
                    r_txt = str(ed.get("replace") or "")
                    if re.search(r"^\s*\d+:\s", s_txt, flags=re.M):
                        s_txt = re.sub(r"^\s*\d+:\s?", "", s_txt, flags=re.M)
                        r_txt = re.sub(r"^\s*\d+:\s?", "", r_txt, flags=re.M)
                    if s_txt and s_txt in updated:
                        updated = updated.replace(s_txt, r_txt, 1)
                        applied += 1
                    else:
                        sl = [l.rstrip() for l in s_txt.splitlines()]
                        ul = updated.splitlines()
                        pos = -1
                        if sl:
                            for i in range(0, len(ul) - len(sl) + 1):
                                if all(ul[i + k].rstrip() == sl[k] for k in range(len(sl))):
                                    pos = i
                                    break
                        if pos >= 0:
                            updated = "\n".join(ul[:pos] + r_txt.splitlines() + ul[pos + len(sl) :]) + "\n"
                            applied += 1
                        else:
                            failed_snips.append(s_txt[:80])
                if applied == 0:
                    fb = f"PATCH_NOT_FOUND: none of {len(edits)} search blocks matched current candidate.lean ({failed_snips}). Check exact lines or call `write_and_check`."
                    acc["turn_log"].append({"turn": turn, "tool": "patch_and_check", "applied": 0, "cost": meta["offpeak_usd"]})
                    messages.append({"role": "tool", "tool_call_id": tc["id"], "content": fb})
                    continue

                prev_code, prev_err_n, prev_skel_ok = cur_code, cur_err_n, cur_skel_ok
                prev_sorry_n = len(re.findall(r"\b(?:sorry|admit)\b", prev_code))
                new_sorry_n = len(re.findall(r"\b(?:sorry|admit)\b", updated))
                solved, err_n, fb, skel_ok = check_candidate_code(task, updated, sdir, turn, args)
                new_compile_err = 0 if skel_ok else err_n
                # b3ehive ratchet: auto-revert ONLY if sorry count did NOT decrease AND compile errors severely regressed!
                regressed = (not solved) and (new_sorry_n >= prev_sorry_n) and (
                    (prev_err_n < 999 and new_compile_err >= prev_err_n + 5)
                )
                if regressed:
                    acc["turn_log"].append({"turn": turn, "tool": "patch_and_check", "applied": applied, "reverted": True, "errs": new_compile_err, "prev_errs": prev_err_n, "cost": meta["offpeak_usd"]})
                    messages.append({
                        "role": "tool", "tool_call_id": tc["id"],
                        "content": f"AUTO-REVERTED (patch regressed errors {prev_err_n} -> {new_compile_err}; candidate.lean restored to prior state):\n{fb}\nTry a smaller surgical fix!",
                    })
                    continue

                cur_code = updated
                cur_err_n = new_compile_err
                cur_skel_ok = skel_ok
                acc["turn_log"].append({"turn": turn, "tool": "patch_and_check", "applied": applied, "solved": solved, "errs": err_n, "skel": skel_ok, "cost": meta["offpeak_usd"]})
                if solved:
                    (tdir / "candidate.lean").write_text(cur_code, encoding="utf-8")
                    (tdir / "worker_verify.json").write_text((sdir / "worker_verify.json").read_text(encoding="utf-8"), encoding="utf-8")
                    solved_now = True
                elif not re.search(r"\b(?:sorry|admit)\b", cur_code) and err_n <= best_err_n:
                    best_err_n, best_code, best_feedback = err_n, cur_code, fb
                    (tdir / "candidate.lean").write_text(best_code, encoding="utf-8")
                elif skel_ok and err_n < best_sorry_n and best_err_n == 999:
                    best_sorry_n, best_code, best_feedback = err_n, cur_code, fb
                    (tdir / "candidate.lean").write_text(best_code, encoding="utf-8")
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": f"Applied {applied}/{len(edits)} edits.\n{fb}"})
                continue

            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": f"ERROR: Unknown tool `{fn_name}`."})

        if solved_now:
            acc.update({"passed": True, "best_errors": 0})
            rec_path.write_text(json.dumps(acc, indent=2) + "\n", encoding="utf-8")
            print(f"[{stage_name} PASS] {task.task_id} turns={turn} offpeak=${acc['offpeak_usd']:.5f} hit={acc['cache_hit_tokens']}/{max(1,acc['cache_hit_tokens']+acc['cache_miss_tokens'])}", flush=True)
            return acc

    acc["best_errors"] = best_err_n
    acc["best_sorry_count"] = best_sorry_n
    acc["best_feedback"] = best_feedback[:2500]
    write_handoff_ledger(tdir, stage_name, best_err_n, best_sorry_n, best_feedback)
    rec_path.write_text(json.dumps(acc, indent=2) + "\n", encoding="utf-8")
    print(f"[{stage_name} END] {task.task_id} turns={acc['turns_used']} errs={best_err_n} sorrys={best_sorry_n} offpeak=${acc['offpeak_usd']:.5f} hit={acc['cache_hit_tokens']}/{max(1,acc['cache_hit_tokens']+acc['cache_miss_tokens'])}", flush=True)
    return acc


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
    tactic = "intros; first | rfl | trivial | tauto | decide | omega | ring | norm_num | linarith | nlinarith | positivity | simp | aesop | grind"
    body = tactic if re.search(r":=\s*by\s*$", before) else f"(by {tactic})"
    return before + body + task.full_source[pos + len(last.group(0)) :]


def run_stage1_r0(task: bp.MathTask, tdir: Path, args: argparse.Namespace) -> dict:
    rec_path = tdir / "stage1_r0.json"
    if args.resume and rec_path.is_file():
        return json.loads(rec_path.read_text(encoding="utf-8"))
    cand = make_r0_candidate(task)
    if not cand:
        res = {"task_id": task.task_id, "stage": "S1_R0", "passed": False, "skipped": True, "cost_usd": 0.0, "peak_usd": 0.0, "offpeak_usd": 0.0, "tokens": 0, "cache_hit_tokens": 0, "cache_miss_tokens": 0}
        rec_path.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
        return res
    sdir = tdir / "stage1_r0"
    sdir.mkdir(parents=True, exist_ok=True)
    cpath = sdir / "candidate.lean"
    cpath.write_text(cand, encoding="utf-8")
    with _LEAN_SEM:
        vr = bp.run_verifier(task, cpath, sdir / "verify.json", 120, args.raisin_lean, False, verify_host=args.verify_host, remote_bench_lean_root=args.remote_bench_lean_root, fast_worker=True)
    passed = bool(vr.get("passed"))
    if passed:
        (tdir / "candidate.lean").write_text(cand, encoding="utf-8")
        (tdir / "worker_verify.json").write_text(json.dumps(vr, indent=2) + "\n", encoding="utf-8")
        print(f"[S1 R0 PASS] {task.task_id} ($0.000)", flush=True)
    res = {"task_id": task.task_id, "stage": "S1_R0", "passed": passed, "cost_usd": 0.0, "peak_usd": 0.0, "offpeak_usd": 0.0, "tokens": 0, "cache_hit_tokens": 0, "cache_miss_tokens": 0}
    rec_path.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    return res


def process_task(task: bp.MathTask, run_dir: Path, args: argparse.Namespace) -> dict:
    tdir = run_dir / "tasks" / task.task_id
    tdir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()

    s1 = run_stage1_r0(task, tdir, args)
    if s1.get("passed"):
        return finalize_task(task, tdir, "S1_R0", True, [s1], started)

    # Stage 2: Ultra-cheap DeepSeek-Flash Lean-REPL Agent (<=10 turns, $0.022 budget cap)
    s2 = run_repl_session(
        task, tdir, "S2_FLASH_REPL", args.flash_model,
        include_x4s=False, max_turns=args.flash_turns, max_budget_offpeak=args.flash_budget,
        max_reasoning_per_turn=args.flash_max_reas, seed_code="", seed_feedback="", args=args,
    )
    if s2.get("passed"):
        return finalize_task(task, tdir, "S2_FLASH_REPL", True, [s1, s2], started)

    # Stage 3: DeepSeek V4 Pro Lean-REPL Agent (<=12 turns, inherits best draft + x4s CatCore prior)
    cand_path = tdir / "candidate.lean"
    seed_code = cand_path.read_text(encoding="utf-8") if cand_path.is_file() else ""
    seed_fb = str(s2.get("best_feedback") or "")
    s3 = run_repl_session(
        task, tdir, "S3_V4PRO_REPL", args.pro_model,
        include_x4s=True, max_turns=args.pro_turns, max_budget_offpeak=args.pro_budget,
        max_reasoning_per_turn=args.pro_max_reas, seed_code=seed_code, seed_feedback=seed_fb, args=args,
    )
    if s3.get("passed"):
        return finalize_task(task, tdir, "S3_V4PRO_REPL", True, [s1, s2, s3], started)

    # Stage 4: Cheap Flash REPL closer ONLY if V4 Pro left 1..6 compile errors with 0 sorrys!
    stages = [s1, s2, s3]
    if cand_path.is_file() and 1 <= int(s3.get("best_errors", 999)) <= 6:
        s4 = run_repl_session(
            task, tdir, "S4_FLASH_CLOSER", args.flash_model,
            include_x4s=False, max_turns=6, max_budget_offpeak=0.012,
            max_reasoning_per_turn=6000, seed_code=cand_path.read_text(encoding="utf-8"),
            seed_feedback=str(s3.get("best_feedback") or ""), args=args,
        )
        stages.append(s4)
        if s4.get("passed"):
            return finalize_task(task, tdir, "S4_FLASH_CLOSER", True, stages, started)

    return finalize_task(task, tdir, "TAIL_FOR_CARBON", False, stages, started)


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
        "stages": {s.get("stage", f"s{i}"): {"passed": s.get("passed"), "turns": s.get("turns_used", 0), "offpeak_usd": s.get("offpeak_usd", 0.0), "peak_usd": s.get("peak_usd", 0.0)} for i, s in enumerate(stages)},
    }
    (tdir / "task_result.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
    return rec


def main() -> int:
    p = argparse.ArgumentParser(description="b3e-math v3.0 Direct-API Lean-REPL Agent (Mode-A $0.05 Cascade)")
    p.add_argument("--bench-root", type=Path, default=ROOT / ".bench_sources" / "PutnamBench")
    p.add_argument("--out-root", type=Path, default=ROOT / "runs")
    p.add_argument("--run-name", default="putnam672_v30_repl_modeA")
    p.add_argument("--slice-file", type=Path, default=None)
    p.add_argument("--theorems", nargs="*", default=[])
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--flash-model", default="deepseek-flash")
    p.add_argument("--pro-model", default="deepseek-v4-pro")
    p.add_argument("--flash-turns", type=int, default=18)
    p.add_argument("--flash-budget", type=float, default=0.025)
    p.add_argument("--flash-max-reas", type=int, default=8000)
    p.add_argument("--pro-turns", type=int, default=26)
    p.add_argument("--pro-budget", type=float, default=0.095)
    p.add_argument("--pro-max-reas", type=int, default=7000)
    p.add_argument("--turn-timeout", type=int, default=150)
    p.add_argument("--workers", type=int, default=12)
    p.add_argument("--raisin-lean", default="raisin-lean")
    p.add_argument("--verify-host", default="sansha-56")
    p.add_argument("--remote-bench-lean-root", default="/home/sansha-2/external/Github/PutnamBench/lean4")
    p.add_argument("--resume", action="store_true", default=True)
    p.add_argument("--no-resume", dest="resume", action="store_false")
    args = p.parse_args()

    sel_ns = argparse.Namespace(
        benchmark="putnam", bench_root=args.bench_root, answer_track="no_answer",
        only_placeholders=False, slice_file=args.slice_file, theorems=args.theorems, limit=args.limit,
    )
    tasks = bp.select_tasks(sel_ns)
    if not tasks:
        raise SystemExit("No PutnamBench tasks selected.")

    run_dir = (args.out_root / args.run_name).resolve()
    (run_dir / "tasks").mkdir(parents=True, exist_ok=True)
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
            "model_track": "deepseek_v30_repl_modeA",
            "arm": "b3e_v30_repl_modeA",
            "theater": "external_iid",
            "runner": "deepseek_api_repl",
            "model": f"R0 -> {args.flash_model}(REPL) -> {args.pro_model}(REPL+x4s) -> {args.flash_model}(closer) -> carbon(tail)",
            "master_only_acceptance": True,
            "retrieval_enabled": False,
            "local_weights": None,
            "tasks": [],
        }
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    print(f"=== LAUNCH b3e-math v3.0 Direct Lean-REPL ({len(tasks)} tasks, workers={args.workers}, offpeak={bp.is_deepseek_offpeak_utc()}) ===", flush=True)
    results: list[dict] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(process_task, t, run_dir, args) for t in tasks]
        for f in concurrent.futures.as_completed(futs):
            results.append(f.result())

    existing = {t["task_id"]: t for t in manifest.get("tasks", [])}
    for r in results:
        existing[r["task_id"]] = r
    manifest["tasks"] = sorted(existing.values(), key=lambda x: x["task_id"])
    solved = [r for r in results if r["worker_passed"]]
    tail = [r for r in results if not r["worker_passed"]]
    manifest["authoritative_state"] = "[_]" if solved else "[ ]"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    n = len(results)
    tot_off = sum(r["offpeak_usd"] for r in results)
    tot_pk = sum(r["peak_usd"] for r in results)
    hit = sum(r["cache_hit_tokens"] for r in results)
    miss = sum(r["cache_miss_tokens"] for r in results)
    by_st: dict[str, int] = {}
    for r in results:
        by_st[r["solved_stage"]] = by_st.get(r["solved_stage"], 0) + 1
    summary = {
        "total": n,
        "solved": len(solved),
        "solve_rate_pct": round(100.0 * len(solved) / max(1, n), 2),
        "tail_for_carbon": len(tail),
        "tail_pct": round(100.0 * len(tail) / max(1, n), 2),
        "stage_breakdown": by_st,
        "total_offpeak_usd": round(tot_off, 5),
        "mean_offpeak_usd": round(tot_off / max(1, n), 5),
        "mean_peak_usd": round(tot_pk / max(1, n), 5),
        "projected_incl_carbon_batch_usd": round((tot_off + len(tail) * 0.28) / max(1, n), 5),
        "cache_hit_pct": round(100.0 * hit / max(1, hit + miss), 2),
    }
    (run_dir / "live_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    (run_dir / "tail_for_carbon.json").write_text(json.dumps([{"task_id": r["task_id"], "best_candidate": r["best_candidate"], "offpeak_usd": r["offpeak_usd"]} for r in tail], indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
