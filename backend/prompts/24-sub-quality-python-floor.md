# 24 — Phase 8d: the interpreter floor moved without anyone deciding it (`H4`)

You are working on the Azura-ELN Django backend at `/home/ronald/git/Azura-ELN/backend`
(`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2
for the environment facts. This is prompt `24` of the Phase 8 wave (`20-phase-8-hardening.md`);
read §0, §4 and §5 of that file first — **read it, do not implement it**.

**Preflight.** Must hold, or stop and tell me:

    cd ~/git/Azura-ELN/backend && .venv/bin/python -V                                                        # Python 3.14.4
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff --version; echo "exit=$?"                          # ruff 0.17.6
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff check . ; echo "exit=$?"                           # exit=0
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff format --check . ; echo "exit=$?"                  # exit=0

## 0. Ground rules

- bash on Linux; append `; echo "exit=$?"` where an exit code matters and read it back.
- The `.venv` is already active — never `source .venv/bin/activate`.
- Output over ~40 lines: `> .tmp/X.log 2>&1` then read the file. `mkdir -p .tmp` first.
- **Ask me before:** `git push`/`reset`/`clean`; a non-scratch DB; `rm -rf` outside `.tmp`; a new
  runtime dependency; changing any URL path, verb, or response field; **adding a `[project]` table to
  `pyproject.toml`** (see §3 — it is deliberately absent).
- This prompt must not change any runtime behaviour. Every code edit is parentheses around an
  exception tuple. If a test's *result* changes, you have changed behaviour, and that is a bug.

## 1. The finding — this is a formatter side effect, and it is measurable

`pyproject.toml:15-16`:

    [tool.ruff]
    target-version = "py314"   # host interpreter is Python 3.14.4

Under that target, **`ruff format` rewrites `except (A, B):` into the PEP-758
parentheses-free form** — syntax that only Python 3.14 parses. It already did this to this
repository. Prove it yourself, in a scratch directory, before reading further:

    printf 'try:\n    pass\nexcept (TypeError, ValueError):\n    pass\n' > /tmp/pep758probe.py
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff format --diff --target-version py314 /tmp/pep758probe.py
    printf 'try:\n    pass\nexcept TypeError, ValueError:\n    pass\n' > /tmp/pep758bare.py
    .venv/bin/python -m ruff check --target-version py313 /tmp/pep758bare.py

The first command shows the rewrite; the second prints exactly:
`invalid-syntax: Multiple exception types must be parenthesized on Python 3.13 (syntax was added in
Python 3.14)`. **Also note the trap: `ruff format --target-version py313` does *not* put the parens
back** — it reports the bare file as "already formatted". So changing the target-version alone fixes
nothing; the 16 sites have to be edited.

The sites, as measured on this checkout (`grep -rnE 'except [A-Za-z_][A-Za-z_.]*, [A-Za-z_.]+.*:'
--include='*.py' --exclude-dir=.venv .` — 16 hits, 10 files):

    resources/views.py:321                     except TypeError, ValueError:
    runsheets/enums.py:57                      except TypeError, ValueError:
    runsheets/views/headers.py:237             except TypeError, ValueError:
    runsheets/views/notes.py:65,76,110,133     except TypeError, ValueError:      (4)
    runsheets/views/steps.py:125               except TypeError, ValueError:
    scheduling/views.py:313                    except KeyError, TypeError, ValueError:
    scheduling/views.py:741                    except KeyError, AttributeError:
    shared/backup.py:918                       except DatabaseError, InterfaceError:
    shared/utils.py:557,569                    except OSError, ValueError:        (2)
    shared/utils.py:611                        except NotImplementedError, SuspiciousFileOperation, ValueError:
    tests/test_shared_auth.py:218              except ValueError, TypeError:
    tests/test_shared_files.py:1352            except ValueError, SyntaxError:

Line numbers will have drifted if `21`-`23` landed; regenerate the list rather than trusting this one,
and confirm the count is unchanged.

Why it matters: `requirements.txt` was compiled with 3.14 and carries no `python_version` markers, the
CI job pins a single `python-version: "3.14"` with no matrix, and **nothing anywhere declares a floor**
(`grep -rn 'requires-python\|python_requires' .` finds nothing). So the project's supported interpreter
is now decided by a formatter default. That is the defect — not the syntax itself.

## 2. Task 1 — restore the parentheses

Add the parens back at all 16 sites, leaving the exception tuples in the same order. This is the only
code edit in the prompt; it must be **a commit that contains nothing else**. Do it with the formatter
disabled for nothing else's sake — hand-edit or `sed`, then verify:

    cd ~/git/Azura-ELN/backend && grep -rnE 'except [A-Za-z_][A-Za-z_.]*, [A-Za-z_.]+.*:' --include='*.py' --exclude-dir=.venv . ; echo "exit=$?"   # expect: no output, exit=1
    cd ~/git/Azura-ELN/backend && grep -rnE 'except \([A-Za-z_.]+(, [A-Za-z_.]+)+\):' --include='*.py' --exclude-dir=.venv . | wc -l

Note `shared/utils.py:611` has three exception types and `scheduling/views.py:313` has two — check the
long ones did not get line-wrapped in a way that changes meaning. Run the suite before moving on;
`tests/test_shared_files.py:1352` and `tests/test_shared_auth.py:218` are inside tests, so the suite
itself is their verification.
## 3. Task 2 — move the formatter target and stop the rewrite recurring

Set `target-version` so the rewrite cannot happen again. `py313` is the floor the next task declares;
`py314` is what caused this. Leave a comment in `pyproject.toml` naming this prompt and recording that
the host runs 3.14.4 while `target-version` is the **floor**, not the host — that comment is the only
thing standing between the next person and "tidying" it back to `py314`.

Then verify **idempotence in both directions**, which is the part people skip:

    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff format --check . ; echo "exit=$?"          # exit=0: py313 formatting == current files
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff format --diff --target-version py314 . ; echo "exit=$?"   # exit=1, listing the 16 restored sites
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff check --target-version py313 . ; echo "exit=$?"           # exit=0

`pyproject.toml:2` currently says: *"No `[project] table yet: packaging metadata is out of scope for
this rebuild."* **Do not add a `[project]` table without asking me** — it changes what tooling thinks
this repository is (an application, not a distribution), and `requires-python` in a `[project]` table
that nothing builds is decoration. Decide and argue which of these actually declares the floor:

1. `[tool.ruff] target-version` — a real, tooling-enforced statement of the syntax level (cheap, and
   already done by §3).
2. A `.python-version` file — read by `pyenv`/`mise`, ignored by everything else. Useful only if you
   use those; ask me.
3. `docs/deployment.md` §2 (Requirements) — the statement an operator reads. Make it explicit:
   *"Python >= 3.13; developed and CI-tested on 3.14.4"*. **Do this one regardless of the others.**
4. A runtime guard raising `ImproperlyConfigured` below the floor (a natural home is the flavour shim in
   `backend/settings/__init__.py`, which already validates environment input). Cheap, and it fails on the
   server with a readable message rather than three frames deep. If you add it, add its test, and prove
   `manage.py check` under the test flavour is unaffected.

If you disagree with 3.13 as the floor — e.g. you find other 3.14-only constructs
(`grep -rn 'except\*' --include='*.py' --exclude-dir=.venv .`, plus anything else you know is 3.14) —
say so and propose a different number rather than quietly choosing one.

**Be explicit about what is *not* verified:** dependencies were pip-compiled on 3.14 and
`requirements.txt` carries zero `python_version` markers, so "runs on 3.13" is a claim about *our*
syntax, not evidence that pinned wheels exist there. Write that sentence into `docs/deployment.md` as
well. Verifying 3.13 end-to-end means recompiling requirements in a 3.13 environment, and that is my
decision, not something to slip into this prompt.

## 4. Task 3 — make the floor a failing test, not a comment

1. **A repository test** in `tests/test_structure.py` (it exists and is small): assert no source file
   carries an unparenthesised multi-exception `except`. Do it with `ast`, not regex — walk
   `ExceptHandler` nodes and assert that where `handler.type` is a `Tuple` with more than one element,
   the source at that node (`ast.get_source_segment(...)`) carries the parentheses. State the honest
   limitation in the docstring: `ast` yields the parsed tuple, not the source text, so the check has to
   read the line back — and say why that is still better than the regex, which is what a reviewer would
   otherwise reach for. This test is what survives the next ruff upgrade changing its formatter's mind.
2. **A CI gate**: add one step `ruff check --target-version py313 .` next to the existing
   `ruff check .` in `.github/workflows/backend-ci.yml`, with a comment naming this prompt and stating
   it is a *syntax floor*, deliberately cheaper than a 3.13 matrix (no recompiled requirements, no second
   service container). Keep the workflow's existing structure, env vars and
   `defaults.run.working-directory: backend` intact; do not reformat the file.

## 5. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py makemigrations --check --dry-run; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && mkdir -p .tmp && .venv/bin/python -m pytest -q > .tmp/all.log 2>&1; echo "exit=$?"; tail -3 .tmp/all.log
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff check . ; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff check --target-version py313 . ; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff format --check . ; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && grep -rnE 'except [A-Za-z_][A-Za-z_.]*, [A-Za-z_.]+.*:' --include='*.py' --exclude-dir=.venv . ; echo "exit=$?"   # exit=1, no output
    cd ~/git/Azura-ELN/backend && git log --oneline -3; echo "exit=$?"

The parenthesis commit must be **separate** from the config/CI/test commit. Show `git log --stat -2`.

## 6. Report format

1. The §1 probes, run by you, verbatim.
2. `git diff --stat` of the parentheses commit alone, plus confirmation the suite result is identical
   before and after it (same pass count).
3. Which floor-declaration mechanisms you chose from §3's four, and which you refused — with reasons.
4. The new test, and evidence that it fails when a pair of parentheses is put back (temporarily — show
   it, then revert).
5. The CI diff, and your statement of what the new step does **not** prove.
6. `git diff --stat` for the whole prompt.

## Session log

*(fill this in when the prompt is finished)*

