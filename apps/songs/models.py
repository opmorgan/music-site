from django.apps import apps
from django.conf import settings
from django.db import models
from django.db.models import Exists, OuterRef, Q
from django.urls import reverse
from django.utils import timezone

from .song_format import preview_text


class Visibility(models.TextChoices):
    PRIVATE = "private"
    PUBLIC = "public"


def can_edit(user, owner_id):
    """Whether user may edit something owned by owner_id.

    Users edit what they own. Staff also edit what the site owns
    (settings.SITE_OWNER_USERNAME): the imported songs and the site's
    collections.
    """
    if not user.is_authenticated:
        return False
    if owner_id == user.pk:
        return True
    return user.is_staff and site_owner_id() == owner_id


def can_edit_lyrics(user, owner_id):
    """Whether user may edit the words of a version owned by owner_id.

    As can_edit, and superusers edit every version's words, private songs
    included. The same goes for a song's title and "written by", but not for
    its visibility (can_change_visibility) or deleting it (can_edit).
    """
    return (user.is_authenticated and user.is_superuser) or can_edit(user, owner_id)


def can_edit_words(user, song, version=None):
    """Whether user may edit the words of song's version (its default
    version if none): as can_edit_lyrics, and someone the song is shared
    with to edit (apps.songbooks Share) may too. The same goes for the
    song's title and "written by"."""
    if can_edit_lyrics(user, (version or song).owner_id):
        return True
    return user.is_authenticated and song.shares.filter(user=user, role="edit", status="accepted").exists()


def can_change_visibility(user, song):
    """Whoever can_edit the song may. Superusers may also make someone else's
    public song private, but not a private one public."""
    return can_edit(user, song.owner_id) or (
        song.visibility == Visibility.PUBLIC and can_edit_lyrics(user, song.owner_id))


def site_owner_id():
    from django.contrib.auth import get_user_model

    return get_user_model().objects.filter(username=settings.SITE_OWNER_USERNAME).values_list("pk", flat=True).first()


class SongQuerySet(models.QuerySet["Song"]):
    def public(self):
        return self.filter(visibility=Visibility.PUBLIC)

    def visible_to(self, user):
        """Public songs; the user's own private ones; those shared with
        them; and those in a collection shared with them (or their own) that
        the song's owner put there (see apps.songbooks Share). Superusers
        see every song."""
        if not user.is_authenticated:
            return self.public()
        if user.is_superuser:
            return self
        # By name: apps.songbooks imports this module.
        Share = apps.get_model("songbooks", "Share")
        CollectionItem = apps.get_model("songbooks", "CollectionItem")
        Collection = apps.get_model("songbooks", "Collection")
        return self.filter(
            Q(visibility=Visibility.PUBLIC) | Q(owner=user)
            | Exists(Share.objects.accepted().filter(song=OuterRef("pk"), user=user))
            | Exists(CollectionItem.objects.filter(
                song=OuterRef("pk"), added_by=OuterRef("owner"),
                collection__in=Collection.objects.member_of(user)))
        )

    def with_lyrics(self, user):
        """Fetch each song's default version and its sections in a few
        queries, and what display_title needs to show the songs to user."""
        same_title = (Song.objects.visible_to(user)
                      .filter(title__iexact=OuterRef("title")).exclude(pk=OuterRef("pk")))
        return (
            self.select_related("owner", "updated_by", "default_version__owner")
            .prefetch_related("default_version__sections")
            .annotate(title_is_shared=Exists(same_title))
        )


