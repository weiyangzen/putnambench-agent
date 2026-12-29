#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Generate pre-clustered Easy->Hard Wave 4 shard briefs for massive parallel Gemini Neon/Carbon fan-out."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import b3e_prove as bp  # noqa: E402
import run_putnam672_v34_sweep as sw  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description="Build Wave 4 domain-clustered shard briefs")
    p.add_argument("--run-dir", type=Path, default=bp.ROOT / "runs" / "putnam672_v34_sweep")
    p.add_argument("--out-subdir", default="w4_neon_shards")
    p.add_argument("--num-shards", type=int, default=48)
    p.add_argument("--card-tag", default="W3_offpeak_end")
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

    out_dir = args.run_dir / args.out_subdir
    out_dir.mkdir(parents=True, exist_ok=True)
    pitfall = bp.PITFALL_CARD_PATH.read_text(encoding="utf-8").strip()
    x4s = bp.X4S_PRIOR_PATH.read_text(encoding="utf-8").strip()

    n_shards = min(args.num_shards, max(1, len(unsolved)))
    shards: list[list[bp.MathTask]] = []
    # Contiguous slices keep domain & easy->hard locality intact!
    base_sz = len(unsolved) // n_shards
    rem = len(unsolved) % n_shards
    idx = 0
    for i in range(n_shards):
        sz = base_sz + (1 if i < rem else 0)
        shards.append(unsolved[idx : idx + sz])
        idx += sz

    manifest = []
    for s_idx, group in enumerate(shards, start=1):
        doms = Counter(task_domains[t.task_id] for t in group)
        bands = Counter(sw.parse_putnam_difficulty(t)[0] for t in group)
        top_dom = doms.most_common(1)[0][0]
        # Load latest domain API card(s)
        card_texts = []
        for dom_name in doms:
            cp = args.run_dir / "domain_api_cards" / f"{dom_name}_{args.card_tag}.md"
            if cp.is_file():
                card_texts.append(cp.read_text(encoding="utf-8").strip())

        lines = [
            f"# Wave 4 Shard {s_idx:02d}/{n_shards:02d} ({len(group)} tasks | primary={top_dom} | bands={dict(bands)})",
            "",
            pitfall,
            "",
        ]
        if card_texts:
            lines.append("\n\n".join(card_texts))
            lines.append("")
        if max(bands.keys()) >= 2:
            lines.append(x4s)
            lines.append("")

        for t in group:
            tdir = args.run_dir / "tasks" / t.task_id
            dom = task_domains[t.task_id]
            band = sw.parse_putnam_difficulty(t)[0]
            cand_p = tdir / "candidate.lean"
            next_p = tdir / "NEXT.md"
            lines.append(f"## Task `{t.task_id}` (Band {band} | `{dom}` | track=`{t.answer_track}`)")
            lines.append(f"- Write candidate to: `{tdir}/w4_cand.lean`")
            lines.append("### Source Statement (READ-ONLY)")
            lines.append(f"```lean\n{t.full_source.strip()}\n```")
            if next_p.is_file():
                lines.append("### Prior Handoff (`NEXT.md`)")
                lines.append(next_p.read_text(encoding="utf-8").strip()[:600])
            if cand_p.is_file():
                ctxt = cand_p.read_text(encoding="utf-8").strip()
                c_loc = len(ctxt.splitlines())
                sr_cnt = len(re.findall(r"\b(?:sorry|admit)\b", ctxt))
                if c_loc <= 130 and sr_cnt <= 3:
                    lines.append(f"### Existing Compiling Draft/Skeleton (`candidate.lean`, {c_loc} LOC, {sr_cnt} sorrys — patch leaves or replace if dead-end)")
                    lines.append(f"```lean\n{ctxt}\n```")
                else:
                    lines.append(f"- Existing `candidate.lean` ({c_loc} LOC, {sr_cnt} sorrys) at `{cand_p}` (read only if useful; rewriting cleanly is often faster).")
            lines.append("")

        shard_path = out_dir / f"shard_{s_idx:02d}.md"
        shard_path.write_text("\n".join(lines), encoding="utf-8")
        manifest.append({
            "shard_id": f"shard_{s_idx:02d}",
            "path": str(shard_path),
            "count": len(group),
            "primary_domain": top_dom,
            "bands": dict(bands),
            "task_ids": [t.task_id for t in group],
        })

    (out_dir / "shards_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Prepared {len(manifest)} shards covering {len(unsolved)} unsolved tasks in {out_dir}")
    for m in manifest[:6]:
        print(f"  {m['shard_id']}: {m['count']} tasks, dom={m['primary_domain']}, bands={m['bands']}")
    print("  ...")
    for m in manifest[-4:]:
        print(f"  {m['shard_id']}: {m['count']} tasks, dom={m['primary_domain']}, bands={m['bands']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
