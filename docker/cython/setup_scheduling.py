"""Cython build for the Azura ELN backend - the SCHEDULER ONLY.

Successor to ``docker/old/cython/setup.py`` (which compiled all four apps -
``shared``, ``runsheets``, ``resources``, ``scheduling`` - and whose live copy in
this repository is ``backend/cython/setup.py``). Per the deployment brief the
container image compiles **only** the scheduling app: it holds the APS logic
(``utils.py`` ~81 kB, ``utils_mixin.py`` ~41 kB, ``services.py``, ``mule.py``),
it is the part worth protecting, and it is the smallest surface to keep working.

Why discovery instead of a hard-coded list
-----------------------------------------
The comment block in ``backend/cython/setup.py`` records the failure mode of the
explicit list: when ``runsheets/utils.py`` was split into
``group_selection.py`` / ``utilization.py`` and ``runsheets/views/`` became a
package, the list silently went stale and a Cython deployment would have shipped
the new modules as plain source ("no test pins this list, so it is manual").
Here the module list is DISCOVERED from the filesystem, so a new module in
``scheduling/`` is compiled by construction:

* every ``scheduling/*.py`` becomes an extension module;
* ``scheduling/__init__.py`` stays source - the package must stay importable and
  Django's ``AppConfig`` discovery walks it;
* ``scheduling/migrations/**`` stays source: Django loads migrations by path and
  an already-applied migration must never change identity (and backend
  ``.gitignore`` now treats migrations as source, so they ship as written);
* a module whose own source mentions ``numpy`` gets ``numpy.get_include()`` plus
  the ``NPY_NO_DEPRECATED_API`` guard - the flags the old setup.py passed by hand
  for ``services`` / ``utils`` / ``utils_mixin``.

Usage (normally driven by docker/Dockerfile):

    cd /opt/azura/backend
    /opt/azura/venv/bin/python /opt/azura/build/setup_scheduling.py build_ext --inplace
    /opt/azura/venv/bin/python /opt/azura/build/setup_scheduling.py prune

``prune`` is a separate sub-command rather than a post-build step in the old
``cythonize`` shell script so that a failed compile can never leave the tree with
half its sources deleted, and so the deletion is auditable: it prints every path
it removes, refuses to run when nothing was built, and refuses any path that is
not ``scheduling/<name>.py`` or ``scheduling/<name>.c``.
"""

from __future__ import annotations

import argparse
import ast
import glob
import os
import sys

import numpy as np
from Cython.Distutils import build_ext
from setuptools import Extension, setup

# The app that gets compiled. One constant, because the same name drives the
# discovery below, the prune guard, and the Dockerfile comments.
APP = "scheduling"

# Never compiled, whatever the glob finds (see module docstring).
KEEP = {"__init__.py"}


def module_sources(root: str = ".") -> list[str]:
    """Every ``scheduling/*.py`` that becomes a compiled extension."""
    found = sorted(glob.glob(os.path.join(root, APP, "*.py")))
    return [path for path in found if os.path.basename(path) not in KEEP]


def cython_blockers(path: str) -> list[str]:
    """Cython constructs in `path` that Cython 3.x refuses to translate.

    Found by parsing with CPython's own ``ast`` and looking for the one pattern
    measured in this repository. CPython accepts it (PEP 654, Python 3.11:
    starred elements in the exception tuple of an ``except`` clause); Cython 3.3.2
    fails with "starred expression is not allowed here" - measured 2026-12-27
    against ``scheduling/views.py:588`` and ``:672``::

        except (KeyError, ToolItem.DoesNotExist, WaitItem.DoesNotExist, *LOOKUP_ERRORS):

    Skipping such a module keeps the image building; the skip is LOUD (stderr,
    counted in the summary the Dockerfile prints, and listed in docker/README.md)
    rather than silent. The alternative is a one-line change in the backend -
    hoist the tuple into a module constant and use ``except _LOOKUP_TYPES:`` -
    which is the owner's call, not a build script's.
    """
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), filename=path)

    blockers = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler) or node.type is None:
            continue
        if isinstance(node.type, ast.Starred):
            blockers.append(f"line {node.type.lineno}: except clause is a starred expression")
            continue
        if not isinstance(node.type, ast.Tuple):
            continue
        for element in node.type.elts:
            if isinstance(element, ast.Starred):
                blockers.append(
                    f"line {element.lineno}: except clause tuple unpacks a starred expression"
                )
    return blockers


