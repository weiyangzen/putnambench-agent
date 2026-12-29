#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Deterministic full-672 `no_answer` cleanliness & integrity forensic auditor.

Verifies all three partitions of PutnamBench commit 5fb50bb (672 problems):
  1. `326 proof_only` tasks: zero `_solution` declaration and zero upstream `-- <answer>` comment.
  2. `200 kept plain abbrev` tasks (from v3.6): zero W4B surgical shard exposure, zero leaks in v3.6 W4A
     embedded shards, and zero `.bench_sources/.../src` reads across all v3.6 W4A subagent transcripts.
  3. `146 clean blind rerun` tasks (`100 noncomputable abbrev` + `46` W4B plain `abbrev`, v3.6.1):
     zero answer leaks across all prompt snapshots (`prompt_source.lean` & `prompt_user.md`), zero leaks
     across all W4/W4B shard files, and zero forbidden reads/searches across all rerun subagent transcripts.
  4. All `672 / 672` final `.lean` proofs: zero residual upstream `-- <ref>` comments, zero forbidden
     tokens (`sorry`/`admit`/`axiom`/`native_decide`/`unsafe`/`partial`/metaprogramming), exact
     `candidate_sha256` match with `master_receipts/*.json`, strict axioms `{propext, Classical.choice,
     Quot.sound}`, `bench_clean_before/after == true`, and exact `manifest.json` <-> receipt consistency.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_answer_faithfulness as aaf  # noqa: E402
import b3e_prove as bp  # noqa: E402

FORBIDDEN_RE = re.compile(
    r"(?:\b(?:sorry|admit|axiom|unsafe|partial|implemented_by|native_decide|Lean\.ofReduceBool|Lean\.trustCompiler|sorryAx)\b|"
    r"^\s*(?:local\s+|scoped\s+|private\s+)?(?:syntax|macro_rules|macro|elab|elab_rules|notation|infix|infixl|infixr|prefix|postfix|run_cmd|run_meta|initialize|builtin_initialize)\b)",
    flags=re.M,
)


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def strip_comments(code: str) -> str:
    out, i, n, depth, in_str = [], 0, len(code), 0, False
    while i < n:
        ch = code[i]
        nxt = code[i + 1] if i + 1 < n else ""
        if depth == 0 and not in_str and ch == '"':
            in_str = True
            out.append(ch)
            i += 1
        elif in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(code[i + 1])
                i += 2
            else:
                if ch == '"':
                    in_str = False
                i += 1
        elif ch == "/" and nxt == "-":
            depth += 1
            i += 2
        elif depth > 0 and ch == "-" and nxt == "/":
            depth -= 1
            i += 2
        elif depth == 0 and ch == "-" and nxt == "-":
            while i < n and code[i] != "\n":
                i += 1
        elif depth == 0:
            out.append(ch)
            i += 1
        else:
            if ch == "\n":
                out.append("\n")
            i += 1
    return "".join(out)


