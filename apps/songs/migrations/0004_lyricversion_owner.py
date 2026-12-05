import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def owner_from_song(apps, schema_editor):
    LyricVersion = apps.get_model("songs", "LyricVersion")
    for version in LyricVersion.objects.select_related("song"):
        version.owner_id = version.song.owner_id
        version.save(update_fields=["owner"])


class Migration(migrations.Migration):
    dependencies = [
        ("songs", "0003_remove_source_path"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="lyricversion",
            name="owner",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="lyric_versions",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.RunPython(owner_from_song, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="lyricversion",
            name="owner",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="lyric_versions",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
