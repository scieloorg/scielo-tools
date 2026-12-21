from django.db import migrations, models

from manuscript.document_groups import SIMPLE_ARTICLE_TYPES
from manuscript.sps_article_types import SPS_ARTICLE_TYPES


def seed_article_types(apps, schema_editor):
    ArticleType = apps.get_model("manuscript", "ArticleType")
    for sort_order, (code, name, description) in enumerate(SPS_ARTICLE_TYPES):
        ArticleType.objects.get_or_create(
            code=code,
            defaults={
                "name": name,
                "description": description,
                "sort_order": sort_order,
            },
        )


def classify_manuscripts(apps, schema_editor):
    Manuscript = apps.get_model("manuscript", "Manuscript")
    Manuscript.objects.filter(article_type__in=SIMPLE_ARTICLE_TYPES).update(
        document_group="simple"
    )


class Migration(migrations.Migration):
    dependencies = [
        ("manuscript", "0013_manuscript_front_core_infos"),
    ]

    operations = [
        migrations.AddField(
            model_name="manuscript",
            name="document_group",
            field=models.CharField(
                choices=[
                    ("full", "Documento completo (Grupo A)"),
                    ("simple", "Documento simples (Grupo B)"),
                ],
                db_index=True,
                default="full",
                max_length=16,
                verbose_name="Document group",
            ),
        ),
        migrations.RunPython(seed_article_types, migrations.RunPython.noop),
        migrations.RunPython(classify_manuscripts, migrations.RunPython.noop),
    ]
