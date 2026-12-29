#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Build ultra-compact Wave 4B surgical `edit_file`-ONLY closer shards from pristine 0-sorry `w4_cand.lean` drafts!

Each shard brief contains ONLY the exact prioritized Lean 4.33.1 error diagnostics + numbered error windows
for 5 tasks (<=10KB total!), splitting cleanly into:
  - Tier A (`1..8` compile errs, 0 sorrys): ultra-cheap `Gemini Neon (High)` surgical `edit_file` closer
  - Tier B (`>8` errs or `sorry`/broken proof): `Gemini Carbon (High)` deep surgical closer
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import b3e_patcher as patcher  # noqa: E402
import b3e_prove as bp  # noqa: E402
import b3e_repl_agent as ra  # noqa: E402
import run_putnam672_v34_sweep as sw  # noqa: E402


def inspect_task_draft(t: bp.MathTask, run_dir: Path) -> dict:
    tdir = run_dir / "tasks" / t.task_id
    w4c = tdir / "w4_cand.lean"
    cand = tdir / "candidate.lean"
    draft_path = w4c if w4c.is_file() else (cand if cand.is_file() else w4c)
    code = draft_path.read_text(encoding="utf-8") if draft_path.is_file() else ""
    sorrys = len(re.findall(r"\b(?:sorry|admit)\b", code)) if code else 999
    err_n = 999
    pri = ""
    snip = ""
    # Pick the freshest verify.json across all Wave 4 / 4B stages so diagnostics always match w4_cand.lean
    cand_vps = [
        vp for vp in (
            tdir / "W4_FLASH_CLOSER" / "precheck_verify.json",
            tdir / "W4_NEON_HIGH" / "verify.json",
            tdir / "W4_NEON_XHIGH" / "verify.json",
            tdir / "W4B_NEON_HIGH" / "verify.json",
            tdir / "W4B_NEON_XHIGH" / "verify.json",
            tdir / "W4B_CARBON_HIGH" / "verify.json",
            tdir / "W4C_CARBON_HIGH" / "verify.json",
        )
        if vp.is_file()
    ]
    cand_vps.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    for vp in cand_vps:
        try:
            vd = json.loads(vp.read_text(encoding="utf-8"))
            blob = ((vd.get("lean_stdout") or "") + "\n" + (vd.get("lean_stderr") or "")).strip()
            if vd.get("validation") == "lean_compile_fail":
                err_n = patcher.count_lean_errors(vd)
                pri = patcher.prioritize_errors_first(blob, 1800)
                snip = ra.format_code_around_errors(code, pri) if code else ""
            else:
                err_n = 99
                pri = f"VERIFIER_REJECTED ({vd.get('validation')}): {blob[:1000]}"
            break
        except Exception:
            pass
    return {
        "task": t, "draft_path": draft_path, "loc": len(code.splitlines()) if code else 0,
        "sorrys": sorrys, "err_n": err_n, "pri": pri, "snip": snip,
    }


