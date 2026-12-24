"""Forms that edit lyrics as bracket-format text (see song_format.py)."""

from django import forms
from django.db import transaction
from django.utils.text import slugify

from apps.songbooks.models import FEATURED_PUBLIC_ONLY, Collection, asks_to_share, set_song_collections

from .models import LyricVersion, Section, Song, Visibility, can_change_visibility, can_edit_words
from .song_format import format_lyrics, parse_lyrics

LYRICS_HELP = (
)

# LyricVersion fields that the song form edits for the song's default version.
VERSION_FIELDS = ["source", "performed_by", "added_by", "notes"]


class LyricsField(forms.CharField):

    def __init__(self, **kwargs):
        super().__init__(
            required=False, strip=False, help_text=LYRICS_HELP,
            widget=forms.Textarea(attrs={"rows": 30, "cols": 80, "style": "font-family: monospace"}),
            **kwargs,
        )

    def clean(self, value):
        return parse_lyrics(super().clean(value).replace("\r\n", "\n"))


def save_sections(version, sections):
    """Replace version's sections with parsed sections."""
    version.sections.all().delete()
    Section.objects.bulk_create(
        Section(version=version, order=i, type=s.type, text="\n".join(s.lines),
                joins_previous=s.joins_previous)
        for i, s in enumerate(sections)
    )


class LyricVersionForm(forms.ModelForm):
    lyrics = LyricsField()

    class Meta:
        model = LyricVersion
        fields = ["song", "owner", "label", *VERSION_FIELDS]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial["lyrics"] = format_lyrics(self.instance.sections.all())

    def save_lyrics(self):
        """Save the sections. Call after the version itself is saved."""
        save_sections(self.instance, self.cleaned_data["lyrics"])


# Slugs that would collide with other URLs under /songs/.
RESERVED_SLUGS = {"new", "public", "recent"}


def _version_field(name):
    return LyricVersion._meta.get_field(name).formfield()


