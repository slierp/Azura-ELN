#!/usr/bin/env python
"""Non-regression gate for mypy: the known errors must not grow (Phase 8e, prompts/25 §3).

mypy reports hundreds of errors in this codebase and Phase 8 rules out typing them
(prompts/20 §5), so `python -m mypy` cannot go into CI as a pass/fail step as it
stands - and with nothing enforcing it, the number is free to regress silently. This
script makes mypy a gate anyway: it runs mypy, normalises the output to
(file, error-code) -> count pairs, and compares against the committed
`mypy-baseline.txt`. It **fails** when any count increased or a new (file, code) pair
appeared; it **prints** decreases without failing, so the baseline can be refreshed in
a deliberate, separate commit (`--update` rewrites the file - commit the result alone).

The baseline is normalised on purpose: raw mypy output carries line numbers and dies on
the first harmless edit two files up, which trains everyone to ignore the gate. Rows
are `<path>: <error-code> <count>`, paths relative to `backend/` (the directory mypy
runs in), one sorted row per pair; `#` lines are comments.

Constraints honoured here (prompts/25 §3): `[tool.mypy]` is not loosened to make the
gate pass, and no `# type: ignore` is added to lower the number - that trades a loud
error for a silent one and makes the baseline lie.

Run it as::

    cd /home/ronald/git/Azura-ELN/backend
    python scripts/mypy_gate.py            # compare against mypy-baseline.txt (CI runs this)
    python scripts/mypy_gate.py --update   # rewrite the baseline from this run

Exit code: 0 when nothing regressed, 1 on a regression, 2 on misuse or when mypy itself
could not run - a gate that cannot run must not look like it passed.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BASELINE = REPO / "mypy-baseline.txt"

# mypy error lines look like:  runsheets/enums.py:53: error: Function is missing ...  [no-untyped-def]
# (two spaces before the bracket). Notes, the trailing "Found N errors" line and the
# pyproject.toml config warnings deliberately match nothing here.
ERROR_LINE = re.compile(r"^(?P<path>.+?):(?P<line>\d+): error: .*  \[(?P<code>[A-Za-z0-9_-]+)\]$")
# Baseline rows look like:  runsheets/enums.py: no-untyped-def 42
BASELINE_ROW = re.compile(r"^(?P<path>.+?): (?P<code>[A-Za-z0-9_-]+) (?P<count>\d+)$")

HEADER = """\
# mypy-baseline.txt - normalised mypy error counts for the Azura ELN backend.
# One row per (file, error-code) pair:  <path>: <error-code> <count>
# Paths are relative to backend/ (where mypy runs); rows are sorted by path, then code.
# Regenerate deliberately:  python scripts/mypy_gate.py --update   (commit the result alone)
"""


def run_mypy() -> subprocess.CompletedProcess[str]:
    """Run mypy from backend/ so its paths match the baseline's.

    mypy's exit code is not the gate's: 0 (clean) and 1 (errors found) are both
    parseable outcomes; anything else means mypy itself broke and the gate cannot judge.
    """
    return subprocess.run([sys.executable, "-m", "mypy"], cwd=REPO, capture_output=True, text=True)


def parse_counts(text: str) -> dict[tuple[str, str], int]:
    counts: dict[tuple[str, str], int] = {}
    for line in text.splitlines():
        match = ERROR_LINE.match(line.strip())
        if match:
            key = (match["path"], match["code"])
            counts[key] = counts.get(key, 0) + 1
    return counts


def read_baseline(creating: bool = False) -> dict[tuple[str, str], int] | None:
    """Parse mypy-baseline.txt; None when it is missing or carries a malformed row.

    `creating=True` (the `--update` path) stays quiet about a missing file: creating it
    is exactly what `--update` is for. A malformed row is still reported - the file is
    about to be rewritten anyway, and the reason is worth seeing.
    """
    try:
        raw = BASELINE.read_text(encoding="utf-8")
    except FileNotFoundError:
        if not creating:
            print(
                f"mypy_gate: {BASELINE} does not exist - the gate has nothing to compare against. "
                "Create one with: python scripts/mypy_gate.py --update, then run this again.",
                file=sys.stderr,
            )
        return None
    counts: dict[tuple[str, str], int] = {}
    for lineno, line in enumerate(raw.splitlines(), start=1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = BASELINE_ROW.match(line.strip())
        if not match:
            print(f"mypy_gate: {BASELINE}:{lineno}: malformed baseline row: {line!r}", file=sys.stderr)
            return None
        counts[(match["path"], match["code"])] = int(match["count"])
    return counts


def write_baseline(counts: dict[tuple[str, str], int]) -> None:
    rows = "".join(f"{path}: {code} {count}\n" for (path, code), count in sorted(counts.items()))
    BASELINE.write_text(HEADER + rows, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--update",
        action="store_true",
        help="rewrite mypy-baseline.txt from this run, then exit 0 (commit the result alone)",
    )
    args = parser.parse_args(argv)

    try:
        proc = run_mypy()
    except FileNotFoundError:
        print(
            "mypy_gate: mypy is not installed in this interpreter - a gate that cannot run "
            "must not look like it passed. Install requirements-dev.txt first.",
            file=sys.stderr,
        )
        return 2

    if proc.returncode not in (0, 1):
        # mypy itself broke (usage error, crash): report it verbatim, do not judge.
        print(f"mypy_gate: mypy exited {proc.returncode}; it could not run:", file=sys.stderr)
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        return 2

    current = parse_counts(proc.stdout)
    if args.update and not BASELINE.exists():
        # First creation: there is nothing to compare against, and printing every pair
        # as a "regression" against an empty baseline would be noise.
        write_baseline(current)
        print(
            f"baseline created: {len(current)} rows ({sum(current.values())} errors) "
            f"in {BASELINE.relative_to(REPO)} - commit this file alone"
        )
        return 0
    baseline = read_baseline(creating=args.update)
    if baseline is None:
        if not args.update:
            return 2
        # --update with a missing or malformed baseline: there is nothing to compare
        # against yet, and repairing the file is exactly what this invocation asked for.
        baseline = {}

    regressions: list[tuple[tuple[str, str], int, int]] = []
    improvements: list[tuple[tuple[str, str], int, int]] = []
    for pair in sorted(set(current) | set(baseline)):
        now, then = current.get(pair, 0), baseline.get(pair, 0)
        if now > then:
            regressions.append((pair, then, now))
        elif now < then:
            improvements.append((pair, then, now))

    print(f"mypy: {sum(current.values())} errors, baseline {sum(baseline.values())}, {len(regressions)} regressions")
    for (path, code), then, now in regressions:
        print(f"  REGRESSION {path}: {code} {then} -> {now}")
    for (path, code), then, now in improvements:
        print(f"  improved   {path}: {code} {then} -> {now}  (refresh with --update)")

    if args.update:
        write_baseline(current)
        print(f"baseline updated: {len(current)} rows written to {BASELINE.relative_to(REPO)} - commit this file alone")
        return 0

    return 1 if regressions else 0


if __name__ == "__main__":
    sys.exit(main())
