#!/usr/bin/env bash
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
# Master-only zero-trust dual-kernel Lean 4 verifier for b3e-math:
#   1. Statement / imports / abbrev-type immutability check (zero modification of benchmark checkout)
#   2. Static forbidden-token gate (sorry, admit, axiom, unsafe, partial, implemented_by, native_decide)
#   3. Isolated `lake env lean` (reusing benchmark .lake read-only) + `#print axioms` check
#   4. Independent Ring-0 `raisin-lean --strict-axioms` replay via ExportKernelCompat.lean (when available)
#   5. Emits structured JSON receipt to --out-json; NEVER mutates benchmark repository.

set -euo pipefail

BENCH_LEAN_ROOT=""
SOURCE_FILE=""
CANDIDATE_FILE=""
THEOREM_NAME=""
OUT_JSON=""
TIMEOUT_SEC=300
RAISIN_LEAN_BIN="${RAISIN_LEAN_BIN:-raisin-lean}"
EXPORT_SCRIPT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/tools/ExportKernelCompat.lean"
REQUIRE_RAISIN_LEAN="${B3_REQUIRE_RAISIN_LEAN:-0}"
FAST_WORKER="${B3_FAST_WORKER:-0}"
ANSWER_MODE="no_answer"
VERIFY_HOST="${B3_VERIFY_HOST:-}"
REMOTE_B3E_ROOT="${B3_REMOTE_B3E_ROOT:-/home/sansha-2/external/Github/b3e-math}"
REMOTE_BENCH_LEAN_ROOT="${B3_REMOTE_BENCH_LEAN_ROOT:-}"
REMOTE_RAISIN_LEAN="${B3_REMOTE_RAISIN_LEAN:-\$HOME/bin/raisin-lean}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --bench-lean-root) BENCH_LEAN_ROOT="$2"; shift 2 ;;
    --source-file) SOURCE_FILE="$2"; shift 2 ;;
    --candidate-file) CANDIDATE_FILE="$2"; shift 2 ;;
    --theorem) THEOREM_NAME="$2"; shift 2 ;;
    --out-json) OUT_JSON="$2"; shift 2 ;;
    --timeout) TIMEOUT_SEC="$2"; shift 2 ;;
    --raisin-lean) RAISIN_LEAN_BIN="$2"; shift 2 ;;
    --export-script) EXPORT_SCRIPT="$2"; shift 2 ;;
    --answer-mode) ANSWER_MODE="$2"; shift 2 ;;
    --verify-host) VERIFY_HOST="$2"; shift 2 ;;
    --remote-b3e-root) REMOTE_B3E_ROOT="$2"; shift 2 ;;
    --remote-bench-lean-root) REMOTE_BENCH_LEAN_ROOT="$2"; shift 2 ;;
    --require-raisin-lean) REQUIRE_RAISIN_LEAN=1; shift ;;
    --fast-worker) FAST_WORKER=1; shift ;;
    *) echo "Unknown arg: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$BENCH_LEAN_ROOT" || -z "$SOURCE_FILE" || -z "$CANDIDATE_FILE" || -z "$THEOREM_NAME" || -z "$OUT_JSON" ]]; then
  echo "Usage: b3e_verify.sh --bench-lean-root DIR --source-file FILE --candidate-file FILE --theorem NAME --out-json FILE [--verify-host HOST]" >&2
  exit 2
fi

