#!/usr/bin/env python3
"""Guard for the scheduler-only Cython pass - prompt-2-validation.md §7, option B.

The build degrades loudly when Cython refuses a module (`[skip]` on stderr, the `.py`
kept on disk, exit 0). That is correct for ONE known module and dangerous in general: a
second module with the same construct would also be quietly skipped, and "the image
compiles less than you asked for" is exactly the failure mode
docker/cython/setup_scheduling.py's docstring says the old explicit module list caused.

So the skip set is pinned here. The decision, dated:

    Measured 2026-12-27, CPython 3.14.4 / Cython 3.3.2 (the versions backend/requirements.txt
    pins and the image installs): scheduling/views.py is the ONE module of 13 that Cython
    refuses - two `except` clauses that unpack a starred expression (PEP 654, legal in
    CPython since 3.11, refused by Cython 3.3.2), at lines 588 and 672::

        except (KeyError, ToolItem.DoesNotExist, WaitItem.DoesNotExist, *LOOKUP_ERRORS):

    Option A (refactor the backend so all 13 compile) was NOT taken: it edits
    backend/scheduling/, which is the owner's code, and prompt-2-validation.md §0 forbids
    the deployment touching it without an explicit yes. Option B - leave it, make the
    exception auditable - is what this file implements.

This test fails the build (docker/Dockerfile runs it between `build_ext --inplace` and
`prune`) when:

  * a module OTHER than views.py grows a Cython blocker - a new star-tuple somewhere must
    fail loudly instead of shipping as plain source;
  * views.py becomes compilable - that means option A happened, and ALLOWED_SKIPS, the
    Dockerfile comment and README "What is and is not compiled" must be updated
    deliberately, with the date;
  * in a built tree: a module outside the skip set has no `.so`, or a skip-set module has
    one (prune would then have deleted the source it is supposed to keep).

Runnable three ways, like the sibling tests:

    python3 docker/tests/test_cython_guard.py                  # source checkout
    python3 docker/tests/test_cython_guard.py backend          # any backend root
    python3 -m pytest docker/tests/test_cython_guard.py        # backend venv

The blocker scan is deliberately inline (stdlib `ast` only) so the guard can run where
numpy and Cython are not installed - a bare `python3` on a laptop may have neither. The
drift between the inline scan and setup_scheduling.cython_blockers() is caught by
test_scanners_agree_with_setup_scheduling below, which skips itself where those imports
are impossible.
"""

from __future__ import annotations

import ast
import importlib.util
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
SETUP_SCRIPT = REPO / "docker" / "cython" / "setup_scheduling.py"

# The backend tree to inspect. Overridable so the Dockerfile can point the guard at
# /opt/azura/backend and pytest at the checkout without code changes.
BACKEND = Path(os.environ.get("AZURA_BACKEND_ROOT", str(REPO / "backend")))

# The recorded decision (see the module docstring). EXACTLY this set, dated 2026-12-27.
ALLOWED_SKIPS = {"scheduling/views.py"}


# --------------------------------------------------------------------------------------
# The scan
# --------------------------------------------------------------------------------------

def module_sources(root: Path) -> list[Path]:
    """Every ``scheduling/*.py`` that is a candidate for compilation (KEEP excluded,
    same rule as setup_scheduling.module_sources)."""
    app = root / "scheduling"
    if not app.is_dir():
        raise AssertionError(f"no scheduling/ directory under {root} - wrong backend root?")
    return sorted(p for p in app.glob("*.py") if p.name != "__init__.py")


