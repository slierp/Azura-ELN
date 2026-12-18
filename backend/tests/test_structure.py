"""Phase 0 structural guards (prompts/01-phase-0-baseline.md §3.4).

No test here may import Django settings — backend/settings.py cannot load until
Phase 1 (prompts/00-CONTEXT.md §6.1 B1-B5). App packages are safe to import:
every __init__.py is empty (verified 2026-12-06).
"""

import ast
import importlib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
APPS = ["shared", "resources", "runsheets", "scheduling"]
EXPECTED_AUTO_FIELD = "django.db.models.BigAutoField"

# Prompt 24 (H4): directories the interpreter-floor scan must not descend into.
SKIP_DIRS = {
    ".venv",
    "__pycache__",
    ".tmp",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "build",
    "dist",
    "staticfiles",
}


def test_four_apps_importable_as_packages():
    for app in APPS:
        module = importlib.import_module(app)
        assert hasattr(module, "__path__"), f"{app} is not a package"
        # __init__.py must stay side-effect free or later phases inherit surprises.
        init = REPO / app / "__init__.py"
        assert init.exists(), f"{app}/__init__.py missing"
        assert init.stat().st_size == 0, f"{app}/__init__.py is no longer empty"


def test_default_auto_field_declared_consistently():
    """All four AppConfigs must declare the same default_auto_field (guards Q7)."""
    found = {}
    for app in APPS:
        tree = ast.parse((REPO / app / "apps.py").read_text(encoding="utf-8"))
        value = None
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                for stmt in node.body:
                    if (
                        isinstance(stmt, ast.Assign)
                        and any(isinstance(t, ast.Name) and t.id == "default_auto_field" for t in stmt.targets)
                        and isinstance(stmt.value, ast.Constant)
                    ):
                        value = stmt.value.value
        found[app] = value
    assert all(v is not None for v in found.values()), (
        f"apps.py without default_auto_field: {[a for a, v in found.items() if v is None]}"
    )
    assert set(found.values()) == {EXPECTED_AUTO_FIELD}, f"inconsistent default_auto_field: {found}"


def test_manage_py_parses():
    tree = ast.parse((REPO / "manage.py").read_text(encoding="utf-8"))
    assert isinstance(tree, ast.Module)


def _iter_python_files():
    """Every tracked-area .py file under the repo root, cache dirs excluded."""
    for path in sorted(REPO.rglob("*.py")):
        if SKIP_DIRS.isdisjoint(path.relative_to(REPO).parts[:-1]):
            yield path


def test_multi_exception_handlers_carry_parentheses():
    """Prompt 24 (H4): every multi-exception `except` is parenthesised - the 3.13 syntax floor.

    Why this test exists: `target-version = "py314"` made `ruff format` rewrite
    `except (A, B):` into the PEP-758 parentheses-free form, which only Python 3.14
    parses; the repository's interpreter floor moved with no decision recorded
    anywhere (prompts/24 §1). The formatter target alone cannot guard the syntax:
    prompt 24 §1's trap is that `ruff format --target-version py313` does NOT put
    the parens back - it reports the bare file as already formatted - so the syntax
    itself is pinned here, independently of any ruff version or its formatter's
    opinions. This test is what survives the next ruff upgrade changing its mind.

    Honest limitation: `ast` yields the *parsed* handler, and on Python 3.14 the
    parenthesised and the parentheses-free multi-exception forms parse to the same
    `ast.Tuple` - the node alone cannot tell them apart. So the check reads the
    source back with `ast.get_source_segment(source, handler.type)`, which for a
    parenthesised tuple carries the parentheses (measured: CPython's position
    information for the tuple node spans them; the bare form returns the elements
    without). That read-back is still strictly better than the grep a reviewer
    would otherwise reach for: the walk is anchored to real `ExceptHandler` nodes,
    so commented-out code, docstrings and prose mentioning the bare form neither
    pass nor fail it - a regex matches the phrase inside a string literal just as
    happily as in code, which is why this docstring does not spell the form out -
    and the "more than one element" condition is exact rather than a pattern match.
    """
    offenders = []
    for path in _iter_python_files():
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler):
                continue
            handler_type = node.type
            if not (isinstance(handler_type, ast.Tuple) and len(handler_type.elts) > 1):
                continue
            segment = ast.get_source_segment(source, handler_type)
            if segment is None or not (segment.startswith("(") and segment.endswith(")")):
                offenders.append(f"{path.relative_to(REPO)}:{handler_type.lineno}: {segment!r}")
    assert not offenders, "unparenthesised multi-exception except (prompt 24):\n" + "\n".join(offenders)
