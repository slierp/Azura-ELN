# `runsheets/views.py` split plan (prompt 11 §5)

**Nothing here is executed by prompt 11.** This is the layout prompts 12, 13 and 14 move to — one
area per prompt, each reviewed in isolation. Measured on this checkout: `views.py` 1287 lines,
20 API view classes + 1 mixin + 4 module-scope names.

## 1. Target layout

```
runsheets/views/
    __init__.py          # re-export every view class name imported by urls.py
    headers.py           # CreateHeaderView, CreateRandomHeadersView, GetHeadersView,
                         # UpdateSingleHeader, EditHeader, DeleteHeader, ReassignHeader
    groups.py            # AddGroupView, EditGroupsView, DeleteGroupView
    steps.py             # AddStepView, EditStepView, StartStopStepView, DeleteStep,
                         # MoveStepView, CancelStartView
    notes.py             # AddNoteView, DeleteNoteView
    data.py              # GetRunsheetData
    utilization.py       # GetUtilizationData
    _base.py             # HeaderMixin + the owner/state/prefix guard chain  (added by prompt 12)
runsheets/prefixes.py    # get_prefix_list  (added by prompt 12; see §3)
```

`runsheets/services.py` (the 8 backup routes, 73 lines) is **not** part of this split: it already
delegates everything to `shared.backup` and touches no helper from `views.py`.

## 2. Every name `urls.py` imports, and how it still resolves

`runsheets/urls.py:2-6` imports 20 names from `.views` and 6 from `.services`:

| Imported from `.views` | New home |
|---|---|
| `CreateHeaderView`, `CreateRandomHeadersView`, `GetHeadersView`, `UpdateSingleHeader`, `EditHeader`, `DeleteHeader`, `ReassignHeader` | `views/headers.py` |
| `AddGroupView`, `EditGroupsView`, `DeleteGroupView` | `views/groups.py` |
| `AddStepView`, `EditStepView`, `StartStopStepView`, `DeleteStep`, `MoveStepView`, `CancelStartView` | `views/steps.py` |
| `AddNoteView`, `DeleteNoteView` | `views/notes.py` |
| `GetRunsheetData` | `views/data.py` |
| `GetUtilizationData` | `views/utilization.py` |

`urls.py` is **not edited at all**: `from .views import X` keeps resolving because `views` becomes a
package whose `__init__.py` re-exports each class. That is the whole point of the `__init__.py`
line above, and it is what lets the split land in three prompts without touching the URLconf three
times. `__init__.py` must contain **only** imports — no logic, no `django.setup()`, nothing that
would surprise `tests/test_structure.py::test_four_apps_importable_as_packages`.

`test_urlconf_mounts_exactly_the_28_measured_paths` and `test_verb_table_is_pinned` read the
classes out of the live URLconf (`pattern.callback.view_class`), so they verify the re-export
end-to-end: a missing name is an `ImportError` at Django startup, a wrong class is a verb-table
failure.

## 3. Module-scope names in today's `views.py`, and where each goes

| Name | Line | Used by | Destination | Note |
|---|---|---|---|---|
| `HeaderMixin.update()` | `views.py:45-49` | `UpdateSingleHeader`, `AddGroupView`, `EditGroupsView`, `DeleteGroupView`, `AddStepView`, `EditStepView`, `DeleteStep`, `MoveStepView` | `views/_base.py` | bumps `last_update` after a write; prompt 12/13 should fold the three guards of `docs/api/runsheets.md` §3.4 in here too, because all seven layout routes re-spell them |
| `get_prefix_list()` | `views.py:29-43` | **17 call sites**, including three that read the **database row** rather than the claims (`views.py:491, 511, 550`) | `runsheets/prefixes.py` | a **verbatim copy** of `resources/views.py:84`; F10 (bit position → `IndexError` → HTML 500) must be fixed once. The honest destination is `shared/prefixes.py`, which needs a decision from whoever owns `shared`; until then keep the duplicate with a marker |
| `CLEANHTML = re.compile('<.*?>')` | `views.py:24` | `EditHeader` (`:442`), `AddNoteView` (`:978`) | `views/_base.py` | the two routes share "strip tags before storing"; a per-file copy invites drift |
| `utilization_worker = UtilizationWorker()` | `views.py:26` | `GetUtilizationData` (`:1282`) only | `views/utilization.py` | keep it module-level (stateless worker; rebuilding pandas state per request is a regression) |
| `groups_worker = GroupsWorker()` | `views.py:27` | `StartStopStepView` (`:921`) only | `views/steps.py` | despite the name it belongs with the step that freezes `stop_groups`, **not** with `groups.py` |

