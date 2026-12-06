# 09 — Phase 4b: Category access control — the grandchild leak

You are working on the Azura ELN Django backend at `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2 for the full environment facts.
Prompt 08 must be complete first and its fixtures must exist in `tests/conftest.py`. **On the
current Linux checkout they do not yet** (fresh clone of v1.34, 2026-12-06 — `00-CONTEXT.md` §9):
verify before starting; if prompts 01-08 have not been run here, run them first. This is the
highest-value correctness fix in the rebuild.

## 0. Ground rules

- Shell is **bash** on Linux (POSIX conventions; no PowerShell). Where an exit code matters,
  append `; echo "exit=$?"` to the command and read it back. Non-zero means it failed, however
  tidy the output looks.
- The repo path is `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`). No spaces —
  paths do not need quoting. Activate the venv with `source .venv/bin/activate` if you prefer,
  but calling `.venv/bin/python` directly is equally fine.
- Output over ~40 lines: `> .tmp/X.log 2>&1` then read the file. `mkdir -p .tmp` first;
  `rm -rf .tmp` last.
- **Ask me before:** `git push`/`reset`/`clean`; non-scratch DB; any `rm -rf` outside `.tmp`;
  new runtime dependency; changing any URL path, verb, or response field.
- **The HTTP API contract is frozen.**
- Read before you write. Plan, implement, verify with real output.

## 1. The code, verbatim (`resources/views.py:142-174`)

```python
class RestrictedCategoriesMixin(object):

    def getRestrictedCategories(self,objects,payload):
        excluded_categories = set()

        for instance in objects:
            if instance.restrict_access:
                category_access = '{:032b}'.format(instance.runsheet_access)
                user_access = '{:032b}'.format(payload['acc'])
                for i,x in enumerate(category_access):
                    if x == '1' and user_access[i] != '1':
                        excluded_categories.add(instance.id)

        excluded_children = set()
        for instance in objects:
            while True:
                if instance.parent_id:
                    if instance.parent_id.id in excluded_categories:
                        excluded_children.add(instance.id)
                else:
                    break
                instance = instance.parent_id
        print(excluded_categories | excluded_children)
        return excluded_categories | excluded_children
```

## 2. The bug — work it through before touching anything

The second loop rebinds `instance` as it walks up the ancestry. Take `Grandchild` → `Child` → `Root`,
where only `Root` has `restrict_access=True` and is excluded.

| Iteration | `instance` | `instance.parent_id` | parent in `excluded_categories`? | action |
|---|---|---|---|---|
| 1 | `Grandchild` | `Child` | no | nothing |
| 2 | `Child` | `Root` | **yes** | `add(Child.id)` — **adds `Child`, not `Grandchild`** |
| 3 | `Root` | `None` | — | `break` |

**`Grandchild` is never added to any set.** A user with no rights on `Root` cannot see `Root` or
`Child` but **can see `Grandchild`** and everything beneath it. The set collects *ancestors of the
original node* instead of *the original node itself*.

Reproduce first: a test on the `Root`/`Child`/`Grandchild` fixtures asserting `user_b` sees none of
the three. It must **fail now** on `Grandchild` and pass after. Paste both runs.

Then verify the **positive** case does not over-restrict: `user_a` (bit 0) must still see all three,
because `Root`'s requirement is bit 0 and `user_a` has it.

## 3. Correct implementation

Replace the cascade with a real ancestor walk that marks the **original** node:

```python
def _is_excluded(self, instance, excluded, by_id):
    node = instance
    seen = set()
    while node is not None and node.id not in seen:
        if node.id in excluded:
            return True
        seen.add(node.id)
        parent_id = node.parent_id_id            # raw FK id, no extra query
        if parent_id is None:
            return False
        node = by_id.get(parent_id)
        if node is None:                          # parent absent from queryset
            return True                           # fail closed; see §4
    return True                                   # cycle -> fail closed
