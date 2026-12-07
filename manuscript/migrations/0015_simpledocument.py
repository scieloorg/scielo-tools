from django.apps import apps as global_apps
from django.contrib.auth.management import create_permissions
from django.db import migrations

ACTIONS = ("add", "change", "delete", "view")


def copy_manuscript_permissions(apps, schema_editor):
    """Dá aos grupos que já marcam documentos acesso a "Documentos simples"."""
    create_permissions(global_apps.get_app_config("manuscript"), apps=apps, verbosity=0)
    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    for action in ACTIONS:
        source = Permission.objects.filter(
            content_type__app_label="manuscript",
            codename=f"{action}_manuscript",
        ).first()
        target = Permission.objects.filter(
            content_type__app_label="manuscript",
            codename=f"{action}_simpledocument",
        ).first()
        if source is None or target is None:
            continue
        for group in Group.objects.filter(permissions=source):
            group.permissions.add(target)


class Migration(migrations.Migration):
    dependencies = [
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
        ("manuscript", "0014_manuscript_document_group"),
    ]

    operations = [
        migrations.CreateModel(
            name="SimpleDocument",
            fields=[],
            options={
                "verbose_name": "Documento simples",
                "verbose_name_plural": "Documentos simples",
                "proxy": True,
                "indexes": [],
                "constraints": [],
            },
            bases=("manuscript.manuscript",),
        ),
        migrations.RunPython(copy_manuscript_permissions, migrations.RunPython.noop),
    ]