`from resources.views import RestrictedCategoriesMixin, category_id_text` (`views.py:20`) is used by
`AddStepView` (`:725`, `category_id_text` at `:783`) and `GetRunsheetData` (`:1204`): those two

## 4. Cross-app dependency on `runsheets.views`: **none**

Verified across the repo (excluding `.venv`):

    grep -rn "runsheets\.views\|from runsheets import" --include=*.py shared resources scheduling tests backend

returns **nothing** outside `runsheets/`. The coupling that does exist is to models and
serializers, which this split does not move:

| Consumer | Imports |
|---|---|
| `scheduling/models.py:2` | `from runsheets.models import Header, Step` |
| `scheduling/views.py:6-7` | `from runsheets.models import Header, Step`; `from runsheets.serializers import HeaderSerializer` |
| `scheduling/services.py:20` | `from runsheets.models import Step, Header` |
| `scheduling/utils.py:40` | `from runsheets.models import Header, Group, Step` |
| `tests/*`, `backend/urls.py:22` | models, `runsheets.urls`, `runsheets.services` |

The layout is therefore unconstrained by other apps. The one trap is the global
`models.CharField.register_lookup(Length, 'length')` (`models.py:6`) whose only user is
`scheduling/views.py:91` (`operator_stop__length__lt=1`): it lives in `models.py`, not `views.py`,
so moving view files is safe — but nobody may "tidy it away" while doing so (F11).

## 5. Order of operations, one area per prompt

| Prompt | Moves | Creates | Why this order |
|---|---|---|---|
| **12** (headers) | the seven header classes **and the three group classes** | `views/` package, `views/__init__.py`, `views/headers.py`, `views/groups.py`, `views/_base.py`; the prefix helper went to `shared/utils.py`, **not** `runsheets/prefixes.py` | headers own `HeaderMixin`'s heaviest user (`UpdateSingleHeader`) and both `get_prefix_list` row-readers, so the shared base and the prefix helper land with the area that needs them most; everything else stays in `views.py` untouched and simply imports them. **Amended by prompt 12 itself:** §4 of the prompt owns the group findings (`Group` ordering, atomic `edit-groups`, the `delete-group` bitmask verdict), so `views/groups.py` lands here rather than with prompt 13 — and a package named `runsheets.views` cannot coexist with a module `runsheets/views.py`, which is why the ten step/note/data/utilization classes travel to `views/_legacy.py` until prompt 14 empties it |
| **13** (steps) | the six step classes, the two note classes, `GetRunsheetData` (**the three group classes already moved in prompt 12**) | `views/steps.py`, `views/notes.py`, `views/data.py` | the ordering/cost fixes (`delete-step`, `move-step` batching) all live here; `groups_worker` moves with `steps.py`, `GetRunsheetData` joins this prompt because its ordering guarantees are the ones the step renumbering must preserve. The `delete-group` selection reset (F17) is **already decided** by prompt 12 (§13 of `docs/api/runsheets.md`): the silent clear stays, now transactional |
| **14** (utilization) | `GetUtilizationData` | `views/utilization.py` | the report rewrite (CSV rendering, `Sample amount`, unvalidated flags) is self-contained; `utilization_worker` moves with it |

After the last prompt, `runsheets/views.py` must not exist any more — leaving an empty module
behind would keep `Extension("runsheets.views", ["runsheets/views.py"])` in the build (§6) alive
and let a stale class be imported by mistake.

**One file, one commit.** Each prompt: move → `manage.py check` → contract suite green with **no
test edited** → then, in the same prompt, the behaviour fixes, which edit the contract test in a
separate commit so a reviewer can see exactly which pins were re-measured.

## 6. Build / packaging constraint (easy to miss)

`cython/setup.py` compiles modules **explicitly**, one `Extension(...)` per file:

```python
(Extension("runsheets.views", ["runsheets/views.py"]),)  # becomes 8 entries
```

