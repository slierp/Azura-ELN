# Schedule items and the iCal feed

Prompt 18 (Phase 6d). Scope: `add-schedule-item`, `edit-schedule-item`,
`delete-schedule-item`, and the `ical-feed` route. The job lifecycle (lock,
atomicity, recurring update) is `docs/schedule-jobs.md`; the algorithm's output
is prompt 16's `tests/test_scheduling_worker.py`. The HTTP contract is frozen:
`tests/test_scheduling_contract.py` passes with no test edited, and
`tests/test_scheduling_items.py` (30 tests) pins everything below.

## 1. The item endpoints

### 1.1 Guards, in order

* `AddItemView`: auth -> user row -> booking-owner rules (ParseError 400 for a
  non-controller's non-user booking, pinned) -> step lookup by
  `(code, previous_id)` (404) -> **prefix restriction (403, new)** ->
  serializer -> **interval validity** -> save + `last_update` bump.
* `EditItemView` / `DeleteItemView`: auth -> item lookup (404) -> user row ->
  **ownership (403, fixed)** -> **prefix restriction (403, new)** ->
  serializer -> **interval validity over the effective (post-edit) interval**
  -> save/delete + bump.

### 1.2 Ownership (fixed)

The old comparison `payload['id'] != item.user_id` set the JWT's **string**
claim against a **UUID** column — Python answers "unequal" for every input, so
a non-staff user could not edit or delete *even their own* booking (fail-closed,
but broken: the ownership feature never worked). Both sides are normalised to
strings now. Preserved exactly: the 403 status, each route's wording
(`Not owner of item and not a controller!` / `Not owner of item or controller!`),
the staff bypass, and the rule that an unowned item (`user_id` NULL — a staff
non-user booking) belongs to nobody. An owner now gets 200; a cross-user
attempt still gets the pinned 403 and changes nothing.

### 1.3 Prefix restriction (new on the write paths)

A restricted session (`res` claim true) may not book, edit or delete an item
whose sheet lies outside the prefixes its `acc` mask selects — the same
claim-based restriction prompts 12/17 enforce on the read paths, with the same
refusal vocabulary (`AuthenticationFailed` -> **403**,
`Access denied because of experiment sheet prefix!`). The step's 404 stays
first, so a missing step is still "not found" for everyone. The
**category-level** half stays deferred (`docs/schedule-jobs.md` §8 — it needs
the prompt 09 mixin); and there is **no tool-level restriction in this app** to
enforce — tool visibility is category/qualification-based (prompt 09), not
prefix-based, so "a tool they cannot see" is not a check this app can make
claim-wise.

### 1.4 Interval validity

* **Omitted bound** (the shape that used to crash): `validated_data['start']`
  raised `KeyError` -> HTML 500. Now the route's own
  `APIException('Invalid start/stop times!')` -> 500 JSON, the family the
  `start >= stop` refusal already used.
* **Explicit null bound**: the serializer's `"This field may not be null."`
  rejection — the explicitly declared `DateTimeField`s carry no `allow_null`,
  so a null never reached the old comparison either. Unchanged, pinned.
* **`start >= stop`**: unchanged (`Invalid start/stop times!`).
* **Move-only edit** (body carries only `object_id`): validates the
  *effective* interval — the instance's times — and succeeds. Today such a
  body crashes with a `KeyError`; there is no working behaviour to preserve,
  and the fix makes the intended feature work.
* **Far-out-of-horizon rows**: *reported, not refused.* The scheduler skips
  `start >= end` rows (the `process_resources` "sanity check") and a row whose
  interval matches nothing simply never loads a resource — so a booking placed
  far outside the schedule horizon is silently inert, not an error. Adding a
  horizon rejection would be a new refusal the frontend has never seen; left
  to the owner.

### 1.5 Staff non-user booking (fixed)

`AddItemView`'s staff branch set `form['user_id'] = 0` — `0` is not a UUID, so
the serializer rejected it and the route answered its
`APIException(str(serializer.errors))` 500 on **every** attempt: staff could
not make non-user bookings through this endpoint at all. Now `None`, which is
what the column means by "no owner" (`AbstractItem.user_id` is nullable; the
model comment: "some items will have an owner, some will not"). 200 with a
NULL owner, pinned.

### 1.6 `ToolItem.block` — what it means, who sets it

**Vestigial.** Nothing in the codebase ever writes `ToolItem.block = True`
(default `False`, stays `False`): the `block` column in the hot loop is the
scheduler's own *temporary step-blocking state* (`all_steps['block']`, set
while a chain dependency holds), an unrelated frame column. The only reader is
serialisation (`get-schedule-data` includes it; the response shape is frozen).
A client **cannot** set it: both views whitelist the writable keys
(`AddItemView`: start/stop/object_type/object_id/code/user_booking/previous_id;
`EditItemView`: id/start/stop/object_id) and `block` is in neither — the
serializer would accept it, the whitelist is the guard. Pinned both ways
(a `block: true` on add and on edit cannot change the stored value).