def write_tier_shards(items: list[dict], run_dir: Path, out_dir: Path, prefix: str, shard_size: int, task_domains: dict[str, str], card_tag: str) -> list[dict]:
    manifest = []
    pitfall = bp.PITFALL_CARD_PATH.read_text(encoding="utf-8").strip()
    for i in range(0, len(items), shard_size):
        chunk = items[i : i + shard_size]
        sid = f"{prefix}_{i // shard_size + 1:02d}"
        doms = Counter(task_domains[x["task"].task_id] for x in chunk)
        top_dom = doms.most_common(1)[0][0]
        cards = []
        for dn in doms:
            cp = run_dir / "domain_api_cards" / f"{dn}_{card_tag}.md"
            if cp.is_file():
                cards.append(cp.read_text(encoding="utf-8").strip())
        lines = [
            f"# Wave 4B Surgical Closer `{sid}` ({len(chunk)} tasks | primary={top_dom})",
            "", pitfall, "",
        ]
        if cards:
            lines.append("\n\n".join(cards))
            lines.append("")
        for x in chunk:
            t = x["task"]
            dom = task_domains[t.task_id]
            band = sw.parse_putnam_difficulty(t)[0]
            lines.append(f"## Task `{t.task_id}` (Band {band} | `{dom}` | track=`{t.answer_track}` | errs={x['err_n']} | sorrys={x['sorrys']} | loc={x['loc']})")
            lines.append(f"- Edit existing proof in place: `{x['draft_path']}`")
            lines.append("### Source Statement (READ-ONLY, `-- <answer>` stripped)")
            lines.append(f"```lean\n{t.full_source.strip()}\n```")
            if x["pri"]:
                lines.append("### Exact Lean 4.33.1 Compiler Diagnostics")
                lines.append(f"```\n{x['pri']}\n```")
            if x["snip"]:
                lines.append("### Code Around Error Lines")
                lines.append(f"```lean\n{x['snip']}\n```")
            lines.append("")
        sp = out_dir / f"{sid}.md"
        sp.write_text("\n".join(lines), encoding="utf-8")
        manifest.append({
            "shard_id": sid, "tier": prefix, "path": str(sp), "count": len(chunk),
            "primary_domain": top_dom, "task_ids": [x["task"].task_id for x in chunk],
            "err_counts": {x["task"].task_id: x["err_n"] for x in chunk},
        })
    return manifest


def main() -> int:
    p = argparse.ArgumentParser(description="Build ultra-compact Wave 4B surgical closer shards")
    p.add_argument("--run-dir", type=Path, default=bp.ROOT / "runs" / "putnam672_v34_sweep")
    p.add_argument("--out-subdir", default="w4b_surgical_shards")
    p.add_argument("--card-tag", default="W4_FLASH_CLOSER_done")
    p.add_argument("--neon-shard-size", type=int, default=5)
    p.add_argument("--carbon-shard-size", type=int, default=4)
    p.add_argument("--err-split", type=int, default=7, help="<=err_split with 0 sorrys -> Neon High surgical; else Carbon High")
    p.add_argument("--slice-file", type=Path, default=None)
    args = p.parse_args()

    sel = argparse.Namespace(
        benchmark="putnam", bench_root=bp.ROOT / ".bench_sources" / "PutnamBench",
        answer_track="no_answer", only_placeholders=False, slice_file=args.slice_file, theorems=[], limit=0,
    )
    all_tasks = bp.select_tasks(sel)
    task_domains = {t.task_id: sw.classify_domain(t) for t in all_tasks}
    ordered = sw.order_clustered_easy_to_hard(all_tasks, task_domains, band_filter=None)
    unsolved = [t for t in ordered if not sw.is_task_solved(args.run_dir / "tasks" / t.task_id)[0]]

    inspected = [inspect_task_draft(t, args.run_dir) for t in unsolved]
    tier_neon = [x for x in inspected if x["sorrys"] == 0 and 1 <= x["err_n"] <= args.err_split]
    tier_carbon = [x for x in inspected if x not in tier_neon]

    out_dir = args.run_dir / args.out_subdir
    out_dir.mkdir(parents=True, exist_ok=True)
    m_neon = write_tier_shards(tier_neon, args.run_dir, out_dir, "neon_surg", args.neon_shard_size, task_domains, args.card_tag)
    m_carbon = write_tier_shards(tier_carbon, args.run_dir, out_dir, "carbon_deep", args.carbon_shard_size, task_domains, args.card_tag)
    full = {"unsolved_total": len(unsolved), "neon_count": len(tier_neon), "carbon_count": len(tier_carbon), "shards": m_neon + m_carbon}
    (out_dir / "shards_manifest.json").write_text(json.dumps(full, indent=2) + "\n", encoding="utf-8")
    print(f"Prepared {len(m_neon)} Neon surgical shards ({len(tier_neon)} tasks, <= {args.err_split} errs) + {len(m_carbon)} Carbon deep shards ({len(tier_carbon)} tasks) = {len(unsolved)} total")
    for s in full["shards"]:
        print(f"  {s['shard_id']:15s} n={s['count']} dom={s['primary_domain']:20s} bytes={Path(s['path']).stat().st_size:5d} errs={s['err_counts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