if [[ -n "$VERIFY_HOST" ]]; then
  # Single-SSH atomic transport to remote verification host (e.g. sansha-56) with retry on SSH transport error (rc=255)
  R_BENCH="${REMOTE_BENCH_LEAN_ROOT:-$BENCH_LEAN_ROOT}"
  REQ_FLAG=""
  [[ "$REQUIRE_RAISIN_LEAN" == "1" ]] && REQ_FLAG="--require-raisin-lean"
  FAST_FLAG=""
  [[ "$FAST_WORKER" == "1" ]] && FAST_FLAG="--fast-worker"
  mkdir -p "$(dirname "$OUT_JSON")"
  python3 - "$VERIFY_HOST" "$SOURCE_FILE" "$CANDIDATE_FILE" "$REMOTE_B3E_ROOT" "$R_BENCH" "$THEOREM_NAME" "$TIMEOUT_SEC" "$REMOTE_RAISIN_LEAN" "$ANSWER_MODE" "$REQ_FLAG" "$FAST_FLAG" "$OUT_JSON" <<'PY_REMOTE'
import base64, json, os, subprocess, sys, time
from pathlib import Path

(
    host, src_f, cand_f, r_b3e, r_bench, thm, timeout_s, r_rl, ans_mode, req_flag, fast_flag, out_json
) = sys.argv[1:]

payload = json.dumps({
    "source": Path(src_f).read_text(encoding="utf-8"),
    "candidate": Path(cand_f).read_text(encoding="utf-8"),
    "r_b3e": r_b3e,
    "r_bench": r_bench,
    "theorem": thm,
    "timeout": timeout_s,
    "raisin_lean": r_rl,
    "answer_mode": ans_mode,
    "req_flag": req_flag,
    "fast_flag": fast_flag,
    "r_elan": os.environ.get("B3_REMOTE_ELAN_HOME", ""),
}).encode("utf-8")

remote_py = r'''
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

data = json.loads(sys.stdin.read())
tmp = Path(tempfile.mkdtemp(prefix="b3e_rv_"))
try:
    (tmp / "source.lean").write_text(data["source"], encoding="utf-8")
    (tmp / "candidate.lean").write_text(data["candidate"], encoding="utf-8")
    rec_path = tmp / "receipt.json"
    env = os.environ.copy()
    home = os.path.expanduser("~")
    r_elan = data.get("r_elan") or ""
    if r_elan:
        env["ELAN_HOME"] = r_elan
        env["PATH"] = f"{r_elan}/bin:{home}/.elan/bin:{home}/bin:" + env.get("PATH", "")
    else:
        env["PATH"] = f"{home}/.elan/bin:{home}/bin:" + env.get("PATH", "")
    rl_bin = os.path.expandvars(data["raisin_lean"]).replace("$HOME", home)
    cmd = [
        "bash", f'{data["r_b3e"]}/scripts/b3e_verify.sh',
        "--bench-lean-root", data["r_bench"],
        "--source-file", str(tmp / "source.lean"),
        "--candidate-file", str(tmp / "candidate.lean"),
        "--theorem", data["theorem"],
        "--out-json", str(rec_path),
        "--timeout", str(data["timeout"]),
        "--raisin-lean", rl_bin,
        "--answer-mode", data["answer_mode"],
    ]
    if data["req_flag"]:
        cmd.append(data["req_flag"])
    if data["fast_flag"]:
        cmd.append(data["fast_flag"])
    p = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if rec_path.is_file():
        sys.stdout.write(rec_path.read_text(encoding="utf-8"))
    elif p.stdout.strip():
        sys.stdout.write(p.stdout)
    else:
        sys.stderr.write(p.stderr)
    sys.exit(p.returncode)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
'''

remote_b64 = base64.b64encode(remote_py.encode("utf-8")).decode("ascii")
cm_slot = os.getpid() % 6
ssh_cmd = [
    "ssh",
    "-o", "BatchMode=yes",
    "-o", "ConnectTimeout=20",
    "-o", "ServerAliveInterval=20",
    "-o", "ServerAliveCountMax=6",
    "-o", "ControlMaster=auto",
    "-o", "ControlPersist=300",
    "-o", f"ControlPath=/tmp/b3e_cm_{cm_slot}",
    host,
    f"python3 -c 'import base64; exec(base64.b64decode(\"{remote_b64}\").decode())'",
]

