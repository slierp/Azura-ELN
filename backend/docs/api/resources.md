# `resources` — endpoint contract (Phase 4a / prompt 08)

Frozen reference for every route declared in `resources/urls.py`: **32 paths** — 24 API
routes plus the 8 backup routes of the `resources` domain — all hanging off the flat
`/api/` prefix (`backend/urls.py` → `path('api/', include('resources.urls'))`).

This file records what the code does **today**, including the defects that prompt 09
(access control) and prompt 10 (CRUD/robustness) are tasked with fixing. Every row
below was measured against the scratch test database created by `tests/conftest.py`
(`AZURA_TEST_DB_NAME=azura_scratch_test`, never `localhostdb`) and is pinned by
`tests/test_resources_contract.py`:

    cd ~/git/Azura-ELN/backend && python -m pytest tests/test_resources_contract.py -q

## 1. The three guards

| Guard | Where it runs | Decision | Failure body |
|---|---|---|---|
| `check_authentication(request)` | inside `try:` in every view (`views.py:30-33` and friends) | HS256 JWT in the `HTTP_ONLY_COOKIE`; claims `id, tag, exp, stf, spr, res, acc` all required (`shared/views.py:30-48`) | `authentication_failed(request)` → **401** `{"detail":["Login credentials expired or not accepted! Please log out and in again!"]}` — the value is a **list** |
| `check_authentication_staff(payload)` | after the auth guard, on the 18 write routes | the **`stf` claim** only; the database re-read is commented out at `shared/views.py:55-61` | `AuthenticationFailed` → **403** `{"detail":"Current account is not controller!"}` |
| `check_authentication_superuser(payload)` | in `BackupAPIView.authorize`, on the 8 backup routes | the **`spr` claim** only | **403** `{"detail":"Current account is not superuser!"}` |

Two consequences that are part of the contract:

* A missing/expired cookie never reaches a handler as `None`: `check_authentication` re-raises
  a bare `raise` (`shared/views.py:34`), the view's `except:` catches it, and the 401 body
  above is hand-built by `authentication_failed()`. All 32 routes answer that same body.
* An **unimplemented verb never reaches a guard**: DRF's `dispatch` resolves the handler first,
  so `PATCH` (and any other unsupported verb) answers **405**
  `{"detail":"Method \"PATCH\" not allowed."}` for anonymous *and* staff sessions.
* Over-privilege is a claim question, not a row question: minting a cookie with `stf=true`
  for a non-staff user passes the staff guard, and `spr=true` passes the backup guard.

## 2. Route contract