## 2. Overlap — the owner's decision: accepted

Nothing checks two bookings of the same tool for overlapping times, and the
owner ruled (2026-12-17) to **keep today's behaviour exactly** rather than
change a response: overlapping user bookings overbook the tool, but the
scheduler's load model treats an existing booking as load and schedules *other*
steps around it, so a run is never corrupted — the disagreement is between the
UI's picture and the load table, not within the scheduler. The UI team owns a
conflict warning; a write-time rejection or a conflict flag would both change
responses the frontend sees today (prompt 18 §0). Pinned by
`test_overlap_on_the_same_tool_is_accepted_per_owner_decision` so a future
"fix" cannot land silently.

## 3. `last_update` — C26's last share

The bump that used to ride along inside `AbstractItem.save()` / `.delete()`
(one extra SELECT+UPDATE per row write) is gone from the model; the three item
endpoints call `bump_schedule_last_update()` (models.py) — one
`filter(pk=1).update(last_update=...)` — after their write.

**Why not `post_save`/`post_delete` signals** (the prompt's first option):
signals fire **per instance**, and connecting them disables Django's
fast-delete for these models (`deletion.py::can_fast_delete` refuses a model
with signal listeners, `deletion.py:231`). A cascade (Header/Step delete) or a
queryset delete (`clear-schedule`, the updater's deletes) would then
instantiate every item row and bump once per row — reintroducing exactly the
per-row cost C26 measured, and changing today's behaviour (neither path bumps
today). "Once per request" is what the endpoints need, and one statement after
the write gives exactly that, with no listener side effects.

Pinned: the stamp changes after add/edit/delete (once each); it does **not**
change after a direct ORM save, a queryset delete, or a cascade. The
scheduler's write-back keeps its own single bump inside its transaction
(prompt 16 §9 — `bulk_create` fires no signals).

## 4. DST — the wire contract and the round-trip

The wire contract is **UTC wall time both ways**, measured and pinned:

* The serializers' declared `format="%Y-%m-%dT%H:%M"` is **output-only** —
  input parsing runs DRF's broad `DATETIME_INPUT_FORMATS` list (probed: ISO
  offsets and `Z` also parse).
* Naive input is made aware in the **current zone** (`TIME_ZONE = "UTC"`), so
  a booking sent as `2026-03-28T23:45` stores the instant `23:45 UTC`; an
  aware input is normalised to UTC. Output prints UTC without an offset.

`test_booking_across_the_dst_transition_round_trips` pins a booking straddling
the 2026-03-29 Europe/Amsterdam spring-forward (23:45 UTC = 00:45 CET ->
02:15 UTC = 04:15 CEST): stored instants exact, wire read-back identical,
local rendering preserves both instants and their offsets (+1 -> +2). The
classic double-shift would move it an hour. The scheduler-side conversion is
prompt 16's (`tz_convert`, probed equal across the boundary).

## 5. The iCal feed — what it exposes, and to whom

**Authentication:** one shared password in `Globals.ical_password`, arriving
as the **entire query string** (no `password=` prefix stripped), no session.
The arrival path is the frozen contract; changing it is a change to *how the
feed authenticates* (prompt 18 §0) -> proposal in §6.

