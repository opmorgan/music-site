from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from .song_format import REPEATABLE_TYPES, SECTION_TYPES, preview_text


class Visibility(models.TextChoices):
    PRIVATE = "private"
    PUBLIC = "public"


class SongQuerySet(models.QuerySet):
    def public(self):
        return self.filter(visibility=Visibility.PUBLIC)

    def with_lyrics(self):
        """Fetch each song's default version and its sections in a few queries."""
        return self.select_related("default_version").prefetch_related("default_version__sections")


class Song(models.Model):
    """A song or an instrumental tune.

    The words live in one or more LyricVersions. Songs imported from
    content/songs/ have a source_path; the import owns them and keeps them in
    step with the markdown. Songs made on the website have no source_path.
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
    default_version = models.ForeignKey(
        "LyricVersion", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    source_path = models.CharField(
        max_length=500, blank=True,
        help_text="Markdown file this song is imported from, relative to the repository. "
                  "Empty for songs made on the website.",
    )
    created = models.DateTimeField(default=timezone.now)
    # Set on every save. The import saves a song only when its markdown changed.
    updated_at = models.DateTimeField(auto_now=True)

    objects = SongQuerySet.as_manager()

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("song_detail", args=[self.slug])

    @property
    def sections(self):
        """The default version's sections (use with_lyrics() to prefetch them)."""
        return list(self.default_version.sections.all()) if self.default_version else []

    @property
    def preview_text(self):
        return preview_text(self.sections)

    @property
    def is_imported(self):
        return bool(self.source_path)


class LyricVersion(models.Model):
    """One version of a song's words, with where it came from."""

    song = models.ForeignKey(Song, on_delete=models.CASCADE, related_name="versions")
    label = models.CharField(max_length=200, blank=True)
    source = models.CharField(max_length=500, blank=True, help_text="Where the words came from (often a URL).")
    performed_by = models.CharField(max_length=200, blank=True)
    added_by = models.CharField(max_length=200, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["song", "id"]

    def __str__(self):
        return f"{self.song} ({self.label})" if self.label else str(self.song)

    @property
    def is_imported(self):
        return self.song.is_imported


SECTION_TYPE_CHOICES = [(t, t) for t in SECTION_TYPES]


class Section(models.Model):
    """One section of a LyricVersion. See song_format.py for the rules.

    A repeat (is_repeat) has no text of its own: it stands for the
    version's written-out section of the same type.
    """

    version = models.ForeignKey(LyricVersion, on_delete=models.CASCADE, related_name="sections")
    order = models.PositiveIntegerField()
    type = models.CharField(max_length=20, choices=SECTION_TYPE_CHOICES)
    text = models.TextField(blank=True, help_text="One lyric line per line.")
    is_repeat = models.BooleanField(default=False)

    class Meta:
        ordering = ["version", "order"]
        constraints = [
            models.UniqueConstraint(fields=["version", "order"], name="section_order_unique"),
            models.UniqueConstraint(
                fields=["version", "type"],
                condition=Q(is_repeat=False, type__in=sorted(REPEATABLE_TYPES)),
                name="section_one_written_chorus",
                violation_error_message="A chorus, prechorus or postchorus is written out only once per version.",
            ),
            models.CheckConstraint(
                condition=Q(is_repeat=False) | Q(type__in=sorted(REPEATABLE_TYPES), text=""),
                name="section_repeat_is_empty_chorus",
                violation_error_message="Only an empty chorus, prechorus or postchorus can be a repeat.",
            ),
        ]

    def __str__(self):
        return f"{self.version} [{self.type}]{' (repeat)' if self.is_repeat else ''}"

    @property
    def lines(self):
        return self.text.split("\n") if self.text else []