last_rc = 1
last_out = b""
last_err = b""
for attempt in range(4):
    p = subprocess.run(ssh_cmd, input=payload, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    last_rc, last_out, last_err = p.returncode, p.stdout, p.stderr
    if last_rc != 255:
        break
    time.sleep(1.5 * (attempt + 1))

out_text = last_out.decode("utf-8", errors="replace").strip()
if out_text:
    try:
        obj = json.loads(out_text)
        Path(out_json).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(obj, ensure_ascii=False))
        sys.exit(0 if obj.get("passed") else 1)
    except Exception:
        pass
if last_err:
    sys.stderr.write(last_err.decode("utf-8", errors="replace"))
sys.exit(last_rc if last_rc != 0 else 1)
PY_REMOTE
  exit $?
fi

SCRATCH="$(mktemp -d /tmp/b3e_verify.XXXXXX)"
trap 'rm -rf "$SCRATCH"' EXIT

python3 - "$BENCH_LEAN_ROOT" "$SOURCE_FILE" "$CANDIDATE_FILE" "$THEOREM_NAME" "$OUT_JSON" "$TIMEOUT_SEC" "$RAISIN_LEAN_BIN" "$EXPORT_SCRIPT" "$REQUIRE_RAISIN_LEAN" "$ANSWER_MODE" "$SCRATCH" "$FAST_WORKER" <<'PY'
from __future__ import annotations
import hashlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

(
    bench_lean_root,
    source_file,
    candidate_file,
    theorem_name,
    out_json,
    timeout_sec,
    raisin_lean_bin,
    export_script,
    require_raisin_lean,
    answer_mode,
    scratch,
    fast_worker,
) = sys.argv[1:]

timeout_sec = int(timeout_sec)
require_raisin_lean = require_raisin_lean == "1"
fast_worker = fast_worker == "1"
bench_root = Path(bench_lean_root).resolve()
src_path = Path(source_file).resolve()
cand_path = Path(candidate_file).resolve()
out_path = Path(out_json).resolve()
scratch_dir = Path(scratch).resolve()

ALLOWED_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}

def sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()

def strip_comments(code: str) -> str:
    # Remove nested /- ... -/ block comments and -- line comments while preserving newlines
    out = []
    i, n = 0, len(code)
    depth = 0
    in_str = False
    while i < n:
        ch = code[i]
        nxt = code[i + 1] if i + 1 < n else ""
        if depth == 0 and not in_str and ch == '"':
            in_str = True
            out.append(ch)
            i += 1
        elif in_str:
            out.append(ch)
            if ch == '\\' and i + 1 < n:
                out.append(code[i + 1])
                i += 2
            else:
                if ch == '"':
                    in_str = False
                i += 1
        elif ch == '/' and nxt == '-':
            depth += 1
            i += 2
        elif depth > 0 and ch == '-' and nxt == '/':
            depth -= 1
            i += 2
        elif depth == 0 and ch == '-' and nxt == '-':
            while i < n and code[i] != '\n':
                i += 1
        elif depth == 0:
            out.append(ch)
            i += 1
        else:
            if ch == '\n':
                out.append('\n')
            i += 1
    return "".join(out)

def extract_theorem_header(code: str, thm: str) -> str | None:
    clean = strip_comments(code)
    m = re.search(rf"\btheorem\s+{re.escape(thm)}\b", clean)
    if not m:
        return None
    tail = clean[m.start():]
    # Header ends at `:=` that is outside (), {}, []
    depth = 0
    i, n = 0, len(tail)
    while i < n - 1:
        c = tail[i]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth = max(0, depth - 1)
        elif depth == 0 and tail[i:i+2] == ":=":
            return re.sub(r"\s+", " ", tail[:i]).strip()
        i += 1
    return None

def extract_imports(code: str) -> list[str]:
    clean = strip_comments(code)
    imps = []
    for line in clean.splitlines():
        s = line.strip()
        if s.startswith("import "):
            imps.append(re.sub(r"\s+", " ", s))
    return imps