**Exposure (measured, S6/S13):** every `ToolItem` and `WaitItem`, with **no
prefix or category scoping** — the feed has no session, so it cannot honour a
caller's restrictions. Per event: `UID` (item id + `settings.DOMAIN`),
`SUMMARY` (`<prefix><code> #<step> <tool name>`, or `... Wait`), `DESCRIPTION`
(`Owner: <sheet name>` — the sheet's `name` field leaks as "Owner"),
`DTSTART`/`DTEND`, `URL` (the runsheet link), `LOCATION` (the tool's area),
`CLASS` (`User booking`). Pinned by
`test_feed_exposes_every_prefix_documented_disclosure` (prefix A **and** B
sheets both appear in full).

**The leak, stated plainly (§1.3):** a credential in a URL lands in web-server
access logs, browser/proxy history, and `Referer` headers of any outbound link
the calendar app follows. Mitigations within the frozen contract: constant-time
comparison (§1.1 of the prompt), a short-lived cache (§1.4), and rotation that
takes effect immediately (§1.4). The structural fix is §6.

**What prompt 18 changed:**

* **Constant-time comparison** — `constant_time_compare(query_password,
  ical_password)` replaces `==`. Every refusal status is unchanged (missing
  password / wrong password / disabled feed -> the route's pinned HTML 500;
  correct -> 200 `text/calendar`).
* **Read-through cache with a 30 s TTL** — `get_feed_password()` reads the
  cache first (a hit costs no query); a miss queries once and stores for
  `FEED_PASSWORD_CACHE_TTL_SECONDS`. A `post_save`/`post_delete` receiver on
  `Globals` deletes the key on every ORM write, so a rotation through
  `edit-globals` takes effect **immediately** (the old "cached at process
  start, restart to rotate" complaint is gone for good; the TTL only bounds
  writes that bypass the ORM).
* **Empty password denies — the verdict on S13's fourth complaint:** empty is
  the column default, and empty means the feed is **off** (fail-closed,
  `NotFound('Calendar feed is not enabled!')`), never "allow all". Pinned.
* **`get-schedule-creation-settings` warns while the feed is disabled** —
  server-side `logger.warning` (unset credential, or missing `Globals` row).
  A client-visible field would be a response-shape change (prompt 18 §0), so
  the warning is operational, not part of the body.

**django-ical compatibility (Phase 0 requirement):** `django-ical==1.10.0`
declares `Framework :: Django :: 6.1` and requires `django>=5.2` (installed
metadata) — compatible with the pinned Django 6.1; no action needed.

**Query cost (prompt 17 §7, completed here):** the feed's `items()` used to be
`ToolItem.objects.all()` / `WaitItem.objects.all()`, while `item_title`,
`item_description`, `item_link` and `item_location` walk `step_id`,
`step_id.header_id` and (for tool items) `object_id` — **three SELECTs per
event**. Both querysets now carry
`select_related('step_id__header_id'[, 'object_id'])`, the same join
`get-schedule-data` got in prompt 17, so a feed request costs two querysets
regardless of the number of events. Pinned flat by
`test_feed_cost_is_flat_in_the_number_of_events` (4 events vs 8, identical
statement count, every event still in the body).

## 6. Proposal — per-consumer feed tokens (not implemented)

For S6/S13's scoping half, a schema change + frontend coordination, so
proposal-only (prompt 18 §0):

* **Schema:** a `FeedToken` model in `scheduling` — `token` (random 256-bit,
  stored as a hash), `label`, `prefixes` (the access mask it may see, same
  `acc`-claim domain as `get_prefix_list`), `enabled`, `created`, `expires`
  (nullable), `last_used`. One migration; `Globals.ical_password` stays as the
  break-glass credential until every subscription is migrated.
* **Feed:** `EventFeed.__call__` compares the query string against token
  hashes (`constant_time_compare`), resolves the token, and scopes `items()`
  to `ToolItem/WaitItem` whose sheet prefix is in the token's mask; an expired
  or disabled token denies like a wrong password. `last_used` stamped on use
  (revocation = disable, or expiry).
* **Frontend:** one token per calendar subscription, minted in a staff view;
  the URL keeps the same shape (`ical-feed?<token>`), so existing calendar
  clients need no change beyond re-subscribing once.
* **Migration path:** mint tokens -> re-subscribe -> verify `last_used` ->
  clear `Globals.ical_password` (feed then serves tokens only).

## 7. Deferred to the owner

* Overlap rejection or a conflict flag — owner chose accept (§2).
* Per-consumer feed tokens (§6) and the header-instead-of-query-string arrival
  path (an authentication change).
* A horizon check on item times — far rows are silently inert today (§1.4).
* Category-level restriction in the scheduling views (`docs/schedule-jobs.md`
  §8, needs the prompt 09 mixin).