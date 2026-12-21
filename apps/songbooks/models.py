from django.conf import settings
from django.db import models
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.urls import reverse

from apps.songs.models import LyricVersion, Song, Visibility, site_owner_id

# The collections every user starts with, by slug, with their names, in
# order. They're made with the user (create_default_collections), and are
# then like any others: the user can rename or delete them. The old
# addresses, /tags/<slug>/, lead to the signed-in user's own.
DEFAULT_COLLECTIONS = {
    "call": "Songs to call",
    "review": "Songs to review",
    "learn": "Songs to learn",
}

# The site's featured songs (settings.SITE_OWNER_USERNAME's collection with
# this slug), shown first on the home page. Only superusers change it, and
# only public songs go in it: a song that is made private leaves it
# (Song.save).
FEATURED_SLUG = "featured"
FEATURED_PUBLIC_ONLY = "Only Public charts can be featured"

# Slugs no collection gets: they'd collide with other URLs under /tags/,
# or with featured.
RESERVED_SLUGS = {"new", "manage", FEATURED_SLUG}


class CollectionQuerySet(models.QuerySet):
    def site(self):
        """The site's public collections (such as featured), owned by settings.SITE_OWNER_USERNAME."""
        return self.filter(owner__username=settings.SITE_OWNER_USERNAME, visibility=Visibility.PUBLIC)

    def featured(self):
        """The site's featured collection, or None (also if it's private)."""
        return self.site().filter(slug=FEATURED_SLUG).first()

    def editable_by(self, user):
        """The collections user can add songs to: their own, and for
        superusers, the site's (such as featured). Only superusers get
        featured, even if they own it."""
        if not user.is_authenticated:
            return self.none()
        if user.is_superuser:
            return self.filter(Q(owner=user) | Q(owner_id=site_owner_id()))
        return self.filter(owner=user).exclude(owner__username=settings.SITE_OWNER_USERNAME, slug=FEATURED_SLUG)


class Collection(models.Model):
    """A list of songs that a user keeps, such as "Songs to learn".

    The site's own collections (featured) belong to
    settings.SITE_OWNER_USERNAME; each user starts with DEFAULT_COLLECTIONS.
    """

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="collections")
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200)
    visibility = models.CharField(max_length=10, choices=Visibility.choices, default=Visibility.PRIVATE)
    description = models.TextField(blank=True)
    # Set on every save.
    updated_at = models.DateTimeField(auto_now=True)
    # Where the owner's lists show it, among their collections.
    order = models.PositiveIntegerField(default=0)
    songs = models.ManyToManyField(Song, through="CollectionItem", related_name="collections")

    objects = CollectionQuerySet.as_manager()

    class Meta:
        ordering = ["order", "name"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "slug"], name="collection_slug_unique_per_owner"),
        ]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        """The site's collections are at /tags/<slug>/; a user's, under their profile."""
        if self.owner.username == settings.SITE_OWNER_USERNAME:
            return reverse("collection_detail", args=[self.slug])
        return reverse("user_collection", args=[self.owner.username, self.slug])

    @property
    def is_featured(self):
        return self.slug == FEATURED_SLUG and self.owner.username == settings.SITE_OWNER_USERNAME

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

    def clean(self):
        # For the admin, where song may be a new song, not yet saved.
        song = getattr(self, "song", None)
        if self.collection_id and song and self.collection.is_featured and song.visibility != Visibility.PUBLIC:
            raise ValidationError(FEATURED_PUBLIC_ONLY)


def can_hold(collection, song):
    """Only a public song goes in featured."""
    return song.visibility == Visibility.PUBLIC or not collection.is_featured


def add_song(collection, song):
    """Put song at the end of collection, unless it's there already."""
    if not collection.items.filter(song=song).exists():
        last = collection.items.order_by("-order").values_list("order", flat=True).first()
        CollectionItem.objects.create(collection=collection, song=song, order=(last or 0) + 1)
        collection.save(update_fields=["updated_at"])


def remove_song(collection, song_id):
    if collection.items.filter(song_id=song_id).delete()[0]:
        collection.save(update_fields=["updated_at"])


def set_song_collections(song, collections, checked):
    """Put song in the collections (of those given) whose pks are in checked,
    and take it out of the rest."""
    checked = {str(pk) for pk in checked}
    for collection in collections:
        if str(collection.pk) in checked and can_hold(collection, song):
            add_song(collection, song)
        else:
            remove_song(collection, song.pk)


def create_default_collections(user):
    """Give user the DEFAULT_COLLECTIONS they don't have (the site's own account gets none)."""
    if user.username == settings.SITE_OWNER_USERNAME:
        return
    for order, (slug, name) in enumerate(DEFAULT_COLLECTIONS.items()):
        Collection.objects.get_or_create(owner=user, slug=slug, defaults={
            "name": name, "order": order, "visibility": Visibility.PRIVATE})


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def give_new_users_default_collections(sender, instance, created, raw=False, **kwargs):
    if created and not raw:  # not when loading fixtures
        create_default_collections(instance)
