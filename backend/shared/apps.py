from django.apps import AppConfig


class SharedConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "shared"

    def ready(self):
        # prompts/22 §3: register the project's system checks. Importing the module
        # runs its @register decorators - Django's documented wiring point. The
        # import IS the side effect we want (ruff: the name is deliberately unused).
        from backend import checks  # noqa: F401
