# Backup code duplication across the apps (Phase 3a survey, prompt 04 §4)

A map for prompt 06 (the backup refactor). **Nothing in this survey was changed**: prompt 04
touched `views.py`, `tools.py`, `utils.py`, `assistant.py` and the dependency manifests only.
Every number below was read from the working tree on 2026-12-08.

**Status: prompt 06 has since been carried out.** The three `assistant.py` modules are gone
and the implementation lives in `shared/backup.py`; `docs/backup-subsystem.md` describes what
exists now. This file is kept as the survey and as the provenance for the numbers below - the
`assistant.py` line references in it point at deleted code on purpose.

## 1. Where the duplication lives

Only three apps implement a backup flow — `scheduling/` contains no backup code at all
(the single hit is a comment at `scheduling/models.py:6`).

| Layer | shared | resources | runsheets |
|---|---|---|---|
| models | `shared/models.py:56 / :60 / :64` | `resources/models.py:63 / :71 / :75` | `runsheets/models.py:91 / :97 / :101` |
| serializers | `shared/serializers.py:228 / :242 / :256` | `resources/serializers.py:39 / :81 / :95` | `runsheets/serializers.py:60 / :89 / :104` |
| view classes (8 each) | `shared/services.py:23,60,111,171,226,258,272` | `resources/services.py:18,55,170,230,285,317,331` | `runsheets/services.py:18,55,138,198,253,285,299` |
| worker process | `shared/assistant.py:160` | `resources/assistant.py:16` | `runsheets/assistant.py:16` |
| shared mixins | `shared/assistant.py:22` (`BackupEncryptionMixin`), `:52` (`RestoreBackupMixin`) | **imported** from `shared.assistant` (`resources/assistant.py:14`) | **imported** (`runsheets/assistant.py:14`) |
| routes | `shared/urls.py:37-44` | `resources/urls.py:35-42` | `runsheets/urls.py:30-37` |

File sizes: `services.py` 285 / 344 / 311 lines; `assistant.py` 302 / 251 / 214 lines.

## 2. Models — nine tables, not three

`BackupInternal`, `BackupExternal` and `BackupEventLog` are declared **once per app**
(no `abstract = True`, no common base), and each app's `0001_initial` migration creates
its own copy. So the schema holds **nine** tables:
`shared_backupinternal`, `resources_backupinternal`, `runsheets_backupinternal`,
`…_backupexternal` ×3, `…_backupeventlog` ×3.

| Model | shared | resources | runsheets | Verdict |
|---|---|---|---|---|
| `BackupExternal` | `backup` = `FileField(blank,null,upload_to='backups')`, `last_update` `auto_now` | identical | identical | **field-for-field identical in all three** — the only true duplicate |
| `BackupEventLog` | `last_event` `auto_now` | identical | identical | **field-for-field identical in all three** |
| `BackupInternal` | `users` (1 FileField) + `last_update` | `sampletypes`, `categories`, `recipes`, `tools`, `qualifications` (5) + `last_update` | `headers`, `groups`, `steps` (3) + `last_update` | **same idiom, different domain fields** |

Twelve `upload_to='backups'` fields exist in total — 2 in `shared`, 6 in `resources`,
4 in `runsheets` — and all of them are **relative to `MEDIA_ROOT`**, which is why the
archives of the three apps land in one shared directory.

Because the tables are live and per-app, "merge the three backup models into one" is a
**data migration**, not a refactor: prompt 06 has to state the table it keeps and how the
rows move. That is out of scope for any mechanical pass.

## 3. Serializers — three duplicates plus domain ones

`BackupInternalSerializer`, `BackupExternalSerializer`, `BackupEventLogSerializer` are
declared in all three apps (they mirror the per-app models, so their `fields` lists differ
only where `BackupInternal` differs). Domain-specific backup serializers:
`shared/serializers.py:168 UserBackupSerializer`, `runsheets/serializers.py:39 GroupBackupSerializer`,
`:54 StepBackupSerializer` (resources serializes its five domains with the normal
`SampleTypeSerializer` / `ProcessCategorySerializer` / `ProcessRecipeSerializer` /
`ToolSerializer` / `ToolQualificationSerializer` — see the import diff in §5).