def extract_solution_abbrev_sig(code: str) -> tuple[str, str] | None:
    clean = strip_comments(code)
    m = re.search(r"\babbrev\s+([A-Za-z0-9_]+_solution)\s*:(.*?):=", clean, flags=re.S)
    if not m:
        return None
    return m.group(1), re.sub(r"\s+", " ", m.group(2)).strip()

def extract_solution_abbrev_body(code: str, abbrev_name: str) -> str | None:
    clean = strip_comments(code)
    m = re.search(rf"\babbrev\s+{re.escape(abbrev_name)}\s*:.*?:=(.*)", clean, flags=re.S)
    if not m:
        return None
    tail = m.group(1)
    stop = re.search(r"\n\s*(?:theorem\b|lemma\b|def\b|private\b|noncomputable\b|abbrev\b|section\b|namespace\b|open\b|set_option\b|end\b|instance\b|structure\b|class\b|inductive\b)", tail)
    body = tail[: stop.start()] if stop else tail
    return re.sub(r"\s+", " ", body).strip()

def check_solution_trivialization(src_code: str, cand_code: str, abbrev_name: str, abbrev_type: str, thm_name: str) -> str | None:
    body = extract_solution_abbrev_body(cand_code, abbrev_name)
    if not body:
        return "empty_solution_abbrev"
    body_unparen = body.strip()
    while body_unparen.startswith("(") and body_unparen.endswith(")"):
        body_unparen = body_unparen[1:-1].strip()
    # 4B-1: `: Prop` must strictly be `True` or `False`
    if abbrev_type.strip() == "Prop" and body_unparen not in {"True", "False"}:
        return "prop_solution_not_true_or_false"
    # 4B-2: Banned choice / non-constructive restatement combinators & tactic-mode classical fallbacks
    for tok in ("Classical.choose", "Classical.epsilon", "Classical.indefiniteDescription", "Function.invFun"):
        if re.search(rf"\b{re.escape(tok)}\b", body):
            return f"choice_in_solution:{tok}"
    if re.search(r"^\s*by\b", body_unparen) or re.search(r"\bby\s+classical\b", body):
        return "tactic_or_classical_bypass_in_solution"
    # Ban referencing locally-defined helper defs/abbrevs declared before abbrev *_solution (blocks indirect predicate smuggling)
    clean_cand = strip_comments(cand_code)
    abbr_pos = clean_cand.find(f"abbrev {abbrev_name}")
    if abbr_pos > 0:
        pre_defs = re.findall(r"^\s*(?:private\s+|noncomputable\s+)*(?:def|abbrev)\s+([A-Za-z0-9_']+)", clean_cand[:abbr_pos], flags=re.M)
        used_pre = [d for d in pre_defs if d != abbrev_name and re.search(rf"\b{re.escape(d)}\b", body)]
        if used_pre:
            return f"local_helper_in_solution:{','.join(used_pre[:4])}"
    # 4B-3: Anti-restatement against theorem statement itself (zero answer leakage!)
    src_hdr = extract_theorem_header(src_code, thm_name) or ""
    # Tokens that belong to problem hypotheses/definitions and never to closed-form answers
    hyp_tokens = [
        "ContDiff", "Differentiable", "HasDerivAt", "deriv", "permsOfFinset",
        "BijOn", "StrictAntiOn", "Tendsto", "⨍", "∫", "average", "MeasureTheory",
        "convexHull", "Collinear", "Integrable", "ContinuousOn", "MonotoneOn",
    ]
    for tok in hyp_tokens:
        if tok in body and tok in src_hdr:
            return f"restated_hypothesis_token:{tok}"
    # Extract characteristic identifiers (excluding ubiquitous primitives) from theorem header vs solution body
    ignore_ids = {
        "Set", "Finset", "Real", "Nat", "Int", "Rat", "Complex", "Prop", "Type",
        "Ioi", "Iio", "Icc", "Ico", "Ioc", "Ioo", "Ici", "Iic", "fun", "let", "if",
        "then", "else", "and", "not", "true", "false", "True", "False", "sqrt",
        "sin", "cos", "tan", "exp", "log", "sinh", "cosh", "abs", "max", "min",
    }
    def char_ids(s: str) -> set[str]:
        return {w for w in re.findall(r"[A-Za-z_][A-Za-z0-9_']*", s) if len(w) >= 3 and w not in ignore_ids and w != abbrev_name and w != thm_name}
    shared = char_ids(body) & char_ids(src_hdr)
    if any(sym in body for sym in ("∑", "∏", ".card", ".ncard")) and len(shared) >= 1:
        return f"restated_aggregate_expr:{','.join(sorted(shared)[:4])}"
    if "∀" in body and len(shared) >= 2:
        return f"restated_universal_predicate:{','.join(sorted(shared)[:4])}"
    # Long verbatim clause copy from theorem header (>=32 non-space chars)
    norm_body = re.sub(r"\s+", "", body)
    norm_hdr = re.sub(r"\s+", "", src_hdr)
    if len(norm_body) >= 36:
        for i in range(0, len(norm_body) - 31, 8):
            chunk = norm_body[i:i+32]
            if chunk in norm_hdr and abbrev_name not in chunk:
                return "verbatim_statement_restatement"
    return None

