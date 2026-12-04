from django.conf import settings
from django.db import models
from django.urls import reverse

from apps.songs.models import LyricVersion, Song, Visibility


class CollectionQuerySet(models.QuerySet):
    def site(self):
        """The site's public collections (featured, learn, review), owned by the import user."""
        return self.filter(owner__username=settings.IMPORT_OWNER_USERNAME, visibility=Visibility.PUBLIC)


class Collection(models.Model):
    """A list of songs that a user keeps, such as "Songs to learn".

    The featured, learn and review collections are imported from
    content/tags/<slug>/_index.md and have a source_path, like imported songs.
    """

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="collections")
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200)
    visibility = models.CharField(max_length=10, choices=Visibility.choices, default=Visibility.PRIVATE)
    description = models.TextField(blank=True)
    source_path = models.CharField(max_length=500, blank=True)
    # Set on every save. The import saves a collection only when its markdown changed.
    updated_at = models.DateTimeField(auto_now=True)
    songs = models.ManyToManyField(Song, through="CollectionItem", related_name="collections")

    objects = CollectionQuerySet.as_manager()

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "slug"], name="collection_slug_unique_per_owner"),
        ]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("collection_detail", args=[self.slug])

    @property
    def is_imported(self):
        return bool(self.source_path)

    def public_songs(self):
        """The public songs in this collection, with their lyrics, by title."""
        return self.songs.public().with_lyrics()


class CollectionItem(models.Model):
    collection = models.ForeignKey(Collection, on_delete=models.CASCADE, related_name="items")
    song = models.ForeignKey(Song, on_delete=models.CASCADE, related_name="collection_items")
    # Optional: a particular version of the song, if not its default.
    version = models.ForeignKey(LyricVersion, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # The user's order within the collection; later, the "priority".
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["collection", "order", "song__title"]
        constraints = [
            models.UniqueConstraint(fields=["collection", "song"], name="collection_item_unique"),
        ]

    def __str__(self):
        return f"{self.collection}: {self.song}"
