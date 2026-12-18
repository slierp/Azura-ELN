# `runsheets` — endpoint contract (Phase 5a / prompt 11)

Frozen reference for every route declared in `runsheets/urls.py`: **28 paths** — 20 API routes
plus the 8 backup routes of the `runsheets` domain — all hanging off the flat `/api/` prefix
(`backend/urls.py:22` → `path('api/', include('runsheets.urls'))`).

Every row below was **measured against the scratch test database** created by
`tests/conftest.py` (`AZURA_TEST_DB_NAME=azura_scratch_test`, never `localhostdb`) and is pinned
by `tests/test_runsheets_contract.py` (140 tests):

    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest tests/test_runsheets_contract.py -q

This file records what the code does **today**, defects included. Prompt 11 changes no
application behaviour; prompts 12 (headers), 13 (steps) and 14 (utilization) own the fixes, and
each of them must re-pin here whatever it deliberately changes.

## 1. The four guard levels

| Level | How it is reached | Decision | Failure body |
|---|---|---|---|
| anonymous | any route, any implemented verb | `check_authentication` cannot decode `HTTP_ONLY_COOKIE`; the view's bare `except:` catches the bare `raise` and calls `authentication_failed()` (`shared/views.py:30-48`) | **401** `{"detail":["Login credentials expired or not accepted! Please log out and in again!"]}` — the value is a **list**, and the response is hand-built, not a DRF exception |
| ordinary user | cookie valid, claims `id, tag, exp, stf, spr, res, acc` all present | passes `check_authentication`; **403** `{"detail":"Current account is not controller!"}` on `get-utilization-data`; **403** `{"detail":"Current account is not superuser!"}` on the 8 backup routes and `create-random-headers`; everything else reaches the handler | `AuthenticationFailed` raised inside the view's `try:` |
| staff (`stf=True`) | `check_authentication_staff` reads the **claim**; the database re-read is commented out (`shared/views.py:55-61`) | passes the controller guard; **still 403** on the 9 superuser routes | as above |
| superuser (`spr=True`) | `check_authentication_superuser` reads the **`spr` claim** | passes; `create-random-headers` then answers **500** `{"detail":"Not in debug mode!"}` because `settings.DEBUG` is False (`views.py:197-212`) | — |

Three consequences that are part of the contract:

* An **unimplemented verb never reaches a guard**: DRF's `dispatch` resolves the handler first,
  so `PATCH` (and `DELETE` on every route, and the mismatched verb of §2) answers **405**
  `{"detail":"Method \"PATCH\" not allowed."}` for anonymous *and* authenticated sessions.
* Over-privilege is a **claim** question, not a row question: minting a cookie with `stf=True`
  for a non-staff user passes the staff guard, `spr=True` passes the backup guard. The same is
  true of `res`/`acc`, the prefix claims (§10) — a session whose `acc` bit is set reads and writes

## 2. Verb table (28 paths, 30 route/verb rows)

`views` = `runsheets/views.py`; `services` = `runsheets/services.py`. The `POST`-only mutation
routes are not a REST oversight the frontend can switch over: they are the contract.

| Path | Verb(s) | Class | Where | Guard |
|---|---|---|---|---|
| `create-header` | **PUT** | `CreateHeaderView` | `views.py:52` | auth + prefix claim |
| `create-random-headers` | **PUT** | `CreateRandomHeadersView` | `views.py:197` | auth + **superuser** + `settings.DEBUG` |
| `get-headers` | **PUT** | `GetHeadersView` | `views.py:317` | auth + prefix claim |
| `update-header` | **PUT** | `UpdateSingleHeader` | `views.py:379` | auth + ownership |
| `edit-header` | **POST** | `EditHeader` | `views.py:408` | auth + ownership; state 0 → stamps `activation_date` |
| `delete-header` | **POST** | `DeleteHeader` | `views.py:521` | auth + ownership (staff may override) |
| `add-group` | POST | `AddGroupView` | `views.py:566` | auth + ownership + draft + prefix |
| `edit-groups` | **PUT** | `EditGroupsView` | `views.py:620` | auth + ownership + draft + prefix |
| `delete-group` | POST | `DeleteGroupView` | `views.py:679` | auth + ownership + draft + prefix |
| `add-step` | POST | `AddStepView` | `views.py:725` | auth + ownership + draft + prefix (+ `RestrictedCategoriesMixin`) |
| `edit-step` | POST | `EditStepView` | `views.py:832` | auth + ownership + prefix; refused for finished steps |
| `startstop-step` | POST | `StartStopStepView` | `views.py:886` | auth + prefix **only** — no ownership check |
| `cancelstart-step` | POST | `CancelStartView` | `views.py:929` | auth + prefix **only** — no ownership check |
| `add-note` | POST | `AddNoteView` | `views.py:962` | auth + prefix **only**, works on active sheets |
| `delete-note` | POST | `DeleteNoteView` | `views.py:1014` | auth + prefix; author **or** sheet owner |
| `delete-step` | POST | `DeleteStep` | `views.py:1073` | auth + ownership + prefix; refused for finished steps |
| `move-step` | POST | `MoveStepView` | `views.py:1127` | auth + ownership + prefix; refused if the move touches a finished step |
| `get-runsheet-data` | **PUT** | `GetRunsheetData` | `views.py:1204` | auth + prefix claim (+ `RestrictedCategoriesMixin`) |
| `reassign-header` | POST | `ReassignHeader` | `views.py:469` | auth; **staff** may reassign anybody's sheet |
| `get-utilization-data` | **PUT** | `GetUtilizationData` | `views.py:1265` | auth + **controller** (`stf`) |
| `get-runsheets-backup-status` | GET | `BackupStatusView` | `services.py:47` | auth + superuser |
| `create-runsheets-internal-backup` | **GET** | `CreateInternalBackupView` | `services.py:51` | auth + superuser |
| `create-runsheets-external-backup` | **GET** | `CreateExternalBackupView` | `services.py:55` | auth + superuser |
| `download-runsheets-external-backup` | GET, **PUT** | `ExternalBackupView` | `services.py:59` | auth + superuser |
| `upload-runsheets-external-backup` | GET, **PUT** | `ExternalBackupView` | `services.py:59` | auth + superuser |
| `restore-runsheets-backup` | PUT | `RestoreBackupView` | `services.py:64` | auth + superuser |
| `get-runsheets-backup-event-log-data` | GET | `GetBackupEventLog` | `services.py:68` | auth + superuser |
| `clear-runsheets-backup-event-log-data` | GET | `ClearBackupEventLog` | `services.py:72` | auth + superuser |

Oddities preserved deliberately:

* 7 API routes are served by **PUT** (`create-header`, `create-random-headers`, `get-headers`,
  `update-header`, `edit-groups`, `get-runsheet-data`, `get-utilization-data`), while `edit-header`
  is a **POST** sitting right next to the PUT `update-header`.
* `ExternalBackupView` is mounted on **two paths** and carries both `get` and `put` on each, so
  `download-…` accepts `PUT` and `upload-…` accepts `GET`; each side then fails on its own missing
  input, not on the verb.
* There is **no `DELETE` verb anywhere**: `delete-header`, `delete-group`, `delete-step` and

## 3. Route-by-route contract

`{"detail":…}` bodies are exact. "Response" is the body on success.

> **Prompt 12 (Phase 5b) changed eight of the cells below.** The table still shows the
> behaviour prompt 11 measured, because that is the frozen contract; §13 lists every cell
> that moved, what it answers now, and the test that pins it. Where a cell moved, §13 wins.

### 3.1 Headers