def extensions(root: str = ".", report=sys.stderr) -> list[Extension]:
    exts = []
    skipped = 0
    for path in module_sources(root):
        blockers = cython_blockers(path)
        if blockers:
            skipped += 1
            print(f"[skip] {path} stays plain source (Cython cannot compile it):", file=report)
            for blocker in blockers:
                print(f"       {blocker}", file=report)
            continue
        relative = os.path.relpath(path, root)
        dotted = relative[: -len(".py")].replace(os.sep, ".")
        kwargs = {}
        if needs_numpy(path):
            kwargs = {
                "include_dirs": [np.get_include()],
                "define_macros": [("NPY_NO_DEPRECATED_API", "NPY_1_7_API_VERSION")],
            }
        ext = Extension(dotted, [relative], **kwargs)
        ext.cython_directives = {"language_level": "3"}  # all are Python-3
        exts.append(ext)
    if skipped:
        print(f"[skip] {skipped} module(s) of {APP}/ left uncompiled (see above)", file=report)
    return exts



def needs_numpy(path: str) -> bool:
    """True when the module touches numpy and therefore needs its C headers.

    Reading the source instead of hard-coding three names keeps the flags correct
    when numpy use moves between modules.
    """
    with open(path, encoding="utf-8") as handle:
        return "numpy" in handle.read()


def built_extensions(root: str = ".") -> set[str]:
    """Module names that already have a compiled ``.so`` next to their source.

    ``scheduling/utils.cpython-314-x86_64-linux-gnu.so`` -> ``scheduling/utils``.
    Matching on this, rather than on "everything the glob found", is what keeps a
    module skipped by :func:`extensions` (see ``cython_blockers``) on disk: no
    extension was produced for it, so its source is its only implementation.
    """
    compiled = set()
    for so in glob.glob(os.path.join(root, APP, "*.so")):
        stem = os.path.basename(so).split(".")[0]
        compiled.add(os.path.join(APP, stem))
    return compiled


def prune(root: str = ".") -> int:
    """Delete the sources and generated C files that the .so modules replace.

    Guarded three ways: a source is removed only when its own compiled extension
    exists, it only ever touches ``scheduling/<name>.py`` / ``.c`` (one path
    segment deep), and it prints every removal.
    """
    compiled = built_extensions(root)
    if not compiled:
        print(f"[prune] no .so under {APP}/ - refusing to delete sources", file=sys.stderr)
        return 1

    removed = 0
    for path in module_sources(root):
        stem = path[:-3]
        if os.path.normpath(stem) not in compiled:
            print(f"[prune] keeping {path} (no extension module built for it)")
            continue
        for candidate in (path, f"{stem}.c"):
            normalised = os.path.normpath(candidate)
            if normalised.startswith(os.sep) or normalised.count(os.sep) != 1:
                print(f"[prune] refusing to touch {normalised}", file=sys.stderr)
                return 1
            if os.path.isfile(normalised):
                os.remove(normalised)
                removed += 1
                print(f"[prune] removed {normalised}")
    print(f"[prune] {removed} file(s) removed; {len(compiled)} extension module(s) remain")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Cython build of the scheduling app only")
    parser.add_argument("command", nargs="?", default="list",
                        choices=["list", "prune", "build_ext"],
                        help="list = print the modules; prune = delete the sources the "
                             "extensions replaced; build_ext = the setuptools build")
    parser.add_argument("--inplace", action="store_true", help="forwarded to build_ext")
    args, extra = parser.parse_known_args()

    if args.command == "list":
        modules = extensions()
        for ext in modules:
            note = " [numpy headers]" if ext.include_dirs else ""
            print(f"{ext.name}: {ext.sources[0]}{note}")
        print(f"{len(modules)} module(s) in {APP}/")
        return 0

    if args.command == "prune":
        return prune()

    # build_ext: setuptools wants the classic argv layout, so rebuild it here and
    # let anything unknown (--parallel, -j, ...) through untouched.
    sys.argv = [sys.argv[0], args.command] + (["--inplace"] if args.inplace else []) + extra
    setup(
        cmdclass={"build_ext": build_ext},
        ext_modules=extensions(),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

