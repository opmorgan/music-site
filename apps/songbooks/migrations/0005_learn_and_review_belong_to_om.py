"""Learn and review became each user's own collections (PERSONAL_COLLECTIONS
in apps/songbooks/models.py): the site's become om's."""

from django.conf import settings
from django.db import migrations

SLUGS = ["learn", "review"]
NEW_OWNER = "om"


def move(apps, from_username, to_username, visibility):
    Collection = apps.get_model("songbooks", "Collection")
    User = apps.get_model(*settings.AUTH_USER_MODEL.split("."))
    source = User.objects.filter(username=from_username).first()
    target = User.objects.filter(username=to_username).first()
    if source is None or target is None:
        return
    for collection in Collection.objects.filter(owner=source, slug__in=SLUGS):
        if not Collection.objects.filter(owner=target, slug=collection.slug).exists():
            collection.owner = target
            collection.visibility = visibility
            collection.save(update_fields=["owner", "visibility"])


def forwards(apps, schema_editor):
    move(apps, settings.SITE_OWNER_USERNAME, NEW_OWNER, "private")


def backwards(apps, schema_editor):
    move(apps, NEW_OWNER, settings.SITE_OWNER_USERNAME, "public")


class Migration(migrations.Migration):

    dependencies = [
        ("songbooks", "0004_remove_source_path"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [migrations.RunPython(forwards, backwards)]
