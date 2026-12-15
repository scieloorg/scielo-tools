from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("manuscript", "0012_manuscript_creator_source_sha256"),
    ]

    operations = [
        migrations.AddField(
            model_name="manuscript",
            name="front_core_infos",
            field=models.JSONField(
                blank=True, default=dict, verbose_name="Front Core infos"
            ),
        ),
    ]
