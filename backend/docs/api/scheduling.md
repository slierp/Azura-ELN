# `scheduling` — endpoint contract (Phase 7 / prompts/19 §5)

Frozen reference for every route declared in `scheduling/urls.py`: **15 paths** — 14 API
routes plus the `ical-feed` calendar view — all hanging off the flat `/api/` prefix
(`backend/urls.py` → `path("api/", include("scheduling.urls"))`).

This file is the **endpoint contract**. The job lifecycle, the concurrency matrix and the
defect history live in `docs/schedule-jobs.md`; the algorithm map is
`docs/scheduling-map.md`; the item/state vocabulary is `docs/schedule-items.md` and
`docs/runsheet-states.md`. Read those first if you are changing behaviour rather than
calling the API.

Pinned by `tests/test_scheduling_contract.py` and `tests/test_scheduling_jobs.py`:

```sh
cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest tests/test_scheduling_contract.py tests/test_scheduling_jobs.py -q
```

> **Provenance.** Every row below was read from `scheduling/views.py` and
> `scheduling/urls.py` at the Phase 7 T5 commit. The *behavioural* claims (status codes,
> refusal wording, the pagination envelope) are the ones the contract tests pin; they were
> not re-measured route-by-route while writing this file.

---

## 1. The guards

Three guards, all from `shared/views.py`, applied inside each handler:

| Guard | Decision | Failure body |
|---|---|---|
| `check_authentication(request)` | HS256 JWT in the `HTTP_ONLY_COOKIE`; claims `id, tag, exp, stf, spr, res, acc` all required | `authentication_failed(request)` → **401** `{"detail":["Login credentials expired or not accepted! Please log out and in again!"]}` — the value is a **list** |
| `check_authentication_staff(payload)` | the **`stf` claim** only | `AuthenticationFailed` → **403** `{"detail":"Current account is not controller!"}` |
| `ical-feed` shared secret | `constant_time_compare(query_password, Globals.ical_password)` | see §4 |

Two consequences that are part of the contract:

* **A missing/expired cookie never reaches a handler as `None`.** `check_authentication`
  re-raises with a bare `raise` (`shared/views.py:47-50`), so an anonymous request arrives as
  `RuntimeError("No active exception to re-raise")` and an expired/undecodable token as a
  `jwt.PyJWTError` subclass. `AUTH_ERRORS = (jwt.PyJWTError, RuntimeError)`
  (`scheduling/views.py:69`) is the whole set, and every route answers the same hand-built
  401 — which also **deletes every cookie except `AUTO_LOGIN_COOKIE`**
  (`shared/views.py:117-118`), so a 401 is effectively a logout for the caller.
* **An unimplemented verb never reaches a guard.** DRF's `dispatch` resolves the handler
  first, so an unsupported verb answers **405** for anonymous *and* staff sessions — pinned
  by `tests/test_scheduling_contract.py::test_unimplemented_verb_is_405_before_auth`, which
  asserts the status only. The body is DRF's default
  `{"detail":"Method \"POST\" not allowed."}`; the exact-body assertion exists for the
  `runsheets` routes (`tests/test_runsheets_contract.py:373`), not for `scheduling`.

### 1.1 The exception vocabulary (prompts/17 §7)

`scheduling/views.py` narrowed its bare `except:` families into two named tuples, so the
three apps agree on what a guard can actually produce:

| Tuple | Members | Becomes |
|---|---|---|
| `AUTH_ERRORS` | `jwt.PyJWTError`, `RuntimeError` | the pinned **401** body above |
| `LOOKUP_ERRORS` | `ValidationError`, `ValueError`, `TypeError` | the route's pinned **404** `{"detail":"Not found."}` |

The narrowing was chosen so that **no status code changes for any input**. The one class of
change that does happen — and is the point of the exercise: a **database outage** during a
lookup now answers **500** instead of the route's 404/401 wording. Before, an outage was
reported as "log in again" or "not found", which sent an operator hunting for a permissions
problem when the database was down.

---

## 2. Route contract

"auth" = `check_authentication`. "auth+staff" = both guards. All paths are relative to `/api/`.