| Route | Request body | Response | Behaviour measured |
|---|---|---|---|
| `create-header` (PUT) | `{"code_copy": int, "copy_notes": bool, "title": str, "prefix": str}` — **plus nothing that matters**: `code`, `name`, `state`, every date and `filenames` in the body are ignored | the **new `code` as a bare JSON number**, e.g. `8` | `code = max(code)+1`; `name` = the session `tag`; `state=0`, `priority=1`, `budget_code/involved/description=""`, `filenames={}`; `created = last_update = activation_date` = now **truncated to the minute**; `earliest_date` = now rounded down to the hour **+1 h**; `completion_date = earliest_date + 1 day` (`views.py:97-98, 180-184`) |
| `create-header` (copy) | same, `code_copy` = the code to duplicate | the new code | duplicates every `Group` and `Step` in order; the copy is always **unstarted** (sentinel `start`/`stop`, empty `operator_start`/`operator_stop`), `state` forced to 0; `copy_notes: false` empties `notes`, `true` copies them **without re-keying them to the copying user**; unknown source → **404** `{"detail":"Object to be copied not found!"}` |
| `create-random-headers` (PUT) | ignored | — | superuser **and** `settings.DEBUG`; with `DEBUG=False` it answers **500** `{"detail":"Not in debug mode!"}`. It mass-creates headers, groups and steps with random data (§11 F1). With `DEBUG=True` and an empty `Step` table it refuses **400** `{"detail":"No steps to copy! Create at least one step first."}` (`ParseError`) **before the first header is written** — prompt 25 §4; it used to crash with Django's HTML 500 via `random.randint(0, -1)`, nondeterministically. The decision is recorded in `docs/ledger.md` §5.10: the route is superuser- and DEBUG-gated, so no production client observes the change and no frozen cell moves |
| `get-headers` (PUT) | **all six**: `{"page_number","page_size","search","filter_state","filter_age","filter_user"}` | `{"data": [row], "num_pages": int}`; `row` keys exactly `prefix, title, code, name, state, last_update` | `order_by('-code')`; page numbers outside the range **clamp** (too big → last page), non-integer page → first page (`PageNotAnInteger`/`EmptyPage`, `views.py:364-369`); `filter_state` → `state__lte=1`; `filter_age` → `created >= now-1y` (a `ValueError` guard exists for 29 February, `views.py:336`); `filter_user` → rows owned by the session tag; `search` is a substring filter; prefix claim filters rows, and an empty page still reports `num_pages: 1` |
| `update-header` (PUT) | the **header UUID as a raw JSON string** | **200 with an empty body** | writes **only** `last_update` = now, at **microsecond precision** (§6); unknown id → **404** `{"detail":"Object not found!"}`; non-owner → **403** `{"detail":"Not owner of experiment sheet!"}`. This is the "somebody changed your sheet" ping the editor uses |
| `edit-header` (POST) | **all nine or a 500**: `{"id","title","budget_code","description","involved","earliest_date","completion_date","priority","state","filenames"}` | the whole `Header` through `HeaderSerializer` (16 keys, §7.1) | `form[key] = request.data[key]` with **no membership guard** (`views.py:438-439`) → dropping any key is an uncaught `KeyError` = **HTML 500**; `description` is HTML-stripped (`re.sub(CLEANHTML,'',…)`); `state` 0 → non-0 stamps `activation_date` = now, further edits leave it; `prefix`/`code`/`name`/`created` are `read_only_fields`; non-owner → 403 `Not owner of experiment sheet!` |
| `delete-header` (POST) | `{"header_id": "<uuid>"}` | **200 with an empty body** | order: sheet lookup → **404** `{"detail":"Experiment sheet object not found!"}`; prefix claim of the **sheet row**; then owner check, whose body is the *different* string **`{"detail":"Not owner of runsheet!"}`** (`views.py:521-563`); a step with `operator_stop != ""` blocks deletion → **400** `{"detail":"Experiment sheet deletion is disallowed with finished steps!"}`; `is_staff` skips both the owner and the finished-step refusal; success cascades to `Group` and `Step` |
| `reassign-header` (POST) | `{"header_id": "<uuid>", "to_user": "<4-char tag>"}` | **200 with an empty body** | order (`views.py:478-517`): sheet → **404** `{"detail":"Experiment sheet not found!"}`; the **caller's `User` row** (not the claims!) for `restrict_access`/`runsheet_access`; caller prefix check → 403 `Access denied because of experiment sheet prefix!`; staff are exempt from the owner check; the new owner is looked up by `name` → **404** `{"detail":"User account of new owner not found!"}`; the **target** must admit the sheet's prefix → 403 prefix |

### 3.2 Sample groups

| Route | Request body | Response | Behaviour measured |
|---|---|---|---|
| `add-group` (POST) | `{"header_id": "<uuid>", "label": str, "size": int}` (`description`, `sample_type` optional) | **all** groups of the sheet, `order_by('id')`; row keys `id, label, header_id, description, sample_type, size, prefix` | `header_id` serialises to the FK **UUID string**; `prefix` is copied from the header; 52 rows is the cap → the 53rd answers **500** `{"detail":"Maximum number of groups reached!"}` (an `APIException`, whose default status is 500, `views.py:599`) |
| `edit-groups` (PUT) | a **list** of `{"id", "header_id", …}` | the edited groups | one `serializer.save()` per row → **one `UPDATE runsheets_group` per row** (pinned at exactly 2 for 2 rows); a `header_id` in a row that is not the sheet the row belongs to → **400** `{"detail":"Inconsistent data!"}` |
| `delete-group` (POST) | the **group id as a raw JSON number** | the remaining groups of the sheet | does **not** refuse a group that a step selected: it first clears `selection_method=0, selected_groups=0` on **every unfinished step** of the sheet (`views.py:711`), then deletes; missing id → **404** `{"detail":"Group object not found!"}` |


### 3.3 Process steps and notes