def blockers(path: Path) -> list[str]:
    """Cython-refused constructs in `path`.

    Inline mirror of cython_blockers() in docker/cython/setup_scheduling.py, kept
    dependency-free on purpose (see the module docstring); the drift check below is what
    keeps the two honest.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler) or node.type is None:
            continue
        if isinstance(node.type, ast.Starred):
            found.append(f"line {node.type.lineno}: except clause is a starred expression")
            continue
        if not isinstance(node.type, ast.Tuple):
            continue
        for element in node.type.elts:
            if isinstance(element, ast.Starred):
                found.append(
                    f"line {element.lineno}: except clause tuple unpacks a starred expression"
                )
    return found


def blocked_modules(root: Path) -> set[str]:
    blocked = set()
    for path in module_sources(root):
        if blockers(path):
            blocked.add(str(path.relative_to(root)))
    return blocked


def compiled_stems(root: Path) -> set[str]:
    """Module stems that have a compiled .so next to their source (post build_ext)."""
    return {so.name.split(".")[0] for so in (root / "scheduling").glob("*.so")}


def is_built_tree(root: Path) -> bool:
    """True when this tree has been through cythonize/build_ext at all.

    Deliberately looks at .c as well as .so: cythonize writes the .c before the compiler
    produces the .so, so a tree with .c files but no .so is a build that died halfway -
    which must be reported, not mistaken for a source checkout (the first draft of this
    guard got exactly that wrong: deleting the only .so made the whole check skip).
    """
    app = root / "scheduling"
    return any(app.glob("*.so")) or any(app.glob("*.c"))


# --------------------------------------------------------------------------------------
# cases
# --------------------------------------------------------------------------------------

def test_blocked_set_is_exactly_the_recorded_decision() -> None:
    blocked = blocked_modules(BACKEND)
    if blocked == ALLOWED_SKIPS:
        return
    if not blocked:
        raise AssertionError(
            "no Cython blockers left in scheduling/: scheduling/views.py appears to have "
            "been refactored (§7 option A). That is fine - but update ALLOWED_SKIPS in "
            "this file, the guard comment in docker/Dockerfile, and README 'What is and is "
            "not compiled', each with the date. The guard fails on purpose: a changed skip "
            "set is a decision, and decisions get recorded.")
    extra = sorted(blocked - ALLOWED_SKIPS)
    gone = sorted(ALLOWED_SKIPS - blocked)
    raise AssertionError(
        f"the Cython skip set drifted from the recorded decision {sorted(ALLOWED_SKIPS)}: "
        f"newly blocked {extra}, no longer blocked {gone}. A module silently shipping as "
        "plain source is exactly what this guard exists to prevent "
        "(prompt-2-validation.md §7 option B). Fix the construct, or make the change "
        "deliberately, with the owner.")


def test_built_tree_compiles_everything_except_the_skip_set() -> None:
    sources = module_sources(BACKEND)
    if not is_built_tree(BACKEND):
        # Source checkout: nothing has been cythonized yet, which is normal. The blocker
        # scan above is the check that runs there; the .so accounting only exists once
        # build_ext has produced something (in the image, between build_ext and prune).
        print("     (source checkout - no .so/.c under scheduling/, build-tree check n/a)")
        return
    compiled = compiled_stems(BACKEND)
    for path in sources:
        name = str(path.relative_to(BACKEND))
        if name in ALLOWED_SKIPS:
            assert path.stem not in compiled, (
                f"{name} was compiled - option A happened; update ALLOWED_SKIPS (docstring)")
            assert path.is_file(), f"{name} must remain on disk as plain source"
        else:
            assert path.stem in compiled, (
                f"{name} has no .so next to it - it would ship as plain source without "
                "being in ALLOWED_SKIPS; the build compiled less than it claimed")


def test_scanners_agree_with_setup_scheduling() -> None:
    """The inline scan above must not drift from setup_scheduling.cython_blockers().

    Importing setup_scheduling needs numpy + Cython (present in the backend venv and in
    the image's build stage, not in a bare python3), so this check says so and moves on
    where those imports are impossible, rather than failing somewhere it cannot run.
    """
    try:
        spec = importlib.util.spec_from_file_location("setup_scheduling", SETUP_SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)  # type: ignore[union-attr]
    except ImportError as error:
        print(f"     (skipped: cannot import setup_scheduling here: {error})")
        return
    for path in module_sources(BACKEND):
        expected = module.cython_blockers(str(path))
        assert blockers(path) == expected, (
            f"{path}: the guard and the build script disagree - "
            f"guard={blockers(path)!r} build={expected!r}")


def main() -> int:
    # Standalone use: first non-flag argument is the backend root (the Dockerfile passes
    # /opt/azura/backend). pytest never passes a bare path as argv[1], so this cannot
    # swallow a pytest argument.
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        os.environ["AZURA_BACKEND_ROOT"] = sys.argv[1]
        global BACKEND
        BACKEND = Path(sys.argv[1])

    tests = [value for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    failures = 0
    for test in tests:
        try:
            test()
        except AssertionError as error:
            failures += 1
            print(f"FAIL {test.__name__}: {error}")
        except Exception as error:  # noqa: BLE001 - a crash is a failure, not a skip
            failures += 1
            print(f"ERROR {test.__name__}: {type(error).__name__}: {error}")
        else:
            print(f"ok   {test.__name__}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())