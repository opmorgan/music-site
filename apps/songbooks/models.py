from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse

from apps.songs.models import LyricVersion, Song, Visibility, site_owner_id

# Every user's own collections, by slug, with the names they start with, in
# the order the home page and the Collections page show them.
# They're made the first time they're needed (CollectionQuerySet.personal),
# and shown at /tags/<slug>/ to their owner.
PERSONAL_COLLECTIONS = {
    "call": "Songs to call",
    "review": "Songs to review",
    "learn": "Songs to learn",
}


class CollectionQuerySet(models.QuerySet):
    def site(self):
        """The site's public collections (such as featured), owned by settings.SITE_OWNER_USERNAME."""
        return self.filter(owner__username=settings.SITE_OWNER_USERNAME, visibility=Visibility.PUBLIC)

    def personal(self, user):
        """user's own collections (PERSONAL_COLLECTIONS), made if missing, by slug."""
        return {
            slug: self.get_or_create(owner=user, slug=slug,
                                     defaults={"name": name, "visibility": Visibility.PRIVATE})[0]
            for slug, name in PERSONAL_COLLECTIONS.items()
        }

    def editable_by(self, user):
        """The collections user can add songs to: their own, and for
        superusers, the site's (such as featured)."""
        if not user.is_authenticated:
            return self.none()
        mine = Q(owner=user)
        if user.is_superuser:
            mine |= Q(owner_id=site_owner_id())
        return self.filter(mine)


class Collection(models.Model):
    """A list of songs that a user keeps, such as "Songs to learn".

    The site's own collections (featured) belong to
    settings.SITE_OWNER_USERNAME; each user has their own learn and review
    (PERSONAL_COLLECTIONS).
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

    def songs_for(self, user):
        """The songs in this collection that user can see, with their lyrics,
        by title (see Song.display_title)."""
        return self.songs.visible_to(user).with_lyrics(user)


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