| Route | Request body | Response | Behaviour measured |
|---|---|---|---|
| `add-step` (POST) | `{"header_id": "<uuid>", "selected_recipe_id": "<uuid>"}` (`previous_id` in the body is ignored) | **all** steps of the sheet, in `previous_id` order | the step is a **snapshot**: `process_recipe`, `protocol`, `time_fixed`, `time_per_batch`, `batch_size`, `custom_settings` copied from the `ProcessRecipe`; `process_category`, `tool`, `operator`, `groups`, `dependency`, `time`, `chain` copied from the `ProcessCategory`, with the `*_needed` twins initialised to the same capability (`views.py:785-789, 810-816`); `previous_id` = append at end; `prefix` from the header; `start`/`stop` = the **1990 sentinel** (§6); 128 steps is the cap → **400** `{"detail":"Maximum number of steps reached!"}` (a `ParseError`, `views.py:764` — the two caps answer with different statuses); a recipe in a category the caller may not see → **500** containing `No access to category` |
| `edit-step` (POST) | `{"id": <int>, …}` plus any of the **12 whitelisted keys**: `tool_needed, operator_needed, selection_method, selected_groups, customization_needed, custom_settings, dependency_needed, chain_needed, time_fixed, time_per_batch, time_delta, time_delta_sign` (plus `protocol`/`customization`/`same_day_needed` handling, `views.py:840-847`) | **the single edited step** (not the sheet's list) | keys outside the whitelist are **silently dropped** — `notes`, `previous_id`, `header_id`, `operator_stop`, `process_recipe` cannot be written here; `dependency_needed` **and** `chain_needed` both true → **400** `{"detail":"Dependency and chain functions cannot both be active!"}`; a finished step (§"finished") → **400** `{"detail":"Edit not permitted for finished step!"}` |
| `startstop-step` (POST) | the **step id as a raw JSON number** | `[step]` — a one-element list | a **three-state toggle**: no `operator_start` → set it to the session tag + `start=now`; else no `operator_stop` → set it + `stop=now` + freeze the group selection into `stop_groups`; else **nothing happens** (a third call changes neither operator nor dates). **No ownership check** — any session whose prefix claim admits the step drives it, and the sheet may be active |
| `cancelstart-step` (POST) | the **step id as a raw JSON number** | **all** steps of the sheet | clears `operator_start` **only** when the step is started and not stopped; the `start` **date is left untouched**; already-finished and never-started steps are no-ops; unknown id → **404** `{"detail":"Object not found!"}` |
| `delete-step` (POST) | the **step id as a raw JSON number** | the remaining steps | finished step → **400** `{"detail":"Deletion not allowed when step has already finished!"}`; otherwise the row is deleted and the sheet is renumbered 0..n-1 in **two batched UPDATEs** (park-then-place) of the rows that moved (prompt 13 commit D, §9); unknown id → **404** `{"detail":"Step object not found!"}` |
| `move-step` (POST) | `[step_id, offset]` (a two-element JSON array) | **all** steps of the sheet, in the new order | positions are **renumbered from 0 across the whole sheet** after every move, applied as **two batched UPDATEs** (park-then-place; PostgreSQL checks the unique index row by row inside one statement) so a 3-row swap costs two `UPDATE`s; touching or jumping over a finished step → **400** `{"detail":"Step movement affecting finished step not allowed!"}`; `previous_id + offset` outside the range → **400** `{"detail":"Step movement is out of range!"}` |
| `add-note` (POST) | `{"id": "<step uuid-ish id>", "note_text": str}` | the **whole stored `notes` value** — a JSON *string* containing a JSON array, so the client decodes twice (§5) | appends `{"name": tag, "user_id": "<user uuid>", "text": note_text}`; the author is stamped **from the session**, whatever the body claims; **no ownership check and no draft-state check** (an active sheet can be annotated); HTML stripped (`views.py:978`); empty text → **400** `{"detail":"Empty note not permitted!"}`; finished step → **400** `Edit not permitted for finished step!`; unknown step → **404** `{"detail":"Object not found!"}` |
| `delete-note` (POST) | `{"id": <step id>, "note_index": int}` | the whole remaining `notes` value (double-encoded, §5) | allowed for the **author of that note or the sheet owner**, else **403** `{"detail":"Not author or owner of experiment sheet!"}`; `note_index` out of range → **400** `{"detail":"Note to be deleted not found!"}`; a step with **no notes stored at all** → **400** `{"detail":"JSON storage error!"}` (the `json.loads(None)` path); finished step → 400 `Edit not permitted for finished step!` |

**"Finished" means `operator_stop != ""` — not `stop != SENTINEL`.** A step with a real `stop`
date but an empty `operator_stop` is still editable, movable and deletable
(`views.py:866, 1089, 1144`); a step whose `operator_stop` is set is finished even if `stop` is
still the sentinel. Pinned by `test_finished_means_operator_stop_not_the_stop_date`.

### 3.4 The three guards every layout route runs, in this order

| Order | Refusal | Body |
|---|---|---|
| 1. sheet owner (`header.name` == session tag) | 403 | `{"detail":"Not owner of experiment sheet!"}` |
| 2. draft state (`header.state == 0`) | 400 | `{"detail":"Experiment sheet is not in draft mode!"}` |
| 3. prefix claim (`res` false → allowed; else `header.prefix in get_prefix_list(acc)`) | 403 | `{"detail":"Access denied because of experiment sheet prefix!"}` |

Measured for all seven routes `add-group`, `edit-groups`, `delete-group`, `add-step`,
`edit-step`, `delete-step`, `move-step` (`LAYOUT_ROUTES`). Routes that skip a guard are the
interesting ones: `startstop-step`, `cancelstart-step`, `add-note` (no owner, no state),
`delete-note` (owner replaced by author-or-owner), `update-header` (owner only),
`edit-header` (owner only, no state), `reassign-header` (prefix from the **row**, staff exempt).

All three run the owner → draft-state → prefix guard chain of §3.4.

  `delete-note` are `POST` with the id inside the body.
* The three backup "create" routes are **GET** — a read verb that writes to disk.
* `test_anonymous_wall` walks all 30 route/verb rows; `test_verb_table_is_pinned` re-derives the
  table from the URLconf, so renaming a handler method fails the build.

  sheets it cannot own. This is defect **S14** (`00-CONTEXT.md` §6.2): fix it once in `shared`.
* A missing, expired or wrongly-signed cookie is the **401 with a list body**; so is a `KeyError`
  inside a guard, because the whole guard sits inside the view's `except:`.

## 4. What a well-formed but empty body `{}` does today

Twelve routes answer **Django's HTML 500 error page** — not JSON — because the missing-key
`KeyError` is raised *outside* the view's `try:` block (only the auth guard sits inside it).
`Client(raise_request_exception=False)` is required to observe them, and a client gets HTML where
it expects `{"detail":…}`.

| Route | user | staff | superuser |
|---|---|---|---|
| `add-group`, `add-note`, `add-step`, `create-header`, `delete-header`, `delete-note`, `edit-groups`, `edit-header`, `edit-step`, `get-headers`, `move-step`, `reassign-header` | **HTML 500** | **HTML 500** | **HTML 500** |
| `cancelstart-step`, `delete-step`, `get-runsheet-data`, `update-header` | 404 | 404 | 404 |
| `delete-group` | 404 `{"detail":"Group object not found!"}` | 404 | 404 |
| `startstop-step` | 404 `{"detail":"Object not found!"}` | 404 | 404 |
| `get-utilization-data` | 403 (not controller) | **404** `{"detail":"Insufficient input information!"}` | 404 |
| `create-random-headers` | 403 (not superuser) | 403 | **500** `{"detail":"Not in debug mode!"}` |

`edit-step` is in the first group for a different reason than `edit-header`: `edit-step` does
guard its keys, but `request.data["id"]` is read before the guard. Both are pinned per route by
`test_empty_json_body_answers_todays_missing_key_behaviour`.

## 5. JSON columns: two of the four are double-encoded

| Column | Written by | What the row actually holds | What the API returns |
|---|---|---|---|
| `Header.filenames` | `create-header` (`{}`), `edit-header` | real JSON object | the object |
| `Step.custom_settings` | `add-step` (copied from the recipe), `edit-step` | real JSON array | the array |
| `Step.notes` | `add-note`, `delete-note`, `create-header` (copy) | `json.dumps(list)` → a JSON **string**, i.e. `jsonb_typeof(notes) = 'string'` (`views.py:1007, 1066`) | the stored **string**, itself re-encoded by the renderer → the client must `json.loads` **twice** |
| `Step.stop_groups` | `startstop-step` when stopping (`views.py:921`) | same, a JSON string | same, double-encoded |

Reading is symmetric damage: `json.loads(step_instance.notes)` on a value the ORM has already
decoded (`views.py:998, 1042`). Both note routes therefore crash into
`{"detail":"JSON storage error!"}` (400) rather than reporting a 500 when `notes` is `None` —
which `add-step` never writes, so a step without notes has `notes IS NULL`, not `""`.

## 6. Dates: no defaults, no nulls, one sentinel, two precisions

* `Header.created, last_update, earliest_date, completion_date, activation_date` and
  `Step.start, stop` are `DateTimeField(blank=True)` — **`null=False`, no default**, and the
  `auto_now*` / `auto_now_add` arguments are commented out in `models.py:17-24, 63-64`.
  Creating a `Header` or `Step` without them raises `IntegrityError`
  (`test_creating_a_header_or_step_without_dates_raises_at_the_database`).
* **No `datetime.min`, no `0001-01-01`, no year-1 sentinel exists anywhere in this app.** The
  only sentinel is `Step.start = Step.stop = 1990-01-01T00:00:00Z` (rendered
  `"1990-01-01T00:00"`), written by `add-step`, by the `create-header` copy path and by
  `create-random-headers`. It is what makes a fresh step "schedulable long ago" for the scheduler,
  and it is the value `get-runsheet-data` reports for an unstarted step.
* Two precisions for the same column: `create-header` truncates `created`/`last_update`/
  `activation_date` to the **minute**; `update-header` writes **microseconds**. A sheet that has
  been pinged through `update-header` compares unequal to its own `created`.
* Serializers emit `"%Y-%m-%dT%H:%M"` for the five `Header` dates and for `Step.start`/`stop`, so
  the wire format silently drops seconds; the raw column keeps them.

### 6.1 Schema proposal for the seven date fields (prompt 11 §4.3) — **awaiting approval**

What §4.2 assumed is not true of this schema: there is **no `0001-01-01` and no `datetime.min`
anywhere** (proven by `test_the_only_sentinel_in_this_app_is_1990_on_the_step_dates`), so the
"data migration that normalises sentinel values to NULL" has exactly one candidate — the 1990
marker on `Step.start`/`Step.stop` — and that marker is not a forgotten blank, it is the value
three apps compare against:

| Site | What it does with the sentinel |
|---|---|
| `views.py:153-154` (`create-header` copy), `:293-295` (`create-random-headers`), `:814-815` (`add-step`) | writes `'1990-01-01T00:00:00'` as a **string into the serializer form**, which is how a blank-looking `blank=True` column gets a value at all |
| `get-runsheet-data` (`StepSerializer`) | reports it verbatim as `"1990-01-01T00:00"` — the frontend's "not started yet" test today |
| `views.py:886-927` (`startstop-step`) | decides start/stop from `operator_start`/`operator_stop`, **never** from the dates, so it is the one consumer a NULL would not break |
| `runsheets/utils.py:72-82` (`get-utilization-data`) | filters `start__gte` / `stop__lte` over finished steps; a NULL silently drops the row from the report |
| `scheduling/utils.py:639-640` | `items['start'].fillna(pd.Timestamp("19900101"))` — the worker **re-creates the sentinel** when a join produces NaN |

Recommendation, per field:

* `Header.created`, `Header.last_update` — **keep `NOT NULL`, drop the lie.** `blank=True` only
  hides them from form validation; every route computes them itself, and no consumer can render a
  missing one. Do **not** switch to `auto_now_add`/`auto_now`: `create-header` truncates to the
  minute and `update-header` writes microseconds, and the sheet list orders/filters on `created` —
  those two precisions are visible today (F19) and changing them changes
  the response bodies. Instead: remove `blank=True`, keep the views authoritative, and let DRF
  reject an omitted value with a proper 400 rather than an `IntegrityError`.
* `Header.earliest_date`, `completion_date` — **keep `NOT NULL`.** They are always derived
  (nearest hour + 1 h, + 1 day) and the scheduler compares `earliest_date <= interval`; a NULL
  would make a sheet permanently unschedulable rather than immediately schedulable, which is the
  opposite of the §4.2 worry and needs its own decision.
* `Header.activation_date` — the only genuine candidate for `null=True`: it duplicates `created`
  while the sheet is a draft and is stamped only on the way into `state == 1` (`views.py:456-457`).
  NULL would be honest ("never activated"), but it reaches `HeaderSerializer` and therefore the
  sheet editor, so it is a frontend-visible contract change.
* `Step.start`, `Step.stop` — the sentinel belongs to the scheduler as much as to `runsheets`
  (`scheduling/utils.py:639-640`), so normalising it to NULL cannot be a `runsheets`-only change.

Proposed migration, **not written and not applied** (prompt 11 §4.3 says wait; prompts 13 and 16
own the two apps involved): one reversible data migration `UPDATE runsheets_step SET start=NULL,
stop=NULL WHERE start='1990-01-01 00:00:00+00'` shipped **in the same release** as the
`get-utilization-data` window rewrite (prompt 14), the `StepSerializer` null handling (prompt 13),
and the removal of the `fillna(19900101)` fallback (prompt 16). Reversibility is only nominal —
re-writing the sentinel cannot recover which rows were genuinely never started.


## 7. `get-runsheet-data` — the payload the whole editor is built on

`PUT /api/get-runsheet-data`, body = the **header code as a bare JSON number**.

```jsonc
{
  "header":      { /* HeaderSerializer, 16 keys, exact order */ },
  "groups":      [ /* GroupSerializer, 7 keys, order_by('id') */ ],
  "steps":       [ /* StepSerializer, order_by('previous_id') */ ],
  "categories":  [ /* resources.ProcessCategory, active=True only */ ],
  "recipes":     [ /* resources.ProcessRecipe, active=True only */ ],
  "sampletypes": [ /* resources.SampleType,   active=True only */ ]
}
```

* **Top-level key order is part of the contract**: `header, groups, steps, categories, recipes,
  sampletypes`.
* `header` key order: `prefix, title, id, code, name, created, activation_date, last_update,
  earliest_date, completion_date, budget_code, involved, state, priority, description, filenames`.
* `groups` key order: `id, label, header_id, description, sample_type, size, prefix`.
* `steps[i]["header_id"]` is the header's **UUID string**, taken from the `header_id_id` attname —
  the FK is never dereferenced, which is why there is no N+1 (§9).
* **`groups` are in insertion order (`order_by('id')`), not label order.**
  `runsheets/group_selection.py::select_group_flags` (prompt 14; was `runsheets/utils.py:156`)
  turns the group rows into a positional list, and `Step.selected_groups` is a **bitmask keyed
  on that position**. Re-ordering this list by label silently re-interprets every stored
  selection. The same bit positions are read by `scheduling/utils.py`, which now calls the
  **same function** instead of keeping its own copy (§15).
* **`steps` are in `previous_id` order** (`views.py:1231`), which `move-step` renumbers from 0.
* The three resource lists are **`active=True` only**, and `RestrictedCategoriesMixin`
  (`resources/views.py`) hides categories the caller's claims exclude.
* Prefix claim failure → **403** `{"detail":"Access denied because of experiment sheet prefix!"}`;
  unknown code → **404** `{"detail":"Object not found!"}`.
* **6 SQL queries whatever the sheet size** — measured at 5 steps and at 200 steps.

## 8. `get-utilization-data` — a CSV handed to the JSON renderer

`PUT /api/get-utilization-data`, controller-only. Body keys (12): `month`, `year`, `include_all`,
`category`, `recipe`, `code`, `author`, `title`, `amount`, `duration`, `tool`, `operator`.

Served by `runsheets/views/utilization.py` over `runsheets/utilization.py::UtilizationWorker`
(prompt 14; both were `views/_legacy.py` and `runsheets/utils.py`). The wire shape is unchanged;
what changed is listed in §15.

* Non-empty result: **200**, `Content-Type: application/json`, body = the **JSON-encoded CSV
  string** — `Response.data` is set to `report.to_csv(index=False, lineterminator="\n")`, so
  `json.loads(response.content)` must run before the CSV is parsed.
  Header line: `Experiment sheet,Category,Recipe,Equipment utilization,Operator utilization,Duration,Title,Owner,Budget code,Sample amount`.
  Byte-for-byte pinned by `tests/golden/utilization.csv`.
* Empty result: **200 with a completely empty body and no `Content-Type` header at all** — that
  absence is the only way a client can tell "no rows" from "one empty row".
* The window is the calendar month in the frontend timezone and is **half-open**:
  `[first instant of the month, first instant of the next month)`. A step spanning the month
  boundary is reported in **neither** month (apportionment would change every number; §15).
  The old upper bound was the last day at `23:59:59.000000` with `stop__lte`, so a step ending
  `23:59:59.500000` was dropped from the month it belonged to.
* Only rows with both `operator_start` and `operator_stop` set (finished steps) are collected.
  Both columns are `NOT NULL` CharFields, so `__exact=''` cannot miss a NULL row (§4 verified).
* `Sample amount` is the **sum of the sizes in the step's frozen `stop_groups`** (`json.loads`,
  not `pd.read_json`), or `0` when the step has no frozen list. A row that cannot be decoded is
  zeroed, **logged by step id and counted** — it no longer zeroes the rows after it (§15).