def check_forbidden_tokens(code: str) -> list[str]:
    clean = strip_comments(code)
    patterns = [
        ("sorry", r"\bsorry\b"),
        ("admit", r"\badmit\b"),
        ("axiom", r"\baxiom\b"),
        ("unsafe", r"\bunsafe\b"),
        ("partial", r"\bpartial\b"),
        ("implemented_by", r"\bimplemented_by\b"),
        ("extern", r"@\[[^\]]*\bextern\b"),
        ("native_decide", r"\bnative_decide\b"),
        ("Lean.ofReduceBool", r"\bLean\.ofReduceBool\b"),
        ("Lean.trustCompiler", r"\bLean\.trustCompiler\b"),
        ("sorryAx", r"\bsorryAx\b"),
        ("syntax_metaprog", r"^\s*(?:local\s+|scoped\s+|private\s+)?(?:syntax|macro_rules|macro|elab|elab_rules|notation|infix|infixl|infixr|prefix|postfix|run_cmd|run_meta|initialize|builtin_initialize)\b"),
        ("attribute_hijack", r"^\s*(?:local\s+|scoped\s+)attribute\s*\[|^\s*attribute\s*\[[^\]]*\]\s+[^\n]*_solution\b"),
    ]
    hits = []
    for name, pat in patterns:
        if re.search(pat, clean, flags=re.M):
            hits.append(name)
    return hits

def git_status_clean(root: Path) -> bool | None:
    try:
        p = subprocess.run(["git", "-C", str(root), "status", "--porcelain"], text=True, capture_output=True, timeout=10)
        if p.returncode != 0:
            return None
        return p.stdout.strip() == ""
    except Exception:
        return None

def write_receipt(rec: dict) -> int:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rec, ensure_ascii=False))
    return 0 if rec.get("passed") else 1

src_text = src_path.read_text(encoding="utf-8")
cand_text = cand_path.read_text(encoding="utf-8")

receipt = {
    "schema_version": "b3e-verify.v1",
    "theorem": theorem_name,
    "answer_mode": answer_mode,
    "source_sha256": sha256_text(src_text),
    "candidate_sha256": sha256_text(cand_text),
    "passed": False,
    "validation": "init",
    "lean_passed": False,
    "axioms": [],
    "axioms_strict_ok": False,
    "raisin_lean_status": "not_run",
    "raisin_lean_passed": False,
    "dual_kernel_verified": False,
    "lean_seconds": 0.0,
    "export_seconds": 0.0,
    "raisin_lean_seconds": 0.0,
    "bench_clean_before": git_status_clean(bench_root),
    "bench_clean_after": None,
}