| Path | Verb | Guard | Request body | Response | Notes |
|---|---|---|---|---|---|
| `get-schedule-creation-settings` | GET | auth+staff | — | the settings row + `headers` + `priority_list` | Prefix-filtered for restricted sessions (§2.5). Tolerates a missing settings row (returns empty) but **not** a database outage. |
| `edit-priority-list` | PUT | auth+staff | the whole priority list | the replacement | Replaces the entire `SchedulingPriorityItem` table (delete + inserts) in **one transaction**, so a failed replacement never leaves a half-empty list. Last writer wins. |
| `create-schedule` | PUT | auth+staff | subset of `start_time, end_time, week_days, schedule_duration, schedule_start_now, schedule_start, strict_prioritization, business_block, replace_existing` | bare **200** | **Starts** a `WorkerProcess` child. See §3. |
| `stop-signal-scheduling` | GET | auth+staff | — | bare **200** | **Signals** this process's children via an inherited `mp.Event`. Idempotent; nothing running → plain 200. Signals the scheduler worker **and** the updater; either failure → 500 `"Sending shutdown signal was not successful!"` (§2.4). |
| `clear-schedule` | PUT | auth+staff | `clear_switch` + the flags below | bare **200** | Refused while a run is in progress. Three clear modes (§2.3); the two DELETEs run in **one transaction**. |
| `edit-schedule-item` | **POST** | auth | the item fields | — | Per-item; owner/controller gated inside the view. Note the verb is **POST**, not PUT. |
| `delete-schedule-item` | **POST** | auth | the item id | — | **POST**, not PUT/DELETE. |
| `add-schedule-item` | **POST** | auth | the item fields | — | **POST**, not PUT. |
| `get-recurring-update` | GET | auth+staff | — | the `RecurringAutomaticUpdate` row | Read-only. |
| `edit-recurring-update` | PUT | auth+staff | recurring-update fields | the row | Writes row 1 (`last_update` is `auto_now`). The mule picks the row up within its 3-hour recheck loop. A bad `week_days` now schedules nothing instead of crashing the mule (§5). |
| `update-schedule` | PUT | auth+staff | update fields | bare **200** | **Starts** an `UpdateProcess` child, which holds the lock for the **whole** update. `clear_old` is forced to 0 here, so a manual update never clears old items. |
| `get-schedule-data` | GET | auth | — | `{"settings", "time", "items", "tools", "operators"}` | **Ordinary users included** — no staff guard. Shows the **pre-run** schedule while a run is in progress. |
| `get-event-log-data` | **PUT** | auth | `{"page_number", "page_size"}` | `{"data", "num_pages"}` | A **read served by PUT**. Out-of-range page → last page; non-integer page → first page. Same envelope shape `runsheets` uses. |
| `clear-event-log-data` | GET | auth+staff | — | bare **200** | DELETEs every `SchedulingEventLog` row. One statement = atomic, so a failing run's error row is either before the clear (gone) or after it (kept) — no lost-write window. |
| `ical-feed` | GET | shared secret in the query string | — | an `.ics` document | See §4. **Not** cookie-authenticated. |

### 2.1 Verbs that surprise

Three routes are **POST** where a RESTful reading would expect PUT/DELETE
(`edit-schedule-item`, `delete-schedule-item`, `add-schedule-item`), and one read is
served by **PUT** (`get-event-log-data`). These are frozen contract — the frontend calls
them this way. Changing a verb is a contract change, so it is proposed, not done.

### 2.2 `get-schedule-data` is the widest read

It carries **no staff guard** — ordinary users can call it. That is deliberate and part of
the frozen contract: the schedule is visible to everyone who can log in. Its payload is
the settings row, a server timestamp, the concatenated `ToolItem` + `WaitItem` lists, and
the active tools/operators. `select_related("step_id__header_id", "object_id")` replaced
the per-row N+1 that prompt 15 quantified as defect C4; the response shape is unchanged
and the contract test pins the keys.

If no `ScheduleCreationSettings` row exists yet, the route raises
`APIException("No schedule created yet!")` → **500**, not a 404. That wording is pinned.

### 2.3 `clear-schedule` — the three modes

`clear_switch` is read straight off the body (`views.py:529`) and selects the queryset that
gets deleted. It is a **destructive** endpoint and the modes are not symmetric:

| `clear_switch` | Deletes | User bookings? |
|---|---|---|
| `0` — clear all | every `ToolItem` + every `WaitItem` | **yes, deleted too** — the `include_user_bookings` flag does not gate this mode |
| `1` — clear items | those matching `clear_upcoming_items` (`start__gte=now`) and/or `clear_past_items` (`stop__lte=now`) | gated by `include_user_bookings` — the **only** mode where the flag matters |
| `2` — clear runsheet code items | every item whose `step_id.header_id.code == clear_runsheet_code` | **yes, deleted too** |
| anything else | — | `ParseError("Improper clear schedule command!")` → **400** |

This is the **only** route in `scheduling` that returns a 400. Note the asymmetry: switches
`0` and `2` delete user bookings by design, so a caller who sets
`include_user_bookings=False` while using mode `0` or `2` will still lose them. That is
documented intent (`views.py:561-564`), not a bug — but it is the kind of thing that
generates an on-call incident, so it is stated here explicitly.

If neither `clear_upcoming_items` nor `clear_past_items` is truthy under mode `1`, neither
queryset is ever assigned — there is no default binding before the dispatch (verified by AST:
the only assignments are at `views.py:533-534`, `538-550`, `554-555`, and the use is at
`565-566`). The `transaction.atomic()` block then raises `NameError: name 'tool_items' is not
defined` → **500**. Mode `1` with no flags is therefore a *crash*, not a no-op and not a
clear-all. Likewise a body missing `clear_switch`, or missing `clear_upcoming_items` /
`clear_past_items` under mode `1`, raises `KeyError` → **500**. Send all the fields.

The two DELETEs are wrapped in one `transaction.atomic()` (prompt 17 §2.3) so a failure
part-way cannot leave tools cleared and waits not.

### 2.4 `stop-signal-scheduling` only reaches its own process's children

The shutdown event is an `mp.Event` **inherited by the fork**, so it only reaches a child
that *this* uwsgi worker started. A run begun in another worker **cannot be signalled from
here** — and with `processes = N` that is the normal case, not the exception.

What actually fences a run across processes is the advisory lock (§3), not this route. So
the operator-facing story is:

* `stop-signal-scheduling` returns **200** when nothing was running, whether or not a run is
  genuinely in progress elsewhere. **A 200 is not evidence the run stopped.**
* To stop a run you cannot signal, kill the child process; the session-level advisory lock
  then self-releases when its connection dies (§3), so no manual lock cleanup is needed.
* The `'Scheduler stop signal received'` event-log row is written by
  `WorkerProcess.shutdown()` (`scheduling/utils.py:351`), **not** by the view. A route that
  returns 200 without signalling anything writes no row — so the absence of that row is the
  signal that the stop never landed.

The route signals both `get_worker()` and `get_updater()`, and collects failures from each
rather than short-circuiting on the first, so one broken child does not hide the other.

### 2.5 `get-schedule-creation-settings` and restricted sessions

A session with an `acc` claim may only read, or prioritise, sheets inside its prefix. The
view therefore filters the `headers` list it returns through `get_prefix_list` (prompt 17
§4.3) — otherwise a restricted session could learn the title or code of an out-of-prefix
sheet simply by listing headers, and could place one in the priority list.

Two behaviours an on-call operator should know:

* **A missing `ScheduleCreationSettings` row is tolerated**, not raised: the response carries
  an empty settings payload. A database *outage* is not tolerated and propagates as a 500
  (prompt 17 §7) — which is the correct distinction, but means "500 here" and "empty settings
  here" have very different causes.
* **A disabled iCal feed is logged, never returned.** When `Globals.ical_password` is empty
  (the column default) or the `Globals` row is missing, the view writes
  `logger.warning("ical feed disabled: ...")` and carries on. A client-visible warning would
  be a response-shape change, which prompts/18 §0 gates behind approval. So **the feed being
  silently off is only discoverable in the server log** — see `docs/oncall.md`.

---

## 3. The two run-starting routes

`create-schedule` and `update-schedule` are the only routes that start long-running work.
Both refuse a concurrent invocation with the **same** pinned shape, so the frontend sees one
signal no matter where the work runs:

```
APIException("Work on schedule is already ongoing!")   -> 500
```

`create-schedule` checks **two** things before starting (`views.py:374-381`):

1. `worker.is_alive()` — the in-process guard for *this* worker;
2. `scheduler_run_in_progress()` — the cross-process probe, which takes the PostgreSQL
   advisory lock on a throwaway connection and releases it by closing.

`clear-schedule` refuses with a different, also pinned, wording:
`APIException("Work on schedule is ongoing!")` — note **"a"**, not **"already"**.

The authority for mutual exclusion is **not** either of these probes. It is the child-side
fail-closed lock in `scheduling/locks.py`:

* `pg_try_advisory_lock(741001)` on a **dedicated psycopg connection** the child opens
  after the fork, outside Django's connection lifecycle (the run calls
  `connections.close_all()`, which would drop a lock held on a Django-managed connection).
* **Fail-closed** for the child: if the lock cannot be acquired *or the database cannot be
  reached*, no run happens and the caller logs `SKIPPED_RUN_MESSAGE`.
* **Fail-open** for the view probe: a database error there degrades to today's behaviour
  rather than turning a transient blip into a refused request.
* Session-level, so a harakiri kill, an OOM or a crash leaves **no stale lock**.

This is why `max-requests` worker recycling is safe in `uwsgi/uwsgi.ini` — see
`docs/deployment.md` §5.1 for the full argument, including the residual risk that an
orphaned child is invisible to its replacement worker's `is_alive()`.

### 3.1 `create-schedule` refusal vocabulary

| Condition | Answer |
|---|---|
| A run is in progress (either probe) | 500 `"Work on schedule is already ongoing!"` |
| Settings serializer invalid | 500 `str(serializer.errors)` — the *repr* of the error dict, not a 400 |
| Priority list yields no schedulable sheet | 500 `"No experiment sheets available from priority list to add to the schedule!"` |
| Worker `__init__` raised | 500 `"Schedule initialization was not successful!"` (cause logged) |
| Worker `start()` raised | 500 `"Schedule work was not successful!"` (cause logged) |

**All of these are 500s.** There is no 400 anywhere on this route; the frontend
distinguishes cases by the message string. Do not "fix" the status codes.

### 3.2 The equal-bounds convention

`business_block=True` with `start_time == end_time` would make `process_resources` disable
every interval — the scheduler would produce an **empty schedule with no error**. The view
forces the block off for that combination (`views.py:411-412`), and
`read_schedule_settings` agrees. The convention is **"equal bounds mean no restriction"**,
documented in `docs/schedule-jobs.md` §5.

`replace_existing=False` also filters the priority list: any header that already has
non-user-booked `ToolItem`/`WaitItem` rows is dropped before the run starts, and if that
leaves nothing the route refuses with the "No experiment sheets available…" message.

---

## 4. `ical-feed` — the one non-cookie route

`/api/ical-feed` is not a DRF `APIView`; it is an `ICalFeed` subclass, so the auth story is
different and the failure codes are **not** the app-wide 401/403/405 trio:

| Condition | Answer |
|---|---|
| No query string at all | `NotFound` → **404** `"No password entered!"` |
| `Globals` row missing | `NotFound` → **404** `"Calendar feed settings unavailable!"` |
| Feed disabled (empty password) | `NotFound` → **404** `"Calendar feed is not enabled!"` |
| Wrong secret | `AuthenticationFailed` → **403** `"Incorrect password!"` |

The **entire query string** is the secret — no `password=` prefix is stripped. That is a
frozen contract detail: a client that sends `?password=abc` is being compared against the
stored secret *including* the word `password=`, and will be refused.

The comparison is `constant_time_compare` (prompt 18 §1.1, defect S13). The refusal statuses
above are unchanged; only the comparison is new.

Two notes for an operator debugging a feed:

* `item_link` switches on `settings.DOMAIN == "localhost:4200"` to decide between an `http`
  and an `https` link, and between the `/experiments/sheet/…` and
  `/en/experiments/sheet/…` path. A wrong `AZURA_DOMAIN` produces a feed that loads fine but
  links nowhere useful.