## 4. Routes — 24 endpoints, one word of difference

`shared/urls.py:37-44`, `resources/urls.py:35-42`, `runsheets/urls.py:30-37` mount the **same
8 view names** in the same order; the only difference in the whole URL layer is the domain
word in the path.

| View (class name, identical in all three apps) | `shared` path | `resources` path | `runsheets` path | Verbs implemented |
|---|---|---|---|---|
| `BackupStatusView` | `get-profiles-backup-status` | `get-resources-backup-status` | `get-runsheets-backup-status` | GET |
| `CreateInternalBackupView` | `create-profiles-internal-backup` | `create-resources-internal-backup` | `create-runsheets-internal-backup` | **GET** (writes) |
| `CreateExternalBackupView` | `create-profiles-external-backup` | `create-resources-external-backup` | `create-runsheets-external-backup` | **GET** (writes) |
| `ExternalBackupView` | `download-profiles-external-backup` **and** `upload-profiles-external-backup` | …resources… ×2 | …runsheets… ×2 | GET (download) **and** PUT (upload) — the two paths differ **only by verb** |
| `RestoreBackupView` | `restore-profiles-backup` | `restore-resources-backup` | `restore-runsheets-backup` | PUT |
| `GetBackupEventLog` | `get-profiles-backup-event-log-data` | … | … | GET |
| `ClearBackupEventLog` | `clear-profiles-backup-event-log-data` | … | … | **GET** (deletes every row) |

So 8 view classes exist **three times** (24 classes) and 8 routes **three times** (24 routes).
The verb quirks recorded in `docs/api/shared.md` §4 — writing GETs, and
download/upload distinguished only by verb — are declared identically in all three apps.
Measured for `shared` by the 350-row matrix; the other two apps were **not probed** in
prompt 04 (out of scope), so their behaviour is asserted only at class-declaration level.

## 5. Divergence evidence

Raw diff sizes (unified, line counts):

| Comparison | Added lines | Removed lines |
|---|---|---|
| `shared/services.py` → `resources/services.py` | +62 | −17 |
| `shared/services.py` → `runsheets/services.py` | +40 | −19 |

What those differences actually are:

| Aspect | shared | resources | runsheets |
|---|---|---|---|
| Internal backup payload | one queryset (`User.objects.order_by('id')`) + `UserBackupSerializer`, one `temp01.pickle` | **five** querysets/serializers → `temp01..temp05.pickle`, and one `BackupInternalSerializer(instance, data=form, partial=True)` + `instance.<field>.delete()` block **per field** | three → `temp01..temp03.pickle` |
| Import of the mixins | `from .assistant import BackupRestoreProcess, BackupEncryptionMixin, RestoreBackupMixin` (`shared/services.py:19`) | `from shared.assistant import BackupEncryptionMixin` + `from .assistant import BackupRestoreProcess` | same shape as resources |
| Leftover imports in `shared/services.py` | `NotFound`, `force_bytes`, `urlsafe_base64_encode`, `password_token_generator`, `EmailMessage`, `RestoreBackupMixin` — imported but unused by that file (reset-link code lives in `views.py`) | not present | not present |
| Exception imports | `from rest_framework.exceptions import APIException, NotFound` (`:3`) | `APIException` only (`:3`) | `APIException` only (`:3`) |

The **shared skeleton** (imports of `pickle, os, glob` at `:8`, `tarfile` at `:10`,
`django.conf.settings` at `:11`, `FileResponse` at `:12`) is line-for-line identical in
all three files, as is the module-level singleton
`backuprestoreworker = BackupRestoreProcess()` (`shared/services.py:21`,
`resources/services.py:16`, `runsheets/services.py:16`) and the three call sites inside
`RestoreBackupView.put` — `backuprestoreworker.is_alive()`,
`backuprestoreworker.__init__(form)`, `backuprestoreworker.start()`
(`:237/:247/:252`, `:296/:306/:311`, `:264/:274/:279`). The duplication is therefore a
copy-paste skeleton with domain fields substituted.