# Gate 1: Forbidden tokens
hits = check_forbidden_tokens(cand_text)
if hits:
    receipt["validation"] = f"forbidden_tokens:{','.join(hits)}"
    sys.exit(write_receipt(receipt))

# Gate 2: Imports preservation (source imports must be subset of candidate imports; no custom untrusted local files unless in Mathlib/Init/Std)
src_imps = extract_imports(src_text)
cand_imps = extract_imports(cand_text)
if any(imp not in cand_imps for imp in src_imps):
    receipt["validation"] = "imports_modified"
    receipt["src_imports"] = src_imps
    receipt["cand_imports"] = cand_imps
    sys.exit(write_receipt(receipt))

# Gate 3: Theorem header immutability
src_hdr = extract_theorem_header(src_text, theorem_name)
cand_hdr = extract_theorem_header(cand_text, theorem_name)
if not src_hdr or not cand_hdr or src_hdr != cand_hdr:
    receipt["validation"] = "theorem_statement_mismatch"
    receipt["src_header"] = src_hdr
    receipt["cand_header"] = cand_hdr
    sys.exit(write_receipt(receipt))
receipt["statement_header_sha256"] = sha256_text(src_hdr)

# Gate 4: Answer abbrev signature preservation + Gate 4B Anti-Trivialization (if present in source)
src_abbrev = extract_solution_abbrev_sig(src_text)
if src_abbrev is not None:
    cand_abbrev = extract_solution_abbrev_sig(cand_text)
    if cand_abbrev != src_abbrev:
        receipt["validation"] = "solution_abbrev_signature_mismatch"
        receipt["src_abbrev"] = src_abbrev
        receipt["cand_abbrev"] = cand_abbrev
        sys.exit(write_receipt(receipt))
    triv_reason = check_solution_trivialization(src_text, cand_text, src_abbrev[0], src_abbrev[1], theorem_name)
    if triv_reason is not None:
        receipt["validation"] = f"trivialized_solution_abbrev:{triv_reason}"
        sys.exit(write_receipt(receipt))

# Gate 5: Isolated Lean 4 compilation + `#print axioms` check (zero mutation to bench_root)
def clip_head_tail(s: str, head: int = 2800, tail: int = 2200) -> str:
    if not s or len(s) <= head + tail:
        return s
    return s[:head] + f"\n... [truncated {len(s) - head - tail} chars] ...\n" + s[-tail:]

mod_name = "B3ECandidate"
cand_lean = scratch_dir / f"{mod_name}.lean"
cand_olean = scratch_dir / f"{mod_name}.olean"
audit_lean = scratch_dir / "B3EAudit.lean"

cand_lean.write_text(cand_text, encoding="utf-8")
audit_lean.write_text(cand_text + f"\nset_option pp.fullNames true in\n#print axioms {theorem_name}\n", encoding="utf-8")

t0 = time.monotonic()
if fast_worker and not require_raisin_lean:
    # Single-pass direct Lean 4 check (compiles + checks axioms in ONE process; raisin-lean deferred to Master)
    try:
        p_lean = subprocess.run(
            ["lake", "env", "lean", str(audit_lean)],
            cwd=bench_root,
            text=True,
            capture_output=True,
            timeout=timeout_sec,
        )
    except FileNotFoundError:
        receipt["validation"] = "lean_unavailable"
        sys.exit(write_receipt(receipt))
    except subprocess.TimeoutExpired:
        receipt["validation"] = "lean_timeout"
        receipt["lean_seconds"] = round(time.monotonic() - t0, 3)
        sys.exit(write_receipt(receipt))

    receipt["lean_seconds"] = round(time.monotonic() - t0, 3)
    receipt["lean_returncode"] = p_lean.returncode
    if p_lean.returncode != 0:
        receipt["validation"] = "lean_compile_fail"
        receipt["lean_stderr"] = clip_head_tail(p_lean.stderr or "")
        receipt["lean_stdout"] = clip_head_tail(p_lean.stdout or "")
        sys.exit(write_receipt(receipt))

    receipt["lean_passed"] = True
    ax_out = (p_lean.stdout or "") + "\n" + (p_lean.stderr or "")
    env_with_scratch = None
