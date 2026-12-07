# 18 — Phase 6d: Schedule items and the iCal feed

You are working on the Azura ELN Django backend at `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2 for the full environment facts.
Prompts 15-17 must be complete first. **On the current Linux checkout none of that output exists
yet** (fresh clone of v1.34, 2026-12-06 — `00-CONTEXT.md` §9): verify before starting; if prompts
01-17 have not been run here, run them first. Scope: `AddItemView`, `EditItemView`, `DeleteItemView`, and `EventFeed`
(`ical-feed`) in `scheduling/views.py`, plus `scheduling/serializers.py`.

## 0. Ground rules

- Shell is **bash** on Linux (POSIX conventions; no PowerShell). Where an exit code matters,
  append `; echo "exit=$?"` to the command and read it back. Non-zero means it failed, however
  tidy the output looks.
- The repo path is `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`). No spaces —
  paths do not need quoting. The `.venv` is **already active** in the shell (`VIRTUAL_ENV` set,
  `.venv/bin` first on `PATH`), so never run `source .venv/bin/activate` — `python`, `pip` and
  `pytest` resolve into it, and `.venv/bin/python` (used throughout below) is equally fine.
- Output over ~40 lines: `> .tmp/X.log 2>&1` then read the file. `mkdir -p .tmp` first;
  `rm -rf .tmp` last.
- **Ask me before:** `git push`/`reset`/`clean`; non-scratch DB; any `rm -rf` outside `.tmp`;
  new runtime dependency; changing any URL path, verb, or response field. **Also before changing
  how `ical-feed` authenticates** — that is visible to anyone holding a saved calendar URL.
- Read before you write. Plan, implement, verify with real output.

## 1. Task 1 — The iCal feed is a shared static credential in a URL

From `scheduling/views.py`:

```python
# at import (L28-32)
try:
    globals_instance = Globals.objects.get(pk=1)
    cache.set('feed_password', globals_instance.ical_password)
except:
    pass

# around L638-643
ical_password = globals_instance.ical_password
if not ical_password:
    ...
if query_password == ical_password:
```

Verify each, then fix:

1. **`query_password == ical_password`** — a non-constant-time comparison of a shared secret. Use
   `constant_time_compare` from `django.contrib.auth.tokens` (or `secrets.compare_digest`).
2. **It is a single global value** — not per-user, not revocable per consumer, and it grants **read access
   to schedule data without authenticating any individual**. Determine exactly which runsheets and which
   fields the feed exposes, and whether it respects prefix/category restrictions at all. If it exposes
   restricted work, that is a disclosure through an unauthenticated URL.
3. **It arrives as a query parameter**, so it lands in uwsgi access logs, browser history, proxy logs and
   `Referer` headers. Say so plainly.
4. **The password is cached at process start.** Change it in `Globals` and running processes keep accepting
   the old one until restart. Prompt 15 removed the import-time side effect; now make the accessor
   read-through with a short TTL.
5. **`if not ical_password`** — empty is the field's **default**. If empty means "allow everything", an
   unset password is an open feed. If it means "deny", the feature is silently off. Determine which, then
   make it explicit and safe: **an empty password must deny**, and `get-schedule-creation-settings` should
   warn when it is unset.
6. **Rotation path:** per-consumer hashed tokens, revocable and scoped, is the right answer. That is a
   schema change and frontend-visible, so **write the proposal, do not implement.**

Also check `django_ical`: imported as `from django_ical.views import ICalFeed`, mounted as `EventFeed()`
rather than `.as_view()`. Confirm the installed version supports Django 6.1. If it does not, that is a
Phase 0 requirements problem — **report it, do not silently pin something older.**

## 2. Task 2 — Item endpoints

`AbstractItem`: FK `step_id`, `user_id` UUID nullable, `start`/`stop` nullable datetimes, `user_booking`
bool. `ToolItem` adds FK `object_id`→`Tool` and `block`.

Report and fix:
1. **Overlap enforcement.** Nothing here appears to stop two `ToolItem`s booking the **same tool over
   overlapping times**. Verify by creating the overlap through `add-schedule-item`. If allowed, the
   scheduler's load model and the UI disagree. Decide: reject, or flag as a conflict for the UI — and pick
   whichever does not change today's response shape unless I approve.
2. **Ownership.** Can user A edit or delete user B's item? Verify both endpoints and enforce ownership with
   staff allowed through. Report the exact status codes preserved.
3. **Prefix / category restriction.** Can a restricted user create an item on a step or tool they cannot
   see? Cross-check prompts 09 and 12.
4. **Interval validity.** `start`/`stop` are nullable. Verify `start >= stop`, `None` start with non-null
   stop, and datetimes far outside the horizon are refused or handled. Note `scheduling/utils.py:701`
   explicitly skips `start >= end` — so bad rows are silently ignored rather than refused at write time.
5. **Timezone correctness.** `process_resources:633-634` converts with
   `datetime.fromtimestamp(x.timestamp(), ZoneInfo(self.timezone_frontend))`. Verify a booking made across
   a DST transition round-trips; this is a classic double-shift where a booking moves an hour. Add a DST test.
6. **`ToolItem.block`** — what it means, who sets it, and whether a client can set it arbitrarily.
7. **`AbstractItem.save()` / `delete()`** bump `ScheduleCreationSettings.last_update` inside
   `try/except: pass` (prompt 15 quantified the cost). Move to `post_save` / `post_delete` firing once per
   request, or a single statement after the view's write — and confirm the `last_update` the UI polls still
   changes exactly when it should.
## 3. Tests

`tests/test_scheduling_items.py`:
- overlap accepted-or-rejected per your decision;
- cross-user edit and delete refused;
- restricted user refused on a hidden step or tool;
- `start >= stop`; null start with non-null stop;
- DST round-trip for a manual booking;
- `block` not client-settable;
- `last_update` still bumps after each write;
- feed: missing password, empty configured password, wrong password, correct password, constant-time
  comparison in use, and the feed honouring restrictions.

## 4. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest tests/test_scheduling_contract.py tests/test_scheduling_items.py -q > .tmp/pytest-items.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && grep -rnE '== ical_password|== settings\.|password ==' --include='*.py' --exclude-dir=.venv .; echo "exit=$?"

The last command must return **no matches**.

## 5. Report format

1. **Exactly what `ical-feed` exposes, to whom, and with which restrictions** — with the field list.
2. What an empty configured password does today.
3. Whether the feed respects prefix/category restrictions.
4. The per-consumer-token proposal: schema, and the migration path for URLs people have already saved.
5. Overlap verdict and what you chose.
6. Cross-user edit/delete verdict per endpoint, with preserved status codes.
7. The DST round-trip result.
8. `django_ical` Django 6.1 compatibility verdict.
9. The `last_update` signal redesign.
10. pytest output.