| Path | Verb | Guard | Request body | Response shape | Notes |
|---|---|---|---|---|---|
| `create-sampletype` | POST | auth+staff | `{"name","active","unit","specification"}` (+ optional `previous_id`) | the **whole** `SampleType` table, `order_by('name')` | duplicate `name` → **500** `{"detail":"{'name': [ErrorDetail(...)]}"}` — the *repr* of the serializer error dict, not a 400 |
| `get-sampletypes` | **PUT** | auth | JSON boolean: `true` → `active=True` only, anything else → every row | list of sample types, `order_by('name')` | a read served by `PUT` (`views.py:52`); no privilege check |
| `edit-sampletypes` | PUT | auth+staff | list of `{"id", <any writable field>}` (`partial=True`) | the whole table, `order_by('name')` | `id` key missing → HTML 500; unknown **uuid** → **404** `{"detail":"Not found."}` (`get_object_or_404`) |
| `delete-sampletype` | PUT | auth+staff | `{"sampletype_id": "<uuid>"}` | the whole table minus the row | unknown id → **404** `{"detail":"Material type not found!"}` (`views.py:107`) |
| `create-processcategory` | POST | auth+staff | `{"name","operator","tool","groups","dependency","time","chain","restrict_access","runsheet_access","parent_id"}` | the whole `ProcessCategory` table, `order_by('name')` | duplicate `name` → 500 repr'd error; new rows are top-level (`parent_id` null) |
| `get-processcategories` | **PUT** | auth | JSON boolean (`active` filter) | every category, **minus** `getRestrictedCategories()` when the `res` claim is true | C1's one-level cascade lived here (`views.py:142-174`); prompt 09 rewrote the mixin — the corrected contract is §6.1 |
| `edit-processcategories` | PUT | auth+staff | list of `{"id", <field>}` | every category the session is allowed to see | the per-request access check at `views.py:219-220` never fires (§6) |
| `delete-processcategory` | PUT | auth+staff | `{"category_id": "<uuid>"}` | the pre-delete `objects` queryset, re-evaluated lazily → the row is gone | `parent_id` is `on_delete=CASCADE`: one call deletes the **whole subtree**, their recipes and qualifications (`views.py:266`) |
| `create-processrecipe` | POST | auth+staff | `{"selected_category": "<uuid>", "name", "protocol", "custom_settings", …}`; the key is renamed to `category_id` at `views.py:294` | **only that category's** recipes, `order_by('name')` | missing `selected_category` → HTML 500 (`KeyError` outside any `try:`) |
| `get-processrecipes` | GET | auth | (no body) | **all active** recipes, `order_by('name')`, category-filtered | `views.py:317` |
| `get-processrecipes` | POST | auth | `{"category_id": "<uuid>"}` | that category's recipes, **including inactive** ones | a hidden category answers the JSON list `[]`; the `return Response({}, 200)` branch (Phase 4a `views.py:344-345`) was unreachable because of C2's type mismatch, and prompt 09 **left it unreachable on purpose** — enabling it would answer the object `{}` instead of the list (`docs/api/resources.md` §6.1, decision D2) |
| `edit-processrecipes` | PUT | auth+staff | `[ {"id", <field>}, …, "<category uuid>" ]` — the **last** element is the category (`views.py:361`) | that category's recipes | empty list → HTML 500 (`forms[-1]` → `IndexError`) |
| `edit-processrecipe` | PUT | auth+staff | `{"id": "<int pk>", <field>}` | **bare 200**: empty body, **no `Content-Type` header** (`Response(status=…)` at `views.py:408`) | `ProcessRecipe.pk` is an **integer** `AutoField`, unlike the UUID pks of the other four models |
| `delete-processrecipe` | PUT | auth+staff | a bare JSON string holding the integer id (`request.data` **is** the id, `views.py:422`) | bare 200 (empty body, no content type) | unknown id → **404** `{"detail":"Recipe not found!"}` |
| `get-tools` | **PUT** | auth | JSON boolean | `Tool` rows with `object_type=0`, `order_by('name')` | **never** category-filtered: `Tool` has no category FK |
| `create-tool` | POST | auth+staff | `{"name","start_time","end_time","week_days","area",…}`; `object_type` is forced to `0` at `views.py:473` | all `object_type=0` rows | `count > 52` → **500** `{"detail":"Maximum amount of equipment reached!"}` — a 53rd tool is allowed, a 54th is not |
| `edit-tools` | PUT | auth+staff | list of `{"id", <field>}` | all `object_type=0` rows | — |
| `delete-tool` | PUT | auth+staff | `{"tool_id": "<uuid>"}` | remaining `object_type=0` rows | `ToolQualification.object_id` is `on_delete=CASCADE` → the tool's qualifications vanish |
| `get-operators` | **PUT** | auth | JSON boolean | `Tool` rows with `object_type=1`, `order_by('name')` | same table, different discriminator |
| `create-operator` | POST | auth+staff | as `create-tool`, `object_type` forced to `1` | all `object_type=1` rows | different cap message: `"Maximum number of operators reached!"` (`views.py:563`) |
| `edit-operators` | PUT | auth+staff | list of `{"id", <field>}` | all `object_type=1` rows | — |
| `delete-operator` | PUT | auth+staff | `{"operator_id": "<uuid>"}` | remaining `object_type=1` rows | unknown id → 404 `{"detail":"Object not found!"}` |
| `add-qualification` | POST | auth+staff | `{"category_id": "<uuid>", "object_id": "<uuid>"}` | the **whole** `ToolQualification` table (unordered) | duplicate pair → **500** `{"detail":"Duplicate items found!"}` (`views.py:644`); unknown `object_id` → 500 `"Invalid pk …"` |
| `delete-qualification` | POST | auth+staff | a bare JSON string holding the **integer** id | the whole table minus the row | unknown id → 404 `{"detail":"Object not found!"}` |
| `get-active-resources` | GET | auth | (no body) | object of five lists: `categories`, `recipes`, `qualifications`, `tools`, `operators` (`views.py:731-737`) | every list is `active=True`-filtered; categories/recipes/qualifications are also category-filtered |

