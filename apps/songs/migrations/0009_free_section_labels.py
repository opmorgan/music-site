from django.db import migrations, models


def unlabel_verses(apps, schema_editor):
    """Verses used to be shown in the editor without their header, unless
    they joined the stanza above. Those are now sections with no label."""
    apps.get_model("songs", "Section").objects.filter(type="verse", joins_previous=False).update(type="")


class Migration(migrations.Migration):

    dependencies = [
        ("songs", "0008_song_updated_by"),
    ]

    operations = [
        migrations.RemoveConstraint(model_name="section", name="section_one_written_chorus"),
        migrations.RemoveConstraint(model_name="section", name="section_repeat_is_empty_chorus"),
        # A repeat is now any section with no text.
        migrations.RemoveField(model_name="section", name="is_repeat"),
        migrations.AlterField(model_name="section", name="type", field=models.TextField(blank=True)),
        migrations.RunPython(unlabel_verses, migrations.RunPython.noop),
    ]