class Song(models.Model):
    """A song or an instrumental tune.

    The words live in one or more LyricVersions; default_version is the one
    the site shows.
    """

    class Kind(models.TextChoices):
        SONG = "song"
        INSTRUMENTAL = "instrumental"

    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200, unique=True)
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.SONG)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="songs")
    visibility = models.CharField(max_length=10, choices=Visibility.choices, default=Visibility.PRIVATE)
    license = models.CharField(max_length=100, blank=True, help_text='For example "public domain".')
    written_by = models.CharField("written by", max_length=200, blank=True)
    default_version = models.ForeignKey(
        "LyricVersion", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created = models.DateTimeField(default=timezone.now)
    # Set on every save.
    updated_at = models.DateTimeField(auto_now=True)
    # Who saved the song or its words last, in the editor or the admin.
    # Blank for songs last saved before this was kept.
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, editable=False,
                                   on_delete=models.SET_NULL, related_name="+")

    objects = SongQuerySet.as_manager()

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.visibility != Visibility.PUBLIC:
            # Only public songs are featured (apps.songbooks FEATURED_SLUG).
            from apps.songbooks.models import FEATURED_SLUG

            self.collection_items.filter(collection__slug=FEATURED_SLUG,
                                         collection__owner__username=settings.SITE_OWNER_USERNAME).delete()

    def get_absolute_url(self):
        return reverse("song_detail", args=[self.slug])

    @property
    def display_title(self):
        """The title, as lists and search results show it.

        When another song the viewer can see has the same title (in any
        case), the title is followed by whose version this is and its label:
        "Wayfaring Stranger | Version (om): Tony Rice". The viewer is the user
        given to with_lyrics(); without it, only public songs count.
        """
        shared = getattr(self, "title_is_shared", None)
        if shared is None:
            shared = Song.objects.public().filter(title__iexact=self.title).exclude(pk=self.pk).exists()
        if not shared:
            return self.title
        version = self.default_version
        version_info = f"Version ({(version.owner if version else self.owner).username})"
        if version and version.label:
            version_info += f": {version.label}"
        return f"{self.title} | {version_info}"

    @property
    def sections(self):
        """The default version's sections (use with_lyrics() to prefetch them)."""
        return list(self.default_version.sections.all()) if self.default_version else []

    @property
    def preview_text(self):
        return preview_text(self.sections)

    def ensure_default_version(self):
        """Make the song's first version the default if it has none. Call it
        after deleting a version, which may have been the default."""
        self.refresh_from_db(fields=["default_version"])
        if self.default_version_id is None and (first := self.versions.first()):
            self.default_version = first
            self.save(update_fields=["default_version"])


class LyricVersion(models.Model):
    song = models.ForeignKey(Song, on_delete=models.CASCADE, related_name="versions")
    # Who can edit these words. Starts as the song's owner.
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="lyric_versions")
    label = models.CharField(max_length=200, blank=True)
    source = models.CharField(max_length=500, blank=True, help_text="Where the words came from (often a URL).")
    performed_by = models.CharField("as performed by", max_length=200, blank=True)
    added_by = models.CharField(max_length=200, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["song", "id"]

    def __str__(self):
        return f"{self.song} ({self.label})" if self.label else str(self.song)

    def get_absolute_url(self):
        if self.pk == self.song.default_version_id:
            return self.song.get_absolute_url()
        return reverse("version_detail", args=[self.song.slug, self.pk])

    def get_edit_url(self):
        if self.pk == self.song.default_version_id:
            return reverse("song_edit", args=[self.song.slug])
        return reverse("version_edit", args=[self.song.slug, self.pk])

    def get_delete_url(self):
        if self.pk == self.song.default_version_id:
            return reverse("song_delete", args=[self.song.slug])
        return reverse("version_delete", args=[self.song.slug, self.pk])


class Section(models.Model):

    version = models.ForeignKey(LyricVersion, on_delete=models.CASCADE, related_name="sections")
    order = models.PositiveIntegerField()
    # The label, as typed: anything, or empty for none (see song_format.py).
    type = models.TextField(blank=True)
    # Empty for a repeat of the first section with the same label.
    text = models.TextField(blank=True, help_text="One lyric line per line.")
    # Shown together with the section before it, as one stanza (in the
    # text, no blank line between them).
    joins_previous = models.BooleanField(default=False)

    class Meta:
        ordering = ["version", "order"]
        constraints = [
            models.UniqueConstraint(fields=["version", "order"], name="section_order_unique"),
        ]

    def __str__(self):
        return f"{self.version} [{self.type}]{'' if self.text else ' (repeat)'}"

    @property
    def lines(self):
        return self.text.split("\n") if self.text else []
