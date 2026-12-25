#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Initialize the unified `runs/putnam672_hybrid` full-672 PutnamBench `no_answer` campaign.

1. Discovers all 672 PutnamBench `no_answer` tasks (346 answer-placeholder + 326 proof-only)
   with `-- <answer>` clue comments strictly stripped before prover prompt generation.
2. Seeds already Master-verified `[x]` solutions from Wave 1 runs in priority order
   (`dsflash_b3e_off` -> `dsflash_b3e_x4s` -> `neon_b3e_x4s` -> `neon_b3e_off` -> `carbon_b3e_off` -> `neon_bare` -> `carbon_bare` -> `dsflash_bare`)
   preserving exact source provenance, candidate.lean, master_recheck receipts, and cost attribution.
3. For the remaining Wave 1 near-compiling `[ ]` problems, imports the candidate.lean + NEXT.md
   with fewest Lean errors (defaulting to `neon_b3e_x4s` / `neon_b3e_off` / `carbon_b3e_off`) into
   `runs/putnam672_hybrid/tasks/<tid>/` so Tier-3 `DeepSeek-Flash` patcher can immediately close them.
4. Partitions the remaining 612 tasks into 6 clean batches (`B1..B6`, 102 tasks each) saved at
   `runs/putnam672_hybrid/batches.json` for pipelined Tier 1 -> Tier 2 -> Tier 3 -> Tier 4 execution.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import b3e_prove as bp  # noqa: E402

WAVE1_PRIORITY = [
    ("deepseek_b3e_off", "wave1_60_dsflash_b3e_off"),
    ("deepseek_b3e_x4s", "wave1_60_dsflash_b3e_x4s"),
    ("deepseek_bare", "wave1_60_dsflash_bare"),
    ("neon_b3e_x4s", "wave1_60_neon_b3e_x4s"),
    ("neon_b3e_off", "wave1_60_neon_b3e_off"),
    ("carbon_b3e_off", "wave1_60_carbon_b3e_off"),
    ("neon_bare", "wave1_60_neon_bare"),
    ("carbon_bare", "wave1_60_carbon_bare"),
]

DRAFT_PRIORITY = [
    ("neon_b3e_x4s", "wave1_60_neon_b3e_x4s"),
    ("neon_b3e_off", "wave1_60_neon_b3e_off"),
    ("carbon_b3e_off", "wave1_60_carbon_b3e_off"),
]


