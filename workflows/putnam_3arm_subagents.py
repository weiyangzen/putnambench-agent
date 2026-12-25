# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Antigravity `run_workflow` script for controlled single-family Neon / Carbon 3-arm PutnamBench evaluation.

Run via Antigravity `run_workflow(ScriptPath=..., Args={...})`.
Args:
  track: "neon" | "carbon"
  model: "Gemini Neon (XHigh)" | "Gemini Carbon (High)"
  arms: ["bare", "b3e_off", "b3e_x4s"]
  limit: int (e.g. 3 for smoke, 60 for full stratified slice)
  slice_file: path to slices/putnam_60_stratified.json
  bench_root: local PutnamBench source checkout path (read-only)
  verify_host: "sansha-56"
  remote_bench_lean_root: "/home/sansha-2/external/Github/PutnamBench/lean4"
  max_tokens_per_problem: int (default 350000)
"""

import json
import subprocess
import time
from pathlib import Path

ROOT = Path("/Users/wangweiyang/Github/putnambench-agent")
TRACK = args.get("track", "neon")
MODEL = args.get("model", "Gemini Neon (XHigh)" if TRACK == "neon" else "Gemini Carbon (High)")
ARMS = args.get("arms", ["bare", "b3e_off", "b3e_x4s"])
LIMIT = int(args.get("limit", 3))
SLICE_FILE = args.get("slice_file", str(ROOT / "slices" / "putnam_60_stratified.json"))
BENCH_ROOT = args.get("bench_root", str(ROOT / ".bench_sources" / "PutnamBench"))
VERIFY_HOST = args.get("verify_host", "sansha-56")
REMOTE_LEAN = args.get("remote_bench_lean_root", "/home/sansha-2/external/Github/PutnamBench/lean4")
ANSWER_TRACK = args.get("answer_track", "no_answer")
MAX_TOKENS = int(args.get("max_tokens_per_problem", 350_000))
RUN_TAG = args.get("run_tag", "putnam_smoke")

PROOF_SCHEMA = {
    "type": "object",
    "properties": {
        "lean_code": {"type": "string", "description": "Complete Lean 4 file preserving imports, theorem header, and _solution abbrev signature with zero sorry/admit/axiom/native_decide, OR empty string if unsolvable."},
        "next_md": {"type": "string", "description": "Optional <=10 line handoff note if unfinished."},
        "status": {"type": "string", "enum": ["candidate", "no_solution"]},
        "note": {"type": "string"},
    },
    "required": ["lean_code", "status"],
}


def verify_remote(source_file: str, cand_file: Path, theorem: str, out_json: Path) -> dict:
    p = subprocess.run(
        [
            "bash", str(ROOT / "scripts" / "b3e_verify.sh"),
            "--bench-lean-root", str(Path(BENCH_ROOT) / "lean4"),
            "--source-file", source_file,
            "--candidate-file", str(cand_file),
            "--theorem", theorem,
            "--out-json", str(out_json),
            "--timeout", "240",
            "--verify-host", VERIFY_HOST,
            "--remote-bench-lean-root", REMOTE_LEAN,
            "--answer-mode", ANSWER_TRACK,
        ],
        text=True,
        capture_output=True,
    )
    if out_json.is_file():
        return json.loads(out_json.read_text(encoding="utf-8"))
    return {"passed": False, "validation": f"verifier_error_rc_{p.returncode}"}


async def solve_one(run_dir: Path, arm: str, item: dict) -> dict:
    tid = item["task_id"]
    thm = item["theorem"]
    src_file = item["source_file"]
    tdir = run_dir / "tasks" / tid
    tdir.mkdir(parents=True, exist_ok=True)
    base_prompt = (run_dir / "prompts" / f"{tid}.md").read_text(encoding="utf-8")

    t0 = time.monotonic()
    max_rounds = 1 if arm == "bare" else 3
    feedback = ""
    next_md = ""
    rejected = []
    passed = False
    best_cand_rel = None
    attempts_used = 0
    total_toks = 0

    for r in range(1, max_rounds + 1):
        attempts_used = r
        stage = "single" if r == 1 else ("relay" if r == 2 else "tree")
        prompt = base_prompt
        if r > 1:
            prompt += (
                f"\n\n## Fresh-Session Continuation (Stage={stage}, Attempt={r})\n"
                f"Previous NEXT.md:\n{next_md or '(none)'}\n\n"
                f"Rejected strategies (DO NOT REPEAT): {json.dumps(rejected, ensure_ascii=False)}\n\n"
                f"Exact Lean verifier diagnostic:\n```\n{feedback[-2200:]}\n```\n"
                "Do NOT modify the theorem statement, imports, or _solution abbrev type. Return the full Lean 4 file in `lean_code`."
            )

        async def _call(scope):
            res = await agent(
                prompt,
                schema=PROOF_SCHEMA,
                role=f"{TRACK}/{arm}/{tid}/r{r}",
                type_name="self",
                model=MODEL,
            )
            return res, tokens_used(scope)

        try:
            res, tu = await with_budget(_call, max_tokens=MAX_TOKENS, max_agents=1, max_seconds=360)
            total_toks += int(tu.get("total_tokens", 0))
        except BudgetExceeded as e:
            feedback = f"budget_exceeded: {e}"
            rejected.append({"round": r, "stage": stage, "reason": "budget_exceeded"})
            break

        adir = tdir / f"attempt_{r:02d}_{stage}"
        adir.mkdir(parents=True, exist_ok=True)
        code = (res.get("lean_code") or "").strip()
        if res.get("status") != "candidate" or not code:
            feedback = res.get("note") or "no_solution"
            next_md = (res.get("next_md") or "")[:600]
            rejected.append({"round": r, "stage": stage, "reason": feedback[:120]})
            continue

        cand_path = adir / "candidate.lean"
        cand_path.write_text(code + "\n", encoding="utf-8")
        vrec = verify_remote(src_file, cand_path, thm, adir / "worker_verify.json")
        if vrec.get("passed"):
            passed = True
            best_cand_rel = str(cand_path.relative_to(run_dir))
            break
        feedback = str(vrec.get("lean_stderr") or vrec.get("validation") or "verify_failed")
        next_md = (res.get("next_md") or "")[:600]
        rejected.append({"round": r, "stage": stage, "reason": str(vrec.get("validation"))})

    item["state"] = "[_]" if passed else "[ ]"
    item["worker_passed"] = passed
    item["best_candidate"] = best_cand_rel
    item["attempts_used"] = attempts_used
    item["wall_seconds"] = round(time.monotonic() - t0, 3)
    item["tokens"] = total_toks
    item["cost_usd"] = 0.0
    return item


run_dirs = []
for arm in ARMS:
    phase(f"{TRACK} · {arm}")
    p = subprocess.run(
        [
            "python3", str(ROOT / "scripts" / "b3e_prove.py"),
            "--benchmark", "putnam",
            "--bench-root", BENCH_ROOT,
            "--slice-file", SLICE_FILE,
            "--limit", str(LIMIT),
            "--answer-track", ANSWER_TRACK,
            "--track", TRACK,
            "--arm", arm,
            "--runner", "subagent",
            "--model", MODEL,
            "--run-tag", RUN_TAG,
            "--dry-run",
        ],
        text=True,
        capture_output=True,
        check=True,
    )
    rdir = Path(p.stdout.strip().splitlines()[-1])
    mpath = rdir / "manifest.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    updated = await parallel(manifest["tasks"], lambda item, rd=rdir, a=arm: solve_one(rd, a, item))
    manifest["tasks"] = updated
    mpath.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Master-only independent dual-kernel recheck
    acc = subprocess.run(
        [
            "python3", str(ROOT / "scripts" / "b3e_prove.py"),
            "--accept-run", str(rdir),
            "--verify-host", VERIFY_HOST,
            "--remote-bench-lean-root", REMOTE_LEAN,
        ],
        text=True,
        capture_output=True,
        check=True,
    )
    log(f"[{TRACK}/{arm}] master_recheck={acc.stdout.strip()}")
    run_dirs.append(str(rdir))

phase("Grand Table")
out_table = ROOT / "runs" / f"GRAND_TABLE_{RUN_TAG}_{TRACK}.md"
gt = subprocess.run(
    [
        "python3", str(ROOT / "scripts" / "b3e_bench_table.py"),
        "--runs", *run_dirs,
        "--reference-track", f"putnam_{ANSWER_TRACK}",
        "--out", str(out_table),
        "--verify",
    ],
    text=True,
    capture_output=True,
    check=True,
)
log(gt.stdout)
print(json.dumps({"track": TRACK, "run_dirs": run_dirs, "grand_table": str(out_table)}, indent=2))