```

Requirements:
- build `by_id` once from the queryset, and give the queryset `.select_related('parent_id')` — the
  current code issues **one query per FK hop, per row**;
- the `seen` set must guard a **cycle** in `parent_id`. The self-FK has no constraint preventing
  `A→B→A`, and today the loop spins forever. A cycle must fail **closed**. Add a test that builds a
  cycle and asserts it neither hangs nor leaks;
- the result must be **exactly**: a category is visible iff it and every ancestor grant access.
## 4. Two subtleties to decide and document

1. **A filtered queryset breaks the walk.** `GetProcessCategoriesView` may apply `.filter(active=True)`
   (`views.py:187-188`) before calling this. If a category's parent is inactive, the parent is absent
   from `objects`, so `by_id.get(parent_id)` misses it and the walk cannot see the restriction.
   **Fail closed** — treat an unresolvable ancestor as excluded — but first load the ancestor chain
   from the DB independently, so an inactive-but-restricting parent is honoured rather than guessed
   at. State which you did.
2. `user_access[i]` and `category_access[i]` are both `{:032b}` so they align. But if either value
   ever exceeds 32 bits, `format` silently yields a longer string and **the comparison shifts by one
   bit, granting or denying the wrong prefixes with no error.** `PositiveIntegerField` maxes at
   2³¹-1, so today it is safe — add an explicit guard and a test, so a future field-type change
   cannot silently corrupt authorisation.

## 5. The restriction is not applied where it should be

`RestrictedCategoriesMixin` is used only by `GetProcessCategoriesView` and `EditProcessCategoriesView`.
Check every other endpoint exposing category-scoped data and report each:

- **`get-processrecipes`** — recipes FK to a category. If `Grandchild` is hidden but its recipes are
  returned, the category name and `protocol` text are still disclosed.
- **`add-qualification` / `delete-qualification`** — can a user attach a tool to a category they
  cannot see?
- **`get-tools` / `get-operators` / `get-active-resources`** — tools are qualified per category;
  decide whether qualification rows referencing hidden categories must be filtered.
- **`runsheets`** — a step references `process_category` by name. Verify a restricted user cannot
  create a runsheet step pointing at a hidden category. If they can, that is the same leak through a
  different door; report it and coordinate with prompt 13.

For each: leak yes/no, the fix, and **whether the fix changes a response shape** — if it does, stop
and flag it for me rather than shipping it.

## 6. `get_prefix_list` (`resources/views.py:10-24`)

```python
binary_list = bin(runsheet_access)
reverse_list = binary_list[-1:1:-1]   # 0b part cut out as well
alphabet = list(map(chr, range(65, 91)))   # A-Z
for i,x in enumerate(reverse_list):
    if x == '1':
        prefix_list.append(alphabet[i])
```

The reversal is correct while significant bits stay within `A`–`Z`. But `alphabet[i]` raises
**`IndexError`** as soon as bit 26 is set, and `PositiveIntegerField` permits bits up to 30 — so a
`runsheet_access` with bit 26+ set causes a **500**. Add a guard and a test.

Also report: where `payload['acc']` and `payload['res']` are set, and whether the JWT carries the
**current** `runsheet_access` or the value from token issue time. If the latter, a user keeps old
rights until the token expires — revoking access has no immediate effect. That is a real defect;
report and propose, do not implement.

## 7. Performance

The current function iterates `objects` **twice** (two queries on the same queryset unless cached)
and then walks FK chains row by row. After the fix, assert with `django.test.AssertNumQueries` that
`get-processcategories` issues a bounded, sane number of queries — report the before and after
counts for a 100-category tree.

## 8. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest tests/test_resources_access.py -q > .tmp/pytest-acc.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && grep -rnE '^\s*print\(' --include='*.py' resources; echo "exit=$?"

`tests/test_resources_access.py` must cover: the grandchild leak (before/after), the positive case not
over-restricted, a 3-deep chain where the **middle** category is restricted, cycle protection, the
>32-bit guard, and the `alphabet[i]` overflow. The `print()` at `views.py:173` must be gone.

## 9. Report format

1. The reproduction test output **before** the fix, proving the leak, and **after**.
2. The truth table your new code produces for the fixture set: user × category → visible/hidden.
3. Decisions and rationale for both §4 subtleties.
4. The §5 leak-surface table, with anything you refused to change flagged as a contract decision.
5. Query counts before and after for a 100-category tree.
6. The `payload['acc']` staleness verdict and your proposal.
7. Full pytest output.