* All twelve keys are validated by `UtilizationRequestSerializer`. An absent `month`/`year` is
  still the route's **404** `{"detail":"Insufficient input information!"}` (checked first);
  a missing or non-boolean flag, `month=13`, or an out-of-range year is now **400**
  `{"detail":"Invalid report input!"}`. Both used to be Django's **HTML 500** — a `KeyError` /
  `ValueError` raised outside the view's `try`, and only on a month that had rows (§15).
* **Access control: the caller's prefix restriction is NOT applied.** A session limited to
  prefix `B` still reads prefix `A`'s `Owner`, `Budget code` and `Title`. Disclosed, not fixed —
  restricting the rows changes the CSV for restricted users, which is a contract decision (§15).

## 9. Query cost as measured today

| Route | Cost | Note |
|---|---|---|
| `get-runsheet-data` | **6 queries at 5 steps and at 200 steps** | no N+1; prompt 11 §6 predicted one and the prediction is **false** |
| `delete-step` | **1 DELETE + two batched `UPDATE`s** (park-then-place) of the rows that moved — prompt 13 commit D; was 1 DELETE + one single-row `UPDATE runsheets_step` per later step (12 steps → ≥ 11 UPDATEs) | pinned by `test_delete_step_renumbers_the_whole_sheet_in_one_batched_update`; the renumber runs under the header lock (§14) |
| `move-step` | **two batched `UPDATE`s** whatever the distance — prompt 13 commit D; was one `UPDATE` per row of the sheet | pinned by `test_move_step_is_positional_and_rewrites_every_row`; runs under the header lock (§14) |
| `edit-groups` | **one `UPDATE runsheets_group` per row in the body** | `views.py:620-678`; prompt 12 wrapped the loop in one transaction, so the cost is unchanged but a failure no longer commits half of it (§13) |
| `delete-group` | 1 bulk `UPDATE` (clears selections) + 1 `DELETE` + the response list | `views.py:711`; prompt 12 put all three in one transaction (§13) |
| `delete-header` | **10 queries at 5 groups × 20 steps and at 2 groups × 5 steps** (measured by prompt 12, §13) | the cascade is `on_delete=CASCADE` in Postgres, not a loop in Python: no N+1, and the `scheduling` item rows go with the sheet |

Commit E adds lock acquisitions inside the write routes' existing transactions (one or
two `SELECT ... FOR UPDATE` per request — the §14.1 table). **No query-cost pin counts
queries on those routes, so none moved:** `tests/test_runsheets_contract.py` passed
unedited and the full suite is 945 (943 at commit D plus the two new race tests).

## 10. Which other apps' data each route returns

| Route | Foreign data in the response |
|---|---|
| `get-runsheet-data` | `resources.ProcessCategory`, `resources.ProcessRecipe`, `resources.SampleType` (active-only, category-restricted by `RestrictedCategoriesMixin`) |
| `add-step` | a `ProcessRecipe` row and its `ProcessCategory` — **copied into the step**, never referenced afterwards |
| `reassign-header` | `shared.User` (looked up by `name`) |
| `get-utilization-data` | `resources` names via the step rows themselves; produces a CSV, not JSON |
| the 8 backup routes | `scheduling.SchedulingPriorityItem`, `ToolItem`, `WaitItem` are **deleted** before a restore (`services.py:43`) |

## 11. Findings (prompt 11 §6) — reported, not fixed

One line each, with `file:line`. This is the input for prompts 12/13/14.

**First line, as requested:** `create-random-headers` **is** authenticated — it needs a valid
cookie, then `check_authentication_superuser` (the `spr` **claim**), then `settings.DEBUG`;
with `DEBUG=False` (every real deployment) it answers 500 `Not in debug mode!`. If it ever runs it
mass-creates headers (codes from `max+1`), groups and steps with random data across **all**
prefixes, bypassing the prefix-claim checks the normal create path applies (`views.py:197-315`).
Recommendation: drop the route, or gate it on `DEBUG` **before** authentication.

| # | Finding | Where |
|---|---|---|
| F1 | `create-random-headers`: superuser **claim** + `DEBUG`; generates headers/groups/steps for arbitrary prefixes | `views.py:197-315` |
| F2 | **49 bare `except:`** in `views.py` (plus one commented out at `:796`) and 2 in `utils.py` | `views.py:57,202,212,322,384,392,413,421,474,482,487,504,527,535,540,572,580,625,638,684,691,716,730,746,776,837,857,891,898,934,941,967,984,999,1009,1019,1029,1043,1056,1068,1078,1085,1098,1133,1141,1151,1210,1215,1271`; `utils.py:81,134` |
| F3 | **No `transaction` import anywhere in the app** — every multi-write view is non-atomic: `create-header` copy (header + N groups + N steps), `add-step`, `delete-step`, `move-step` (1 DELETE + N UPDATEs), `startstop-step`, `delete-group` (bulk UPDATE + DELETE), `edit-groups` (N saves), `delete-header` (cascade), `add-note`/`delete-note` | `views.py:52-195, 668-739, 1014-1072, 1127-1201, 886-927, 679-721, 620-678, 521-563, 962-1012` |
| F4 | **No `print()` anywhere** in `runsheets` (`grep -rnE '^\\s*print\\(' runsheets` → exit 1) | — |
| F5 | `json.loads` applied to values that are already `JSONField`s: `notes` is decoded by the ORM and re-parsed; the double `json.dumps` write leaves the column holding a JSON **string** | `views.py:998, 1042` (reads), `views.py:1007, 1066` (writes), `utils.py:200`, `views.py:921` (`stop_groups`) |
| F6 | N+1 **predicted but not present** in `get-runsheet-data` (6 queries at 5 and at 200 steps). The linear writers are `delete-step` and `move-step` | `views.py:1118-1119, 1193-1195` |
| F7 | `Step.batch_size` is `null=True` (`models.py:71`); `add-step` copies whatever the recipe holds through a `ProcessRecipeSerializer` dump with keys deleted (`views.py:785-789`), so `None` flows in, and the scheduler divides by it | `scheduling/utils.py:969-974` (`.where(>=1, other=1)` then still `NaN`) |
| F8 | `state` compared to **bare integers, no named constant anywhere**: `state: 0`, `state = 0`, `priority = 1` on create; `state__lte=1` in the list filter; `form['state'] == 1 and old_state != 1` for the activation stamp; `getattr(header_instance,'state') != 0` in seven guards | `views.py:109,177-178,246-247,341,344,457,586,644,700,752,866,1105,1158` |
| F9 | `selection_method` magic numbers `0..5` (`views.py:711` resets to `0`; `utils.py:159-171` interprets `1/2/3` and `>3`), duplicated in the scheduler | `runsheets/utils.py:159-171`, `scheduling/utils.py:901-936` |
| F10 | `get_prefix_list` is a **copy-paste** of `resources/views.py:84` and indexes `alphabet[i]` by bit position, so `acc >= 2**26` raises `IndexError` outside any handler → HTML 500 | `views.py:29-43` |
| F11 | `models.CharField.register_lookup(Length, 'length')` is a **global** monkeypatch whose only user is **another app** | `models.py:6`, `scheduling/views.py:91` |
| F12 | `edit-header` indexes nine body keys without a guard → HTML 500 | `views.py:438-439` |
| F13 | `HeaderSerializer` lists `created` in `read_only_fields` **and** declares it explicitly; the declaration wins, so the serializer accepts a client `created` | `serializers.py:8,14` |
| F14 | **Fixed by prompt 21.** `create-runsheets-internal-backup` used to **crash (HTML 500) as soon as a `Group` or `Step` row existed**: `write_payload` did a plain `json.dump` of `serializer.data`, and `header_id` from `GroupBackupSerializer`/`StepBackupSerializer` (`fields = "__all__"`) is a raw `UUID` the stdlib encoder refuses. `write_payload` now passes `default=str`, so the key is written in its canonical hyphenated string and parsed back by the same serializers | `shared/backup.py::write_payload`, `serializers.py:39` |
| F15 | `ExternalBackupView` is mounted on two paths carrying both verbs, so upload is GET-able and download PUT-able | `services.py:59-61` |
| F16 | Two different bodies for the same refusal: `Not owner of experiment sheet!` (13 routes) vs `Not owner of runsheet!` (`delete-header`) | `views.py:547` |
| F17 | `delete-group` silently clears `selection_method`/`selected_groups` on every **unfinished** step instead of refusing a referenced group | `views.py:711` |
| F18 | `startstop-step`, `cancelstart-step` and `add-note` have **no ownership check**; `delete-note` substitutes author-or-owner. Any session whose prefix claim admits the sheet can start, stop, undo and annotate a colleague's run | `views.py:886, 929, 962, 1014` |
| F19 | One `last_update` column, **two precisions**: `create-header` truncates `created`/`last_update`/`activation_date` to the minute (`now.replace(second=0, microsecond=0)`), while `HeaderMixin.update` assigns `datetime.now(...).astimezone().isoformat()` — a **string**, microseconds and offset included — so a sheet pinged by the editor no longer compares equal to its own `created` | `views.py:97-98` vs `views.py:47-49` |

