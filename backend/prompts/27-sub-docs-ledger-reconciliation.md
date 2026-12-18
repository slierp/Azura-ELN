# 27 — Phase 8g: ledger reconciliation — the file people make deploy decisions from (`H3`)

You are working on the Azura-ELN Django backend at `/home/ronald/git/Azura-ELN/backend`
(`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2
for the environment facts. This is prompt `27`, the **last** of the Phase 8 wave
(`20-phase-8-hardening.md`); read §0, §4 and §5 of that file first — **read it, do not implement
it**. Prompts `21`-`26` should already be committed; this file has to describe what they did.

**Preflight.** Must hold, or stop and tell me:

    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q --collect-only 2>/dev/null | tail -1
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff check . ; echo "exit=$?"

## 0. Ground rules

- bash on Linux; append `; echo "exit=$?"` where an exit code matters and read it back.
- The `.venv` is already active — never `source .venv/bin/activate`.
- Output over ~40 lines: `> .tmp/X.log 2>&1` then read the file. `mkdir -p .tmp` first.
- **Ask me before:** `git push`/`reset`/`clean`; a non-scratch DB; `rm -rf` outside `.tmp`; changing
  any URL path, verb, or response field.
- **This prompt changes no code.** The only file it touches is `docs/ledger.md`. If a row deserves a
  code change, that is a new finding for me — put it in §7's report, do not fix it.
- **Apply the ledger's own rule to the ledger.** `docs/ledger.md:10-11`:
  > *Do not mark anything `fixed` without naming the test or command that demonstrates it. If an
  > earlier prompt's report claims a fix but no test exists, that row is `open`.*
  That rule cuts both ways: a row currently `open` whose fix landed and is pinned by a test must be
  upgraded. Under-reporting is as much a defect as over-reporting, and it is the one that gets the
  ledger ignored.
- Read before you write. Every status you assert must be backed by something you ran.

## 1. Why this prompt exists

`docs/ledger.md` opens by calling itself "the file to read before deciding whether this checkout is
safe to deploy" (`:3-4`). A Phase 8 review found rows in it that **describe code that no longer
exists**, in the direction that makes the ledger look *harder* on the code than the code deserves.
That is the failure mode that quietly destroys a ledger's authority: a reader who finds two stale
`open` rows stops believing the real ones.

The ledger is internally consistent and unusually good at declaring what kind of evidence backs each
row (`measured` vs `carried`, `:23-31`). Preserve that discipline. Every claim you add is `measured`,
with the command quoted, or `carried`, with the test file and test name. **No new claim without one.**

Keep the existing vocabulary exactly: `fixed`, `deferred-contract`, `deferred-approved`,
`not-a-defect`, `open` (`:15-21`). Do not invent a sixth status because a row is awkward — that is
what the evidence column is for.
## 2. Task 1 — the rows the review measured as stale

Re-verify each against the working tree before editing, and cite what **you** looked at, not what is
written here. Line numbers in this table are as measured on 2026-12-17 and will have drifted if `21`-`26`
moved code.

| Row | Where it is written | What the review measured |
|---|---|---|
| **C9** | `:129` — "The write-side `MinValueValidator(1)` + repair migration was prompt 10's and I found **no test** for it"; decision `§5.5` at `:182` — "**Yes — cheap and safe**" | Implemented, and tested. `runsheets/models.py:90` and `resources/models.py:68` carry `MinValueValidator(1)`; `runsheets/migrations/0005_alter_step_batch_size.py` and `resources/migrations/0002_integrity_repairs.py` exist; `tests/test_resources_crud.py:476-499` exercises `normalise_recipe_batch_size()` including idempotence. The decision is **executed**, not pending. |
| **C31** | `:151` — "The database-level uniqueness constraint on `(category_id, object_id)` is **still NOT added**"; decision `§5.8` at `:185` — "**Yes**" | Implemented, and tested. `resources/migrations/0003_integrity_constraints.py:64-67` adds `UniqueConstraint(fields=("category_id", "object_id"), name="unique_qualification_pair")` on `toolqualification`; `tests/test_resources_crud.py:329-350` covers the duplicate-pair race, `:453` the repair that keeps the lowest id. |
| **C11** | `:60` and `:131` — "still assigns `resource_load_np` via an uninitialised `if/else`; a third resource type would silently reuse the wrong arrays" | `scheduling/utils_mixin.py:329-340` and `:421-434` assign every variable in **both** branches of `if not resource_type: … else:`; the parameter is declared `ct.bint`; the only two call sites pass literals (`:161` `False`, `:183` `True`). "A third resource type" is a hypothesis about a future signature change, not a defect that exists. Derive it yourself and choose `not-a-defect` or `deferred-approved` — do not copy this conclusion into the file. |
| **C30** | `:62` and `:150` — "**the original question was never answered** … weakest-evidenced row"; also item 4 of "what I would still want tested", `:399-401` | Answerable now. Determine **by experiment** what is written to the seven `Header` `DateTimeField(blank=True)` columns (`runsheets/models.py:20-26`) when a client omits them, through every write path that touches them — `create-header`, `edit-header`, `update-header`, the copy path, `create-random-headers`, the restore path — and whether a sentinel leaks into `earliest_date` or into a utilisation range. `runsheets/migrations/0003_integrity_repairs.py` and `0006_step_integrity_repairs.py` may already be part of the answer; read them. Then either close the row with the measurements or state precisely what remains unknown and why. |
| **C2** | `:59` and `:122` — "the duplicate-prefix race and sequence-exhaustion halves were assigned to prompt 10 and I found **no test** for either" | At least the `code`-race half is fixed and tested: `tests/test_runsheets_headers.py:155` `test_create_header_retries_after_losing_the_code_race`, with the collision injected at the real interleaving point; `runsheets/views/_base.py:135-155` holds `HEADER_CODE_MAX` and `_is_code_collision()`, which aims the retry at `runsheets_header_code_key` alone. Establish which half, if any, is genuinely still open, and **split the row** rather than leaving one label over three different claims. |
| **S14** | `:58` and the detail row at `:108` — "JWT HS256, no revocation … `AutoLoginView` decodes with `verify_exp=False` and re-checks manually"; `:70` — "S14 is the one I would still resolve before a public deploy" | Both halves are now half-true. `verify_exp` is **on** in both decoders (`shared/views.py:52-53` and `:445-446`, with the comments saying the hand-rolled comparison is gone), and prompt `23` added `openid` rotation. Read what `23` committed and restate the row as what is true today: which credential is revoked, by which events, which is not revoked, and with what TTL (`AUTH_LOGIN_COOKIE_MAX_AGE`, `AUTH_AUTO_LOGIN_COOKIE_MAX_AGE`). A row that still says "no revocation" or "verify_exp=False" after `23` is a lie in the pessimistic direction. |
For each row above, the edit is the same shape: change the status, rewrite the description so it
describes **today's** tree, put the named test or command in the evidence column, and mark it
`measured` only if you ran it in this session. Where a `§5` contract decision has been executed, do
not silently delete it — the decision table is a record of rulings, so mark the row
**"executed — see `<commit or file:line>`"** and keep the reasoning. Deleting a decision loses the
reason someone might later want to reverse it.

## 3. Task 2 — rows Phase 8 itself changed, and new rows for Phase 8's findings

Update in place: **C15** (prompt `26` — `fixed`, with the differential test named, or
`deferred-approved` with the benchmark numbers if that is what `26` concluded).

Add rows in the ledger's existing format (`| ID | Status | Where | Evidence |`) for the Phase 8 wave,
using its finding IDs so `20-phase-8-hardening.md` §1 and the ledger resolve to each other:

| ID | Expected status once you have verified it |
|---|---|
| **F14** | `fixed` by `21` — the internal-backup `TypeError` on UUID keys. Evidence: the inverted test in `tests/test_runsheets_contract.py` (find its new name), plus `docs/api/runsheets.md` no longer listing F14 as an open defect. |
| **H1** | `fixed` by `22` — per-process cache vs `processes = 4`. Evidence: the prod-flavour guard in `tests/test_settings.py` and the sharing test. **Residual risk must be stated**, from `22`'s `incr` probe — whether `AUTH_OTP_MAX_ATTEMPTS` is now shared-and-atomic or shared-and-racy. Do not write `fixed` with a clean conscience if the probe came back non-atomic; write `fixed` **plus** the residual line. |
| **H2** | `fixed` by `23` — `openid` rotation on logout / password change, plus the unique index. Note the cross-reference to S14 and keep the two rows consistent with each other; two rows describing the same mechanism must not contradict. |
| **H4** | `fixed` by `24` — the interpreter floor. Evidence: the `tests/test_structure.py` AST test and the `ruff check --target-version py313 .` CI step. State plainly what this does **not** claim: that the pinned dependencies have 3.13 wheels, or that anything was ever run on 3.13. |
| **H5** | `fixed` by `25` — `pip-audit` and the mypy non-regression gate in CI. Evidence: the workflow steps. Cross-reference `§6.3` (455 mypy errors) and `§6.9` (pip-audit clean) — those sections stay true; what changes is that a regression is now caught. |
| **F-health** | `not-a-defect`. A review claimed `/healthz` caught `django.db.DatabaseError` and would miss psycopg errors. `backend/health.py:37` imports `django.db.utils.Error as DatabaseError`, which **is** the base of every Django database error. Evidence: the parametrised test `25` added. Record it so the finding is not raised a third time. |

Then re-audit **every** row the ledger still calls `open` — its own list is at `:34` and `:54-63`.
Especially **C34** (`:63`, detail at `:154`: `File(file=f, …)` inside the `with` that opened it,
"ContentFile is used nowhere"). `shared/backup.py` has moved since Phase 7 and prompt `21` touched it;
check the current file rather than the ledger's line number, and decide `fixed` / `not-a-defect` /
still-`open` with evidence. Do not leave the count in the prose disagreeing with the table.

## 4. Task 3 — the arithmetic and the prose around the tables

The ledger's own credibility note at `:49-52` says the summary counts were produced **by parsing the
tables programmatically, not by eye**. Honour that: write a throwaway parser under `.tmp/` that reads
the detail tables, tallies each status per family (B/S/C/Q, plus the new Phase 8 family), and prints
the grid. Paste its output, then make the Summary table at `:41-47` match it. If your parser
disagrees with the file as it stands today, **report that before** you change anything — a
pre-existing miscount is itself a finding.

Then make the prose match the tables, because the prose is what people actually read:

- the "six `open` rows are the ones that matter" list (`:34-36`, `:54-63`) — recount and rewrite;
- `:68-70` ("S16 was the one blocker … **S14 is the one I would still resolve before a public
  deploy**") — is that still the right sentence after `23`? If the residual risk is now "a stolen
  *session* token survives until its 2-hour TTL", say that instead, precisely;
- `§7.2` "What I would still want tested before a deploy" (`:392-403`) — item 4 (C30) is now answered,
  so retire it with a pointer to the row; re-check the others;
- `§7.3` "Honest assessment" (`:405-420`) — its numbers (`1133 tests`) and its conclusions predate
  Phase 8. Every figure quoted anywhere in the file must be re-measured and re-dated, or marked with
  the date it was measured;
- `§6.3` (mypy) and `§6.9` (pip-audit) — add one line each about the new CI gate, keeping their
  existing honest framing.

Where a figure changes, keep the old one visible with its date rather than overwriting history — the
file already does this well at `:348-359` ("rows 3 and 6 above are the pre-follow-up run"). Follow
that pattern.
## 5. Task 4 — the verification matrix gets a Phase 8 run

`§7` (`:328-373`) is a matrix of real command output. Re-run it, add the Phase 8 gates, and date the
run. It must contain at least:

    cd ~/git/Azura-ELN/backend && mkdir -p .tmp
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py makemigrations --check --dry-run
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q --collect-only 2>/dev/null | tail -1
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff check .
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff check --target-version py313 .
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff format --check .
    cd ~/git/Azura-ELN/backend && .venv/bin/python scripts/mypy_gate.py
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pip_audit -r requirements.txt --progress-spinner off
    cd ~/git/Azura-ELN/backend && grep -rnE 'except [A-Za-z_][A-Za-z_.]*, [A-Za-z_.]+.*:' --include='*.py' --exclude-dir=.venv . | wc -l
    cd ~/git/Azura-ELN/backend && grep -rnE 'extractall\(\)|pickle\.load|django\.setup\(\)' --include='*.py' --exclude-dir=.venv .

The last two are Phase 8 additions to the matrix: the first must print `0`, the second must reproduce
`§7`'s careful answer (`:361-373`) — comments and tests only, plus the one permitted module-level
`django.setup()`. If either answer changed, explain the change in the matrix row, not in your report.

## 6. What this prompt is finished when

Definition of done — every line pasted, no exceptions:

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py makemigrations --check --dry-run; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && mkdir -p .tmp && .venv/bin/python -m pytest -q > .tmp/all.log 2>&1; echo "exit=$?"; tail -3 .tmp/all.log
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff check . ; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff format --check . ; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && git status --porcelain; echo "exit=$?"

The last command proves the constraint: the only file changed by this prompt is `docs/ledger.md`. If
anything else appears, revert it and re-read §0.

Self-checks before you report:

- the Summary grid matches what your parser printed;
- every row you touched names a test or a command in its evidence column;
- nothing says `fixed` that is justified only by a prompt's report — that is the ledger's rule and you
  are the one enforcing it now;
- no two rows contradict each other (check S14 ↔ H2, C9 ↔ §5.5, C31 ↔ §5.8, C15 ↔ whatever `26`
  committed and the benchmark block in `26-sub-scheduling-chain-copy.md`'s session log);
- `grep -n 'TODO\|FIXME\|XXX' docs/ledger.md` is empty;
- the markdown renders: your parser is also the proof, plus
  `grep -c '^|' docs/ledger.md` before and after, and a manual read of every table you touched.

## 7. Report format

1. **`docs/ledger.md` in full** — this is the deliverable, so paste the whole file, not a summary of it.
2. The parser you wrote, its output, and whether it agreed with the pre-existing counts.
3. A table: every row you changed, old status → new status, and the one-line reason. Include rows that
   did **not** change but that you re-verified — "checked, still open" is a result.
4. Any `§5` decision you marked executed, and any you marked **not** executed despite a report claiming
   otherwise. That last category is the most valuable thing you can bring me.
5. New `open` findings you uncovered while reconciling, each with severity and the evidence command.
6. The §5 matrix run, dated.
7. Your honest answer to the question the ledger exists to answer: **is this safe to deploy, and what
   would you want done first?** If your answer is the same as `§7.3`'s, say whether that is because the
   world has not changed or because you did not look hard enough.

## Session log

### 2026-12-18 — prompt 27 executed (Phase 8g, H3)

Deliverable: `docs/ledger.md` reconciled against `060ed25` and re-verified against the working
tree, committed as **`6569381`** (170 insertions, 92 deletions). One file outside the prompt's
remit changed — see "Deviation" — commit **`d35ddee`**.

**The parser and what it agreed with.** `.tmp/ledger_parser.py` (deleted with `.tmp/`, so the
result is reproduced here) counted the four detail tables by regex on the ID and status cells and
printed the per-family grid plus a duplicate-ID check. It agreed with the Summary grid in the file
exactly: **B 10 (9 fixed, 1 not-a-defect) · S 16 (10 fixed, 3 deferred-contract, 2
deferred-approved, 1 open) · C 35 (28 fixed, 2 deferred-contract, 4 not-a-defect, 1 open) ·
Q 8 (6 fixed, 1 deferred-approved, 1 not-a-defect)** — 69 B/S/C/Q rows, no duplicate IDs — plus
the six §8 rows → 75 total. It also caught the one markdown break this session introduced: an
unescaped `|` inside `C7`'s code span (`.isna() | (… == "")`), now `\|`. Re-running the
column-count check while ignoring escaped pipes reports **0 mismatches** across the file.

**Rows changed, old → new, with the one-line reason:**

| Row | → | Reason |
|---|---|---|
| C9 | `fixed (read side)` → `fixed` | write side landed and is pinned: `MinValueValidator(1)` at `resources/models.py:68` + `runsheets/models.py:89-91`, repairs in `resources/migrations/0002` / `runsheets/migrations/0006`, tests in `tests/test_resources_crud.py`. |
| C31 | `fixed (read side)` → `fixed` | `unique_qualification_pair` real at `resources/models.py:115`, added by `resources/migrations/0003_integrity_constraints.py:63-67` after a lowest-id repair; three named tests. |
| C2 | one row → `fixed` (**C2**) + `not-a-defect` (**C2b**) | the code race is pinned by `tests/test_runsheets_headers.py:156`, which injects the collision at `serializer.save`; the exhaustion half cannot be reached (`HEADER_CODE_MAX` vs `PositiveIntegerField`); the `IndexError` half was already C32's. |
| C11 | `open` → `not-a-defect` | both arms of `if not resource_type:` (`utils_mixin.py:329-340`, `:421-432`) assign every variable; `resource_type` is `ct.bint` with two literal call sites. |
| C34 | `open` → `not-a-defect` | `serializer.save()` (`shared/backup.py:525`) runs **inside** the `with open` that produced the handle (`:511-512`), so the `File` is consumed while the handle is open. |
| C15 | → `fixed` | prompt 26 deleted the inert copy (`060ed25`), after repairing the crash in `8f056b8`. |
| C30 | `open` (unanswered) → `open` (answered) | measured through every write path; the sentinel leak is disproven; stays open only because the columns lack `null=True`/a default. |
| S14 | "no revocation, `verify_exp=False`" → `open`, scoped | `verify_exp` is on in both decoders and prompt 23 rotates `openid`; the residual is the **session JWT** alone, and nothing pins its expiry. |
| C20 | print count 30 → 40 | Phase 7's anchored `grep -rnE '^\s*print\('` answers 40 today: `schema_diff.py` 26 + `mypy_gate.py` 9 + `test_settings.py` 4 + `test_shared_auth.py` 1. The unanchored `grep -rn 'print('` answers 54, and the row now accounts for the 14 non-calls (comments in `scheduling/`, `resources/views.py:30`, `backend/settings/base.py:357,358,403`, the two `get_random_secret_key()` snippets, two test docstrings). App code still print-free. |
| §6.3 / §7.1 row 8 / §7.3 / §7.5 / H5 | RED → green | the gate was failing at HEAD; `d35ddee` cleared both errors, baseline untouched. |

Checked and **unchanged**: B2 (`USE_L10N` is inert, `check` exit 0), C22 (no `name` column exists
in the deployed schema; the citation now points at `runsheets/models.py:70`), Q8 (`shared/html/*`
still does not resolve through the loader, so §5.9 still stands), S10 / S12 / S15, Q1-Q6, and every
`carried` row that names its test.




**§5 decisions marked executed:** **5.5** (C9) and **5.8** (C31) — both recommendations landed and
are pinned, so neither needs a ruling any more. **Still genuinely awaiting the maintainer:**
**5.1** (iCal feed secret), **5.2** (narrowing the 45 bare `except:`), **5.3** (backup-key
rotation), **5.6** (JSON-as-string columns), **5.7** (`SCHEDULER_RESOURCE_ORDER`). 5.4 stays
RESOLVED; 5.9 stays open and **unfixed** — it is the highest-value pair of handlers in `shared/`
and nobody has touched it.

**Citation drift corrected** (measured today, never copied): `shared/views.py` sits +7 lines after
the H2 rotation work — `except: raise` 65 → **72**, template opens 156/595 → **233/691**, the S7
trio 634-655 / 572-607 / 610-631 → **730-752 / 668-703 / 706-727**, `rotate_openid` **112-143**;
`shared/backup.py` extractall 297 → **310**, `legacy_pickle_loads` 217 → **230** (function at
**222**), scratch dirs 524/541 → **556/594**, in-function `django.setup()` 876 → **929**;
`scheduling/utils.py` dedup 1257/1462 → **1667/1684**; `tests/test_backup.py` 556-567 → the named
`test_the_gated_reader_is_the_only_deserialiser_left` at **671-692**; `backend/settings/base.py`
`LOGGING` 381 → **393**, the `EMAIL_*` block 421-429 → **433-441**, MAILERS NOTE **423**, TTLs
**347/351/352**; `tests/test_settings.py` 613-616 → **664-666**; `runsheets/models.py` 51 → **70**
(C22) and 20-26 → **20-27**; `test_resource_selection_gate` 347 → **351**;
`test_prefix_mask_overflow_answers_html_500` 612 → **615**;
`test_create_header_retries_after_losing_the_code_race` 157 → **156**;
`tests/test_migrations_baseline.py` 198 → **202**. The checker printed every `file:NNN` reference in
the ledger together with the content of that line; the only references it could not resolve are
venv-internal (`django/core/cache/backends/base.py:275`, `django/db/utils.py:112`,
`jwt/api_jwt.py:149`, `pytest_django/plugin.py:394`) — each was opened and confirmed — and
`.github/workflows/backend-ci.yml:157`, which lives at the **repo root**, one directory above the
search path; the citation itself is correct.

**Verification matrix (§7.1), 2026-12-18, after both commits:** `manage.py check` → no issues,
exit 0 · `makemigrations --check --dry-run` → No changes detected, exit 0 · `pytest -q` → **1170
passed, 11 warnings in 127.30s** · `--collect-only` → 1170 collected · `ruff check .` → All checks
passed · `ruff check --target-version py313 .` → All checks passed · `ruff format --check .` →
**160 files already formatted** · `scripts/mypy_gate.py` → **462 errors, baseline 462, 0
regressions**, exit 0 · the PEP-758 parentheses grep → **0** · the DoD grep (extractall / pickle /
django.setup) → the same answer as §7.2. `grep -n 'TODO\|FIXME\|XXX' docs/ledger.md` → empty.
Table rows 156 → 172.

**Deviation from §0, stated plainly.** §0 says "this prompt changes no code", and the Phase 8
review had recorded the mypy gate as stale bookkeeping. It was not bookkeeping:
`scripts/mypy_gate.py` failed at HEAD with two real errors introduced by `060ed25`, and CI runs
that gate, so the repository was red. The owner asked for them to be fixed, so
`tests/test_scheduling_worker.py` is the one code file touched (`d35ddee`): uniform nine-slot tuple
arity in `test_chain_availability_matches_the_copy_reference`, an explicit `configs` annotation, the
grid loop's variable renamed so it stops shadowing the loop that reads the ninth element, and no
`type: ignore` and no baseline change. The reconciliation's own process finding belongs in
`90-session-log.md`: **a commit that adds mypy errors must refresh `mypy-baseline.txt` in the same
commit**, or CI is red the moment it lands and the next prompt inherits a red gate as background
noise.

**Answer to the question the ledger exists to answer.** Deployable against a known user base today,
with the three caveats §7.3 already carries and one now cleared. Nothing about the mypy gate blocks
a deploy any more. What would still stop me: uwsgi has never been run here and `uwsgi/uwsgi.ini` is
unexercised; the proxy config is not in this repository, so the `/files/` exposure proof covers
Django routing only; and **S14** — a copied 8-hour session JWT survives logout and a password
change — next to the untouched **§5.9** CWD-relative template open. Rotate the `root` password
regardless: the hash sat in a plaintext file since 2025-05-25. My answer matches Phase 7's because
the underlying surface genuinely did not move this phase — not because I did not look: the
reconciliation moved three rows that were wrong in the pessimistic direction (C2b, C11, C34) and
found one gate red in a way no report had flagged.