The eight backup routes of the `resources` domain are the standard per-app set wired in
`resources/services.py:57-83` from the mixins of `shared/backup.py`; their bodies are
specified once in `docs/backup-subsystem.md` §2 and only the guard differs per app:

| Path | Verb | Guard | Notes |
|---|---|---|---|
| `get-resources-backup-status` | GET | auth+superuser | `{"internal":{"last_update": …},"external":{"last_update": …}}`; both values are `""` while no `BackupInternal`/`BackupExternal` row exists |
| `create-resources-internal-backup` | GET (writes) | auth+superuser | `{"last_update": …}`; dumps the five domain files of `RESOURCES_BACKUP` |
| `create-resources-external-backup` | GET (writes) | auth+superuser | `{"last_update": …}`; builds the encrypted `ext_bu_resources.tar.gz` |
| `download-resources-external-backup` | GET **and PUT** | auth+superuser | the tar.gz bytes / the upload handler |
| `upload-resources-external-backup` | GET **and PUT** | auth+superuser | the mirror row above: one class (`ExternalBackupView`) is mounted on **both** paths, so each path answers **both** verbs. Frozen behaviour, pinned in `EXPECTED_VERB_TABLE` |
| `restore-resources-backup` | PUT | auth+superuser | the body **is** the boolean: `true` → restore from internal, `false` → from external; bare 200; destructive — see `docs/backup-subsystem.md` §3 |
| `get-resources-backup-event-log-data` | GET | auth+superuser | list of event rows; `[]` when `BackupEventLog` is empty |
| `clear-resources-backup-event-log-data` | GET (deletes) | auth+superuser | bare 200, empty body, **no content type** |

## 3. Full refreshed list vs bare success

Writes come back in three shapes, and which one a route uses is contract:

| Shape | Routes |
|---|---|
| **full refreshed list** of the model it just touched (`SampleType`, `ProcessCategory`, `Tool` restricted by `object_type`, or **all** `ToolQualification`) | `create-sampletype`, `edit-sampletypes`, `delete-sampletype`, `create-processcategory`, `edit-processcategories`, `delete-processcategory`, `create-tool`, `edit-tools`, `delete-tool`, `create-operator`, `edit-operators`, `delete-operator`, `add-qualification`, `delete-qualification` |
| **one category's list** (`filter(category_id=<the category named in the body>)`) | `create-processrecipe`, `edit-processrecipes` |
| **bare success** — `Response(status=200)`: empty body, **no `Content-Type` header** | `edit-processrecipe`, `delete-processrecipe`, `clear-resources-backup-event-log-data` |

`add/delete-qualification` differ from the other list returns: their queryset is
`ToolQualification.objects.all()` with **no** `order_by`, so the row order of the response is
whatever PostgreSQL happens to return.

## 4. Missing bodies: the error envelope matrix

Every *body access* in these views happens **outside** the `try:`/`except:` that wraps the
auth guard, so a missing key escapes the view and Django answers its **HTML**
`Server Error (500)` page. Tests therefore need `Client(raise_request_exception=False)`.
Replayed at staff level with **no body at all** (DRF hands `request.data` an empty
`QueryDict`), all 25 API (route, verb) pairs measured as follows:

| Group | Status | Envelope |
|---|---|---|
| `create-sampletype` POST, `create-processcategory` POST | 500 | JSON `{"detail":"{'name': [ErrorDetail(string='This field is required.', code='required')]}"}` — the serializer ran, and `APIException(str(serializer.errors))` stringified the error dict |
| `get-sampletypes` PUT, `get-processcategories` PUT, `get-tools` PUT, `get-operators` PUT, `get-processrecipes` GET, `get-active-resources` GET | 200 | the normal list — `request.data == True` is simply false for an empty `QueryDict` |
| `edit-sampletypes` PUT, `edit-processcategories` PUT, `edit-tools` PUT, `edit-operators` PUT | 200 | the `for item in request.data:` loop iterates nothing, then re-serialises the whole table |
| `delete-sampletype` PUT, `delete-processcategory` PUT, `delete-tool` PUT, `delete-operator` PUT, `add-qualification` POST, `create-processrecipe` POST, `create-tool` POST, `create-operator` POST, `get-processrecipes` POST, `edit-processrecipes` PUT, `edit-processrecipe` PUT | 500 | **HTML** `Server Error (500)` — `KeyError` / `IndexError` / assignment to an immutable `QueryDict` escapes the view |
| `delete-processrecipe` PUT, `delete-qualification` POST | 404 | JSON `{"detail":"Recipe not found!"}` / `{"detail":"Object not found!"}` — the id lookup is inside a bare `except:` that turns *any* error into a 404 |

Three more envelope rules, all pinned by the contract tests:

* A serializer validation failure is **never** a 400: `raise APIException(str(serializer.errors))`
  answers **500** with a single string (duplicate `name`, invalid pk).
* A "prevented" condition is also a 500: the equipment caps and `"Duplicate items found!"`.
* An id naming no row is a 404 carrying the view's own wording — five different strings exist
  (`'Material type not found!'`, `'Category object not found!'`, `'Recipe not found!'`,
  `'Object not found!'` ×2) — while `get_object_or_404` in the `edit-*` routes answers the
  generic `{"detail":"Not found."}`.

## 5. The access bitmask convention (the fixture set in `tests/conftest.py`)

`ProcessCategory.runsheet_access` is an integer read as bits, bit 0 ↔ prefix `'A'`
(`get_prefix_list`, `resources/views.py:10-24`; `views.py:151-152` compares it digit-by-digit
against `payload['acc']`, both 32-bit padded). The values the reusable fixtures
`resource_users` / `category_tree` / `resource_rows` use:

| user | `restrict_access` | `runsheet_access` (`acc` claim) | meaning |
|---|---|---|---|
| `user_open` | `False` | `0b000` (0) | no restriction: `payload['res']` is falsy, so no filter runs at all |
| `user_a` | `True` | `0b001` (1) | prefix bit 0 only |
| `user_b` | `True` | `0b010` (2) | prefix bit 1 only |
| `controller` | `False` | `0b000` (0) | `is_staff=True`; used for the write routes |

| category | `restrict_access` | `runsheet_access` | parent |
|---|---|---|---|
| `Root` | `True` | `0b001` (1) | — (`user_a` may see it, `user_b` may not) |
| `Child` | `False` | 0 | `Root` |
| `Grandchild` | `False` | 0 | `Child` |
| `Other` | `False` | 0 | — |
| `OtherChild` | `False` | 0 | `Other` |
| `Locked` | `True` | `0b100` (4) | — (bit 2: visible to **neither** fixture user) |

Hanging off that tree: a recipe **and** a qualification on each of `Root`, `Child`,
`Grandchild`, plus a qualification on `Other`; two `object_type=0` tools (`tool-one`,
`tool-two`) and one `object_type=1` operator (`oper-one`). `tool-two` is the object of the
`Other` qualification, so deleting it exercises the `object_id` cascade.

## 6. Access-control findings — Phase 4a (prompt 08): measured, then fixed by prompt 09

Measured with the fixture set above. The **visible** rows per session **as Phase 4a
shipped them** (`user_b`'s row is the C1 leak; prompt 09 corrected it — the fixed
truth table is §6.1):

| Session | `get-processcategories` (body `false`) | `get-active-resources` (categories, recipes, qualifications) |
|---|---|---|
| `user_open` (`res=false`) | `Child, Grandchild, Locked, Other, OtherChild, Root` | 6, 3, 4 |
| `user_a` (`acc=0b001`) | `Child, Grandchild, Other, OtherChild, Root` | 5, 3, 4 |
| `user_b` (`acc=0b010`) | `Grandchild, Other, OtherChild` — **`Grandchild` is the leak** | 3, 1, 2 |

