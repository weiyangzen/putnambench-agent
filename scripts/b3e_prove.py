#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""b3e-math: Universal Ultra-Minimal Lean 4 Theorem-Proving Harness (distilled from b3ehive v3.3).

Supports:
  - Benchmarks: `putnam` (PutnamBench no_answer / with_answer), `lean_eval`, `generic` (ArXivLean / FATE / etc.)
  - 3 Controlled Arms: `bare` (B3_LOOP=null, prior=off) | `b3e_off` (full loop, prior=off) | `b3e_x4s` (full loop + static x4s_catcore_prior)
  - 3 Single-Family Tracks: `neon` | `carbon` | `deepseek` (+ `codex` / `custom`)
  - 3 Proof Shapes (for b3e_* arms): Tier 1 `single` -> Tier 2 `relay` (minimal Flame-Chase) -> Tier 3 `tree` (typed sorry DAG + lanes)
  - Master-only Dual-Kernel Acceptance: `b3e_verify.sh` (statement SHA-256 + `lake env lean` + `ExportKernelCompat` + `raisin-lean --strict-axioms`)
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROVE_LAW_PATH = ROOT / "PROVE_LAW.md"
X4S_PRIOR_PATH = ROOT / "priors" / "x4s_catcore_prior.md"
PITFALL_CARD_PATH = ROOT / "priors" / "lean433_api_pitfall_card.md"
VERIFY_SH = ROOT / "scripts" / "b3e_verify.sh"

# Official DeepSeek API USD per 1M tokens (verified against api.deepseek.com & opencode billing)
DEEPSEEK_PRICING = {
    "deepseek-flash": {
        "peak": {"input": 0.15, "cache_hit": 0.003, "output": 0.60},
        "offpeak": {"input": 0.15, "cache_hit": 0.003, "output": 0.60},
    },
    "deepseek-v4.1-flash": {
        "peak": {"input": 0.15, "cache_hit": 0.003, "output": 0.60},
        "offpeak": {"input": 0.15, "cache_hit": 0.003, "output": 0.60},
    },
    "deepseek-v4-pro": {
        "peak": {"input": 1.32, "cache_hit": 0.044, "output": 3.96},
        "offpeak": {"input": 0.66, "cache_hit": 0.022, "output": 1.98},
    },
}


def is_deepseek_offpeak_utc(now: datetime | None = None) -> bool:
    """DeepSeek V4 Pro off-peak 50% discount: weekends + weekdays outside 01:00-04:00 & 06:00-10:00 UTC."""
    dt = now or datetime.now(timezone.utc)
    if dt.weekday() >= 5:  # Sat/Sun
        return True
    h = dt.hour
    if (1 <= h < 4) or (6 <= h < 10):
        return False
    return True


def compute_deepseek_cost(model: str, cache_miss: int, cache_hit: int, completion: int) -> tuple[float, float, float]:
    """Return (actual_usd, peak_usd, offpeak_usd) for a DeepSeek direct API call."""
    norm = model.split("/")[-1].strip()
    rates = DEEPSEEK_PRICING.get(norm, DEEPSEEK_PRICING["deepseek-v4-pro"])
    peak = (
        cache_miss * rates["peak"]["input"]
        + cache_hit * rates["peak"]["cache_hit"]
        + completion * rates["peak"]["output"]
    ) / 1_000_000.0
    offpeak = (
        cache_miss * rates["offpeak"]["input"]
        + cache_hit * rates["offpeak"]["cache_hit"]
        + completion * rates["offpeak"]["output"]
    ) / 1_000_000.0
    actual = offpeak if is_deepseek_offpeak_utc() else peak
    return round(actual, 6), round(peak, 6), round(offpeak, 6)


def load_deepseek_api_key() -> str:
    env_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if env_key:
        return env_key
    auth_path = Path.home() / ".local" / "share" / "opencode" / "auth.json"
    if auth_path.is_file():
        data = json.loads(auth_path.read_text(encoding="utf-8"))
        entry = data.get("deepseek") or {}
        if isinstance(entry, dict) and entry.get("key"):
            return str(entry["key"]).strip()
    raise RuntimeError("DEEPSEEK_API_KEY not set and ~/.local/share/opencode/auth.json has no deepseek key")


def classify_lean_error(err_blob: str) -> str:
    """Route failure to `API_SYNTAX` (use V4 Pro b3e_off) vs `STUCK_GOAL` (use V4 Pro b3e+x4s + NGP)."""
    low = (err_blob or "").lower()
    stuck_markers = (
        "unsolved goals",
        "deterministic timeout",
        "maximum recursion depth",
        "maxheartbeats",
        "no_solution",
        "runner_timeout",
        "empty_output",
        "rejected_missing_theorem",
    )
    api_markers = (
        "unknown identifier",
        "unknown constant",
        "type mismatch",
        "application type mismatch",
        "failed to synthesize",
        "invalid field",
        "unknown field",
        "expected token",
        "unexpected token",
        "tactic 'simp' failed",
        "tactic 'rw' failed",
        "tactic 'rewrite' failed",
        "tactic 'ring' failed",
        "tactic 'linarith' failed",
        "tactic 'omega' failed",
        "linarith failed",
    )
    stuck_hits = sum(1 for m in stuck_markers if m in low)
    api_hits = sum(1 for m in api_markers if m in low)
    if api_hits > 0 and stuck_hits == 0:
        return "API_SYNTAX"
    if api_hits >= 2 and "unsolved goals" not in low and "timeout" not in low and "maxheartbeats" not in low:
        return "API_SYNTAX"
    return "STUCK_GOAL"


TRACK_DEFAULTS = {
    "neon": {"runner": "subagent", "model": "Gemini Neon (XHigh)", "effort": "xhigh"},
    "carbon": {"runner": "subagent", "model": "Gemini Carbon (High)", "effort": "high"},
    "deepseek": {"runner": "deepseek_api", "model": "deepseek-flash", "effort": "high"},
    "deepseek_pro": {"runner": "deepseek_api", "model": "deepseek-v4-pro", "effort": "high"},
    "codex": {"runner": "codex", "model": "gpt-5.6-sol", "effort": "high"},
    "custom": {"runner": "mock", "model": "custom", "effort": "high"},
}


@dataclass
class MathTask:
    task_id: str
    benchmark: str
    source_file: str
    bench_lean_root: str
    theorem: str
    statement: str
    full_source: str
    problem_text: str
    has_answer_placeholder: bool
    answer_track: str  # no_answer | with_answer | proof_only


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def est_tokens(text: str) -> int:
    return int(max(len(text.split()) * 1.3, len(text) / 4.0))


def now_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def git_revision(repo: Path) -> str:
    try:
        return subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def read_toolchain(lean_root: Path) -> str:
    tc = lean_root / "lean-toolchain"
    return tc.read_text(encoding="utf-8").strip() if tc.is_file() else "unknown"


def harness_loc() -> int:
    total = 0
    for rel in ("scripts/b3e_prove.py", "scripts/b3e_verify.sh", "scripts/b3e_bench_table.py"):
        p = ROOT / rel
        if p.is_file():
            total += sum(1 for l in p.read_text(encoding="utf-8").splitlines() if l.strip() and not l.strip().startswith("#"))
    return total


