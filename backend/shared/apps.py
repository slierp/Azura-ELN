from django.apps import AppConfig


class SharedConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "shared"

    def ready(self):
        # prompts/22 §3: register the project's system checks. Importing the module
        # runs its @register decorators - Django's documented wiring point. The
        # import IS the side effect we want (ruff: the name is deliberately unused).
        from backend import checks  # noqa: F401

        # Python 3.14 made `forkserver` the default multiprocessing start method on Linux,
        # and the children this project starts (scheduler worker, schedule updater, backup
        # restore) are written for `fork`: they inherit the parent's loaded app registry.
        # Pin it once per process at the earliest point every entry point passes through -
        # runserver, an uwsgi worker, the mule, a management command - so nothing started
        # before a child's own `start()` can pick up the 3.14 default. See
        # shared/mp_start.py and docs/oncall.md §4.7.
        from shared import mp_start

        mp_start.ensure_fork_start_method()
