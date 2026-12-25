#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Backfill exact token & USD cost accounting from Antigravity subagent transcripts
using official Google Gemini API Standard Paid Tier pricing (verified 2026-12-24
from https://ai.google.dev/gemini-api/docs/pricing).

Rates (USD per 1M tokens, Standard Paid Tier, unified 1M context):
  - gemini-4-neon   : input=$3.00, cache_read=$0.15, output(incl. thinking)=$15.00
  - gemini-4-carbon : input=$4.00, cache_read=$0.20, output(incl. thinking)=$20.00
  (Batch/Flex tier is 0.5x across all components.)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

OFFICIAL_RATES_USD_PER_1M = {
    "standard": {
        "neon": {"input": 3.00, "cache_read": 0.15, "output": 15.00},
        "carbon": {"input": 4.00, "cache_read": 0.20, "output": 20.00},
    },
    "batch": {
        "neon": {"input": 1.50, "cache_read": 0.075, "output": 7.50},
        "carbon": {"input": 2.00, "cache_read": 0.10, "output": 10.00},
    },
}


def detect_family(model_str: str, fallback_track: str) -> str:
    s = (model_str or fallback_track).lower()
    if "carbon" in s:
        return "carbon"
    if "neon" in s:
        return "neon"
    raise ValueError(f"Cannot infer Gemini 4 pricing family from model={model_str!r}, track={fallback_track!r}")


def parse_transcript_usage(transcript_path: Path, task_ids: list[str], fallback_track: str, tier: str) -> dict:
    total_in = 0
    total_cache = 0
    total_out = 0
    steps = 0
    model_seen = ""

    # Track active task as tool calls reference task IDs (for per-task attribution; shared init splits evenly)
    per_task = {tid: {"input": 0, "cache_read": 0, "output": 0} for tid in task_ids}
    shared = {"input": 0, "cache_read": 0, "output": 0}
    active_tid: str | None = None

    for line in transcript_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        # Update active task hint from tool calls / content
        blob = json.dumps(obj.get("tool_calls") or "") + " " + str(obj.get("content") or "")
        mentioned = [tid for tid in task_ids if tid in blob]
        if len(mentioned) == 1:
            active_tid = mentioned[0]
        elif len(mentioned) > 1:
            active_tid = None

        if obj.get("type") == "PLANNER_RESPONSE":
            steps += 1
            if obj.get("model"):
                model_seen = obj["model"]
            i_tok = int(obj.get("input_tokens") or 0)
            c_tok = int(obj.get("cache_read_tokens") or 0)
            o_tok = int(obj.get("output_tokens") or 0)
            total_in += i_tok
            total_cache += c_tok
            total_out += o_tok
            bucket = per_task[active_tid] if active_tid in per_task else shared
            bucket["input"] += i_tok
            bucket["cache_read"] += c_tok
            bucket["output"] += o_tok

    family = detect_family(model_seen, fallback_track)
    rates = OFFICIAL_RATES_USD_PER_1M[tier][family]

    def calc_cost(i_tok: float, c_tok: float, o_tok: float) -> float:
        return (i_tok * rates["input"] + c_tok * rates["cache_read"] + o_tok * rates["output"]) / 1_000_000.0

    n = max(1, len(task_ids))
    task_usage = {}
    for tid in task_ids:
        ti = per_task[tid]["input"] + shared["input"] / n
        tc = per_task[tid]["cache_read"] + shared["cache_read"] / n
        to = per_task[tid]["output"] + shared["output"] / n
        task_usage[tid] = {
            "input_tokens": int(round(ti)),
            "cache_read_tokens": int(round(tc)),
            "output_tokens": int(round(to)),
            "tokens": int(round(ti + tc + to)),
            "cost_usd": round(calc_cost(ti, tc, to), 6),
        }

    total_cost = calc_cost(total_in, total_cache, total_out)
    return {
        "pricing_source": f"ai.google.dev/gemini-api/docs/pricing (2026-12-24, {tier} tier)",
        "pricing_family": family,
        "model_reported": model_seen,
        "rates_usd_per_1m": rates,
        "planner_steps": steps,
        "total_input_tokens": total_in,
        "total_cache_read_tokens": total_cache,
        "total_output_tokens": total_out,
        "total_tokens": total_in + total_cache + total_out,
        "total_cost_usd": round(total_cost, 6),
        "cost_breakdown_usd": {
            "input": round(total_in * rates["input"] / 1_000_000.0, 6),
            "cache_read": round(total_cache * rates["cache_read"] / 1_000_000.0, 6),
            "output": round(total_out * rates["output"] / 1_000_000.0, 6),
        },
        "per_task": task_usage,
    }


def main() -> int:
    p = argparse.ArgumentParser(description="Backfill exact Gemini Neon/Carbon token & USD costs into b3e-math manifest")
    p.add_argument("--run-dir", type=Path, required=True)
    p.add_argument("--transcript", type=Path, nargs="+", required=True, help="One or more subagent transcript.jsonl files for this run")
    p.add_argument("--tier", choices=["standard", "batch"], default="standard")
    args = p.parse_args()

    mp = args.run_dir / "manifest.json"
    manifest = json.loads(mp.read_text(encoding="utf-8"))
    tids = [t["task_id"] for t in manifest.get("tasks", [])]

    agg_in = agg_cache = agg_out = agg_steps = 0
    agg_cost = 0.0
    model_seen = ""
    family = ""
    rates = {}
    per_task_acc = {tid: {"input_tokens": 0, "cache_read_tokens": 0, "output_tokens": 0, "tokens": 0, "cost_usd": 0.0} for tid in tids}

    for tp in args.transcript:
        # Determine which tasks belong to this shard transcript by scanning task ID mentions
        txt = tp.read_text(encoding="utf-8")
        shard_tids = [tid for tid in tids if tid in txt] or tids
        u = parse_transcript_usage(tp, shard_tids, manifest.get("model_track", ""), args.tier)
        agg_in += u["total_input_tokens"]
        agg_cache += u["total_cache_read_tokens"]
        agg_out += u["total_output_tokens"]
        agg_steps += u["planner_steps"]
        agg_cost += u["total_cost_usd"]
        model_seen = u["model_reported"] or model_seen
        family = u["pricing_family"]
        rates = u["rates_usd_per_1m"]
        for tid, tu in u["per_task"].items():
            for k in ("input_tokens", "cache_read_tokens", "output_tokens", "tokens"):
                per_task_acc[tid][k] += tu[k]
            per_task_acc[tid]["cost_usd"] = round(per_task_acc[tid]["cost_usd"] + tu["cost_usd"], 6)

    for item in manifest.get("tasks", []):
        tu = per_task_acc[item["task_id"]]
        item.update(tu)

    manifest["transcript_usage"] = {
        "pricing_source": f"ai.google.dev/gemini-api/docs/pricing (2026-12-24, {args.tier} tier)",
        "pricing_family": family,
        "model_reported": model_seen,
        "rates_usd_per_1m": rates,
        "shard_count": len(args.transcript),
        "planner_steps": agg_steps,
        "total_input_tokens": agg_in,
        "total_cache_read_tokens": agg_cache,
        "total_output_tokens": agg_out,
        "total_tokens": agg_in + agg_cache + agg_out,
        "total_cost_usd": round(agg_cost, 6),
        "cost_breakdown_usd": {
            "input": round(agg_in * rates["input"] / 1_000_000.0, 6),
            "cache_read": round(agg_cache * rates["cache_read"] / 1_000_000.0, 6),
            "output": round(agg_out * rates["output"] / 1_000_000.0, 6),
        },
    }
    manifest["transcript_paths"] = [str(tp) for tp in args.transcript]
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "run_id": manifest["run_id"],
        "shards": len(args.transcript),
        "model": model_seen,
        "in_tok": agg_in,
        "cache_tok": agg_cache,
        "out_tok": agg_out,
        "total_usd": round(agg_cost, 6),
        "mean_usd_per_prob": round(agg_cost / max(1, len(tids)), 4),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