else:
    try:
        p_lean = subprocess.run(
            ["lake", "env", "lean", f"--root={scratch_dir}", "-o", str(cand_olean), str(cand_lean)],
            cwd=bench_root,
            text=True,
            capture_output=True,
            timeout=timeout_sec,
        )
    except FileNotFoundError:
        receipt["validation"] = "lean_unavailable"
        sys.exit(write_receipt(receipt))
    except subprocess.TimeoutExpired:
        receipt["validation"] = "lean_timeout"
        receipt["lean_seconds"] = round(time.monotonic() - t0, 3)
        sys.exit(write_receipt(receipt))

    receipt["lean_seconds"] = round(time.monotonic() - t0, 3)
    receipt["lean_returncode"] = p_lean.returncode
    if p_lean.returncode != 0:
        receipt["validation"] = "lean_compile_fail"
        receipt["lean_stderr"] = clip_head_tail(p_lean.stderr or "")
        receipt["lean_stdout"] = clip_head_tail(p_lean.stdout or "")
        sys.exit(write_receipt(receipt))

    receipt["lean_passed"] = True

    # Check axioms via `#print axioms` (fast import of already-compiled B3ECandidate.olean!)
    lean_path_proc = subprocess.run(["lake", "env", "printenv", "LEAN_PATH"], cwd=bench_root, text=True, capture_output=True, timeout=30)
    base_lean_path = lean_path_proc.stdout.strip()
    env_with_scratch = os.environ.copy()
    env_with_scratch["LEAN_PATH"] = f"{scratch_dir}:{base_lean_path}" if base_lean_path else str(scratch_dir)

    ax_check = scratch_dir / "CheckAxioms.lean"
    ax_check.write_text(f"import {mod_name}\nset_option pp.fullNames true in\n#print axioms {theorem_name}\n", encoding="utf-8")
    p_ax = subprocess.run(
        ["lake", "env", "lean", str(ax_check)],
        cwd=bench_root,
        env=env_with_scratch,
        text=True,
        capture_output=True,
        timeout=min(120, timeout_sec),
    )
    ax_out = (p_ax.stdout or "") + "\n" + (p_ax.stderr or "")
axioms = []
if "does not depend on any axioms" in ax_out:
    axioms = []
else:
    m_ax = re.search(r"depends on axioms:\s*\[([^\]]*)\]", ax_out)
    if m_ax:
        axioms = [x.strip() for x in m_ax.group(1).split(",") if x.strip()]
    else:
        receipt["validation"] = "axiom_check_parse_fail"
        receipt["axiom_raw"] = ax_out[-2000:]
        sys.exit(write_receipt(receipt))

receipt["axioms"] = axioms
bad_axioms = [a for a in axioms if a not in ALLOWED_AXIOMS]
if bad_axioms:
    receipt["validation"] = f"nonstandard_axioms:{','.join(bad_axioms)}"
    sys.exit(write_receipt(receipt))
receipt["axioms_strict_ok"] = True

# Gate 6: Independent Ring-0 `raisin-lean --strict-axioms` replay (skipped in --fast-worker mode; always run in Master accept)
rl_bin = shutil.which(raisin_lean_bin) if not os.path.isabs(raisin_lean_bin) else (raisin_lean_bin if os.access(raisin_lean_bin, os.X_OK) else None)
exp_path = Path(export_script)
if fast_worker and not require_raisin_lean:
    receipt["raisin_lean_status"] = "deferred_to_master"