class SongForm(forms.ModelForm):

    lyrics = LyricsField()
    source = _version_field("source")
    performed_by = _version_field("performed_by")
    added_by = _version_field("added_by")
    notes = _version_field("notes")

    class Meta:
        model = Song
        exclude = ["default_version"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        version = self.instance.default_version if self.instance.pk else None
        if version:
            self.initial.update({f: getattr(version, f) for f in VERSION_FIELDS})
            self.initial["lyrics"] = format_lyrics(version.sections.all())

    def clean_slug(self):
        # A reserved slug ("new") gets a suffix ("new-1"), as in the editor.
        slug = self.cleaned_data["slug"]
        if slug in RESERVED_SLUGS:
            slug = unique_slug(slug, Song.objects.exclude(pk=self.instance.pk))
        return slug

    def save_version(self):
        song = self.instance
        version = song.default_version or LyricVersion(song=song, owner=song.owner)
        for name in VERSION_FIELDS:
            setattr(version, name, self.cleaned_data[name])
        version.save()
        if "owner" in self.changed_data and "owner" in self.initial:
            # The song's old owner hands over their versions of it too, as a
            # version's owner is who can edit it.
            song.versions.filter(owner=self.initial["owner"]).update(owner=song.owner)
        save_sections(version, self.cleaned_data["lyrics"])
        if song.default_version_id != version.pk:
            song.default_version = version
            song.save(update_fields=["default_version"])


def unique_slug(title, taken=Song.objects, reserved=RESERVED_SLUGS, fallback="song"):
    """A slug for title that isn't reserved or already used in taken (a
    queryset): "new" becomes "new-1" (no "new" is a song), a second
    "pillow" "pillow-2"."""
    base = slugify(title)[:190] or fallback
    slug, n = base, 0 if base in reserved else 1
    while slug in reserved or taken.filter(slug=slug).exists():
        n += 1
        slug = f"{base}-{n}"
    return slug


class EditorForm(forms.Form):
    """The site's song editor (not the admin): one version's words.

    The song's own fields (title, visibility, written by) are there only for
    someone who may change them (models.can_edit_words and
    can_change_visibility). A new song is owned by its author, and so is its
    first version. Collections are the user's own (as on the song page), so
    two users editing one song each see their own.
    """

    title = Song._meta.get_field("title").formfield()
    visibility = forms.ChoiceField(choices=Song._meta.get_field("visibility").choices, widget=forms.RadioSelect)
    written_by = Song._meta.get_field("written_by").formfield()
    lyrics = LyricsField()
    source = _version_field("source")
    performed_by = _version_field("performed_by")
    notes = _version_field("notes")
    collections = forms.ModelMultipleChoiceField(
        Collection.objects.none(), required=False, widget=forms.CheckboxSelectMultiple)
    # Asked for, and shown, only when the user puts their private song in a
    # shared collection (apps.songbooks.models.asks_to_share).
    confirm_sharing = forms.BooleanField(required=False, label="Share song with everyone who can access this collection")

    def __init__(self, *args, user, song=None, version=None, **kwargs):
        self.user, self.song, self.version = user, song, version
        self.asks_to_share = False  # see clean()
        editable = Collection.objects.editable_by(user)
        initial = {"visibility": Song._meta.get_field("visibility").default}
        if song:
            initial.update(title=song.title, visibility=song.visibility, written_by=song.written_by,
                           collections=list(editable.filter(items__song=song)))
        if version:
            initial.update({f: getattr(version, f) for f in ["source", "performed_by", "notes"]})
            initial["lyrics"] = format_lyrics(version.sections.all())
        super().__init__(*args, initial=initial, **kwargs)
        self.fields["collections"].queryset = editable
        self.fields["lyrics"].widget.attrs.update(placeholder="[verse]", spellcheck="false")
        self.fields["lyrics"].help_text = ""
        self.fields["notes"].widget.attrs["rows"] = 2
        if song and not can_edit_words(user, song):
            del self.fields["title"], self.fields["written_by"]
        if song and not can_change_visibility(user, song):
            del self.fields["visibility"]
            if song.visibility != Visibility.PUBLIC:
                # Only public songs are featured, and this one stays private.
                self.fields["collections"].queryset = editable = editable.exclude(
                    pk__in=[c.pk for c in editable if c.is_featured])
        self.featured_pk = next((c.pk for c in editable if c.is_featured), None)

    @property
    def featured_hidden(self):
        """Whether to hide the featured checkbox (js/editor.js shows it when
        Public is chosen)."""
        return "visibility" in self.fields and self["visibility"].value() != Visibility.PUBLIC

    def clean(self):
        data = super().clean()
        visibility = data.get("visibility", self.song.visibility if self.song else None)
        if visibility != Visibility.PUBLIC and any(c.is_featured for c in data.get("collections", [])):
            self.add_error("collections", FEATURED_PUBLIC_ONLY)
        self.asks_to_share = bool(asks_to_share(data.get("collections", []), self.song or Song(), self.user,
                                                visibility))
        if self.asks_to_share and not data.get("confirm_sharing"):
            self.add_error("collections", "This collection is shared; adding a private song will make the song visible to everyone with access to this collection. To add it, tick the box below.")
        return data

    def detail_fields(self):
        song_fields = [self["written_by"]] if "written_by" in self.fields else []
        # The order the song page's details show them in (views.song_info).
        return [*song_fields, self["performed_by"], self["source"], self["notes"]]

    @transaction.atomic
    def save(self):
        """Save, and return the version."""
        data, user = self.cleaned_data, self.user
        song = self.song or Song(owner=user, slug=unique_slug(data["title"]))
        for name in ["title", "visibility", "written_by"]:
            if name in data:  # __init__ removes those the user may not change
                setattr(song, name, data[name])
        song.updated_by = user
        song.save()  # also bumps the song's "last updated" date
        version = self.version or LyricVersion(song=song, owner=user)
        for name in ["source", "performed_by", "notes"]:
            setattr(version, name, data[name])
        version.save()
        save_sections(version, data["lyrics"])
        if song.default_version_id is None:
            song.default_version = version
            song.save(update_fields=["default_version"])
        set_song_collections(song, self.fields["collections"].queryset, [c.pk for c in data["collections"]], user)
        return version