**C1 — the cascade reaches exactly one level.**
`RestrictedCategoriesMixin.getRestrictedCategories` (`views.py:142-174`) builds
`excluded_categories` in one pass and `excluded_children` in a second. The second pass
tests `instance.parent_id.id in excluded_categories` — never
`in excluded_categories | excluded_children` — so a child of an excluded *child* is missed:
`user_b` loses `Root` and `Child` but **keeps `Grandchild`**, and with it
`rec-Grandchild` and that category's qualification. The `while True:` loop also rebinds
`instance` without re-testing the newly found exclusion, so it cannot cascade at any depth.

**C2 — every explicit per-request access check is dead code.** They compare values of
incompatible types:

| Line | Comparison | Why it never fires |
|---|---|---|
| `views.py:219-220` (`edit-processcategories`) | body `category_ids` (**str**) ∩ `excluded_categories` (**UUID** objects) | empty intersection |
| `views.py:262-263` (`delete-processcategory`) | `category_id` (**str**) `in` UUID set | always false |
| `views.py:291-292` (`create-processrecipe`) | `category_id` (**str**) `in` UUID set | always false |
| `views.py:344-345` (`get-processrecipes` POST) | same str/UUID mismatch | the `return Response({}, 200)` branch is unreachable — the client really sees the JSON list `[]` |
| `views.py:367-368` (`edit-processrecipes`) | `category_id` (**str**) `in` UUID set | always false |
| `views.py:398-399`, `views.py:429-430` (`edit/delete-processrecipe`) | `instance.category_id` (a **`ProcessCategory` instance**: the FK attribute is `category_id`, its column `category_id_id`) `in` UUID set | always false |
| `views.py:649-650`, `views.py:683-684` (`add/delete-qualification`) | the same two mismatches | always false |

Consequence, pinned by `test_a_restricted_controller_writes_through_its_own_category_filter`
(Phase 4a name — prompt 09 renamed it to `…_cannot_write_through_…` and inverted its assertions):
a session holding `res=true, acc=0b010` and a staff claim can create a recipe and a
qualification on `Locked`, edit and delete the recipe of `Root`, edit the hidden `Root`
category itself, delete `Locked` outright, and delete the qualification of `Child` —
while the same session's *reads* keep hiding those rows. Filtering therefore happens only at
queryset level (`.exclude(id__in=…)` / `.exclude(category_id__in=…)`), which is exactly why
the hidden-category `POST get-processrecipes` still answers `[]`.

**C3 — `runsheet_access` and `restrict_access` are writable by any controller**: both are
inside `ProcessCategorySerializer`'s `fields = '__all__'` set, so
`edit-processcategories` can lower a category's `restrict_access` or set
`runsheet_access` to `0` (admitting every prefix) with no check of any kind.

### 6.1 The corrected contract (prompt 09 / Phase 4b, `tests/test_resources_access.py`)

The rule the mixin now implements, and the only one the tests assert: **a category is
visible iff it and every one of its ancestors grant the session's mask**.

| Session | `get-processcategories` (body `false`) | `get-active-resources` (categories, recipes, qualifications) |
|---|---|---|
| `user_open` (`res=false`) | `Child, Grandchild, Locked, Other, OtherChild, Root` | 6, 3, 4 |
| `user_a` (`acc=0b001`) | `Child, Grandchild, Other, OtherChild, Root` | 5, 3, 4 |
| `user_b` (`acc=0b010`) | `Other, OtherChild` | 2, 0, 1 |

What changed, and where the decision lives:

* **The cascade is transitive, at any depth, and marks the row it was asked about**
  (`resources/views.py`, `RestrictedCategoriesMixin._category_excluded`). C1's second loop
  recorded the *ancestor* it happened to test, so one level was all it reached.
* **The returned set is pk *text*** (`category_id_text`), so the eight per-request
  guards of C2 compare like for like: `str` from a request body, a `uuid`, or a
  `ProcessCategory` instance read off an FK all normalise to the same key. All eight
  now fire, and each refused write is HTTP 500 with `{"detail": "<the view's own message>"}`
  — the envelope those routes already use for a prevented condition (Phase 4a §4) —
  with **nothing written**.
