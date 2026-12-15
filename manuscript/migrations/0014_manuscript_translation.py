import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("manuscript", "0013_manuscript_front_core_infos"),
    ]

    operations = [
        migrations.AddField(
            model_name="manuscript",
            name="role",
            field=models.CharField(
                choices=[("original", "Original"), ("translation", "Translation")],
                default="original",
                max_length=16,
                verbose_name="Role",
            ),
        ),
        migrations.AddField(
            model_name="manuscript",
            name="source_manuscript",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="translations",
                to="manuscript.manuscript",
                verbose_name="Source manuscript",
            ),
        ),
        migrations.AddField(
            model_name="manuscript",
            name="incorporation_status",
            field=models.CharField(
                blank=True,
                choices=[
                    ("draft", "Draft"),
                    ("marked", "Marked"),
                    ("incorporated", "Incorporated"),
                    ("withdrawn", "Withdrawn"),
                ],
                max_length=16,
                null=True,
                verbose_name="Incorporation status",
            ),
        ),
        migrations.AddField(
            model_name="manuscript",
            name="subarticle_id",
            field=models.CharField(
                blank=True,
                max_length=32,
                null=True,
                verbose_name="Sub-article id",
            ),
        ),
        migrations.AddField(
            model_name="manuscript",
            name="id_suffix",
            field=models.CharField(
                blank=True,
                default="",
                max_length=8,
                verbose_name="Id suffix",
            ),
        ),
        migrations.AddField(
            model_name="manuscript",
            name="incorporate_requested",
            field=models.BooleanField(
                default=False,
                verbose_name="Incorporate requested",
            ),
        ),
        migrations.AddField(
            model_name="manuscript",
            name="incorporated_at",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="Incorporated at",
            ),
        ),
        migrations.AddField(
            model_name="manuscript",
            name="withdrawn_at",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="Withdrawn at",
            ),
        ),
        migrations.AddConstraint(
            model_name="manuscript",
            constraint=models.UniqueConstraint(
                condition=models.Q(("role", "translation")),
                fields=("source_manuscript", "language"),
                name="uniq_manuscript_translation_source_language",
            ),
        ),
        migrations.AddConstraint(
            model_name="manuscript",
            constraint=models.UniqueConstraint(
                condition=models.Q(("role", "translation")),
                fields=("source_manuscript", "subarticle_id"),
                name="uniq_manuscript_translation_subarticle_id",
            ),
        ),
        migrations.AddConstraint(
            model_name="manuscript",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("role", "original"),
                    ("source_manuscript__isnull", True),
                )
                | models.Q(
                    ("role", "translation"),
                    ("source_manuscript__isnull", False),
                ),
                name="manuscript_source_required_iff_translation",
            ),
        ),
    ]