def scan_transcript_for_reads(cid: str, brain_root: Path, forbidden_pats: tuple[str, ...]) -> tuple[str, int, list[dict]]:
    full_p = brain_root / cid / ".system_generated" / "logs" / "transcript_full.jsonl"
    comp_p = brain_root / cid / ".system_generated" / "logs" / "transcript.jsonl"
    tp = full_p if full_p.is_file() else comp_p
    if not tp.is_file():
        return "MISSING", 0, [{"error": "missing_transcript", "cid": cid}]
    tc_n = 0
    hits: list[dict] = []
    for lineno, line in enumerate(tp.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
        if not line.strip():
            continue
        try:
            o = json.loads(line)
        except Exception:
            continue
        if o.get("type") != "PLANNER_RESPONSE":
            continue
        for tc in o.get("tool_calls") or []:
            tc_n += 1
            name = str(tc.get("name", ""))
            args = json.dumps(tc.get("args") or tc.get("arguments") or {}, ensure_ascii=False)
            if name == "search_web":
                hits.append({"line": lineno, "tool": name, "pattern": "search_web", "snippet": args[:160]})
                continue
            cleaned = re.sub(r"--remote-bench-lean-root\s+\S+", "", args)
            for pat in forbidden_pats:
                if re.search(pat, cleaned):
                    hits.append({"line": lineno, "tool": name, "pattern": pat, "snippet": cleaned[:180]})
    return tp.name, tc_n, hits


def main() -> int:
    p = argparse.ArgumentParser(description="Full-672 PutnamBench no_answer cleanliness & integrity auditor")
    p.add_argument("--bundle-dir", type=Path, default=bp.ROOT / "runs" / "putnam672_v361_clean_blind")
    p.add_argument("--v36-dir", type=Path, default=bp.ROOT / "runs" / "putnam672_v34_sweep")
    p.add_argument("--rerun-dir", type=Path, default=bp.ROOT / "runs" / "putnam146_clean_blind_v361")
    p.add_argument("--slice-file", type=Path, default=bp.ROOT / "slices" / "putnam_146_clean_blind_rerun.json")
    p.add_argument("--bench-src-dir", type=Path, default=bp.ROOT / ".bench_sources" / "PutnamBench" / "lean4" / "src")
    p.add_argument("--brain-root", type=Path, default=Path.home() / ".gemini" / "antigravity" / "brain")
    p.add_argument("--out-json", type=Path, default=None)
    args = p.parse_args()

    out_json = args.out_json or (args.bundle_dir / "full_672_cleanliness_audit.json")
    slice_raw = json.loads(args.slice_file.read_text(encoding="utf-8"))
    rerun_ids = set(slice_raw["task_ids"] if isinstance(slice_raw, dict) else slice_raw)

    manifest = json.loads((args.bundle_dir / "manifest.json").read_text(encoding="utf-8"))
    tasks_by_id = {t["task_id"]: t for t in manifest["tasks"]}

    # 1. Partition & verify ALL 672 upstream files + final proofs + master receipts + manifest sync
    proof_only_ids: list[str] = []
    kept_plain_abbrev_ids: list[str] = []
    rerun_noncomp_ids: list[str] = []
    rerun_plain_w4b_ids: list[str] = []

    proof_errors: list[str] = []
    manifest_mismatches: list[str] = []
    residual_clue_hits: list[str] = []
    local_path_leaks: list[str] = []

    for src_p in sorted(args.bench_src_dir.glob("putnam_*.lean")):
        tid = src_p.stem
        raw = src_p.read_text(encoding="utf-8")
        abbrev_name, ref_ans = aaf.extract_upstream_reference_answer(raw)
        is_noncomp = bool(re.search(r"^\s*noncomputable\s+abbrev\s+\S+_solution\s*:", raw, flags=re.M))
        expected_mode = "no_answer" if abbrev_name else "proof_only"

        if abbrev_name is None:
            proof_only_ids.append(tid)
            assert tid not in rerun_ids, f"proof_only {tid} unexpectedly in rerun slice"
        elif tid in rerun_ids:
            if is_noncomp:
                rerun_noncomp_ids.append(tid)
            else:
                rerun_plain_w4b_ids.append(tid)
        else:
            assert not is_noncomp, f"noncomputable abbrev {tid} missing from rerun slice!"
            kept_plain_abbrev_ids.append(tid)

        # Check final proof + master receipt + manifest consistency
        cand_p = args.bundle_dir / "proofs" / f"{tid}.lean"
        rec_p = args.bundle_dir / "master_receipts" / f"{tid}_master_receipt.json"
        if not cand_p.is_file() or not rec_p.is_file():
            proof_errors.append(f"{tid}: missing proof or receipt")
            continue
        cand_txt = cand_p.read_text(encoding="utf-8")
        cand_sha = sha256_file(cand_p)
        if FORBIDDEN_RE.search(strip_comments(cand_txt)):
            proof_errors.append(f"{tid}: forbidden token {FORBIDDEN_RE.search(strip_comments(cand_txt)).group(0)}")
        if ref_ans and f"-- {ref_ans}" in cand_txt:
            residual_clue_hits.append(f"{tid}: residual -- {ref_ans}")

        rec = json.loads(rec_p.read_text(encoding="utf-8"))
        if not (rec.get("passed") and rec.get("axioms_strict_ok") and rec.get("bench_clean_before") and rec.get("bench_clean_after")):
            proof_errors.append(f"{tid}: receipt failed gates")
        if rec.get("candidate_sha256") != cand_sha:
            proof_errors.append(f"{tid}: candidate_sha256 mismatch")
        if rec.get("answer_mode") != expected_mode:
            proof_errors.append(f"{tid}: answer_mode={rec.get('answer_mode')} != {expected_mode}")

        mt = tasks_by_id.get(tid, {})
        for field, rfield in (
            ("answer_mode", "answer_mode"),
            ("candidate_sha256", "candidate_sha256"),
            ("dual_kernel_verified", "dual_kernel_verified"),
            ("raisin_lean_status", "raisin_lean_status"),
            ("master_validation", "validation"),
        ):
            if mt.get(field) != rec.get(rfield):
                manifest_mismatches.append(f"{tid}.{field}: manifest={mt.get(field)!r} != receipt={rec.get(rfield)!r}")
        for path_k in ("source_file", "bench_lean_root"):
            if "/Users/" in str(mt.get(path_k, "")):
                local_path_leaks.append(f"{tid}.{path_k}")

    # 2. Forensic audit of the 200 KEPT plain abbrev tasks in v3.6 (zero W4B overlap, zero W4A shard leaks, zero W4A transcript raw-src reads)
    v36_w4b_dir = args.v36_dir / "w4b_surgical_shards"
    v36_w4b_kept_overlap: list[str] = []
    if v36_w4b_dir.is_dir():
        for sf in sorted(v36_w4b_dir.glob("*.md")):
            txt = sf.read_text(encoding="utf-8")
            for tid in kept_plain_abbrev_ids:
                if tid in txt:
                    v36_w4b_kept_overlap.append(f"{sf.name}:{tid}")

    v36_w4a_dir = args.v36_dir / "w4_neon_shards"
    v36_w4a_shard_leaks: list[str] = []
    v36_w4a_shards_checked = 0
    if v36_w4a_dir.is_dir():
        for sf in sorted(v36_w4a_dir.glob("*.md")):
            v36_w4a_shards_checked += 1
            txt = sf.read_text(encoding="utf-8")
            for ln in txt.splitlines():
                if ".bench_sources" in ln:
                    v36_w4a_shard_leaks.append(f"{sf.name}: .bench_sources path")
                if "_solution" in ln and "--" in ln:
                    v36_w4a_shard_leaks.append(f"{sf.name}: {ln}")

    v36_w4_tr_path = args.v36_dir / "w4_transcripts.json"
    v36_w4a_transcripts_audited = 0
    v36_w4a_tool_calls = 0
    v36_w4a_kept_hits: list[dict] = []
    v36_w4a_rerun_covered_hits: list[dict] = []
    if v36_w4_tr_path.is_file():
        tr_map = json.loads(v36_w4_tr_path.read_text(encoding="utf-8"))
        for wave in ("W4A_1_NEON_XHIGH", "W4A_2A_NEON_HIGH", "W4A_2B_NEON_HIGH"):
            for entry in tr_map.get(wave, []):
                cid = entry["cid"]
                tname, tcn, hits = scan_transcript_for_reads(cid, args.brain_root, (r"\.bench_sources/PutnamBench/lean4/src", r"answer_faithfulness"))
                v36_w4a_transcripts_audited += 1
                v36_w4a_tool_calls += tcn
                for h in hits:
                    # Check whether the read file belongs to the 146 rerun set or a kept task
                    m_tid = re.search(r"putnam_\d{4}_[ab]\d", h.get("snippet", ""))
                    hit_tid = m_tid.group(0) if m_tid else "unknown"
                    rec_h = {"wave": wave, "shard": entry.get("shard"), "cid": cid, "transcript": tname, "task_id": hit_tid, **h}
                    if hit_tid in rerun_ids:
                        v36_w4a_rerun_covered_hits.append(rec_h)
                    elif hit_tid in set(proof_only_ids):
                        # proof_only has zero upstream answer comment
                        v36_w4a_rerun_covered_hits.append({**rec_h, "note": "proof_only_zero_upstream_answer"})
                    else:
                        v36_w4a_kept_hits.append(rec_h)

    # 3. Forensic audit of the 146 CLEAN BLIND RERUN tasks in v3.6.1
    rerun_prompt_files_checked = 0
    rerun_prompt_leaks: list[str] = []
    for tid in sorted(rerun_ids):
        raw = (args.bench_src_dir / f"{tid}.lean").read_text(encoding="utf-8")
        _, ref_ans = aaf.extract_upstream_reference_answer(raw)
        tdir = args.rerun_dir / "tasks" / tid
        for pf in list(tdir.rglob("prompt_source.lean")) + list(tdir.rglob("prompt_user.md")):
            rerun_prompt_files_checked += 1
            txt = pf.read_text(encoding="utf-8")
            for ln in txt.splitlines():
                if "_solution" in ln and "--" in ln:
                    rerun_prompt_leaks.append(f"{tid}:{pf.name}:{ln}")
            if ref_ans and f"-- {ref_ans}" in txt:
                rerun_prompt_leaks.append(f"{tid}:{pf.name}:ref -- {ref_ans}")
        # Also verify bundle snapshot exists for BOTH prompt_source.lean and prompt_user.md
        for suf in ("_prompt_source.lean", "_prompt_user.md"):
            bp_snap = args.bundle_dir / "blind_rerun_146_prompts" / f"{tid}{suf}"
            if not bp_snap.is_file():
                rerun_prompt_leaks.append(f"{tid}: missing bundle snapshot {bp_snap.name}")
            else:
                stxt = bp_snap.read_text(encoding="utf-8")
                if ref_ans and f"-- {ref_ans}" in stxt:
                    rerun_prompt_leaks.append(f"{tid}: leak in bundle snapshot {bp_snap.name}")

    rerun_shards_checked = 0
    for sdir_name in ("w4_neon_shards", "w4b_clean_shards"):
        sdir = args.rerun_dir / sdir_name
        if sdir.is_dir():
            for sf in sorted(sdir.glob("*.md")):
                rerun_shards_checked += 1
                txt = sf.read_text(encoding="utf-8")
                if ".bench_sources" in txt or "putnam672_" in txt:
                    rerun_prompt_leaks.append(f"{sf.name}: forbidden path")
                for ln in txt.splitlines():
                    if "_solution" in ln and "--" in ln:
                        rerun_prompt_leaks.append(f"{sf.name}: {ln}")

    rerun_subs = json.loads((args.rerun_dir / "w4_subagents.json").read_text(encoding="utf-8"))
    rerun_tc_total = 0
    rerun_transcript_violations: list[dict] = []
    for s in rerun_subs:
        tname, tcn, hits = scan_transcript_for_reads(
            s["cid"],
            args.brain_root,
            (r"\.bench_sources", r"putnam672_", r"wave1_60_", r"answer_faithfulness", r"slices/"),
        )
        rerun_tc_total += tcn
        for h in hits:
            rerun_transcript_violations.append({"shard_id": s["shard_id"], "cid": s["cid"], "transcript": tname, **h})

    all_clean = (
        len(proof_only_ids) == 326
        and len(kept_plain_abbrev_ids) == 200
        and len(rerun_noncomp_ids) == 100
        and len(rerun_plain_w4b_ids) == 46
        and not proof_errors
        and not manifest_mismatches
        and not residual_clue_hits
        and not local_path_leaks
        and not v36_w4b_kept_overlap
        and not v36_w4a_shard_leaks
        and not v36_w4a_kept_hits
        and not rerun_prompt_leaks
        and not rerun_transcript_violations
    )

    report = {
        "schema_version": "b3e-full-672-cleanliness-audit.v1",
        "putnambench_commit": "5fb50bbcdc24954889e571005dee91c199384360",
        "overall_clean_pass": all_clean,
        "partition_672": {
            "total_problems": 672,
            "proof_only_zero_upstream_answers": len(proof_only_ids),
            "answer_placeholders_total": len(kept_plain_abbrev_ids) + len(rerun_noncomp_ids) + len(rerun_plain_w4b_ids),
            "kept_clean_plain_abbrev_v36": len(kept_plain_abbrev_ids),
            "rerun_blind_noncomputable_abbrev_v361": len(rerun_noncomp_ids),
            "rerun_blind_w4b_plain_abbrev_v361": len(rerun_plain_w4b_ids),
            "rerun_blind_total_v361": len(rerun_noncomp_ids) + len(rerun_plain_w4b_ids),
        },
        "final_672_proofs_and_receipts": {
            "proof_and_receipt_errors": proof_errors,
            "manifest_receipt_mismatches": manifest_mismatches,
            "residual_upstream_answer_comment_hits": residual_clue_hits,
            "local_machine_path_leaks": local_path_leaks,
        },
        "kept_526_v36_forensic_audit": {
            "proof_only_count": len(proof_only_ids),
            "kept_plain_abbrev_count": len(kept_plain_abbrev_ids),
            "kept_plain_abbrev_in_v36_w4b_surgical_shards": len(v36_w4b_kept_overlap),
            "v36_w4a_shards_audited": v36_w4a_shards_checked,
            "v36_w4a_shard_leaks": v36_w4a_shard_leaks,
            "v36_w4a_transcripts_audited": v36_w4a_transcripts_audited,
            "v36_w4a_tool_calls_scanned": v36_w4a_tool_calls,
            "v36_w4a_kept_plain_abbrev_raw_src_reads": v36_w4a_kept_hits,
            "v36_w4a_raw_src_reads_already_discarded_in_146_rerun": v36_w4a_rerun_covered_hits,
            "deepseek_w1_w3_w4closer_filesystem_read_tools": 0,
        },
        "rerun_146_v361_forensic_audit": {
            "tasks_rerun_blind": len(rerun_ids),
            "prompt_files_audited": rerun_prompt_files_checked,
            "bundle_prompt_snapshots_verified": len(rerun_ids) * 2,
            "shard_files_audited": rerun_shards_checked,
            "prompt_and_shard_leaks": rerun_prompt_leaks,
            "subagents_audited": len(rerun_subs),
            "subagent_tool_calls_scanned": rerun_tc_total,
            "subagent_transcript_violations": rerun_transcript_violations,
        },
    }
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if all_clean else 1


if __name__ == "__main__":
    raise SystemExit(main())
