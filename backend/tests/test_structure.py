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
                        and any(
                            isinstance(t, ast.Name) and t.id == "default_auto_field"
                            for t in stmt.targets
                        )
                        and isinstance(stmt.value, ast.Constant)
                    ):
                        value = stmt.value.value
        found[app] = value
    assert all(v is not None for v in found.values()), (
        f"apps.py without default_auto_field: "
        f"{[a for a, v in found.items() if v is None]}"
    )
    assert set(found.values()) == {EXPECTED_AUTO_FIELD}, (
        f"inconsistent default_auto_field: {found}"
    )


def test_manage_py_parses():
    tree = ast.parse((REPO / "manage.py").read_text(encoding="utf-8"))
    assert isinstance(tree, ast.Module)