* **A filtered queryset no longer breaks the walk** (prompt 09 §4.1): the tree shape is read
  with one `.values('id','parent_id_id',…)` query, and any ancestor missing from the
  (possibly `active=True`-filtered) queryset is resolved from the database one level per
  query, so an **inactive but restricting** parent still hides its children. An ancestor
  that cannot be resolved at all is treated as restricted — **fail closed**.
* **A cycle in the self-FK fails closed** (prompt 09 §3): `A → B → A` is legal for this
  FK, and the old `while True:` loop spun forever on it. Both rows are hidden for every
  session; the test wraps the call in a `SIGALRM` watchdog so a hang is a failure.
* **The mask domain is declared and guarded**: `ACCESS_MASK_BITS = 32`, and a value
  outside it — on either side of the comparison — is **never granted** and logs
  `access_mask_out_of_domain` (`logger = logging.getLogger("azura.resources")`).
  `PositiveIntegerField` can only store up to bit 30, but `payload['acc']` is a **claim**:
  a 33-bit claim used to shift every bit position of the `'{:032b}'` comparison and silently
  grant a category the session does not hold (`tests/test_resources_access.py::test_an_oversized_session_mask_cannot_shift_a_bit_position`). An unusable session mask hides the whole scope in the tests' fixture set — fail closed, decision D1.
