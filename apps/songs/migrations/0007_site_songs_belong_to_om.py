"""The songs the site account owned (imported from Hugo) became om's, with
their lyric versions. The site keeps its collections (featured).

Not undone by migrating back: afterwards there's no telling which of om's
songs were the site's.
"""

from django.conf import settings
from django.db import migrations

NEW_OWNER = "om"


def forwards(apps, schema_editor):
    User = apps.get_model(*settings.AUTH_USER_MODEL.split("."))
    site = User.objects.filter(username=settings.SITE_OWNER_USERNAME).first()
    om = User.objects.filter(username=NEW_OWNER).first()
    if site is None or om is None:
        return
    apps.get_model("songs", "Song").objects.filter(owner=site).update(owner=om)
    apps.get_model("songs", "LyricVersion").objects.filter(owner=site).update(owner=om)


class Migration(migrations.Migration):

    dependencies = [
        ("songs", "0006_written_by_and_as_performed_by"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