* `item_guid` is `f"{item.id}{settings.DOMAIN}"`, so a domain change silently changes every
  GUID. Calendar clients will treat the events as new and may duplicate them.

---

## 5. The mule: `edit-recurring-update` is asynchronous

`edit-recurring-update` only writes row 1 of `RecurringAutomaticUpdate`. The **recurring
mule** (`scheduling/mule.py`) is the thing that acts on it, and it re-checks the row roughly
every 3 hours. So the endpoint's 200 means *"recorded"*, not *"scheduled"* — an operator who
edits the recurring settings and sees nothing happen within a few minutes should check the
mule, not the view.

The mule's failure handling is worth knowing, because the view gives no feedback about any
of it:

* **`week_days` is range-guarded, not validated.** `mule.py:131-136` skips the job with a
  `logger.warning` when `week_days == 0` (the model default — an admin who flips `enable`
  without picking days gets *nothing*, silently from the API's point of view) and with a
  `logger.error` when `week_days > 127`. Valid range is **0-127 inclusive**. The row is
  written unconditionally by the view, so a bad edit degrades to "no run" rather than
  taking down the mule — but the operator sees a 200 and must read the mule log to learn why.
* **A short `week_days` mask is padded, not rejected.** The integer is converted to a binary
  day mask and `ljust(7, "0")` pads it (`mule.py:149`). Before that fix a mask shorter than
  seven characters — the default `week_days=31` gives five — raised `IndexError` on any
  Saturday or Sunday check, so the feature died silently on weekends (prompt 17 §6).
* **`check_updates()` is wrapped, so one bad cycle does not kill the mule.**
  `mule.py:237-238` catches `Exception`, logs `mule check_updates failed; continuing`, and
  the loop sleeps `time.sleep(10800)` — **three hours** — before the next pass. A database
  outage during a cycle is therefore survivable, but it is also invisible until you read the
  log.
* **The mule is stopped cleanly on reload.** `die-on-term` in `uwsgi/uwsgi.ini` sends
  SIGTERM/SIGINT to mules (prompt 15 §3), so a deploy does not leave a half-registered job.

### 5.1 Where the run actually happens

| Trigger | Process | Holds the advisory lock? |
|---|---|---|
| `create-schedule` / `update-schedule` | a **child forked from a uwsgi worker** | yes, for the run |
| recurring mule | the **mule** (a long-lived process, *not* a worker) | yes, for the run |
| the view probes | the worker, on a throwaway connection | no — taken and released immediately |

`max-requests` recycles **workers only**, so it cannot orphan the mule. It *can* orphan a
child forked from a worker, which is reparented to PID 1 — survivable, for the reasons in §3
and `docs/deployment.md` §5.1.

---

## 6. Observability: the event log

`SchedulingEventLog` is the audit trail an operator reads when a schedule did not do what
was expected. It is written by the run path — error rows, and the
`'Scheduler stop signal received'` row from `WorkerProcess.shutdown()`
(`scheduling/utils.py:351`) — and exposed through the two `*-event-log-data` routes.

* `get-event-log-data` is a **PUT**, ordered `-last_event`, paginated with the
  `{"data", "num_pages"}` envelope.
* Out-of-range page numbers are clamped, never rejected: a non-integer page gives page 1,
  an empty page gives the last page. A client that keeps paging past the end will keep
  seeing the last page — that is the contract, not a bug.
* `clear-event-log-data` is a staff-gated GET that deletes **every** row. There is no
  partial clear and no archive; clearing is destructive and irreversible.

Because the clear is a single `DELETE`, a run writing an error row cannot interleave *inside*
it: the row is either before the clear (gone) or after it (kept). The race analysis is in
`docs/schedule-jobs.md` §7.

---

## 7. What is *not* in this contract

* **No pagination parameters on any list route except `get-event-log-data`.** The per-item
  routes operate on a single item; the priority-list route replaces the whole list.
* **No filtering by header, owner or tool on `get-schedule-data`.** It returns the entire
  schedule every time.
* **No versioning.** The `/api/` prefix is flat and frozen; there is no `/api/v1/` and no
  content negotiation.
* **No OpenAPI schema.** The contract is these tables plus `tests/test_scheduling_contract.py`.