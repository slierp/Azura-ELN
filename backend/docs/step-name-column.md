# `Step.name` — the C22 verdict (prompt 11 §3)

`runsheets/models.py:51-52` reads:

```python
class AbstractStep(models.Model):
    header_id = models.ForeignKey(Header, on_delete=models.CASCADE)
    previous_id = models.PositiveSmallIntegerField(null=True)
    process_category = name = models.CharField(blank=True, max_length=16)
```

The chained assignment binds **two** class attributes, so the worry recorded in `00-CONTEXT.md`
§6.3 as **C22** was that Django's model metaclass registers both and the `runsheets_step` table
carries a stray `name varchar(16)` column.

## Verdict: **C22 is false.** There is no `name` column.

`Field.set_attributes_from_name()` does `self.name = self.name or name`, so the field keeps the
name it was first bound to. `process_category` wins the registration and the second binding is a
dead class attribute.

Measured on this checkout (Django 6.1.4, PostgreSQL, schema built from `runsheets/migrations` by
`tests/conftest.py`, read back with `connection.introspection.get_table_description`):

```
Header 16
id, code, prefix, title, budget_code, description, involved, created, last_update,
earliest_date, completion_date, priority, state, name, activation_date, filenames

Step 34
id, previous_id, process_category, process_recipe, tool, tool_needed, operator,
operator_needed, groups, selection_method, selected_groups, start, stop, operator_start,
operator_stop, notes, time_fixed, time_per_batch, time, time_delta, time_delta_sign,
batch_size, customization, customization_needed, custom_settings, same_day_needed,
dependency, dependency_needed, chain, chain_needed, stop_groups, prefix, protocol,
header_id_id
```

`runsheets_step` has 34 columns, `process_category` among them and **no `name`**;
`Step._meta.get_field("name")` raises `FieldDoesNotExist`.

This re-measures the verdict Phase 2 already reached — `00-CONTEXT.md` §6.3 **C22** was
**closed as FALSE on 2026-12-08**, from the generated `runsheets/0001_initial.py` and a restored
production schema dump, and is guarded there by
`tests/test_migrations_baseline.py::test_step_has_no_stray_name_column_c22_is_false` (which asserts
on `Step._meta.fields`). The guard prompt 11 §3 asks to keep is added next to it in the contract
suite, asserting on the **live schema** (`get_table_description`) and on `FieldDoesNotExist`, so the
claim is pinned at both levels.

## Nothing reads `Step.name` — and what looks like it does not

| Hit | Verdict |
|---|---|
| `Header.name` | **legitimate** — the owning user's 4-character tag (`models.py:24`), serialized into `HeaderSerializer`/`HeaderListSerializer` and compared against the session tag by every ownership check |
| `scheduling/utils.py` copies `header['name']` into the step frame | a **header** column joined onto step rows, not a step column |
| `step['name']` / `step.name` anywhere in `runsheets`, `resources`, `shared` | no matches |
| `resources` step-ish tables | unrelated |

## Consequence

No migration: there is nothing to drop, so the "wait for approval before dropping a column" path
of prompt 11 §3 is moot. What remains is a **readability defect**: the chained assignment makes the
model look like it declares two fields, and it is one `Tab` away from becoming a real schema change
if somebody reorders the assignment or Django's binding rule changes.

Proposed cleanup (prompt 12/13 territory, **no schema effect**): delete `= name` from
`models.py:52`. Guard test stays, unchanged, to catch a regression or a future Django change.
