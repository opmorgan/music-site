"""Songs to call, review and learn became ordinary collections, which every
user starts with (DEFAULT_COLLECTIONS in apps/songbooks/models.py). Users
who don't have them yet get them now, and collections get an order."""

from django.conf import settings
from django.db import migrations, models

# DEFAULT_COLLECTIONS as it was when this ran.
DEFAULTS = [("call", "Songs to call"), ("review", "Songs to review"), ("learn", "Songs to learn")]


def create_defaults(apps, schema_editor):
    Collection = apps.get_model("songbooks", "Collection")
    User = apps.get_model(*settings.AUTH_USER_MODEL.split("."))
    for user in User.objects.exclude(username=settings.SITE_OWNER_USERNAME):
        for order, (slug, name) in enumerate(DEFAULTS):
            collection, created = Collection.objects.get_or_create(
                owner=user, slug=slug, defaults={"name": name, "order": order, "visibility": "private"})
            if not created:
                Collection.objects.filter(pk=collection.pk).update(order=order)


class Migration(migrations.Migration):

    dependencies = [
        ("songbooks", "0006_songs_to_call"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(model_name="collection", name="order", field=models.PositiveIntegerField(default=0)),
        migrations.AlterModelOptions(name="collection", options={"ordering": ["order", "name"]}),
        migrations.RunPython(create_defaults, migrations.RunPython.noop),
    ]
