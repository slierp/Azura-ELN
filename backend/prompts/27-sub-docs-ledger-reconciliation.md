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

*(fill this in when the prompt is finished)*



