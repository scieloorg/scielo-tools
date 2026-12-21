from django.apps import AppConfig
from django.db.models.signals import post_migrate


class UsersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "users"

    def ready(self):
        from users.testers import ensure_tester_group

        post_migrate.connect(
            ensure_tester_group,
            dispatch_uid="users_ensure_tester_group",
        )