* **`get_prefix_list` (`resources/views.py:31-64`) validates before it maps**: bit 26 no
  longer raises `IndexError` (C32's 500); it raises `ValueError` naming the bit and the
  `A`–`Z` alphabet (`PREFIX_ALPHABET`).
* **`runsheets/views.py:782` was the same leak through another door** — its guard compared
  an FK instance to the excluded set, so a restricted controller could `add-step` from a
  recipe of a hidden category and receive `process_category`, `tool`, `operator` and the
  recipe's `protocol` text. Prompt 09 closed it with the one normalising call the other
  guards use (`runsheets/views.py:20` already imported from `resources.views`); **prompt 13
  owns the rest of that app**, so this is the single line touched outside `resources`,
  flagged here for the operator.
* **Contract decision D2, refused**: `POST get-processrecipes` for a hidden category still
  answers the JSON list `[]`. Its guard now *resolves*, which makes the
  `return Response({}, 200)` branch reachable — but turning a list into the object `{}`
  is a response-shape change the frozen frontend was never asked for, so prompt 09 §5
  stopped there and flagged it (`resources/views.py:487-493` carries the comment).
* `Tool` rows still carry no category FK: `get-tools` / `get-operators` are never
  category-filtered, and `get-active-resources` still returns all tools and operators.

## 7. Robustness findings — for prompt 10

* **34 bare `except:` in `resources/views.py`** — lines
  32, 56, 72, 98, 107, 112, 125, 182, 204, 244, 255, 267, 279, 314, 332, 355, 388, 416,
  423, 434, 446, 462, 490, 514, 523, 539, 555, 583, 607, 616, 630, 668, 677, 698.
  Twenty-five are the auth guard (`except: return authentication_failed(request)`), which is
  how a `RuntimeError` re-raise, a `KeyError` on a missing claim, or a typo inside the
  `try` all collapse into a **401 "log in again"** answer. The other nine are
  `except: raise NotFound(...)` / `except: raise APIException(...)`: they turn a broken
  query, a `ValueError` from a malformed id, or a database integrity/deletion error into
  "not found"/"could not be deleted" — `views.py:110-113` will even swallow the
  `ProtectedError` a real dependency would raise.
* **No `transaction.atomic()` anywhere in the app** (`grep -c transaction.atomic resources/*.py`
  → 0). Multi-row writes loop over the request — `edit-sampletypes` (`views.py:77-90`),
  `edit-processcategories` (`views.py:222-231`), `edit-processrecipes` (`views.py:370-381`),
  `edit-tools`/`edit-operators` (`views.py:495-507`, `views.py:588-600`) — saving each item
  separately, so an exception raised halfway (e.g. `APIException(str(serializer.errors))`
  at `views.py:86`) leaves the earlier items committed and the response lost.
  `create-processrecipe` (`views.py:296-305`) and `add-qualification`
  (`views.py:652-657`) race their "does it already exist?" check against their own insert,
  and `ProcessRecipe.name` has no unique constraint to fall back on.
* **`print()` in production code**: exactly one, `views.py:173` (Phase 4a)
  (`print(excluded_categories | excluded_children)`) — it fired on **every** restricted-user
  read of `get-processcategories`, `get-processrecipes` and `get-active-resources`.
  Removed by prompt 09 together with the rewritten mixin; `grep -rnE '^\s*print\('
  --include='*.py' resources` now finds nothing, and
  `test_no_print_survives_in_resources_views` keeps it that way.
* **`custom_settings` is a `JSONField(blank=True, null=True)`** (`models.py:38`, comment
  "empty list does not work in angular"). Nothing in `resources` inspects it: the serializers
  use `fields = '__all__'`, so it is a passthrough and `null` round-trips freely through
  `create-processrecipe` / `edit-processrecipes`. The null-vs-`[]` decision belongs to
  whichever consumer reads it, not to these routes.
* **`Tool.week_days` is nullable** (`models.py:51`): no `resources` endpoint reads it, so
  `get-tools` / `get-active-resources` return `"week_days": null` and
  `create-tool` / `create-operator` accept a body without the key. Only the `scheduling`
  arithmetic (`scheduling/utils.py:255`, `scheduling/utils.py:1647`) calls `bin(week_days)`,
  which raises on `None` — a cross-app hazard, not a `resources` one.
* **`ToolQualification.object_type` costs one query per row** — measured in §8.

## 8. Measured N+1 costs (pinned with `django_assert_num_queries`)

Counts taken against the fixture set (6 categories, 3 recipes, 4 qualifications, 3 tools):

| Session | Route | Queries | Breakdown |
|---|---|---|---|
| `user_open` | `get-processcategories` / `get-processrecipes` / `get-tools` | 1 | the response queryset only |
| `user_a` or `user_b` | the same three | **6** *(Phase 4a)* → **2** after prompt 09 | `getRestrictedCategories` iterated the same queryset **twice** (Phase 4a `views.py:147`, then again at `views.py:162`, where `.exclude(...)` has built a new queryset), and dereferenced `instance.parent_id` per row (`:166`) with no `select_related` → 3 extra SELECTs for the 3 child rows; plus the response queryset: 1 + 1 + 3 + 1. The rewritten mixin reads the tree shape in **one** `.values()` query and joins the parent (`select_related('parent_id')` on the response querysets), so the count is **1 scan + 1 response** |
| `user_open` | `get-active-resources` | **9** | five querysets + one `SELECT` **per qualification row**, because `ToolQualification.object_type` is a property over a FK (`models.py:59-61`) read by the serializer — prompt 10's subject, unchanged here |
| `user_b` | `get-active-resources` | **12** *(Phase 4a)* → **7** | 5 response querysets + 1 scan + the rows that survive the now-transitive category filter (1 qualification) |
| `user_a` | `get-active-resources` | **14** *(Phase 4a)* → **10** | 5 + 1 + 4 qualification rows |

Both costs grew with table size in Phase 4a: the category scan was `2 + #rows_with_a_parent`
— measured **11 queries for a 10-category tree and 200 for a 100-category tree** — and the
qualification cost was exactly `#rows`. Prompt 09 made the scan flat: the same request costs
**2 queries for 10 categories and 2 for 100**
(`test_the_query_budget_of_a_100_category_tree_does_not_grow_with_the_rows`); the
qualification-per-row cost is **prompt 10's**, together with `select_related("object_id")`
for the qualification list.

## 9. Response key order (part of the frozen shape)

Every `resources` serializer is `fields = '__all__'` except
`ToolQualificationSerializer`, which names its fields
(`serializers.py:32-37`: `['id','object_type','object_id','category_id']` with
`object_type` read-only — it is the model `@property` at `models.py:59-61`). Key order in the
JSON is therefore fixed as measured, and is asserted wholesale by
`test_response_keys_and_order_are_pinned`:

| Model | Key order |
|---|---|
| `SampleType` | `id, name, active, unit, specification, previous_id` |
| `ProcessCategory` | `id, previous_id, name, active, operator, tool, groups, dependency, time, chain, restrict_access, runsheet_access, parent_id` |
| `ProcessRecipe` | `id, previous_id, name, active, time_fixed, time_per_batch, batch_size, customization, custom_settings, same_day_needed, protocol, category_id` — the two `DurationField`s come back as `"00:00:00"` |
| `Tool` | `id, start_time, end_time, name, previous_id, active, specification, availability_set, week_days, object_type, area` — `ToolSerializer` re-declares both time fields with `format="%H:%M"` (`serializers.py:25-26`), so `"00:00"`, and `week_days` is `null` unless the row set it |
| `ToolQualification` | `id, object_type, object_id, category_id` — `id` is an **integer**, the two FKs are UUID strings |
| `get-active-resources` | top-level keys `categories, recipes, qualifications, tools, operators` (`views.py:731-737`) |

`previous_id` is present in four of the five row shapes and is `0` for every row the backend
creates; `docs/previous-id.md` §3 records why it is never maintained.

## 10. Which test pins which row

| Contract area | Test in `tests/test_resources_contract.py` |
|---|---|
| 32 routes, no duplicates, 24 API + 8 backup | `test_urlconf_declares_the_32_routes_this_file_covers` |
| verbs read out of the view classes | `test_verb_table_of_every_route_is_pinned` (`EXPECTED_VERB_TABLE`) |
| anonymous 401 on all 32 | `test_anonymous_answers_the_frozen_401` |
| 405 before any guard | `test_unimplemented_verb_answers_405_before_any_authentication` |
| ordinary user 403 + nothing written | `test_ordinary_user_is_refused_by_the_staff_guard` |
| read routes at ordinary level, `active` filter | `test_the_ordinary_user_reads_the_read_rows` |
| key order and value formats | `test_response_keys_and_order_are_pinned` |
| `previous_id` is exposed, never maintained | `test_previous_id_is_exposed_but_never_maintained` |
| refreshed list vs bare success, per route | `test_sample_type_writes_return_the_full_refreshed_list`, `test_process_category_writes`, `test_process_recipe_writes_and_the_bare_success_shape`, `test_tool_writes_and_the_qualification_cascade`, `test_qualification_pair_writes_answer_with_every_row` |
| cascade deletes | `test_deleting_a_category_cascades_through_the_tree`, `test_tool_writes_and_the_qualification_cascade` |
| off-by-one equipment caps | `test_the_equipment_cap_is_off_by_one`, `test_the_operator_cap_uses_a_different_message` |
| §4 error envelopes | `test_a_request_with_no_body_at_all` (`NO_BODY_ROWS`, 25 rows) |
| §6 visibility matrix | `test_category_visibility_of_the_three_users`, `test_hiding_a_category_hides_its_recipes_and_qualifications` — both **re-pinned by prompt 09** to the transitive rule (see §6.1); the leak they used to freeze is reproduced in `tests/test_resources_access.py` |
| §6 dead per-request guards | `test_a_restricted_controller_cannot_write_through_its_own_category_filter` (Phase 4a it was `…writes_through_…` and pinned the eight writes as accepted; prompt 09 re-pinned them as 500 refusals that write nothing) |
| §8 query counts | `test_the_restricted_category_scan_costs_one_query_per_level_not_one_per_row` (was `…re_evaluates_its_queryset_and_walks_fks`, pinned 6; prompt 09 re-pinned it to 2), `test_qualification_object_type_costs_one_query_per_row` (9 unchanged; `user_b` re-pinned 12 → 7) |
| §6.1 the corrected contract | `tests/test_resources_access.py` — 32 tests: the leak, the truth table, arbitrary-depth cascade, cycle watchdog, mask-domain guards, `get_prefix_list` overflow, the eight write refusals, the `runsheets` `add-step` door, the flat query budget, no `print()` |
| backup routes refuse anonymous, ordinary and staff alike | `test_backup_routes_refuse_user_and_staff_alike` |
| `spr` claim, backup read routes | `test_a_superuser_claim_reaches_the_backup_views` |