# ---------------------------------------------------------------------------
# Benchmark Adapters (putnam | lean_eval | generic)
# ---------------------------------------------------------------------------

SOLUTION_ABBREV_LINE_RE = re.compile(
    r"^\s*(?:(?:noncomputable|private|protected|local)\s+)*abbrev\s+\S+_solution\s*:",
    flags=re.M,
)
SOLUTION_ABBREV_SORRY_RE = re.compile(
    r"^\s*(?:(?:noncomputable|private|protected|local)\s+)*abbrev\s+\S+_solution\s*:.*:=\s*sorry\b",
    flags=re.M,
)


def strip_no_answer_clues(code: str) -> str:
    """Remove PutnamBench's `-- <answer>` clue comment lines immediately after `(noncomputable) abbrev ..._solution := sorry` (including inline trailing comments)."""
    lines = code.splitlines()
    out: list[str] = []
    in_solution_decl = False
    skip_clue = False
    for line in lines:
        if SOLUTION_ABBREV_SORRY_RE.match(line):
            out.append(re.sub(r"\s*--.*$", "", line).rstrip())
            in_solution_decl = False
            skip_clue = True
            continue
        if SOLUTION_ABBREV_LINE_RE.match(line):
            out.append(line)
            in_solution_decl = True
            skip_clue = False
            continue
        if in_solution_decl:
            if re.search(r":=\s*sorry\b", line):
                out.append(re.sub(r"\s*--.*$", "", line).rstrip())
                in_solution_decl = False
                skip_clue = True
            else:
                out.append(line)
            continue
        if skip_clue and re.match(r"^\s*--", line):
            continue
        skip_clue = False
        out.append(line)
    return "\n".join(out) + ("\n" if code.endswith("\n") else "")


