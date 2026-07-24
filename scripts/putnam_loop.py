#!/usr/bin/env python3
"""Local PutnamBench shadow evaluator.

The script is deliberately conservative: it never edits the benchmark checkout,
never publishes proof text, and treats model output as candidate evidence until a
separate validation step accepts it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import time
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Task:
    task_id: str
    source_file: str
    theorem: str
    statement: str
    problem_text: str
    has_answer: bool
    category: str


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def now_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Run a local PutnamBench shadow loop")
    p.add_argument("--putnam-root", type=Path, default=ROOT.parent / "PutnamBench")
    p.add_argument("--awesome-root", type=Path, default=ROOT.parent / "awesome_theorems")
    p.add_argument("--b3ehive-root", type=Path, default=ROOT.parent / "b3ehive")
    p.add_argument("--out-root", type=Path, default=ROOT / "runs")
    p.add_argument("--theorems", nargs="*", default=[])
    p.add_argument("--limit", type=int, default=3)
    p.add_argument("--answer-track", choices=["no_answer", "with_answer", "both"], default="no_answer")
    p.add_argument("--attempts", type=int, default=2)
    p.add_argument("--budget-workers", type=int, default=3)
    p.add_argument("--proposal-count", default="auto")
    p.add_argument("--timeout-seconds", type=int, default=900)
    p.add_argument("--runner", choices=["codex", "mock"], default="codex")
    p.add_argument("--accept-run", type=Path, default=None)
    p.add_argument("--run-model", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    return p.parse_args()


def git_revision(repo: Path) -> str:
    try:
        return subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def source_files(putnam_root: Path) -> list[Path]:
    src = putnam_root / "lean4" / "src"
    if not src.is_dir():
        raise SystemExit(f"missing benchmark source directory: {src}")
    return sorted(src.glob("putnam_*.lean"))


def parse_task(path: Path) -> Task | None:
    text = path.read_text(encoding="utf-8")
    matches = list(re.finditer(r"\btheorem\s+(putnam_[A-Za-z0-9_]+)\b", text))
    if not matches:
        return None
    theorem = matches[-1].group(1)
    prefix = text[: matches[-1].start()]
    # Keep the source theorem exactly; the verifier uses the benchmark file as
    # the canonical statement and this field is only for prompts/receipts.
    statement = text[matches[-1].start() :].strip()
    before = text[: matches[-1].start()]
    docstrings = list(re.finditer(r"/--(.*?)-/", before, flags=re.S))
    if not docstrings:
        docstrings = list(re.finditer(r"/\*(?!\*)(.*?)\*/", before, flags=re.S))
    problem_text = docstrings[-1].group(1).strip() if docstrings else ""
    category = "with_answer" if re.search(r"^abbrev\s+\S+_solution\s*:", prefix, flags=re.M) else "no_answer"
    return Task(path.stem, str(path), theorem, statement, problem_text, category == "with_answer", category)


def select_tasks(args: argparse.Namespace) -> list[Task]:
    parsed = [t for p in source_files(args.putnam_root) if (t := parse_task(p))]
    requested = set(args.theorems)
    if requested:
        parsed = [t for t in parsed if t.theorem in requested or t.task_id in requested]
        missing = requested - {t.theorem for t in parsed} - {t.task_id for t in parsed}
        if missing:
            raise SystemExit(f"theorems not found: {', '.join(sorted(missing))}")
    if args.answer_track != "both":
        wrong_track = [t.theorem for t in parsed if t.category != args.answer_track]
        if wrong_track:
            raise SystemExit(
                "selected theorem(s) do not match --answer-track=%s: %s"
                % (args.answer_track, ", ".join(sorted(wrong_track)))
            )
    # Prefer a deterministic small no-answer set for an uncontaminated smoke
    # test. Explicit --theorems always wins over --limit.
    parsed.sort(key=lambda t: (t.has_answer, t.task_id))
    return parsed if requested else parsed[: max(0, args.limit)]


def theorem_digest(args: argparse.Namespace, task: Task) -> dict:
    candidates = []
    target_manifest = args.awesome_root / "Docs" / "Stage1_Targets_rev-5.6.json"
    if target_manifest.is_file():
        raw = target_manifest.read_text(encoding="utf-8")
        for needle in (task.theorem, task.task_id):
            if needle in raw:
                candidates.append({"source": str(target_manifest), "match": needle})
    # The theorem library does not claim to contain Putnam IDs. Search a small,
    # deterministic set of prose terms for reusable formalization patterns, but
    # never treat a text hit as proof credit.
    words = re.findall(r"[A-Za-z][A-Za-z0-9]{4,}", task.problem_text)
    terms = list(dict.fromkeys(words))[:6]
    pattern_matches = []
    search_root = args.awesome_root / "Formalizations" / "Lean"
    if search_root.is_dir() and terms:
        for term in terms:
            try:
                files = subprocess.check_output(
                    ["rg", "-l", "--glob", "!\.vendor/**", term, str(search_root)],
                    text=True,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                ).splitlines()[:3]
            except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
                files = []
            if files:
                pattern_matches.append({"term": term, "files": files})
    return {
        "query": task.theorem,
        "matches": candidates,
        "pattern_matches": pattern_matches,
        "policy": "retrieval_only; no theorem proof credit",
    }


def structural_decomposition(task: Task) -> dict:
    statement = task.statement
    obligations = []
    if "∀" in statement:
        obligations.append({"id": "O1", "goal": "introduce all universal hypotheses", "depends_on": []})
    if "∃" in statement:
        obligations.append({"id": "O2", "goal": "construct witnesses for every existential conclusion", "depends_on": ["O1"]})
    if "→" in statement or "->" in statement:
        obligations.append({"id": "O3", "goal": "split implications and retain exact assumptions", "depends_on": ["O1"]})
    obligations.append({"id": "O4", "goal": "normalize arithmetic/algebraic side conditions with checked Mathlib lemmas", "depends_on": [o["id"] for o in obligations] or []})
    obligations.append({"id": "O5", "goal": "compile the unchanged theorem statement with no sorry/admit/axiom", "depends_on": ["O4"]})
    return {"status": "structural_fallback", "task": task.theorem, "obligations": obligations}


def decomposition_prompt(task: Task, digest: dict) -> str:
    return f"""化辞：{task.theorem}，拆义务，不作证明。