**Closed by prompt 12 (Phase 5b), with the evidence in §13:**

* **F8** — `state` has names now: `runsheets/enums.py::HeaderState`, read by both apps, with
  the domain and the transition table in `docs/runsheet-states.md`. The seven bare `!= 0`
  guards are `require_draft`, the two `state__lte=1` filters name `HeaderState.ACTIVE`, and
  the scheduler's `state=1` is `HeaderState.ACTIVE`.
* **F10** — `get_prefix_list` is one copy in `shared/utils.py` (prompt 12 §3.2), imported by
  `resources/views.py` and `runsheets/views/*`; the `runsheets` copy is gone with `views.py`.
* **F3 (partly)** — `runsheets` now imports `transaction`: `create-header` (both paths),
  `create-random-headers`, `edit-groups` and `delete-group` are atomic. The step routes
  (`add-step`, `delete-step`, `move-step`, `startstop-step`) belonged to prompt 13 and
  were still non-atomic at that point.
* **F3 (closed for `views/steps.py`, `views/notes.py`, `views/groups.py`)** — prompt 13
  commits A–E: every step and note writer is atomic now, and the writers that
  read-modify-write a `Step` row hold its row lock (§14). `runsheets/views/_legacy.py`,
  now only `GetUtilizationData` (prompt 14), has no `transaction` at all.
* **F7 (half)** — prompt 13 commit F: `Step.batch_size` carries
  `MinValueValidator(1)` (`models.py`, migration `0005`), the mirror of the
  `resources` C9 fix; `add-step` can no longer store a 0 through the serializer, and
  migration `0006` repairs the existing 0 step rows (`normalise_step_batch_size`; the
  recipe side was repaired by `resources/0002`). The NULL half stays by design — NULL
  is the "no batching" marker the scheduler's `fillna(0)` catches — and
  `report_step_values` counts it (§14.2).
* **F9 (half)** — prompt 13 commit F: `edit-step` refuses a `selection_method` outside
  0..5 with **400** `Selection method is out of range!` (§14.2), so the scheduler's
  fall-through to "all groups" is unreachable from the write path; the interpretation
  itself lived in `runsheets/utils.py` and `scheduling/utils.py` until prompt 14 closed it
  (§15.1).
* **F1 (partly)** — the code race is fixed (§13); the route is still superuser-claim +
  `DEBUG` and still writes across all prefixes, and it now has a second defect (§13, empty
  `Step` table).
* **F2 (partly)** — the header and group modules carry no bare `except:` left; the ten
  classes in `runsheets/views/_legacy.py` (prompts 13/14) still do.
* **F17** — verdict: no dangling bitmask (§13). The silent-clear behaviour is kept and
  documented rather than changed into a refusal.

**Closed by prompt 14 (Phase 5d), with the evidence in §15:**

