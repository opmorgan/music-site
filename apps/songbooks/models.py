from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse

from apps.songs.models import LyricVersion, Song, Visibility, site_owner_id


class CollectionQuerySet(models.QuerySet):
    def site(self):
        """The site's public collections (featured, learn, review), owned by the import user."""
        return self.filter(owner__username=settings.SITE_OWNER_USERNAME, visibility=Visibility.PUBLIC)

    def editable_by(self, user):
        """The collections user can add songs to (see apps.songs.models.can_edit)."""
        if not user.is_authenticated:
            return self.none()
        mine = Q(owner=user)
        if user.is_staff:
            mine |= Q(owner_id=site_owner_id())
        return self.filter(mine)


class Collection(models.Model):
    """A list of songs that a user keeps, such as "Songs to learn".

    The site's own collections (featured, learn, review) belong to
    settings.SITE_OWNER_USERNAME.
    """

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="collections")
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200)
    visibility = models.CharField(max_length=10, choices=Visibility.choices, default=Visibility.PRIVATE)
    description = models.TextField(blank=True)
    # Set on every save.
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

    def public_songs(self, user):
        """The public songs in this collection, with their lyrics, by title,
        as user sees them (see Song.display_title)."""
        return self.songs.public().with_lyrics(user)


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