def materialize_blind_bench(src_dir: Path, out_dir: Path) -> dict:
    """Physically materialize a zero-clue copy of PutnamBench `lean4/src/*.lean` on disk for strict blind runs."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stripped_placeholders = 0
    proof_only = 0
    for src in sorted(src_dir.glob("*.lean")):
        raw = src.read_text(encoding="utf-8")
        has_placeholder = bool(SOLUTION_ABBREV_LINE_RE.search(raw))
        clean = strip_no_answer_clues(raw) if has_placeholder else raw
        if has_placeholder:
            stripped_placeholders += 1
            for ln in clean.splitlines():
                if "_solution" in ln and "--" in ln:
                    raise RuntimeError(f"Residual answer clue comment in {src.name}: {ln}")
        else:
            proof_only += 1
        (out_dir / src.name).write_text(clean, encoding="utf-8")
    return {"total": stripped_placeholders + proof_only, "placeholders_stripped": stripped_placeholders, "proof_only": proof_only, "out_dir": str(out_dir)}


def parse_lean_task(path: Path, benchmark: str, bench_lean_root: Path, answer_track: str = "no_answer") -> MathTask | None:
    text = path.read_text(encoding="utf-8")
    matches = list(re.finditer(r"\btheorem\s+([A-Za-z0-9_']+)", text))
    if not matches:
        return None
    m = matches[-1]
    theorem = m.group(1)
    prefix = text[: m.start()]
    statement = text[m.start() :].strip()
    docs = list(re.finditer(r"/--(.*?)-/", prefix, flags=re.S))
    if not docs:
        docs = list(re.finditer(r"/\*(?!\*)(.*?)\*/", prefix, flags=re.S))
    problem_text = docs[-1].group(1).strip() if docs else ""
    has_placeholder = bool(SOLUTION_ABBREV_LINE_RE.search(prefix))
    track_label = answer_track if has_placeholder else "proof_only"
    prompt_source = strip_no_answer_clues(text) if (has_placeholder and answer_track == "no_answer") else text
    return MathTask(
        task_id=path.stem if benchmark != "lean_eval" else path.parent.name,
        benchmark=benchmark,
        source_file=str(path.resolve()),
        bench_lean_root=str(bench_lean_root.resolve()),
        theorem=theorem,
        statement=statement,
        full_source=prompt_source,
        problem_text=problem_text,
        has_answer_placeholder=has_placeholder,
        answer_track=track_label,
    )


def discover_tasks(args: argparse.Namespace) -> list[MathTask]:
    bench_root = args.bench_root.resolve()
    tasks: list[MathTask] = []
    if args.benchmark == "putnam":
        lean_root = bench_root / "lean4"
        src_dir = lean_root / "src"
        if not src_dir.is_dir():
            raise SystemExit(f"PutnamBench lean4/src not found: {src_dir}")
        for p in sorted(src_dir.glob("putnam_*.lean")):
            t = parse_lean_task(p, "putnam", lean_root, args.answer_track)
            if t:
                tasks.append(t)
    elif args.benchmark == "lean_eval":
        gen_dir = bench_root / "generated"
        if not gen_dir.is_dir():
            raise SystemExit(f"lean-eval generated/ not found: {gen_dir}")
        for chal in sorted(gen_dir.glob("*/Challenge.lean")):
            t = parse_lean_task(chal, "lean_eval", chal.parent, "proof_only")
            if t:
                tasks.append(t)
    else:
        lean_root = bench_root
        for p in sorted(bench_root.rglob("*.lean")):
            if ".lake" in p.parts:
                continue
            t = parse_lean_task(p, "generic", lean_root, "proof_only")
            if t:
                tasks.append(t)
    return tasks


def make_putnam_slice(all_tasks: list[MathTask], n_placeholder: int, n_proof_only: int, out_path: Path, bench_root: Path) -> None:
    """Create a deterministic, era- & difficulty-stratified frozen PutnamBench slice."""
    def sort_key(t: MathTask) -> tuple[int, str, int, str]:
        m = re.match(r"putnam_(\d{4})_([ab])(\d+)", t.task_id)
        if not m:
            return (9999, "z", 9, t.task_id)
        yr, half, num = int(m.group(1)), m.group(2), int(m.group(3))
        era = 0 if yr <= 1985 else (1 if yr <= 2005 else 2)
        diff = 0 if num <= 2 else (1 if num <= 4 else 2)
        return (era * 3 + diff, half, yr, t.task_id)

    def pick_stratified(pool: list[MathTask], k: int) -> list[MathTask]:
        buckets: dict[int, list[MathTask]] = {}
        for t in sorted(pool, key=sort_key):
            b = sort_key(t)[0]
            buckets.setdefault(b, []).append(t)
        selected: list[MathTask] = []
        keys = sorted(buckets.keys())
        idx = 0
        while len(selected) < k and any(buckets.values()):
            b = keys[idx % len(keys)]
            if buckets[b]:
                # Pick evenly spaced items across years inside each bucket
                lst = buckets[b]
                mid = len(lst) // 2 if len(selected) % 2 == 1 else 0
                selected.append(lst.pop(mid))
            idx += 1
        return sorted(selected, key=lambda t: t.task_id)

    placeholders = [t for t in all_tasks if t.has_answer_placeholder]
    proof_only = [t for t in all_tasks if not t.has_answer_placeholder]
    chosen_ph = pick_stratified(placeholders, n_placeholder)
    chosen_po = pick_stratified(proof_only, n_proof_only)
    chosen = sorted(chosen_ph + chosen_po, key=lambda t: t.task_id)
    ids = [t.task_id for t in chosen]
    payload = {
        "schema_version": "b3e-slice.v1",
        "benchmark": "putnam",
        "putnam_revision": git_revision(bench_root),
        "lean_toolchain": read_toolchain(bench_root / "lean4"),
        "count": len(ids),
        "answer_placeholder_count": len(chosen_ph),
        "proof_only_count": len(chosen_po),
        "slice_sha256": sha256_text("\n".join(ids)),
        "task_ids": ids,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in payload.items() if k != "task_ids"}, indent=2))


def select_tasks(args: argparse.Namespace) -> list[MathTask]:
    all_tasks = discover_tasks(args)
    if args.slice_file:
        sl = json.loads(args.slice_file.read_text(encoding="utf-8"))
        wanted = sl.get("task_ids", [])
        by_id = {t.task_id: t for t in all_tasks}
        missing = [tid for tid in wanted if tid not in by_id]
        if missing:
            raise SystemExit(f"slice task_ids missing from checkout: {missing[:5]}")
        tasks = [by_id[tid] for tid in wanted]
        return tasks[: args.limit] if args.limit and args.limit > 0 else tasks

    if args.theorems:
        req = set(args.theorems)
        tasks = [t for t in all_tasks if t.task_id in req or t.theorem in req]
        missing = req - {t.task_id for t in tasks} - {t.theorem for t in tasks}
        if missing:
            raise SystemExit(f"theorems not found: {', '.join(sorted(missing))}")
        return tasks

    if args.benchmark == "putnam" and args.answer_track == "with_answer":
        all_tasks = [t for t in all_tasks if t.has_answer_placeholder]
    elif args.benchmark == "putnam" and args.answer_track == "no_answer":
        # Both answer-placeholder (hard no-answer) and proof-only belong to PutnamBench no_answer;
        # prioritize proof-only first for quick smoke unless --only-placeholders is set.
        if args.only_placeholders:
            all_tasks = [t for t in all_tasks if t.has_answer_placeholder]
    return all_tasks[: args.limit] if args.limit and args.limit > 0 else all_tasks


# ---------------------------------------------------------------------------
# Prompt Builders (3 Arms: bare | b3e_off | b3e_x4s)
# ---------------------------------------------------------------------------

def build_prompt(
    task: MathTask,
    arm: str,
    stage: str,
    attempt: int,
    next_md: str = "",
    rejected_tail: str = "",
    feedback: str = "",
    lane_hint: str = "",
) -> tuple[str, int]:
    """Return (prompt_text, harness_overhead_tokens_excluding_problem)."""
    overhead_parts: list[str] = []

    if arm == "bare":
        instr = (
            "Prove the Lean 4 theorem below. Output ONLY one complete Lean 4 file inside a single "
            "```lean ... ``` block that preserves the exact imports, theorem signature, and (if present) "
            "`_solution` abbrev type with ZERO `sorry`, `admit`, `axiom`, `unsafe`, or `native_decide`. "
            "If you cannot solve it, output `NO_SOLUTION: <reason>`."
        )
        overhead_parts.append(instr)
        prompt = f"{instr}\n\n```lean\n{task.full_source}\n```\n"
        return prompt, est_tokens("\n".join(overhead_parts))

    law_text = PROVE_LAW_PATH.read_text(encoding="utf-8").strip()
    overhead_parts.append(law_text)

    prior_block = ""
    if arm == "b3e_x4s":
        prior_text = X4S_PRIOR_PATH.read_text(encoding="utf-8").strip()
        overhead_parts.append(prior_text)
        prior_block = f"\n\n{prior_text}\n"

    stage_directive = {
        "single": "STAGE: Tier-1 `single` direct proof. Solve cleanly and concisely.",
        "relay": (
            "STAGE: Tier-2 `relay` (fresh-session continuation). Read NEXT.md and REJECTED strategies below. "
            "Do NOT repeat any rejected approach. Output the complete updated Lean 4 file in ```lean ... ```, "
            "and if still unfinished include a concise `NEXT_MD:` block (<=10 lines)."
        ),
        "tree": (
            "STAGE: Tier-3 `tree` decomposition/leaf-closure. Break the proof into <=5 clean typed helper lemmas "
            "and close them completely inside one self-contained ```lean ... ``` file."
        ),
    }[stage]
    overhead_parts.append(stage_directive)

    if lane_hint:
        overhead_parts.append(lane_hint)

    extra = []
    if next_md:
        extra.append(f"## NEXT.md (previous session handoff)\n{next_md.strip()}")
    if rejected_tail:
        extra.append(f"## Rejected Strategies (DO NOT REPEAT)\n{rejected_tail.strip()}")
    if feedback:
        extra.append(f"## Compiler / Verifier Diagnostic (Attempt {attempt})\n```\n{feedback.strip()[:9000]}\n```")
    if lane_hint:
        extra.append(f"## Assigned Orthogonal Direction\n{lane_hint}")

    extra_str = ("\n\n" + "\n\n".join(extra)) if extra else ""
    output_contract = (
        "\n\n## Output Contract\n"
        "Return ONE complete self-contained Lean 4 file inside ```lean ... ``` preserving all imports, "
        "theorem header, and (if present) `_solution` abbrev type verbatim with ZERO `sorry`/`admit`/`axiom`/`native_decide`.\n"
        "CRITICAL `no_answer` RULE: When `abbrev <name>_solution` is present, fill it with an EXPLICIT, CLOSED-FORM mathematical answer "
        "(for `: Prop`, strictly `True` or `False`; for sets/functions/numbers, explicit formulas/families). "
        "NEVER restate the theorem condition, NEVER copy sums/cards/quantifiers from the statement, and NEVER use `Classical.choose`/`Classical.epsilon`.\n"
        "If impossible under budget, output `NO_SOLUTION: <exact mathematical blocker>`."
    )
    overhead_parts.append(output_contract)

    prompt = (
        f"{law_text}{prior_block}\n\n{stage_directive}\n"
        f"Target: `{task.task_id}` (`theorem {task.theorem}`, track=`{task.answer_track}`, attempt={attempt})\n\n"
        f"## Source File (READ-ONLY STATEMENT)\n```lean\n{task.full_source}\n```"
        f"{extra_str}{output_contract}\n"
    )
    return prompt, est_tokens("\n".join(overhead_parts))


def extract_lean_candidate(raw: str, task: MathTask) -> tuple[str | None, str]:
    text = raw.strip()
    if not text:
        return None, "EMPTY_OUTPUT"
    if text.startswith("NO_SOLUTION"):
        return None, text.splitlines()[0][:160]
    blocks = re.findall(r"```(?:lean4|lean)?\s*\n(.*?)```", text, flags=re.S | re.I)
    cand = blocks[-1].strip() if blocks else text
    # If model returned only a proof body (`by ...`), inject into source file safely
    if f"theorem {task.theorem}" not in cand and (cand.startswith("by") or cand.startswith("exact") or cand.startswith("fun")):
        m = re.search(rf"\btheorem\s+{re.escape(task.theorem)}\b", task.full_source)
        if m:
            suffix = task.full_source[m.start() :]
            sorrys = list(re.finditer(r"\bsorry\b", suffix))
            if sorrys:
                last = sorrys[-1]
                pos = m.start() + last.start()
                cand = task.full_source[:pos] + cand + task.full_source[pos + len(last.group(0)) :]
    if f"theorem {task.theorem}" not in cand:
        return None, "REJECTED_MISSING_THEOREM"
    return cand + "\n", "candidate_extracted"


def extract_next_md(raw: str) -> str:
    m = re.search(r"NEXT_MD:\s*\n(.*)", raw, flags=re.S)
    if not m:
        return ""
    lines = [l.rstrip() for l in m.group(1).strip().splitlines()[:10]]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Multi-Platform Runners (opencode | agy | pi | codex | grok | external | subagent | mock)
# ---------------------------------------------------------------------------

def run_agent(
    runner: str,
    model: str,
    effort: str,
    prompt: str,
    attempt_dir: Path,
    timeout_s: int,
    external_cmd: str | None = None,
    system_prompt: str = "",
    max_tokens: int = 16384,
    max_reasoning_tokens: int = 0,
) -> dict:
    prompt_file = attempt_dir / "prompt.md"
    if system_prompt:
        prompt_file.write_text(f"=== SYSTEM ===\n{system_prompt}\n\n=== USER ===\n{prompt}\n", encoding="utf-8")
    else:
        prompt_file.write_text(prompt, encoding="utf-8")

    if runner == "mock":
        return {
            "raw": "NO_SOLUTION: mock_runner", "seconds": 0.01, "returncode": 0,
            "cost_usd": 0.0, "peak_usd": 0.0, "offpeak_usd": 0.0, "tokens": 0,
            "cache_hit_tokens": 0, "cache_miss_tokens": 0, "completion_tokens": 0, "reasoning_tokens": 0,
            "spiral_cut": False,
        }

    if runner == "deepseek_api":
        # Direct HTTPS SSE to api.deepseek.com: zero 8.5k opencode prompt bloat + static system prefix KV-cache
        # + live 1:1 reasoning-token circuit breaker (aborts infinite empty thinking spirals cleanly)!
        api_key = load_deepseek_api_key()
        api_model = model.split("/")[-1].strip() or "deepseek-flash"
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        use_stream = max_reasoning_tokens > 0
        req_body: dict = {
            "model": api_model,
            "messages": messages,
            "max_tokens": max_tokens,
        }
        if use_stream:
            req_body["stream"] = True
            req_body["stream_options"] = {"include_usage": True}
        if effort in ("low", "medium", "high"):
            req_body["reasoning_effort"] = effort
        elif effort == "none":
            req_body["thinking"] = {"type": "disabled"}
        payload = json.dumps(req_body).encode("utf-8")
        t0 = time.monotonic()
        last_err = ""
        for try_idx in range(4):
            req = urllib.request.Request(
                "https://api.deepseek.com/chat/completions",
                data=payload,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
            )
            try:
                spiral_cut = False
                if use_stream:
                    r_parts: list[str] = []
                    c_parts: list[str] = []
                    r_chunks = 0
                    c_chunks = 0
                    usage: dict = {}
                    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                        for raw_ln in resp:
                            if (time.monotonic() - t0) >= timeout_s:
                                spiral_cut = (c_chunks == 0)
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
                            if choices:
                                delta = choices[0].get("delta") or {}
                                rc_txt = delta.get("reasoning_content")
                                if rc_txt:
                                    r_parts.append(rc_txt)
                                    r_chunks += 1
                                c_txt = delta.get("content")
                                if c_txt:
                                    c_parts.append(c_txt)
                                    c_chunks += 1
                            # Circuit breaker: cut infinite thinking spiral ONLY if content has not started yet!
                            if c_chunks == 0 and r_chunks >= max_reasoning_tokens:
                                spiral_cut = True
                                break
                    raw = "".join(c_parts).strip()
                    reasoning = "".join(r_parts).strip()
                    if not usage:
                        p_est = est_tokens(system_prompt) + est_tokens(prompt)
                        c_hit = int(est_tokens(system_prompt) * 0.8) if system_prompt else 0
                        c_miss = max(0, p_est - c_hit)
                        comp = r_chunks + c_chunks
                        reas = r_chunks
                        tot = p_est + comp
                        usage = {
                            "prompt_tokens": p_est, "prompt_cache_hit_tokens": c_hit,
                            "prompt_cache_miss_tokens": c_miss, "completion_tokens": comp,
                            "total_tokens": tot, "estimated_on_cut": True,
                        }
                    else:
                        c_hit = int(usage.get("prompt_cache_hit_tokens") or (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
                        p_tot = int(usage.get("prompt_tokens") or 0)
                        c_miss = int(usage.get("prompt_cache_miss_tokens") if usage.get("prompt_cache_miss_tokens") is not None else max(0, p_tot - c_hit))
                        comp = int(usage.get("completion_tokens") or (r_chunks + c_chunks))
                        reas = int((usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or r_chunks)
                        tot = int(usage.get("total_tokens") or (p_tot + comp))
                else:
                    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                        body = resp.read().decode("utf-8", "replace")
                    data = json.loads(body)
                    msg = (data.get("choices") or [{}])[0].get("message") or {}
                    raw = (msg.get("content") or "").strip()
                    reasoning = (msg.get("reasoning_content") or "").strip()
                    usage = data.get("usage") or {}
                    c_hit = int(usage.get("prompt_cache_hit_tokens") or (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
                    p_tot = int(usage.get("prompt_tokens") or 0)
                    c_miss = int(usage.get("prompt_cache_miss_tokens") if usage.get("prompt_cache_miss_tokens") is not None else max(0, p_tot - c_hit))
                    comp = int(usage.get("completion_tokens") or 0)
                    reas = int((usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0)
                    tot = int(usage.get("total_tokens") or (p_tot + comp))

                actual_usd, peak_usd, offpeak_usd = compute_deepseek_cost(api_model, c_miss, c_hit, comp)
                elapsed = round(time.monotonic() - t0, 3)
                meta_out = {
                    "model": api_model, "usage": usage, "spiral_cut": spiral_cut,
                    "actual_usd": actual_usd, "peak_usd": peak_usd, "offpeak_usd": offpeak_usd,
                    "offpeak_active": is_deepseek_offpeak_utc(), "seconds": elapsed,
                }
                (attempt_dir / "api_usage.json").write_text(json.dumps(meta_out, indent=2) + "\n", encoding="utf-8")
                if reasoning:
                    (attempt_dir / "reasoning.txt").write_text(reasoning + "\n", encoding="utf-8")
                default_empty = "NO_SOLUTION: reasoning_spiral_cut" if spiral_cut else "NO_SOLUTION: empty_deepseek_content"
                return {
                    "raw": raw or default_empty,
                    "reasoning": reasoning,
                    "seconds": elapsed,
                    "returncode": 0,
                    "cost_usd": actual_usd,
                    "peak_usd": peak_usd,
                    "offpeak_usd": offpeak_usd,
                    "tokens": tot,
                    "cache_hit_tokens": c_hit,
                    "cache_miss_tokens": c_miss,
                    "completion_tokens": comp,
                    "reasoning_tokens": reas,
                    "spiral_cut": spiral_cut,
                }
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", "replace")[:400]
                last_err = f"HTTP_{exc.code}: {err_body}"
                if exc.code in (429, 500, 502, 503, 504) and try_idx < 3:
                    time.sleep(2.0 * (try_idx + 1))
                    continue
                break
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                if try_idx < 3 and ("timed out" not in last_err.lower()):
                    time.sleep(2.0 * (try_idx + 1))
                    continue
                break
        elapsed = round(time.monotonic() - t0, 3)
        (attempt_dir / "runner.stderr").write_text(last_err + "\n", encoding="utf-8")
        return {
            "raw": f"NO_SOLUTION: deepseek_api_error ({last_err[:120]})",
            "seconds": elapsed, "returncode": 1,
            "cost_usd": 0.0, "peak_usd": 0.0, "offpeak_usd": 0.0, "tokens": 0,
            "cache_hit_tokens": 0, "cache_miss_tokens": 0, "completion_tokens": 0, "reasoning_tokens": 0,
            "spiral_cut": False,
        }

    if runner == "subagent":
        # Wait for external Antigravity subagent or pre-populated candidate.raw / candidate.lean
        cand_raw = attempt_dir / "candidate.raw"
        cand_lean = attempt_dir / "candidate.lean"
        if cand_lean.is_file():
            return {"raw": "```lean\n" + cand_lean.read_text(encoding="utf-8") + "\n```", "seconds": 0.0, "returncode": 0, "cost_usd": 0.0, "tokens": 0}
        if cand_raw.is_file():
            return {"raw": cand_raw.read_text(encoding="utf-8"), "seconds": 0.0, "returncode": 0, "cost_usd": 0.0, "tokens": 0}
        return {"raw": "NO_SOLUTION: awaiting_subagent_worker", "seconds": 0.0, "returncode": 0, "cost_usd": 0.0, "tokens": 0}

    proc_env = os.environ.copy()
    if runner == "opencode":
        # Run opencode in an isolated empty temp dir + private XDG_DATA_HOME (with copied auth.json)
        # so N parallel workers run with ZERO SQLite `database is locked` contention!
        iso_dir = Path("/tmp") / f"b3e_oc_{os.getpid()}_{int(time.time() * 1000)}_{abs(hash(str(attempt_dir))) % 100000}"
        xdg_data = iso_dir / "xdg_data"
        oc_data = xdg_data / "opencode"
        oc_data.mkdir(parents=True, exist_ok=True)
        src_auth = Path.home() / ".local" / "share" / "opencode" / "auth.json"
        if src_auth.is_file():
            shutil.copy2(src_auth, oc_data / "auth.json")
        proc_env["XDG_DATA_HOME"] = str(xdg_data)
        oc_prompt = (
            "IMPORTANT: Do NOT use bash, read, glob, grep, or any filesystem tools. "
            "An external verifier compiles your Lean 4.33.1 proof automatically on a dedicated Mathlib server. "
            "Respond directly with ONLY the final answer.\n\n" + prompt
        )
        cmd = ["opencode", "run", "--pure", "--dir", str(iso_dir), "-m", model, "--format", "json", oc_prompt]
    elif runner == "agy":
        cmd = ["agy", "-p", "--dangerously-skip-permissions", "--model", model, "--add-dir", str(attempt_dir), prompt]
    elif runner == "pi":
        cmd = ["pi", "-p", "--no-session", "--model", model, prompt]
    elif runner == "grok":
        cmd = ["grok", "--always-approve", "--cwd", str(attempt_dir), "-m", model, "--prompt-file", str(prompt_file)]
    elif runner == "codex":
        cmd = [
            "codex", "exec", "--ephemeral", "--skip-git-repo-check",
            "--cd", str(attempt_dir), "--model", model,
            "-c", f"model_reasoning_effort={effort}",
            "-s", "workspace-write", "-o", str(attempt_dir / "last_message.txt"), "-",
        ]
    elif runner == "external":
        if not external_cmd:
            raise SystemExit("--runner external requires --external-cmd or B3_RUNNER_CMD")
        expanded = external_cmd.format(prompt_file=str(prompt_file), out_dir=str(attempt_dir), model=model, effort=effort)
        cmd = shlex.split(expanded)
    else:
        raise SystemExit(f"Unsupported runner: {runner}")

    t0 = time.monotonic()
    stdout, stderr, rc = "", "", 0
    max_tries = 3 if runner == "opencode" else 1
    for try_idx in range(max_tries):
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE if runner == "codex" else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=proc_env,
                start_new_session=True,
            )
            try:
                stdout, stderr = proc.communicate(prompt if runner == "codex" else None, timeout=timeout_s)
                rc = proc.returncode
            except subprocess.TimeoutExpired as exc:
                os.killpg(proc.pid, signal.SIGTERM)
                stdout, stderr = proc.communicate()
                (attempt_dir / "runner.stdout").write_text(stdout or (exc.stdout or ""), encoding="utf-8")
                (attempt_dir / "runner.stderr").write_text((stderr or (exc.stderr or "")) + "\ntimeout", encoding="utf-8")
                if runner == "opencode":
                    shutil.rmtree(iso_dir, ignore_errors=True)
                return {
                    "raw": "NO_SOLUTION: runner_timeout",
                    "seconds": round(time.monotonic() - t0, 3),
                    "returncode": 124,
                    "cost_usd": 0.0,
                    "tokens": 0,
                }
        except FileNotFoundError as exc:
            return {"raw": f"NO_SOLUTION: runner_unavailable ({exc})", "seconds": 0.0, "returncode": 127, "cost_usd": 0.0, "tokens": 0}
        if runner == "opencode" and "database is locked" in (stderr or "") and try_idx + 1 < max_tries:
            time.sleep(1.5 * (try_idx + 1))
            continue
        break

    elapsed = round(time.monotonic() - t0, 3)
    (attempt_dir / "runner.stdout").write_text(stdout or "", encoding="utf-8")
    (attempt_dir / "runner.stderr").write_text(stderr or "", encoding="utf-8")
    cost_usd = 0.0
    toks = 0
    if runner == "opencode":
        text_chunks: list[str] = []
        for line in (stdout or "").splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            part = ev.get("part") or {}
            if ev.get("type") == "text" and isinstance(part.get("text"), str):
                text_chunks.append(part["text"])
            elif ev.get("type") == "step_finish":
                tinfo = part.get("tokens") or {}
                toks += int(tinfo.get("total", 0))
                cost_usd += float(part.get("cost", 0.0) or 0.0)
        raw = "\n".join(text_chunks).strip() if text_chunks else "NO_SOLUTION: empty_opencode_text"
        shutil.rmtree(iso_dir, ignore_errors=True)
        if toks == 0:
            toks = est_tokens(prompt) + est_tokens(raw)
    else:
        last_msg = attempt_dir / "last_message.txt"
        raw = last_msg.read_text(encoding="utf-8") if (runner == "codex" and last_msg.is_file()) else (stdout or "")
        toks = est_tokens(prompt) + est_tokens(raw)
    return {"raw": raw, "seconds": elapsed, "returncode": rc, "cost_usd": round(cost_usd, 6), "tokens": toks}


# ---------------------------------------------------------------------------
# Verifier Invocation (`b3e_verify.sh`)
# ---------------------------------------------------------------------------

def run_verifier(
    task: MathTask,
    cand_lean: Path,
    out_json: Path,
    timeout_s: int,
    raisin_lean_bin: str,
    require_raisin: bool,
    verify_host: str = "",
    remote_bench_lean_root: str = "",
    remote_b3e_root: str = "",
    fast_worker: bool = False,
) -> dict:
    if not remote_b3e_root:
        remote_b3e_root = os.getenv("B3_REMOTE_B3E_ROOT", "/home/sansha-2/external/Github/b3e-math")
    cmd = [
        "bash", str(VERIFY_SH),
        "--bench-lean-root", task.bench_lean_root,
        "--source-file", task.source_file,
        "--candidate-file", str(cand_lean),
        "--theorem", task.theorem,
        "--out-json", str(out_json),
        "--timeout", str(timeout_s),
        "--raisin-lean", raisin_lean_bin,
        "--answer-mode", task.answer_track,
    ]
    if verify_host:
        cmd.extend(["--verify-host", verify_host, "--remote-b3e-root", remote_b3e_root])
        if remote_bench_lean_root:
            cmd.extend(["--remote-bench-lean-root", remote_bench_lean_root])
    if require_raisin:
        cmd.append("--require-raisin-lean")
    if fast_worker:
        cmd.append("--fast-worker")
    p = subprocess.run(cmd, text=True, capture_output=True)
    if out_json.is_file():
        return json.loads(out_json.read_text(encoding="utf-8"))
    return {"passed": False, "validation": f"verifier_crash_rc_{p.returncode}", "stderr": (p.stderr or "")[-1000:]}


# ---------------------------------------------------------------------------
# Single-Task Closed Loop (3 Arms: bare | b3e_off | b3e_x4s)
# ---------------------------------------------------------------------------

LANE_HINTS = [
    "Lane A: Prioritize algebraic/normal-form pullback (CatCore F01/F02/F12, Move M5 Pullback Transport).",
    "Lane B: Prioritize variational/extremal/order duality (CatCore F03/F07/F10, Move M2/M3/M7).",
    "Lane C: Prioritize structural decomposition & compactness/induction (CatCore F08/F09/F11, Move M1/M4/M8).",
]


def execute_task(task: MathTask, run_dir: Path, args: argparse.Namespace) -> dict:
    task_dir = run_dir / "tasks" / task.task_id
    task_dir.mkdir(parents=True, exist_ok=True)
    rejected_path = task_dir / "rejected.jsonl"
    next_md_path = task_dir / "NEXT.md"

    started = time.monotonic()
    total_cost = 0.0
    total_tokens = 0
    attempt_records: list[dict] = []
    best_candidate_rel: str | None = None
    best_passed = False
    stalls = 0
    feedback = ""
    next_md = ""
    prompt_overhead_tok = 0

    # Schedule stages by arm
    if args.arm == "bare":
        plan = [("single", 1, "")]
    else:
        plan = [("single", 1, "")]
        for r_idx in range(1, args.relay_turns + 1):
            plan.append(("relay", 1 + r_idx, ""))
        for l_idx in range(args.lanes):
            hint = LANE_HINTS[l_idx % len(LANE_HINTS)] if args.arm == "b3e_x4s" else f"Lane {l_idx+1}: independent proof decomposition."
            plan.append(("tree", 1 + args.relay_turns + l_idx + 1, hint))

    for stage, attempt_no, lane_hint in plan:
        elapsed_so_far = time.monotonic() - started
        if elapsed_so_far >= args.max_wall_seconds or total_cost >= args.max_cost_usd:
            break
        if args.arm != "bare" and stalls >= 3:
            break

        attempt_dir = task_dir / f"attempt_{attempt_no:02d}_{stage}"
        attempt_dir.mkdir(parents=True, exist_ok=True)
        rejected_tail = ""
        if rejected_path.is_file():
            rejected_tail = "\n".join(rejected_path.read_text(encoding="utf-8").splitlines()[-6:])

        effective_arm = args.arm
        if getattr(args, "cross_prior", False) and args.arm != "bare":
            effective_arm = "b3e_off" if (attempt_no % 2 == 1) else "b3e_x4s"
        prompt, overhead = build_prompt(task, effective_arm, stage, attempt_no, next_md=next_md, rejected_tail=rejected_tail, feedback=feedback, lane_hint=lane_hint)
        prompt_overhead_tok = overhead

        remaining_wall = max(30, int(args.max_wall_seconds - elapsed_so_far))
        run_meta = run_agent(
            args.runner,
            args.model,
            args.effort,
            prompt,
            attempt_dir,
            timeout_s=min(args.timeout_seconds, remaining_wall),
            external_cmd=args.external_cmd,
        )
        raw = run_meta.get("raw", "")
        (attempt_dir / "candidate.raw").write_text(raw, encoding="utf-8")
        total_cost += float(run_meta.get("cost_usd", 0.0))
        total_tokens += int(run_meta.get("tokens", 0))

        cand_code, extraction = extract_lean_candidate(raw, task)
        rec = {
            "attempt": attempt_no,
            "stage": stage,
            "extraction": extraction,
            "runner_seconds": run_meta.get("seconds", 0.0),
            "passed": False,
            "validation": extraction,
            "attempt_dir": str(attempt_dir.relative_to(run_dir)),
        }
        if cand_code is not None:
            cand_lean = attempt_dir / "candidate.lean"
            cand_lean.write_text(cand_code, encoding="utf-8")
            v_rec = run_verifier(
                task, cand_lean, attempt_dir / "worker_verify.json", min(300, remaining_wall),
                args.raisin_lean, args.require_raisin_lean,
                verify_host=args.verify_host,
                remote_bench_lean_root=args.remote_bench_lean_root,
                remote_b3e_root=args.remote_b3e_root,
                fast_worker=True,
            )
            rec.update({
                "passed": bool(v_rec.get("passed")),
                "validation": v_rec.get("validation"),
                "lean_seconds": v_rec.get("lean_seconds", 0.0),
                "raisin_lean_status": v_rec.get("raisin_lean_status"),
                "dual_kernel_verified": bool(v_rec.get("dual_kernel_verified")),
                "candidate_sha256": v_rec.get("candidate_sha256"),
            })
            if rec["passed"]:
                best_passed = True
                best_candidate_rel = str(cand_lean.relative_to(run_dir))
                attempt_records.append(rec)
                break
            err_parts = [x for x in (v_rec.get("lean_stdout"), v_rec.get("lean_stderr")) if x]
            err_msg = "\n".join(err_parts) if err_parts else (v_rec.get("validation") or extraction)
            if cand_code and len(cand_code) < 16000:
                feedback = f"Previous Lean errors:\n{err_msg}\n\nPrevious candidate (fix the errors cleanly without changing imports/statement):\n```lean\n{cand_code}\n```"
            else:
                feedback = str(err_msg)
        else:
            feedback = extraction

        stalls += 1
        with rejected_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"attempt": attempt_no, "stage": stage, "reason": rec["validation"]}, ensure_ascii=False) + "\n")
        nm = extract_next_md(raw)
        if nm:
            next_md = nm
            next_md_path.write_text(next_md + "\n", encoding="utf-8")
        attempt_records.append(rec)

    wall_total = round(time.monotonic() - started, 3)
    summary = {
        "task_id": task.task_id,
        "theorem": task.theorem,
        "benchmark": task.benchmark,
        "track": task.answer_track,
        "source_file": task.source_file,
        "bench_lean_root": task.bench_lean_root,
        "statement_sha256": sha256_text(task.statement),
        "state": "[_]" if best_passed else "[ ]",
        "accepted_by_master": False,
        "dual_kernel_verified": False,
        "worker_passed": best_passed,
        "best_candidate": best_candidate_rel,
        "attempts_used": len(attempt_records),
        "stalls": stalls,
        "wall_seconds": wall_total,
        "cost_usd": round(total_cost, 4),
        "tokens": total_tokens,
        "prompt_overhead_tokens": prompt_overhead_tok,
        "attempts": attempt_records,
    }
    (task_dir / "task_result.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


# ---------------------------------------------------------------------------
# Master-Only Acceptance (`--accept-run`)
# ---------------------------------------------------------------------------

def accept_run(run_dir: Path, args: argparse.Namespace) -> int:
    run_dir = run_dir.resolve()
    manifest_path = run_dir / "manifest.json"
    if not manifest_path.is_file():
        raise SystemExit(f"manifest.json not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    master_dir = run_dir / "master_recheck"
    master_dir.mkdir(exist_ok=True)

    # First sync any worker_meta.json timings/attempts cleanly
    for item in manifest.get("tasks", []):
        meta_p = run_dir / "tasks" / item["task_id"] / "worker_meta.json"
        if meta_p.is_file():
            try:
                wm = json.loads(meta_p.read_text(encoding="utf-8"))
                if "wall_seconds" in wm and wm["wall_seconds"] is not None:
                    item["wall_seconds"] = wm["wall_seconds"]
                if "attempts_used" in wm and wm["attempts_used"] is not None:
                    item["attempts_used"] = wm["attempts_used"]
            except Exception:
                pass

    def verify_one(item: dict) -> tuple[str, dict]:
        tid = item["task_id"]
        # Skip already Master-accepted tasks when --skip-accepted is set
        if getattr(args, "skip_accepted", False) and item.get("accepted_by_master") and item.get("state") == "[x]":
            return tid, {"skipped": True, "passed": True, "dual_kernel_verified": bool(item.get("dual_kernel_verified"))}
        src_path = Path(item["source_file"])
        lean_root = Path(item["bench_lean_root"])
        cand_rel = item.get("best_candidate")
        if not cand_rel:
            direct = run_dir / "tasks" / tid / "candidate.lean"
            if direct.is_file():
                cand_rel = str(direct.relative_to(run_dir))
                item["best_candidate"] = cand_rel

        if not cand_rel or not (run_dir / cand_rel).is_file():
            item["state"] = "[ ]"
            item["accepted_by_master"] = False
            item["dual_kernel_verified"] = False
            return tid, {"passed": False, "validation": "no_candidate_file"}

        task = parse_lean_task(src_path, item.get("benchmark", manifest.get("benchmark", "putnam")), lean_root, item.get("track", "no_answer"))
        if task is None or sha256_text(task.statement) != item.get("statement_sha256"):
            item["state"] = "[ ]"
            item["accepted_by_master"] = False
            return tid, {"passed": False, "validation": "source_statement_changed_or_missing"}

        out_json = master_dir / f"{tid}_master_receipt.json"
        rec = run_verifier(
            task, run_dir / cand_rel, out_json, args.timeout_seconds,
            args.raisin_lean, args.require_raisin_lean,
            verify_host=args.verify_host,
            remote_bench_lean_root=args.remote_bench_lean_root,
            remote_b3e_root=args.remote_b3e_root,
            fast_worker=False,
        )
        item["master_evidence"] = str(out_json.relative_to(run_dir))
        if rec.get("passed"):
            item["state"] = "[x]"
            item["accepted_by_master"] = True
            item["dual_kernel_verified"] = bool(rec.get("dual_kernel_verified"))
            item["raisin_lean_status"] = rec.get("raisin_lean_status")
        else:
            item["state"] = "[ ]"
            item["accepted_by_master"] = False
            item["dual_kernel_verified"] = False
        return tid, rec

    tasks_list = manifest.get("tasks", [])
    n_workers = max(1, int(getattr(args, "workers", 1)))
    if n_workers <= 1:
        outcomes = [verify_one(item) for item in tasks_list]
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=n_workers) as ex:
            outcomes = list(ex.map(verify_one, tasks_list))

    accepted: list[str] = []
    dual_accepted: list[str] = []
    rejected: list[dict] = []
    for tid, rec in outcomes:
        if rec.get("passed"):
            accepted.append(tid)
            if rec.get("dual_kernel_verified"):
                dual_accepted.append(tid)
        else:
            rejected.append({"task_id": tid, "reason": rec.get("validation")})

    total = len(tasks_list)
    manifest["authoritative_state"] = "[x]" if total and len(accepted) == total else ("[_]" if accepted else "[ ]")
    manifest["master_recheck"] = {
        "accepted": accepted,
        "dual_kernel_accepted": dual_accepted,
        "rejected": rejected,
        "accepted_count": len(accepted),
        "dual_kernel_count": len(dual_accepted),
        "eligible_count": total,
        "solve_rate_pct": round(100.0 * len(accepted) / total, 2) if total else 0.0,
        "verifier": "b3e_verify.sh (statement_sha256 + lake env lean + ExportKernelCompat + raisin-lean --strict-axioms)",
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest["master_recheck"], ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="b3e-math: Universal Lean 4 proving & 3-arm ablation harness")
    p.add_argument("--benchmark", choices=["putnam", "lean_eval", "generic"], default="putnam")
    p.add_argument("--bench-root", type=Path, default=ROOT.parent / "PutnamBench")
    p.add_argument("--out-root", type=Path, default=ROOT / "runs")
    p.add_argument("--answer-track", choices=["no_answer", "with_answer", "both"], default="no_answer")
    p.add_argument("--only-placeholders", action="store_true")
    p.add_argument("--slice-file", type=Path, default=None)
    p.add_argument("--make-slice", type=Path, default=None, help="Write a frozen stratified PutnamBench slice JSON and exit")
    p.add_argument("--slice-placeholders", type=int, default=30)
    p.add_argument("--slice-proof-only", type=int, default=30)
    p.add_argument("--theorems", nargs="*", default=[])
    p.add_argument("--limit", type=int, default=0)

    p.add_argument("--arm", choices=["bare", "b3e_off", "b3e_x4s"], default="b3e_x4s")
    p.add_argument("--cross-prior", action="store_true", help="Cross b3e_off (odd attempts) and b3e_x4s (even attempts) for hybrid coverage")
    p.add_argument("--track", choices=list(TRACK_DEFAULTS.keys()), default="deepseek")
    p.add_argument("--runner", choices=["auto", "deepseek_api", "opencode", "agy", "pi", "codex", "grok", "subagent", "external", "mock"], default="auto")
    p.add_argument("--model", default="")
    p.add_argument("--effort", default="")
    p.add_argument("--external-cmd", default=os.getenv("B3_RUNNER_CMD", ""))

    p.add_argument("--attempts", type=int, default=1)
    p.add_argument("--relay-turns", type=int, default=2)
    p.add_argument("--lanes", type=int, default=2)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--timeout-seconds", type=int, default=600)
    p.add_argument("--max-wall-seconds", type=int, default=900)
    p.add_argument("--max-cost-usd", type=float, default=3.0)

    p.add_argument("--raisin-lean", default=os.getenv("RAISIN_LEAN_BIN", "raisin-lean"))
    p.add_argument("--require-raisin-lean", action="store_true")
    p.add_argument("--verify-host", default=os.getenv("B3_VERIFY_HOST", ""))
    p.add_argument("--remote-bench-lean-root", default=os.getenv("B3_REMOTE_BENCH_LEAN_ROOT", ""))
    p.add_argument("--remote-b3e-root", default=os.getenv("B3_REMOTE_B3E_ROOT", "/home/sansha-2/external/Github/b3e-math"))
    p.add_argument("--run-model", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--accept-run", type=Path, default=None)
    p.add_argument("--materialize-blind-bench", type=Path, default=None, help="Write a physically stripped zero-clue copy of PutnamBench lean4/src/*.lean to DIR")
    p.add_argument("--skip-accepted", action="store_true", help="Skip tasks already marked [x] during --accept-run")
    p.add_argument("--resume", action="store_true", help="Resume an existing --run-name run by skipping completed task_result.json tasks")
    p.add_argument("--run-name", default="", help="Fixed run directory name (for clean campaign naming)")
    p.add_argument("--run-tag", default="")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.accept_run:
        return accept_run(args.accept_run, args)

    if args.materialize_blind_bench:
        summary = materialize_blind_bench(args.bench_root / "lean4" / "src", args.materialize_blind_bench)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    if args.make_slice:
        all_tasks = discover_tasks(args)
        make_putnam_slice(all_tasks, args.slice_placeholders, args.slice_proof_only, args.make_slice, args.bench_root)
        return 0

    if args.run_model and args.dry_run:
        raise SystemExit("Choose either --dry-run or --run-model")

    tdef = TRACK_DEFAULTS[args.track]
    if args.runner == "auto":
        args.runner = tdef["runner"]
    if not args.model:
        args.model = tdef["model"]
    if not args.effort:
        args.effort = tdef["effort"]

    tasks = select_tasks(args)
    if not tasks:
        raise SystemExit("No tasks selected.")

    tag = f"{args.run_tag}_" if args.run_tag else ""
    run_id = args.run_name if args.run_name else f"{now_id()}_{tag}{args.track}_{args.arm}"
    run_dir = args.out_root / run_id
    (run_dir / "prompts").mkdir(parents=True, exist_ok=True)
    (run_dir / "tasks").mkdir(parents=True, exist_ok=True)

    # Compute exact static prompt overhead tokens
    _, sample_overhead = build_prompt(tasks[0], args.arm, "single", 1)
    manifest = {
        "schema_version": "b3e-math-run.v1",
        "run_id": run_id,
        "authoritative_state": "[ ]",
        "benchmark": args.benchmark,
        "benchmark_revision": git_revision(args.bench_root),
        "lean_toolchain": read_toolchain(Path(tasks[0].bench_lean_root)),
        "answer_track": args.answer_track,
        "model_track": args.track,
        "arm": args.arm,
        "runner": args.runner,
        "model": args.model,
        "effort": args.effort,
        "prove_law_sha256": sha256_text(PROVE_LAW_PATH.read_text(encoding="utf-8")),
        "x4s_prior_enabled": args.arm == "b3e_x4s",
        "x4s_prior_sha256": sha256_text(X4S_PRIOR_PATH.read_text(encoding="utf-8")) if args.arm == "b3e_x4s" else None,
        "prompt_overhead_tokens": sample_overhead,
        "harness_loc": harness_loc(),
        "lease": {
            "max_cost_usd_per_problem": args.max_cost_usd,
            "max_wall_seconds_per_problem": args.max_wall_seconds,
            "relay_turns": 0 if args.arm == "bare" else args.relay_turns,
            "lanes": 0 if args.arm == "bare" else args.lanes,
        },
        "master_only_acceptance": True,
        "retrieval_enabled": False,
        "tasks": [],
    }

    for task in tasks:
        p0, _ = build_prompt(task, args.arm, "single", 1)
        (run_dir / "prompts" / f"{task.task_id}.md").write_text(p0, encoding="utf-8")
        manifest["tasks"].append({
            "task_id": task.task_id,
            "theorem": task.theorem,
            "benchmark": task.benchmark,
            "track": task.answer_track,
            "source_file": task.source_file,
            "bench_lean_root": task.bench_lean_root,
            "statement_sha256": sha256_text(task.statement),
            "state": "[ ]",
            "accepted_by_master": False,
            "dual_kernel_verified": False,
        })

    manifest_path = run_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.dry_run or not args.run_model:
        print(run_dir)
        return 0

    results: list[dict] = []

    def run_or_resume(t: MathTask) -> dict:
        tr_path = run_dir / "tasks" / t.task_id / "task_result.json"
        if getattr(args, "resume", False) and tr_path.is_file():
            try:
                existing = json.loads(tr_path.read_text(encoding="utf-8"))
                print(f"[resume] {t.task_id}: state={existing.get('state')} wall={existing.get('wall_seconds')}s cost=${existing.get('cost_usd')}", flush=True)
                return existing
            except Exception:
                pass
        res = execute_task(t, run_dir, args)
        print(f"[done] {t.task_id}: state={res.get('state')} att={res.get('attempts_used')} wall={res.get('wall_seconds')}s cost=${res.get('cost_usd')}", flush=True)
        return res

    if args.workers <= 1:
        for t in tasks:
            results.append(run_or_resume(t))
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = [ex.submit(run_or_resume, t) for t in tasks]
            for f in futs:
                results.append(f.result())

    by_id = {r["task_id"]: r for r in results}
    manifest["tasks"] = [by_id[t.task_id] for t in tasks]
    worker_solved = sum(1 for r in results if r["worker_passed"])
    manifest["authoritative_state"] = "[_]" if worker_solved else "[ ]"
    manifest["worker_shadow_summary"] = {
        "worker_passed": worker_solved,
        "eligible": len(tasks),
        "note": "Provisional [_] only. Run --accept-run for authoritative master [x] acceptance.",
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(run_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