Two code smells worth recording for prompt 06 (not touched by prompt 04):

* re-`__init__`ing a live `multiprocessing.Process` subclass instance instead of creating
  a new one, on a module-level singleton created at **import time** — so it exists in every
  process that imports the app: each WSGI worker, every management command, and the test
  session;
* the same singleton is shared by whichever backup route runs first, so two apps'
  restore paths race on one object.

## 6. What is already consolidated

`BackupEncryptionMixin` (`shared/assistant.py:22`) and `RestoreBackupMixin`
(`shared/assistant.py:52`) exist **exactly once**, and both other apps import them:
`resources/assistant.py:14` and `runsheets/assistant.py:14`
(`from shared.assistant import RestoreBackupMixin, BackupEncryptionMixin`). What is
duplicated is only the **domain wiring**: one `BackupRestoreProcess(mp.Process,
RestoreBackupMixin, BackupEncryptionMixin)` per app (`shared/assistant.py:160`,
`resources/assistant.py:16`, `runsheets/assistant.py:16`), whose body is what differs.
So the crypto/restore mechanism is a solved consolidation; prompt 06's problem is the
per-domain serialisation loop and the nine tables.

## 7. What prompt 06 may do mechanically — and what it may not

| Consolidation candidate | Mechanical? | Why |
|---|---|---|
| the two mixins | already done | single definition, imported by all three apps |
| dropping the leftover imports in `shared/services.py` | **mechanical**, deferred to prompt 06 | ruff-visible and unreferenced, but `services.py` was out of prompt 04's edit scope; removing them changes no response |
| one `BackupExternal` / `BackupEventLog` model instead of six | **not mechanical** | six live tables with data and six migration histories; merging is a data migration plus a decision about which `db_table` survives |
| one parameterised `BackupInternal` | **not mechanical** | the field *sets* are the domain contract (`users` vs 5 fields vs 3) and the frontend reads `BackupStatusView`'s shape |
| one backup view set with a domain argument | **not mechanical** | 24 URLs are the public contract; the verb quirks (writing GETs, download/upload by verb) are pinned in `docs/api/shared.md` §4 and by 350 measured cells |
| extracting the pickle/tar loop | **behaviour-preserving only if** the temp-file names (`temp01.pickle`…) and the CWD are kept | those paths are observable in failure (500s) and are deployment-coupled — see §8 |

## 8. Deployment couplings (why these paths were never exercised)

* every backup `FileField` uses `upload_to='backups'`, **relative to `MEDIA_ROOT`**, shared
  by all three apps;
* `html_body` / `send_html_email` in `shared/utils.py` read their HTML templates by a path
  **relative to the current working directory**, like the `tempNN.pickle` files the internal
  backup writes;
* `BackupRestoreProcess` spawns a `multiprocessing` child that **restores a database** —
  running the success path against the scratch database would drop tables, and prompt 04
  therefore measured only the failure paths (`500 No existing backup found!`,
  `500 Work on backup restore is already ongoing!`, …) which are recorded in
  `docs/api/shared.md` §3 and §6;
* `GET` on `create-*-backup` and `clear-*-backup-event-log-data` means a crawler or a
  browser prefetch can write archives or delete every event-log row — the reason prompt 06
  must add guards rather than re-verb these routes.

Reproduce the survey with:

```bash
cd ~/git/Azura-ELN/backend
wc -l shared/services.py resources/services.py runsheets/services.py
diff -u shared/services.py resources/services.py | grep -c '^+[^+]'   # 62
diff -u shared/services.py runsheets/services.py  | grep -c '^+[^+]'  # 40
grep -n 'class Backup' shared/models.py resources/models.py runsheets/models.py
grep -n 'backup' shared/urls.py resources/urls.py runsheets/urls.py
```
