#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Backward-compatible PutnamBench entrypoint delegating to universal `b3e_prove.py`."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import b3e_prove  # noqa: E402


def main() -> int:
    # Map legacy `--putnam-root` flag transparently to `--bench-root` with `--benchmark putnam`
    argv = list(sys.argv[1:])
    mapped: list[str] = ["--benchmark", "putnam"]
    i = 0
    while i < len(argv):
        if argv[i] == "--putnam-root" and i + 1 < len(argv):
            mapped.extend(["--bench-root", argv[i + 1]])
            i += 2
        elif argv[i] == "--awesome-root" and i + 1 < len(argv):
            # Legacy retrieval disabled by default in clean b3e-math benchmark mode
            i += 2
        elif argv[i] == "--b3ehive-root" and i + 1 < len(argv):
            i += 2
        elif argv[i] == "--budget-workers" and i + 1 < len(argv):
            i += 2
        elif argv[i] == "--proposal-count" and i + 1 < len(argv):
            mapped.extend(["--lanes", "2" if argv[i + 1] == "auto" else argv[i + 1]])
            i += 2
        else:
            mapped.append(argv[i])
            i += 1
    return b3e_prove.main(mapped)


if __name__ == "__main__":
    raise SystemExit(main())