行事：
原始声明（只读）：
```lean
{task.statement}
```
非形式化题面（只读）：
{task.problem_text or '(未提供)'}
检索摘要：{json.dumps(digest, ensure_ascii=False, sort_keys=True)}

只输出 JSON：{{\"obligations\":[{{\"id\":\"O1\",\"goal\":\"...\",\"depends_on\":[]}}]}}。
每项必须是可由 Lean 编译验证的局部义务；不得改题、不得输出证明正文、不得使用
`sorry`、`admit`、`axiom` 或外部 oracle。无可靠拆分时输出空 obligations。
"""


def parse_decomposition(raw: str, task: Task) -> dict:
    blocks = re.findall(r"```(?:json)?\s*\n(.*?)```", raw, flags=re.S | re.I)
    text = blocks[-1].strip() if blocks else raw.strip()
    try:
        value = json.loads(text)
        obligations = value.get("obligations")
        if not isinstance(obligations, list):
            raise ValueError("obligations is not a list")
        clean = []
        for idx, item in enumerate(obligations, 1):
            if not isinstance(item, dict) or not item.get("goal"):
                continue
            clean.append({"id": str(item.get("id") or f"O{idx}"), "goal": str(item["goal"]), "depends_on": list(item.get("depends_on") or [])})
        if clean:
            return {"status": "model", "task": task.theorem, "obligations": clean}
    except (ValueError, json.JSONDecodeError, TypeError):
        pass
    return structural_decomposition(task) | {"status": "fallback_after_invalid_model_plan"}


def chunqiu_prompt(
    task: Task,
    digest: dict,
    decomposition: dict,
    attempt: int,
    feedback: str = "",
    lean_workspace: Path | None = None,
    proposal: int | None = None,
) -> str:
    return f"""化辞：{task.theorem}，取定命题，作 Lean 证明，受内核验。

行事：
题目：{task.theorem}
答案轨：{'with_answer' if task.has_answer else 'no_answer'}
原始声明（只读）：
```lean
{task.statement}
```
检索摘要：{json.dumps(digest, ensure_ascii=False, sort_keys=True)}
拆义务：{json.dumps(decomposition, ensure_ascii=False, sort_keys=True)}
轮次：{attempt}
提案通道：{proposal or '(计划阶段)'}

上轮验证反馈：{feedback or '无；首轮作答。'}

Lean 工作区：{lean_workspace or '(未启动；只作计划)'}
可在该工作区内读取题目、写 scratch 文件并运行 `lake env lean`；不得把 scratch
或修改后的题目当作最终证据。最终只认下方 Lean body，再由独立验证器编译。

只输出一个可直接替换 benchmark 文件中最后 `sorry` 的 Lean term/tactic body。
不得使用 `sorry`、`admit`、`axiom`、`unsafe` 或外部 oracle；`by_contra!` 仅可在
其普通 Lean 语义下使用。不得修改命题、假设、类型、docstring 或导入。
若不能证明，输出 `NO_SOLUTION` 及一行具体阻塞原因；不得伪造通过。
"""


def run_codex(
    prompt: str,
    out_dir: Path,
    timeout: int,
    model: str,
    effort: str,
    workdir: Path | None = None,
    read_only: bool = False,
) -> str:
    prompt_file = out_dir / "prompt.md"
    prompt_file.write_text(prompt, encoding="utf-8")
    cmd = [
        "codex", "exec", "--ephemeral", "--skip-git-repo-check", "--cd", str(workdir or out_dir),
        "--model", model, "-c", f"model_reasoning_effort={effort}",
        "-s", "read-only" if read_only else "workspace-write",
        "--add-dir", str(out_dir),
        "-o", str(out_dir / "last_message.txt"), "-",
    ]
    started = time.monotonic()
    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        try:
            stdout, stderr = proc.communicate(prompt, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            os.killpg(proc.pid, signal.SIGTERM)
            stdout, stderr = proc.communicate()
            (out_dir / "runner.stdout").write_text(stdout or exc.stdout or "", encoding="utf-8")
            (out_dir / "runner.stderr").write_text((stderr or exc.stderr or "") + "\ntimeout", encoding="utf-8")
            (out_dir / "runner.meta.json").write_text(json.dumps({"cmd": cmd, "error": "runner_timeout"}, indent=2), encoding="utf-8")
            return "NO_SOLUTION\nrunner_timeout"
        proc = subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)
    except FileNotFoundError as exc:
        (out_dir / "runner.stderr").write_text(str(exc), encoding="utf-8")
        (out_dir / "runner.meta.json").write_text(json.dumps({"cmd": cmd, "error": "runner_unavailable"}, indent=2), encoding="utf-8")
        return "NO_SOLUTION\nrunner_unavailable"
    elapsed = time.monotonic() - started
    (out_dir / "runner.stdout").write_text(proc.stdout, encoding="utf-8")
    (out_dir / "runner.stderr").write_text(proc.stderr, encoding="utf-8")
    (out_dir / "runner.meta.json").write_text(json.dumps({"cmd": cmd, "returncode": proc.returncode, "seconds": elapsed}, indent=2), encoding="utf-8")
    if proc.returncode != 0:
        return "NO_SOLUTION\nrunner_exit=%d" % proc.returncode
    candidate = out_dir / "last_message.txt"
    return candidate.read_text(encoding="utf-8") if candidate.is_file() else proc.stdout


def run_model(
    prompt: str,
    out_dir: Path,
    timeout: int,
    model: str,
    effort: str,
    workdir: Path,
    runner: str,
    read_only: bool = False,
) -> str:
    if runner == "mock":
        if '只输出 JSON' in prompt:
            return '{"obligations": []}'
        return "NO_SOLUTION\nmock_runner"
    return run_codex(prompt, out_dir, timeout, model, effort, workdir=workdir, read_only=read_only)


def extract_body(raw: str) -> tuple[str | None, str]:
    text = raw.strip()
    if text.startswith("NO_SOLUTION"):
        return None, text
    blocks = re.findall(r"```(?:lean)?\s*\n(.*?)```", text, flags=re.S | re.I)
    body = blocks[-1].strip() if blocks else text
    if any(token in body for token in ("sorry", "admit", "axiom", "unsafe")):
        return None, "REJECTED_FORBIDDEN_TOKEN"
    # A body must be a tactic term; prose outside a code block is not accepted.
    if not (body.startswith("by") or body.startswith("exact") or body.startswith("fun")):
        return None, "REJECTED_NOT_LEAN_TERM"
    return body, "candidate"


def inject_body(source_text: str, theorem: str, body: str) -> str:
    match = re.search(r"\btheorem\s+" + re.escape(theorem) + r"\b", source_text)
    if not match:
        raise ValueError(f"theorem declaration not found: {theorem}")
    suffix = source_text[match.start() :]
    sorry_matches = list(re.finditer(r"\bsorry\b", suffix))
    if not sorry_matches:
        raise ValueError(f"theorem body has no sorry: {theorem}")
    # With-answer files contain a solution abbrev whose sorry must remain until
    # the benchmark's rewrite script expands the known answer. Replace only the
    # final sorry belonging to the theorem body.
    target = sorry_matches[-1]
    absolute = match.start() + target.start()
    return source_text[:absolute] + body + source_text[absolute + len(target.group(0)) :]


def extract_sorry_body(source_text: str, theorem: str, body: str) -> str:
    """Create a standalone theorem file while preserving the exact target type."""
    match = re.search(r"\btheorem\s+" + re.escape(theorem) + r"\b", source_text)
    if not match:
        raise ValueError(f"theorem declaration not found: {theorem}")
    prefix = source_text[:match.start()]
    theorem_text = source_text[match.start() :]
    theorem_text = inject_body(theorem_text, theorem, body)
    return prefix + theorem_text


def isolated_lean_copy(putnam_root: Path, destination: Path) -> Path:
    shutil.copytree(
        putnam_root / "lean4",
        destination,
        ignore=shutil.ignore_patterns(".git", ".lake", "solutions_replaced_new", "__pycache__"),
    )
    return destination


def accept_run(run_dir: Path, args: argparse.Namespace) -> int:
    run_dir = run_dir.resolve()
    manifest_path = run_dir / "manifest.json"
    if not manifest_path.is_file():
        raise SystemExit(f"run manifest not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    current_revision = git_revision(args.putnam_root)
    if manifest.get("putnam_revision") not in {current_revision, "unknown"}:
        raise SystemExit(
            "benchmark revision changed; rerun the same pinned checkout or create a new run "
            f"(run={manifest.get('putnam_revision')}, current={current_revision})"
        )
    master_dir = run_dir / "master_recheck"
    master_dir.mkdir(exist_ok=True)
    accepted = []
    rejected = []
    results = manifest.get("results", [])
    for item in manifest.get("tasks", []):
        task_id = item["task_id"]
        source = args.putnam_root / "lean4" / "src" / f"{task_id}.lean"
        task = parse_task(source) if source.is_file() else None
        if task is None or sha256_text(task.statement) != item.get("statement_sha256"):
            item["state"] = "[ ]"
            item["accepted_by_master"] = False
            rejected.append({"task_id": task_id, "reason": "statement_hash_mismatch_or_missing"})
            continue
        candidates = [r for r in results if r.get("task_id") == task_id and r.get("passed") and r.get("attempt_dir")]
        if not candidates:
            item["state"] = "[ ]"
            item["accepted_by_master"] = False
            rejected.append({"task_id": task_id, "reason": "no_worker_pass_receipt"})
            continue
        worker = candidates[-1]
        worker_dir = run_dir / worker["attempt_dir"]
        body_path = worker_dir / "candidate.body"
        if not body_path.is_file():
            item["state"] = "[ ]"
            item["accepted_by_master"] = False
            rejected.append({"task_id": task_id, "reason": "candidate_body_missing"})
            continue
        check_dir = master_dir / task_id
        check_dir.mkdir(exist_ok=True)
        body = body_path.read_text(encoding="utf-8")
        receipt = verify_candidate(args, task, body, check_dir)
        (check_dir / "master_receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
        if receipt.get("passed"):
            item["state"] = "[x]"
            item["accepted_by_master"] = True
            item["master_evidence"] = str((check_dir / "master_receipt.json").relative_to(run_dir))
            accepted.append(task_id)
        else:
            item["state"] = "[ ]"
            item["accepted_by_master"] = False
            rejected.append({"task_id": task_id, "reason": receipt.get("validation")})
    accepted_set = set(accepted)
    manifest["authoritative_state"] = "[x]" if len(accepted_set) == len(manifest.get("tasks", [])) else "[_]" if accepted_set else "[ ]"
    manifest["master_recheck"] = {"accepted": accepted, "rejected": rejected, "validator": "fresh isolated lake env lean"}
    score = manifest.setdefault("shadow_score", {})
    score["master_accepted"] = len(accepted)
    score["master_fraction"] = len(accepted) / len(manifest.get("tasks", [])) if manifest.get("tasks") else 0
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest["master_recheck"], ensure_ascii=False, indent=2))
    return 0


def route_and_estimator(args: argparse.Namespace) -> tuple[dict, dict]:
    proposal_count = (
        min(max(1, args.budget_workers), 3)
        if args.proposal_count == "auto"
        else max(1, int(args.proposal_count))
    )
    route = {
        "route_id": "ROUTE-LOCAL-PUTNAM-001",
        "selected_skill_path": [
            "awesome_theorems retrieval digest",
            "b3ehive compete coverage_union",
            "b3ehive execution worker_then_master",
            "chunqiu terse prompt rendering",
        ],
        "route_class": "high_reasoning_formal_proof",
        "model_class": "frontier_reasoning",
        "runner": args.runner,
        "model": os.getenv("CODEX_MODEL", "gpt-5.6-sol"),
        "reasoning_effort": os.getenv("CODEX_REASONING_EFFORT", "high"),
        "validator_strength": "strong_lean_kernel_check",
        "context_strategy": "statement_plus_retrieval_digest_plus_structural_obligations",
        "side_effect_class": "isolated_candidate_only",
        "fallback_route": ["retry_with_validator_feedback", "record_no_reward_and_pause"],
    }
    estimator = {
        "estimate_id": "EST-LOCAL-PUTNAM-001",
        "task_ref": "run",
        "skill": "b3ehive-compete-plus-execution",
        "input_signals": {
            "question_type": "coverage",
            "validator_strength": "strong",
            "budget_workers": args.budget_workers,
            "answer_track": args.answer_track,
        },
        "estimated_parameters": {
            "proposal_count": proposal_count,
            "choose_count": "all_valid",
            "retry_count": args.attempts,
            "route_class": "high_reasoning_formal_proof",
        },
        "hard_caps": {
            "worker_can_write_x": False,
            "max_diff_scope": "isolated_attempt_directory",
            "benchmark_checkout_mutation": False,
        },
        "rationale": [
            "coverage uses all-valid union rather than one lucky proposal",
            "kernel compilation is the acceptance validator",
            "master review remains separate from worker evidence",
        ],
    }
    return route, estimator


def verify_candidate(args: argparse.Namespace, task: Task, body: str, attempt_dir: Path) -> dict:
    # We validate syntax and theorem identity in an isolated copy. The upstream
    # source remains untouched. A full build is intentionally opt-in because it
    # may download the pinned Mathlib cache.
    work = attempt_dir / "lean_check"
    isolated_lean_copy(args.putnam_root, work)
    source = work / "src" / f"{task.task_id}.lean"
    text = source.read_text(encoding="utf-8")
    if not re.search(r"\btheorem\s+" + re.escape(task.theorem) + r"\b", text):
        return {"status": "[_]", "validation": "theorem_identity_mismatch", "passed": False}
    if not re.search(r"\bsorry\b", text[text.index(task.theorem) :]):
        return {"status": "[_]", "validation": "source_has_no_sorry", "passed": False}
    source.write_text(inject_body(text, task.theorem, body), encoding="utf-8")
    check_target = source
    rewrite = work / "scripts" / "rewrite_solutions.py"
    rewrite_stdout = ""
    rewrite_stderr = ""
    if task.has_answer:
        if not rewrite.is_file():
            return {"status": "[_]", "validation": "answer_rewrite_script_missing", "passed": False}
        rewrite_proc = subprocess.run(["python3", str(rewrite)], cwd=work, text=True, capture_output=True)
        rewrite_stdout, rewrite_stderr = rewrite_proc.stdout, rewrite_proc.stderr
        check_target = work / "solutions_replaced_new" / f"{task.task_id}_sol.lean"
        if rewrite_proc.returncode != 0 or not check_target.is_file():
            (attempt_dir / "rewrite.stdout").write_text(rewrite_stdout, encoding="utf-8")
            (attempt_dir / "rewrite.stderr").write_text(rewrite_stderr, encoding="utf-8")
            return {"status": "[_]", "validation": "answer_rewrite_failed", "passed": False}
    started = time.monotonic()
    try:
        proc = subprocess.run(["lake", "env", "lean", str(check_target)], cwd=work, text=True, capture_output=True, timeout=args.timeout_seconds)
        timed_out = False
    except FileNotFoundError as exc:
        (attempt_dir / "lean.stderr").write_text(str(exc), encoding="utf-8")
        return {"status": "[_]", "validation": "lean_unavailable", "passed": False}
    except subprocess.TimeoutExpired as exc:
        proc = subprocess.CompletedProcess([], 124, exc.stdout or "", exc.stderr or "timeout")
        timed_out = True
    elapsed = time.monotonic() - started
    (attempt_dir / "lean.stdout").write_text((rewrite_stdout or "") + (proc.stdout or ""), encoding="utf-8")
    (attempt_dir / "lean.stderr").write_text((rewrite_stderr or "") + (proc.stderr or ""), encoding="utf-8")
    passed = proc.returncode == 0 and not timed_out
    return {"status": "[_]", "validation": "lean_pass" if passed else "lean_fail", "passed": passed, "returncode": proc.returncode, "seconds": elapsed, "timed_out": timed_out, "checked_target": str(check_target)}


def main() -> int:
    args = parse_args()
    if args.run_model and args.dry_run:
        raise SystemExit("choose one: --dry-run or --run-model")
    tasks = select_tasks(args)
    if not tasks:
        raise SystemExit("no tasks selected")
    route, estimator = route_and_estimator(args)
    run_dir = args.out_root / now_id()
    (run_dir / "tasks").mkdir(parents=True)
    (run_dir / "prompts").mkdir()
    manifest = {
        "run_id": run_dir.name,
        "authoritative_state": "[_]",
        "putnam_revision": git_revision(args.putnam_root),
        "awesome_theorems_revision": git_revision(args.awesome_root),
        "b3ehive_revision": git_revision(args.b3ehive_root),
        "chunqiu_skill": str(Path.home() / ".codex" / "skills" / "chunqiu" / "SKILL.md"),
        "model": os.getenv("CODEX_MODEL", "gpt-5.6-sol"),
        "reasoning_effort": os.getenv("CODEX_REASONING_EFFORT", "high"),
        "runner": args.runner,
        "attempts": args.attempts,
        "budget_workers": args.budget_workers,
        "proposal_count": estimator["estimated_parameters"]["proposal_count"],
        "choose_count": "all_valid",
        "answer_track": args.answer_track,
        "master_only_acceptance": True,
        "selection_mode": "all_valid",
        "route_decision": route,
        "estimator_decision": estimator,
        "looper_log": {
            "log_id": "LLOG-LOCAL-PUTNAM-001",
            "grain": "task",
            "target_object": {"kind": "benchmark", "ref": "shadow-run", "desired_movement": "candidate proofs reach kernel-validated [_] evidence"},
            "instrument_set": {"skills": ["chunqiu", "b3ehive", "awesome_theorems"]},
            "instrument_object": {"kind": "skill_composition", "observed_effect": "planned", "change_authority": "evidence_only"},
        },
        "tasks": [],
    }
    for task in tasks:
        digest = theorem_digest(args, task)
        decomposition = structural_decomposition(task)
        prompt = chunqiu_prompt(task, digest, decomposition, 1)
        (run_dir / "tasks" / f"{task.task_id}.json").write_text(json.dumps({"task": asdict(task), "digest": digest, "decomposition": decomposition}, ensure_ascii=False, indent=2), encoding="utf-8")
        (run_dir / "prompts" / f"{task.task_id}.md").write_text(prompt, encoding="utf-8")
        manifest["tasks"].append({"task_id": task.task_id, "theorem": task.theorem, "track": task.category, "state": "[ ]", "statement_sha256": sha256_text(task.statement)})
    (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.dry_run or not args.run_model:
        print(run_dir)
        return 0
    results = []
    proposal_count = int(manifest["proposal_count"])
    for item in manifest["tasks"]:
        task = next(t for t in tasks if t.task_id == item["task_id"])
        task_record = json.loads((run_dir / "tasks" / f"{task.task_id}.json").read_text(encoding="utf-8"))
        task_dir = run_dir / "tasks" / task.task_id
        task_dir.mkdir()
        plan_dir = task_dir / "decomposition"
        plan_dir.mkdir()
        plan_prompt = decomposition_prompt(task, task_record["digest"])
        if args.run_model:
            plan_raw = run_model(plan_prompt, plan_dir, args.timeout_seconds, manifest["model"], manifest["reasoning_effort"], plan_dir, args.runner, read_only=True)
            decomposition = parse_decomposition(plan_raw, task)
            (plan_dir / "candidate.raw").write_text(plan_raw, encoding="utf-8")
        (plan_dir / "plan.json").write_text(json.dumps(decomposition, ensure_ascii=False, indent=2), encoding="utf-8")
        for proposal in range(1, proposal_count + 1):
            feedback = ""
            proposal_dir = task_dir / f"proposal_{proposal:03d}"
            proposal_dir.mkdir()
            for attempt in range(1, args.attempts + 1):
                attempt_dir = proposal_dir / f"attempt_{attempt:02d}"
                attempt_dir.mkdir()
                model_workspace = attempt_dir / "lean_workspace"
                isolated_lean_copy(args.putnam_root, model_workspace)
                prompt = chunqiu_prompt(task, task_record["digest"], decomposition, attempt, feedback, model_workspace, proposal)
                raw = run_model(prompt, attempt_dir, args.timeout_seconds, manifest["model"], manifest["reasoning_effort"], model_workspace, args.runner)
                body, extraction = extract_body(raw)
                (attempt_dir / "candidate.raw").write_text(raw, encoding="utf-8")
                result = {"task_id": task.task_id, "proposal": proposal, "attempt": attempt, "extraction": extraction, "candidate_sha256": sha256_text(body) if body else None}
                if body:
                    result.update(verify_candidate(args, task, body, attempt_dir))
                    (attempt_dir / "candidate.body").write_text(body, encoding="utf-8")
                else:
                    result.update({"status": "[_]", "validation": extraction, "passed": False})
                result["attempt_dir"] = str(attempt_dir.relative_to(run_dir))
                (attempt_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
                results.append(result)
                if result.get("passed"):
                    break
                feedback = result.get("validation", extraction)
        item["state"] = "[_]"
        item["accepted_by_master"] = False
    passed = {r["task_id"] for r in results if r.get("passed")}
    manifest["results"] = results
    manifest["shadow_score"] = {"solved": len(passed), "eligible": len(tasks), "fraction": len(passed) / len(tasks)}
    (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(run_dir)
    return 0


if __name__ == "__main__":
    cli = parse_args()
    if cli.accept_run:
        raise SystemExit(accept_run(cli.accept_run, cli))
    raise SystemExit(main())
