"""Tunes to call became Songs to call."""

from django.db import migrations


def rename(old, new):
    def run(apps, schema_editor):
        apps.get_model("songbooks", "Collection").objects.filter(slug="call", name=old).update(name=new)
    return run


class Migration(migrations.Migration):

    dependencies = [
        ("songbooks", "0005_learn_and_review_belong_to_om"),
    ]

    operations = [migrations.RunPython(rename("Tunes to call", "Songs to call"),
                                       rename("Songs to call", "Tunes to call"))]