* **F5** — the `stop_groups` half is resolved: the report decodes the column with
  `json.loads` (one decode of a JSON *string*, prompt 13's C21 verdict) instead of
  `pd.read_json`, which treated the value as a **path**. The `notes` read paths are
  untouched and stay deferred with the double-encoding ruling (§5).
* **F9 (closed)** — the `selection_method` magic numbers now have **one** interpreter,
  `runsheets/group_selection.py::select_group_flags`, called by both `GroupsWorker` and
  `scheduling/utils.py`; the two copies cannot drift again. The numbers themselves stay
  (the frontend sends them), but they are read in one place and tabulated in §15.
* **F2 (closed for `runsheets/utils.py`)** — that module is gone; its two bare `except:`
  are a per-row typed `except` in `runsheets/utilization.py` and an `AUTH_ERRORS` tuple in
  `views/utilization.py`. `views/_legacy.py`, the last module that carried them, is gone
  too: `grep -rnE "^\s*except\s*:" runsheets/` now returns **nothing** — the app has no
  live bare `except:` statement left (the remaining matches are comments naming them).

## 12. Where each promise is pinned

`tests/test_runsheets_contract.py` sections map 1:1 to this file:

| § of this doc | Test section |
|---|---|
| 2 verb table, 405-before-auth | §1 `test_urlconf_mounts_exactly_the_28_measured_paths`, `test_verb_table_is_pinned`, `test_no_route_responds_to_delete`, `test_one_class_answers_both_backup_download_and_upload_paths`, `test_unimplemented_verb_answers_405_before_authentication` |
| 1 guard levels | §2 `test_anonymous_wall` (30 rows), `test_backup_routes_are_superuser_only`, `test_create_random_headers_is_superuser_only_and_debug_gated`, `test_get_utilization_data_needs_the_controller_claim_not_superuser`, `test_expired_or_foreign_cookie_fails_closed` |
| 4 missing keys | §3 `test_empty_json_body_answers_todays_missing_key_behaviour` |
| 7 `get-runsheet-data` | §4 shape/key order/orderings, inactive-resource filter, prefix claim, constant query cost |
| 5 JSON columns | §5 `test_notes_round_trip_is_double_encoded`, `test_stop_groups_is_stored_as_a_json_string` |
| 3.1 headers | §6 create path, copy path, prefix claim, `test_get_headers_needs_all_six_keys_and_paginates_by_code_desc` |
| 3.4 three guards | §7 parametrised over `LAYOUT_ROUTES` (draft, ownership, prefix) |
| 3.3 `add-step` | §8 recipe snapshot, restricted category, 128/52 caps |
| 9 query cost, "finished" | §9 move/delete, `edit-step` whitelist, dependency conflict, group routes |
| 3.3 running a step | §10 `test_startstop_step_is_a_three_state_toggle_without_ownership_check`, `test_cancelstart_step_only_undoes_a_started_but_unstopped_step` |
| 3.3 notes | §11 add-note, refusals, author-or-owner |
| 3.1 header routes | §12 `edit-header` nine keys, activation stamp, `update-header`, `reassign-header`, `delete-header` |
| 8 utilization | §13 CSV wrapping, month window, empty result, unfinished steps — **rewritten by prompt 14**; the sample-amount, flag-validation and bad-month cells moved to `tests/test_runsheets_utilization.py` (§15) |
| backup routes | §14 status + descriptor, empty-domain archives, **F14 fixed** (a UUID foreign key round-trips through `GroupBackupSerializer`; `test_internal_backup_succeeds_with_groups_and_steps`, `test_internal_backup_of_a_populated_domain_writes_json_archives`), event-log round trip and 41-row trim |
| 6 dates, `Step.name` verdict | §15 date columns, IntegrityError, 1990 sentinel, precision split, `test_step_has_no_stray_name_column_defect_c22_is_false` |
| 13 prompt 12 changes | `tests/test_runsheets_headers.py` — one test per changed cell, named in §13 below |
| 14 prompt 13 write race | `tests/test_runsheets_steps.py` — `test_a_note_written_mid_stop_cannot_unstop_the_step`, `test_two_concurrent_add_notes_preserve_both_notes` (both forced by `wait_for_blocked_step_writer`), plus the commit-D ordinal tests |
| 14.2 prompt 13 write validations | `tests/test_runsheets_steps.py` — `test_add_step_validates_the_selected_recipe`, `test_add_step_refuses_a_recipe_whose_category_is_not_active`, `test_edit_step_refuses_a_selection_method_above_five`, and the two `integrity.py` function tests (all named in §14.2 below) |
| 14.3 prompt 13 capability rule | `tests/test_runsheets_steps.py` — `test_edit_step_refuses_a_needed_flag_without_its_capability` (all four pairs refuse; acceptance when the capability is on), plus the un-frozen `test_edit_step_accepts_only_the_twelve_whitelisted_keys` in the contract suite |

## 13. Prompt 12 (Phase 5b) — what changed, and what it answers now

Prompt 12 owned the header and group area: the `views.py` → `views/` split (§6 of the prompt,
plan §5), and the header/group lifecycle fixes T1–T5. The contract suite was **not edited**;
it stayed at 140 passing, which is the evidence that no pinned cell moved by accident. The
new behaviour is pinned in `tests/test_runsheets_headers.py` (27 tests).

| Cell | Was (prompt 11) | Now | Pinned by |
|---|---|---|---|
| `create-header` code allocation | `max(code)+1`, read outside any transaction; a concurrent create took the unique violation through the view → **500** | `next_header_code()` reads `Max('code')` inside the caller's transaction; a code collision is retried per `atomic()` up to `HEADER_CODE_ATTEMPTS = 5`, then 500 `Experiment sheet code is in use, please retry!`. A *different* unique violation is not retried | `test_create_header_retries_after_losing_the_code_race`, `test_only_a_code_collision_is_retried` |
| `create-header` (copy) source | `code_copy` read **any** sheet in the database, whatever the caller's prefix claim | the **source** must clear the same prefix list as the destination → **403** `Access denied because of experiment sheet prefix!` | `test_copying_from_a_prefix_the_caller_may_not_read_is_refused` |
| `create-header` (copy) prefixes | the copy's `Group`/`Step` rows kept the **source** sheet's prefix (C12's sibling) | re-stamped with the **destination** prefix, so sheet and layout agree | `test_a_copy_carries_the_destination_prefix_not_the_source_one` |
| every write in `create-header` | committed row by row; a failure half-way left a sheet with half its layout (C3) | one transaction per request (`create_header_atomically`); the copy path and the random batch both roll back whole | `test_create_header_copy_is_one_transaction`, `test_a_failed_random_batch_leaves_no_sheets_at_all` |
| `edit-header` `state` | any integer accepted; `state: "x"` → 500; `ACTIVE -> DRAFT` and `CLOSED -> *` stored | **400** `Unknown experiment sheet state!` outside `STATE_DOMAIN`, **400** `Experiment sheet state transition is not allowed!` for a forbidden move; the legal moves and the same-state edit still answer 200. Table: `docs/runsheet-states.md` | `test_edit_header_refuses_a_state_the_app_has_no_name_for`, `test_edit_header_refuses_forbidden_transitions`, `test_edit_header_still_answers_200_for_every_legal_transition` |
| `create-random-headers` | one `max(code)+1` per sheet inside the loop, no transaction | `next_header_code()` per iteration, whole batch in one transaction, sheets written as `HeaderState.ACTIVE` | `test_create_random_headers_starts_every_sheet_active` |
| `edit-groups` | one `UPDATE` per row, committed as it went; group N of N+1 failing left the earlier ones renamed | one transaction for the whole body; a failure rolls every row back | `test_edit_groups_rolls_the_whole_body_back` |
| `delete-group` | verdict asked for in writing: does it leave a dangling bitmask? | **No** — `selection_method=0, selected_groups=0` is written on every *unfinished* step before the group goes; finished steps keep their record. Now inside one transaction | `test_delete_group_clears_the_selection_bit_of_every_unfinished_step` |
| `delete-header` | verdict asked for in writing: cascade and query cost | one `delete()` cascades groups, steps, `steps_groups` and every `scheduling` item (`on_delete=CASCADE`, `scheduling/models.py:78,178,207,236,265`); **10 queries at both 26 rows and 8 rows** — constant cost, no N+1 | `test_delete_header_cost_does_not_grow_with_the_sheet` (both shapes) |
| `Group` ordering | a comment ("order in database is order in groups") plus three `order_by('id')` call sites | `Group._meta.ordering = ("id",)` (migration `runsheets/0002_alter_group_options.py`, no new column); the explicit `order_by('id')` calls stay | `test_group_ordering_is_declared_on_the_model_and_is_the_primary_key`, `test_group_ordering_survives_a_query_that_does_not_ask_for_it` |
| the guards | bare `except:` around auth, bare `object.objects.get` + manual compare | `AUTH_ERRORS = (jwt.PyJWTError, RuntimeError)`, `LOOKUP_ERRORS = (ValidationError, ValueError, TypeError)` via `row_or_not_found`, and the shared `require_sheet_owner` / `require_draft` / `require_prefix_allowed` chain | `test_the_anonymous_wall_survives_the_narrowed_except` (401 preserved on all three paths) |
| `get_prefix_list` | two copies (`runsheets/views.py`, `resources/views.py`) | one copy in `shared/utils.py` with `ACCESS_MASK_BITS` / `PREFIX_ALPHABET`; both apps import it | contract suite unchanged (140) |

**New defect found while writing the tests, reported not fixed — `Fixed by prompt 25 §4`.**
`create-random-headers` crashed on an empty `Step` table — it builds each sheet by copying
random existing steps, so `random.randint(0, len(steps)-1)` is `randint(0, -1)` →
`ValueError: empty range` outside any handler → HTML 500. A superuser on a fresh database
could not seed sheets at all. The product decision prompt 12 deferred ("copy nothing" vs
"copy only steps") was taken in prompt 25 §4: the route now refuses **400** `{"detail":"No
steps to copy! Create at least one step first."}` before the first header is written
(decision recorded in `docs/ledger.md` §5.10), pinned by
`test_create_random_headers_refuses_when_there_are_no_steps_to_copy`, with the one-row
success case beside it proving the feature still runs.

**Deliberately not changed** (recorded so the next prompt does not re-litigate them):

* `delete-header` still runs the `finished_steps` check **outside** the delete's transaction,
  so two concurrent deletes can both pass it. Fixing it changes the row-lock profile of a
  route that is single-user in practice.
* `Group.label` is still not unique per sheet (§4.3 of the prompt asked for a verdict: the
  frontend keys rows by `id`, not `label`, so a duplicate label is a UI problem, not a data
  one; a `UniqueConstraint` would need a data migration over existing sheets first).
* The `code` allocator reuses a code whose loser rolled back with it, and never reclaims a
  code above the maximum: deleting the highest sheet frees that code for reuse, and
  2^31−1 exhaustion is a `PositiveIntegerField` limit nobody will reach. Documented, not
  designed around.

## 14. Prompt 13 (Phase 5c) — steps, notes, and the write race

Prompt 13 owned the step and note area, in eight commits (plan A–H). Landed:
**A** `6fbc9bf` split `_legacy.py` into `views/steps.py`, `views/notes.py` and
`views/data.py` (verbatim), **B** `a33cb3e` narrowed the bare-`except:` families in
those modules, **C** `ac5c6ec` pinned the full `get-runsheet-data` response, **D**
`89ece98` the step-ordinal invariant (§2: `previous_id` NOT NULL and unique per sheet,
batched park-then-place renumbering under the header lock — the §3.3 and §9 cells above
are its current state), **E** `68bec70` the write-race locks of prompt 13 §4/§5
(§14.1), **F** `406d270` the pin-safe §3 write validations (§14.2), **G**
`f944ca7` the capability rule the frozen pin was holding (§14.3), and **H** — the
phase report itself (`prompts/90-session-log.md`); with it prompt 13 (Phase 5c) is
complete.

### 14.1 The lock order — header first, then step

Commit D put the renumbering writers under the header-row lock; commit E extended the
same global order — **Header first, then Step**, stated once in
`views/_base.py::locked_row_or_not_found` and mirrored in `runsheets/integrity.py` —
to the writers that do not renumber. Two writers in opposite orders deadlock and
PostgreSQL kills one: a 500 that looks random.

| Route | Locks, in order | Why this and no more |
|---|---|---|
| `add-step` | header | D: assigns the next ordinal; nothing else is shared |
| `move-step`, `delete-step` | header | D: the renumber UPDATEs rewrite later rows; the lock serialises them against every other sheet writer |
| `edit-step` | header → step | E: `serializer.save()` is a full-object write — without the locks an edit that read the step before a concurrent stop lands the stale `operator_stop`/`start`/`stop` back over it |
| `startstop-step` | header → step | E: the pre-lock fetch still answers the pinned 404 and resolves the sheet; the toggle itself runs under both locks — the header lock against the finished-step guards of move/delete (the edge D's move test deferred), the step lock against the note routes' saves |
| `cancelstart-step` | step | E: writes no sheet-level state and never asks for a header lock, so it cannot join a cycle |
| `add-note`, `delete-note` | step | E: the read-modify-write of `notes`; `delete-note`'s author-or-owner fallback reads the `Header` **unlocked**, so it cannot close a cycle either |
| `delete-group` | header | E: its bulk step `UPDATE` takes step locks only after the header lock — in the old order it mirrored `add-step` and the two could deadlock |
| `edit-groups` | none | writes `Group` rows only; prompt 12's transaction is the whole guarantee |

A lock failure is **not** mapped to a 400/404: `delete-group` takes its header lock
outside the `try` so a lock failure stays a 500 (commit B's precedent), and every
pinned refusal body is untouched — no status code moves for any input.

**What the locks close:** the clobber. A note written mid-stop can no longer land a
stale full-object `save()` over the committed stop (`operator_stop` back to `''` is
exactly what makes the scheduler re-run a finished step), and two concurrent
`add-note`s can no longer drop one of the two notes. Both interleavings are forced
deterministically in `tests/test_runsheets_steps.py`:
`wait_for_blocked_step_writer` polls `pg_locks` until the other session is visibly
blocked on the step row and only then commits — pre-E the blocked statement is B's
stale `UPDATE` (its read already happened, which is the race under test), post-E it
is B's `SELECT ... FOR UPDATE` (the fix). Measured against the pre-E code, both tests
fail with the defect they name: *"the note clobbered the stop back open"* and
`['second'] == ['first', 'second']`.

**Reported, not fixed (C16 precedent):** the *guard reads* that happen before the
locks — `operator_stop` in move/delete-step, the owner and draft guards — still read
pre-lock rows; commit E closes the clobber, not those reads. The scheduler's own
stale snapshot (the worker half of §4) stays open: the worker never writes `Step`
rows, and retracting items it already computed is prompt 16's gated territory.

### 14.2 Write-time validation — commit F

Prompt 13 §3 asked for the validations the scheduler silently assumes. Commit F
enforced four of the six rules at the write path and *reported* the other two — the
fifth was blocked by a frozen pin, the sixth is a per-run condition no migration can
see. Commit G (§14.3) has since enforced the fifth, the `*_needed` capability rule;
the sixth stays reported. The contract suite passed **unedited** through F: no
pinned cell moved, and no query-cost pin counts a query on these routes, so no pin
moved either.

| §3 rule | Where it is enforced | Wire answer on refusal |
|---|---|---|
| `process_recipe` must exist | `views/steps.py::AddStepView`, right after the fetch | **404** `{"detail":"Recipe not found!"}` — the same body the unparseable-id branch already answered; before F a missing row crashed with `recipe.name` on `None` (HTML 500) |
| its category must be one the caller may see | the restricted-category check (prompt 09), untouched | **500** `No access to category that the recipe belongs to!` (pinned) |
| its category must be active | `views/steps.py::AddStepView`, placed *after* the restricted check so the pinned 500 cannot move; every fixture category is active by default, so no existing pin sees it | **400** `{"detail":"Category is not active!"}` |
| `process_recipe` must belong to `process_category` | structural: `add-step` copies both from the same `ProcessRecipe` row, and neither name is writable through `edit-step`'s twelve keys | — |
| `selection_method` in 0..5 | `views/steps.py::EditStepView`, before the row is fetched; non-int values are left to the serializer so today's answer for them does not move | **400** `{"detail":"Selection method is out of range!"}` — above 5 the scheduler falls through to "all groups" (F9) |
| `batch_size >= 1` | `MinValueValidator(1)` on `Step.batch_size` (`models.py`, migration `0005`), the mirror of `resources`' C9 fix; NULL stays valid — it is the "no batching" marker | serializer error → **500** on the existing `APIException` path; a 0 is unreachable from `add-step` once the recipe side is validated (prompt 10) and repaired (`resources/0002`), and migration `0006` repairs the pre-existing step rows |

**The two rules F reported, and what G did with them:**

* *A `*_needed` flag must be `False` whenever its capability twin is `False`* — F did
  not enforce this because the frozen
  `test_edit_step_accepts_only_the_twelve_whitelisted_keys` (prompt 11, `392f2b7`)
  required `edit-step` to keep answering **200** for exactly that pair
  (`{"id": …, "tool_needed": True}` on a `tool=False` step). **Commit G enforced it**
  (§14.3); the two pins it blocked are rewritten in that commit. The scheduler still
  collapses the pair silently (`scheduling/utils.py` builds the resource frame from the
  capability column), and §3's "both operands must be non-null booleans" premise is
  unreachable on the current schema — all eight columns are `NOT NULL` with
  `default=False`, and the dev dump holds no NULLs — so the guard refuses the
  inconsistent *pair*, and `report_step_values` still measures the rows written before
  it (zero in the deployed dev dump).
* *`chain_needed` vs `strict_prioritization`* — `scheduling/utils_mixin.py` disables
  chaining entirely unless the scheduling **run** has `strict_prioritization` on,
  which is per-run config no migration can know: a step with `chain_needed=True` gets
  nothing from a non-strict run and no error. Commit G's ruling enforced the
  *capability* half at the write path (a `chain_needed=True` on a `chain=False` step is
  now refused, §14.3); the *runtime* mismatch — chaining silently disabled in a
  non-strict run — is scheduler-side (prompt 16) and stays reported.
  `report_step_values` counts that population (`chain_needed`).

**The migration half** — `runsheets/migrations/0006_step_integrity_repairs.py` calls
`normalise_step_batch_size()` (repairs `batch_size < 1` → 1, idempotent, the
runsheets half of C9/F7) and `report_step_values()` (eight counts, rewrites
nothing). Measured against the deployed dev dump (`prompts/developmentdb_backup.sql`,
9 step rows over 2 sheets) **every count is zero** — batch_size 0 and NULL: 0 and 0;
`selection_method > 5`: 0 (the values present are 0, 1, 2, 3, 5); all four
`*_needed`-without-capability pairs: 0; unresolvable `(process_category,
process_recipe)` name pairs: 0 — so on the deployed data the migration is a standing
instrument, not a cleanup. (`notes` and `stop_groups` are NULL in all nine rows:
§1's double-encoding ruling has no *data* to repair there either — it is purely a
writer/wire question.)

Pinned by, in `tests/test_runsheets_steps.py` — accept **and** reject per §7:
`test_add_step_validates_the_selected_recipe`,
`test_add_step_refuses_a_recipe_whose_category_is_not_active`,
`test_edit_step_refuses_a_selection_method_above_five` (both boundaries 0 and 5
accept), `test_step_batch_size_validator_and_repair`,
`test_step_values_report_counts_without_rewriting`. The `*_needed` capability rule F
reported here is enforced and pinned in §14.3.

### 14.3 The capability rule, enforced — commit G

Commit F reported §3's `*_needed`-without-capability rule instead of enforcing it,
because the frozen twelve-key pin required `edit-step` to answer **200** for exactly
the inconsistent pair. The user ruling landed commit G: **enforce it at the write
path.** `edit-step` now refuses to store a `*_needed` flag whose capability twin is
off.

| | |
|---|---|
| Where | `views/steps.py::EditStepView`, inside the header→step transaction, after the locked fetch and before the serializer; the pairs are `NEEDED_CAPABILITY_PAIRS` (`tool`/`operator`/`dependency`/`chain`) |
| Wire answer on refusal | **400** `{"detail":"<Capability> function is not available for this step!"}` — e.g. `Tool function is not available for this step!` |
| What is refused | switching a `*_needed` flag **on** while its capability is off. Turning one **off** is always allowed, and editing unrelated fields is never blocked by a pre-existing inconsistent row |
| Capability source | the committed row, read under the step-row lock — capability is not writable through `edit-step`'s twelve keys, so it only changes at `add-step` (copied from the category) |

Why this is safe for the rest of the contract:

* `add-step` copies `tool_needed`/`operator_needed` from the category's capability, so
  a freshly added step is always consistent and never meets the guard;
  `dependency_needed`/`chain_needed` default to `False` and are only settable through
  `edit-step`.
* The `dependency_needed` + `chain_needed` "cannot both be active" refusal is a
  form-only check that fires *before* the fetch, so it still answers its pinned body
  first (`test_edit_step_refuses_dependency_and_chain_at_once` is untouched).
* The three layout guards (owner, draft, prefix) all run before the transaction, so
  `LAYOUT_ROUTES`' `edit-step` body (`{"id": …, "tool_needed": True}`) still answers
  its pinned 403/400 — the guard fires before the capability check is reached.
* The check adds no query (it reads the already-locked row) and no query-cost pin
  counts queries on `edit-step`, so no pin moved.

The two pins the ruling un-froze, rewritten in this commit (not deleted):

* `test_edit_step_accepts_only_the_twelve_whitelisted_keys` (contract) — its step now
  carries `tool=True`, so the whitelisted `tool_needed` flag it sends is consistent;
  the test's actual subject (which keys are dropped) is unchanged.
* `test_edit_step_refuses_a_needed_flag_without_its_capability` (steps) — the commit-F
  tripwire, rewritten as it was written to be when the ruling arrived: it now pins the
  400 refusal for all four pairs and the 200 acceptance when the capability is on.

Pre-existing inconsistent rows are **not** rewritten: `report_step_values` (migration
`0006`) still counts them (zero in the deployed dev dump), and the guard only refuses
to write a new one. Turning a flag off clears a row; a bulk repair migration is a
follow-up the ruling did not ask for.

## 15. Prompt 14 (Phase 5d) — the utilisation report, pandas misuse, `GroupsWorker`

Prompt 14 owned `runsheets/utils.py`, `GetUtilizationData` and `GroupsWorker`. Landed:
`runsheets/utilization.py` and `runsheets/views/utilization.py` (the view module was
`views/_legacy.py`, whose last class it now holds), `runsheets/group_selection.py`,
`shared/data.py` (the timezone tables, out of `scheduling`), and
`UtilizationRequestSerializer`. `runsheets/utils.py` and `views/_legacy.py` are **deleted**;
`cython/setup.py` compiles the four new modules and no longer those two.

The suite went **951 → 1023 passed** (73 new tests in `tests/test_runsheets_utilization.py`,
plus one contract test folded into another). Four contract pins were **rewritten, not
deleted**, because the prompt un-froze them: the three `get-utilization-data` cells of §8
and `test_stop_groups_written_by_startstop_step_is_a_json_string` (the parity flip below).

### 15.1 The golden CSV, and the one byte group that moved

`tests/golden/utilization.csv` is the fixture's exact bytes;
`tests/golden/utilization.pre-prompt14.csv` is the **same fixture through the code as it
was before the prompt**. The §8 definition of done asks for byte equality and says to stop
and explain if it cannot be had. It cannot, and the explanation is one sentence:

> **The §6 merge rewrite changed no bytes. The §4 window fix added a row, and that row is
> the only fractional-second `Duration` in the fixture — pandas renders a whole
> `timedelta64` column at the resolution its widest value needs, so admitting it widens
> every `Duration` in the report from `0 days 01:00:00` to `0 days 01:00:00.000000`.**

Measured directly (`pandas 3.1.2`): an all-whole column writes `0 days 01:00:00`; the same
column with one `…00.000005` value writes `.000000` on **every** row. So the widening is a
consequence of the fix the prompt asked for, not of the rewrite, and in production — where
`Step.stop` comes from `datetime.now()` — any month containing a sub-second stop has always
rendered this way. `test_the_snapshot_difference_is_exactly_the_two_fixes` pins the whole
argument: exactly one row is added, exactly one cell changes value (`0` → `12`), and the
`.000000` is the only other difference.

Line endings (§1): `to_csv` with no path uses `os.linesep`, so the old host wrote CRLF and
this one writes LF. `lineterminator="\n"` is now explicit (`CSV_LINE_TERMINATOR`), pinned
directly rather than through the golden file so a golden committed on one host cannot hide
a regression on the other.

The `:61` "without `to_dict` 'name' is converted to int for some godawful reason" claim
is **false on pandas 3.1.2**: the numeric owner `1234` renders `1234`, and the rewrite
dropped the `.squeeze().to_dict()` round-trip entirely. Pinned rather than carried.

### 15.2 The sample amount, and what the bare `except:` was hiding

`pd.read_json(stop_groups)` treats its argument as a **path**, so it raised
`FileNotFoundError` on the first row that had a frozen group list — the bare `except: pass`
around the whole loop swallowed it and the column stayed `0` for the rest of the sheet.
Because the exception escaped the inner loop, **every** row of **every** sheet after the
first non-empty one was zeroed: the report was not understating one number, it was
understating the whole `Sample amount` column. `Step.stop_groups` holds a JSON *string*
(defect **C21**, prompt 13 §1), so the decoder is `json.loads`.

Now: one `try` **per row**, typed `except (TypeError, ValueError, KeyError)`, a
`logger.warning` naming the step id, and a once-per-run count of failed rows. A row that
cannot be decoded is zeroed **and named in the log**; the rows after it are still right.
pandas' missing marker is handled explicitly (`_is_absent` catches `None`, `""` **and**
`float('nan')`, which is truthy and is how the old code reached `pd.read_json(nan)`).
`SettingWithCopyWarning` **does not exist in pandas 3.1.2**, so §2's "escalate it to an
error" is `warnings.simplefilter("error")` for the whole module instead — no warning
escapes the report (`test_no_warning_at_all_escapes_the_report`).

### 15.3 Timezone resolution

`shared/data.py` now owns `globe_areas`, `timezones`, `area_timezones`, `resolve_timezone`,
`TimezoneResolutionError` and `FALLBACK_TIMEZONE`; `scheduling/data.py` is a re-export shim
so its importers and the Cython build keep resolving. **The tables were deliberately not
regenerated from `zoneinfo.available_timezones()`**: the frontend sends these values as
*indices*, so the ordering is wire contract (§3.4 — proposal only, not taken).

* **Two-slash zones (§3.1): latent, not live.** Measured — all **458** shipped entries are
  two-segment, so `split('/')[1]` never truncated anything. The fix keeps the whole
  remainder after the area prefix anyway, and `test_a_two_slash_zone_survives_the_round_trip`
  catches the day somebody appends `America/Argentina/Buenos_Aires`.
  `test_every_shipped_entry_is_a_real_zone` checks the table against the installed tzdata.
* **Out-of-range indices (§3.2)** raise `TimezoneResolutionError`, which the worker catches;
  the old bare `IndexError` was uncaught → 500.
* **The fallback (§3.3)** is `settings.AZURA_DEFAULT_TIMEZONE` (default
  `Europe/Amsterdam` — the value `globe_area=6, timezone=0` resolves to anyway), and every
  fallback is **logged** with its reason. The old bare `except:` also caught a database
  outage and answered as if the `Globals` row simply did not exist; only `DoesNotExist` is
  caught now, so an outage is a 500 like any other.

### 15.4 The group-selection parity table (§5, C28)

One implementation now: `runsheets/group_selection.py::select_group_flags(method, mask,
group_count)`, called by `GroupsWorker` **and** by `scheduling/utils.py` (whose block at
`:904-965` is now a call). It reads the group rows once, `.order_by('id')`, and zips them
against the flags with `strict=True`. The parity test carries a **line-for-line transcription
of the scheduler's block as it was before this prompt** and compares for every method 0-7
and five masks, so "the two agree" is measured, not asserted.

| `selection_method` | What the scheduler does | Groups kept | Old `GroupsWorker` | Now |
|---|---|---|---|---|
| **0** | `groups.iloc[method_none].index, :] = 0` — the whole row is **zeroed** | **none** → amount 0 → **the step is unschedulable** | `[]` — same outcome | unchanged |
| **1** | no zeroing applies; flags all `True` | **all** | all | unchanged |
| **2** | `groups.iloc[odd, ::2] = 0` — even positions zeroed | **odd** positions (1, 3, 5…) | **even** positions | **the scheduler's reading** |
| **3** | `groups.iloc[even, 1::2] = 0` — odd positions zeroed | **even** positions (0, 2, 4…) | **odd** positions | **the scheduler's reading** |
| **4** | bitmask, **then unioned with** `range(first, last)` | bitmask ∪ that range | identical | unchanged |
| **5** | bitmask only | the set bits | identical | unchanged |
| **≥ 6** | falls through (`!= 4 and != 5` → all flags `True`) | **all** | unreachable — `edit-step` refuses > 5 (§14.2) | unchanged |

**Two of the prompt's three defect claims measured false:**

1. *"`selection_method == 0` is 'all groups' in the scheduler"* — **false.** The line's
   `# all groups` comment is wrong: it zeroes the row, so the step gets amount 0 and is
   unschedulable. The user ruled **the scheduler is authoritative**, so method 0 means "no
   samples" in both copies and `GroupsWorker` is unchanged there. The unschedulable step is
   **reported for prompt 16**, not fixed here.
2. *"Method 4 shares an off-by-one that drops the last selected group"* — **false as
   stated.** Method 4 is the **union** of the bitmask and `range(first, last)`, and both
   copies already agreed. Reported, not changed.

The one real behavioural difference is the **2/3 parity flip**: the deleted
`runsheets/utils.py` copy read 2 = even / 3 = odd, the scheduler reads 2 = odd / 3 = even.
The shared function adopts the scheduler's reading, which is what rewrites prompt 13's
`test_stop_groups_written_by_startstop_step_is_a_json_string` pin (§12). Note that
`create-random-headers` comments its `random.randint(1, 3)` as "all, even or odd"
(`views/headers.py:307`) — that comment carries the *old* reading and is now wrong against
the code that decides what gets scheduled.

**Bits beyond the group count (§5.2)** used to raise `IndexError` — a 500 on a legitimate
`startstop-step`, and a dead scheduling run. They are ignored now, and a mask that is
*partly* out of range keeps the bits that do name a group.

There is **no lazy reload** to confirm (§5.4): `Group._meta.ordering = ("id",)` (prompt 12)
means the queryset is already ordered, and `GroupsWorker` now issues **one query** whatever
the group count (`test_process_groups_data_costs_one_query_whatever_the_group_count`).

### 15.5 Cost (§6)

| | old (per-sheet loop) | new (one merge) |
|---|---|---|
| wall clock, 5,000 finished steps over 50 sheets | **0.479 s** median (0.443 s min) | **0.231 s** median (0.230 s min) — **2.1×** |
| SQL queries | 3 (`Globals`, steps, headers) | **3** — the same |

The old code's cost was **pandas, not SQL**: it re-filtered both frames once per sheet and
`pd.concat`-ed the result, i.e. O(sheets × steps) in pandas. The merge does it once and
`_ordered_by_sheet` restores the old row order explicitly (sheet order by first appearance,
start order inside a sheet), which is what makes the golden CSV comparable at all. A step
whose sheet vanished between the two queries is now **logged** instead of silently dropped.

### 15.6 Contract decisions deferred to the owner

* **Prefix restriction (§4) — disclosed, not fixed.** `get-utilization-data` is
  controller-only and returns `Owner`, `Budget code` and `Title` for **every** finished step
  in the month. A session whose `res`/`acc` claims admit only prefix `B` still reads prefix
  `A`'s budget codes and owners: the reporting side door the prompt asks about. Restricting
  the rows changes the CSV for restricted users, so it is a contract decision. Pinned as
  *current* behaviour by `test_the_report_ignores_the_callers_prefix_restriction`, which
  fails the day it is enforced — update §8 with it.
* **Steps spanning the month boundary (§4)** are still reported in **neither** month.
  Apportioning them would change every number in the report; unchanged by this prompt.
* `views/headers.py:307`'s `random.randint(1, 3)` comment now says what the scheduler does
  with the value — "all, odd positions, even positions" — because the prompt 14 parity table
  (§15.4) proved the old "all, even or odd" wording carried the deleted `GroupsWorker`'s
  flipped reading of methods 2 and 3. The code is untouched; only the comment moved.
* **§5.1's unschedulable method-0 step, one line for the record** (the prompt 16 hand-off
  this session inherited): `scheduling/utils.py:914` zeroes the whole group row for
  `selection_method == 0`, so a step with `groups = True` and method 0 gets `amount = 0`
  (`:943`), hence `duration = 0` (`:971-973`), and is pushed a year into the future
  (`:991-999`) — it is never scheduled. `runsheets/group_selection.py` and
  `views/steps.py` agree with the scheduler on this (the user's ruling); the fix belongs
  to prompt 16, which owns what the scheduler should do with a zero-sample step.
* The three modules prompt 14 left behind were tidied without changing behaviour:
  `runsheets/group_selection.py` carries its `import json` / `from .models import Group` at
  the top instead of the bottom (an `E402`-style inversion; ruff had not been run against
  the `F` rules on that file before), and `views/groups.py:9` no longer points at the
  deleted `runsheets/utils.py:156-174`.