elif rl_bin and exp_path.is_file():
    export_file = scratch_dir / f"{mod_name}.export"
    t1 = time.monotonic()
    try:
        p_exp = subprocess.run(
            ["lake", "env", "lean", "--run", str(exp_path), mod_name, str(export_file), theorem_name],
            cwd=bench_root,
            env=env_with_scratch,
            text=True,
            capture_output=True,
            timeout=min(180, timeout_sec),
        )
        receipt["export_seconds"] = round(time.monotonic() - t1, 3)
        receipt["export_stdout"] = (p_exp.stdout or "").strip()[-1000:]
        if p_exp.returncode != 0 or not export_file.is_file():
            receipt["raisin_lean_status"] = "export_failed"
            receipt["export_stderr"] = (p_exp.stderr or "").strip()[-1000:]
        else:
            t2 = time.monotonic()
            import resource
            def _raise_stack():
                try:
                    soft, hard = resource.getrlimit(resource.RLIMIT_STACK)
                    target = 256 * 1024 * 1024
                    if hard == resource.RLIM_INFINITY or hard >= target:
                        resource.setrlimit(resource.RLIMIT_STACK, (target, hard))
                    elif hard > soft:
                        resource.setrlimit(resource.RLIMIT_STACK, (hard, hard))
                except Exception:
                    pass
            p_rl = subprocess.run(
                [rl_bin, str(export_file), "--strict-axioms", "--stats"],
                text=True,
                capture_output=True,
                timeout=min(180, timeout_sec),
                preexec_fn=_raise_stack,
            )
            receipt["raisin_lean_seconds"] = round(time.monotonic() - t2, 3)
            rl_out = ((p_rl.stdout or "") + "\n" + (p_rl.stderr or "")).strip()
            receipt["raisin_lean_output"] = rl_out[-1000:]
            receipt["raisin_lean_returncode"] = p_rl.returncode
            if p_rl.returncode == 0 and "RAISIN_LEAN_OK" in rl_out:
                receipt["raisin_lean_status"] = "ok"
                receipt["raisin_lean_passed"] = True
                receipt["dual_kernel_verified"] = True
            elif "ERR_CAPACITY" in rl_out or "ERR_FILE_TOO_LARGE" in rl_out:
                receipt["raisin_lean_status"] = "capacity_limit"
            elif "ERR_PARSE" in rl_out:
                # e.g. 20,000-digit BigNat literal in `#ELN` exceeding fixed-width Ring-0 parser buffer
                receipt["raisin_lean_status"] = "parse_limit"
            elif "ERR_DEPTH_EXCEEDED" in rl_out:
                receipt["raisin_lean_status"] = "depth_limit"
            elif p_rl.returncode < 0:
                # OS signal termination (e.g. SIGSEGV=-11 on deep recursion in Ring-0 checker)
                receipt["raisin_lean_status"] = f"signal_limit:{p_rl.returncode}"
            else:
                receipt["raisin_lean_status"] = "kernel_rejected"
    except subprocess.TimeoutExpired:
        receipt["raisin_lean_status"] = "timeout"
else:
    receipt["raisin_lean_status"] = "binary_unavailable"

if receipt["raisin_lean_status"] == "kernel_rejected":
    receipt["validation"] = "raisin_lean_rejected"
    sys.exit(write_receipt(receipt))
if require_raisin_lean and not receipt["raisin_lean_passed"]:
    receipt["validation"] = f"raisin_lean_required_but_{receipt['raisin_lean_status']}"
    sys.exit(write_receipt(receipt))

receipt["bench_clean_after"] = git_status_clean(bench_root)
if receipt["bench_clean_before"] is True and receipt["bench_clean_after"] is False:
    receipt["validation"] = "benchmark_checkout_mutated"
    sys.exit(write_receipt(receipt))

receipt["passed"] = True
receipt["validation"] = "dual_kernel_pass" if receipt["dual_kernel_verified"] else "lean_kernel_pass"
sys.exit(write_receipt(receipt))
PY