def main() -> int:
    bench_root = ROOT / ".bench_sources" / "PutnamBench"
    lean_root = bench_root / "lean4"
    out_dir = ROOT / "runs" / "putnam672_hybrid"
    (out_dir / "prompts_off").mkdir(parents=True, exist_ok=True)
    (out_dir / "prompts_x4s").mkdir(parents=True, exist_ok=True)
    (out_dir / "tasks").mkdir(parents=True, exist_ok=True)
    (out_dir / "master_recheck").mkdir(parents=True, exist_ok=True)

    # Load all Wave 1 manifests
    w1_manifests = {}
    for label, rname in WAVE1_PRIORITY:
        mp = ROOT / "runs" / rname / "manifest.json"
        if mp.is_file():
            d = json.loads(mp.read_text(encoding="utf-8"))
            w1_manifests[label] = (ROOT / "runs" / rname, {t["task_id"]: t for t in d.get("tasks", [])})

    sl60 = set(json.loads((ROOT / "slices" / "putnam_60_stratified.json").read_text())["task_ids"])
    src_files = sorted((lean_root / "src").glob("putnam_*.lean"))
    assert len(src_files) == 672, f"Expected 672 PutnamBench files, got {len(src_files)}"

    manifest_tasks = []
    seeded_x = 0
    seeded_drafts = 0
    rem612 = []

    for sf in src_files:
        task = bp.parse_lean_task(sf, "putnam", lean_root, "no_answer")
        assert task is not None, f"Failed to parse {sf}"
        tid = task.task_id
        if tid not in sl60:
            rem612.append(tid)

        # Write both zero-clue prompt variants (off and x4s)
        p_off, _ = bp.build_prompt(task, "b3e_off", "single", 1)
        p_x4s, oh_x4s = bp.build_prompt(task, "b3e_x4s", "single", 1)
        (out_dir / "prompts_off" / f"{tid}.md").write_text(p_off, encoding="utf-8")
        (out_dir / "prompts_x4s" / f"{tid}.md").write_text(p_x4s, encoding="utf-8")

        tdir = out_dir / "tasks" / tid
        tdir.mkdir(parents=True, exist_ok=True)

        entry = {
            "task_id": tid,
            "theorem": task.theorem,
            "benchmark": "putnam",
            "track": task.answer_track,
            "source_file": task.source_file,
            "bench_lean_root": task.bench_lean_root,
            "statement_sha256": bp.sha256_text(task.statement),
            "wave": "wave1_60" if tid in sl60 else "wave2_612",
            "state": "[ ]",
            "accepted_by_master": False,
            "dual_kernel_verified": False,
            "solved_by_tier": None,
            "cost_usd": 0.0,
        }

        # Check if already Master-accepted in Wave 1 (cheapest-first priority!)
        winner = None
        for label, _ in WAVE1_PRIORITY:
            if label not in w1_manifests:
                continue
            rdir, tmap = w1_manifests[label]
            trec = tmap.get(tid)
            if trec and trec.get("accepted_by_master"):
                cand_rel = trec.get("best_candidate") or f"tasks/{tid}/candidate.lean"
                cand_src = rdir / cand_rel
                if cand_src.is_file():
                    winner = (label, rdir, trec, cand_src)
                    break

        if winner:
            label, rdir, trec, cand_src = winner
            shutil.copy2(cand_src, tdir / "candidate.lean")
            mr_src = rdir / "master_recheck" / f"{tid}_master_receipt.json"
            if mr_src.is_file():
                shutil.copy2(mr_src, out_dir / "master_recheck" / f"{tid}_master_receipt.json")
                entry["master_evidence"] = f"master_recheck/{tid}_master_receipt.json"
            entry.update({
                "state": "[x]",
                "accepted_by_master": True,
                "dual_kernel_verified": bool(trec.get("dual_kernel_verified")),
                "raisin_lean_status": trec.get("raisin_lean_status"),
                "best_candidate": f"tasks/{tid}/candidate.lean",
                "solved_by_tier": f"wave1:{label}",
                "cost_usd": float(trec.get("cost_usd") or 0.0),
                "tokens": int(trec.get("tokens") or 0),
            })
            seeded_x += 1
        elif tid in sl60:
            # Copy best near-compiling draft + NEXT.md for immediate Tier-3 patcher
            for label, _ in DRAFT_PRIORITY:
                if label not in w1_manifests:
                    continue
                rdir, tmap = w1_manifests[label]
                cand_src = rdir / "tasks" / tid / "candidate.lean"
                if cand_src.is_file():
                    shutil.copy2(cand_src, tdir / "candidate.lean")
                    nm = rdir / "tasks" / tid / "NEXT.md"
                    if nm.is_file():
                        shutil.copy2(nm, tdir / "NEXT.md")
                    # Also save backup alternate draft if present
                    entry["seed_draft_from"] = label
                    entry["best_candidate"] = f"tasks/{tid}/candidate.lean"
                    seeded_drafts += 1
                    break
            # Save all alternate Wave-1 drafts for Tier-3/4 fallback
            alt_dir = tdir / "wave1_drafts"
            alt_dir.mkdir(exist_ok=True)
            for label, _ in DRAFT_PRIORITY:
                if label not in w1_manifests:
                    continue
                rdir, _ = w1_manifests[label]
                cs = rdir / "tasks" / tid / "candidate.lean"
                if cs.is_file():
                    shutil.copy2(cs, alt_dir / f"{label}.lean")
                ns = rdir / "tasks" / tid / "NEXT.md"
                if ns.is_file():
                    shutil.copy2(ns, alt_dir / f"{label}_NEXT.md")

        manifest_tasks.append(entry)

    # Create 6 balanced striped batches of 102 tasks each for Wave 2 (rem612)
    batches = {f"B{i+1}": rem612[i::6] for i in range(6)}
    (out_dir / "batches.json").write_text(json.dumps(batches, indent=2) + "\n", encoding="utf-8")
    for bname, btids in batches.items():
        sl_p = ROOT / "slices" / f"putnam_w2_{bname}.json"
        sl_p.write_text(json.dumps({
            "schema_version": "b3e-slice.v1",
            "benchmark": "putnam",
            "batch": bname,
            "count": len(btids),
            "task_ids": btids,
        }, indent=2) + "\n", encoding="utf-8")

    manifest = {
        "schema_version": "b3e-math-run.v1",
        "run_id": "putnam672_hybrid",
        "authoritative_state": "[_]",
        "benchmark": "putnam",
        "benchmark_revision": "5fb50bbcdc24954889e571005dee91c199384360",
        "lean_toolchain": "leanprover/lean4:v4.33.1",
        "mathlib_revision": "0df444a360eaa60ab8c11dca51a86af692955474",
        "answer_track": "no_answer",
        "model_track": "hybrid_dsflash_neon_carbon",
        "arm": "b3e_hybrid_off_x4s",
        "runner": "hybrid_cascade",
        "model": "deepseek/deepseek-flash -> gemini-4-neon-xhigh -> gemini-4-carbon-high",
        "effort": "tiered",
        "prove_law_sha256": bp.sha256_text(bp.PROVE_LAW_PATH.read_text(encoding="utf-8")),
        "x4s_prior_enabled": True,
        "x4s_prior_sha256": bp.sha256_text(bp.X4S_PRIOR_PATH.read_text(encoding="utf-8")),
        "prompt_overhead_tokens": oh_x4s,
        "harness_loc": bp.harness_loc(),
        "master_only_acceptance": True,
        "retrieval_enabled": False,
        "tasks": manifest_tasks,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Initialized {out_dir}: total=672, seeded_[x]={seeded_x}/60, seeded_drafts={seeded_drafts}/12, wave2_batches=6x102")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