A split that adds `views/headers.py` etc. without adding extensions leaves those modules as plain
`.py` in a wheel built for Cython deployment — i.e. the production build silently ships less than
the source. Each of the three prompts must add its entries in the same commit that adds the files:

```
runsheets.views            -> runsheets/views/__init__.py
runsheets.views.headers    -> runsheets/views/headers.py
runsheets.views._base      -> runsheets/views/_base.py
... (groups, steps, notes, data, utilization)
```

plus `runsheets.prefixes -> runsheets/prefixes.py` in prompt 12. `tests/test_dependencies.py`
excludes `cython/setup.py` from dependency scanning (`BUILD_ONLY_FILES`) and does **not** pin the
extension list, so nothing catches this — it is a manual checklist item.

Also untouched by the split, and checked by guards that must stay green:

* `tests/test_structure.py` — app `__init__.py` files stay empty, `default_auto_field` consistent.
* `tests/test_settings.py::PERMITTED_MODULE_LEVEL_SETUP` — no new module-level `django.setup()`;
  the new `views/*` modules must not add any.
* `tests/test_migrations_baseline.py` — the app has no model change in this split; the frozen
  column sets (`runsheets.Header`, `runsheets.Group`, `runsheets.Step`) stay as they are.

modules import it directly; nothing from `resources` is re-exported by our `__init__.py`.

## 7. Test mapping after the split

`tests/test_runsheets_contract.py` stays **one file** (it walks the URLconf, not the source tree),
but its sections are what each prompt has to keep green, and each prompt should add its new
behaviour tests in the file prompts 08-10 established:

| Prompt | Contract sections that must stay green untouched | New behaviour tests land in |
|---|---|---|
| 12 headers | §1 (verbs/surface), §2 (guards), §3 (missing keys — the `edit-header` nine-key row), §6 (create/get-headers), §12 (the four header routes), §14 (backup descriptor), §15 (dates) | `tests/test_runsheets_headers.py` |
| 13 steps | §7 (three guards), §8 (`add-step` snapshot), §9 (ordering, `edit-step` whitelist, groups), §10 (start/stop), §11 (notes), and the two **cost pins** in §9 (F6: 11 UPDATEs for 12 steps, ≥3 for a 3-row move) | `tests/test_runsheets_steps.py` |
| 14 utilization | §13 (CSV wrapping, always-zero amount, month window, flag validation, bad month) | `tests/test_runsheets_utilization.py` |

The two cost pins are the ones a well-intentioned fix will trip: **that is intended.** When a fix
batches the `previous_id` rewrite, the number drops; change the assertion in the same commit and
say so in the commit message, otherwise the net cannot be trusted.

## 8. Contract invariants a split must not change (checklist)

Nothing in this list is a judgement call; each is a measured fact in `docs/api/runsheets.md`.

1. 28 paths, and the verb set per path exactly as §2 (including `download/upload` carrying both
   `GET` and `PUT`, and no `DELETE` anywhere).
2. All 30 route/verb rows answer the **401 with the list body** to an anonymous caller.
3. `PATCH` → 405 **before** any authentication.
4. The 12 HTML-500 missing-key rows of §4 (adding validation is a **fix**, prompt 12/13, and must
   re-pin them; a split that moves code and accidentally changes one of them is a bug).
5. `get-runsheet-data` top-level key order and per-row key order, `groups` in **`id` order**
   (bitmask positions!), `steps` in `previous_id` order, 6 queries.
6. Response *types*: bare numbers (`create-header`), bare UUID strings (`update-header` body
   input), lists (`add-group`, `move-step`, `cancelstart-step`), one-element lists
   (`startstop-step`), single objects (`edit-step`), double-encoded strings (`add-note`),
   JSON-encoded CSV (`get-utilization-data`), and empty bodies (`update-header`,
   `reassign-header`, `delete-header`).
7. Error strings verbatim, including the two different "not owner" wordings (F16) and the
   `{"detail": [...]}`-versus-`{"detail": "..."}` shape difference between the 401 and everything
   else.
8. Status codes of the cap guards: steps **400**, groups **500**.
9. The 1990 sentinel, and the minute-vs-microsecond precision split (§6).
10. `notes` / `stop_groups` stay double-encoded until a prompt owns changing them.

