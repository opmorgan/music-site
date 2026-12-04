"""Forms that edit lyrics as bracket-format text (see song_format.py)."""

from django import forms

from .models import LyricVersion, Section, Song
from .song_format import format_lyrics, parse_lyrics

LYRICS_HELP = (
    "Start each section with a line that holds only its type: [verse], [chorus], [prechorus], "
    "[postchorus] or [refrain]. Write a chorus, prechorus or postchorus out once; to repeat it, "
    "write its header with no lines under it. Write each refrain out in full."
)

# LyricVersion fields that the song form edits for the song's default version.
VERSION_FIELDS = ["source", "performed_by", "added_by", "notes"]


class LyricsField(forms.CharField):
    """A text box of bracket-format lyrics. Cleans to a list of parsed sections."""

    def __init__(self, **kwargs):
        super().__init__(
            required=False, strip=False, help_text=LYRICS_HELP,
            widget=forms.Textarea(attrs={"rows": 30, "cols": 80, "style": "font-family: monospace"}),
            **kwargs,
        )

    def clean(self, value):
        sections, errors = parse_lyrics(super().clean(value).replace("\r\n", "\n"))
        if errors:
            raise forms.ValidationError([f"Line {e.line}: {e.message}" for e in errors])
        return sections


def save_sections(version, sections):
    """Replace version's sections with parsed sections."""
    version.sections.all().delete()
    Section.objects.bulk_create(
        Section(version=version, order=i, type=s.type, text="\n".join(s.lines), is_repeat=s.is_repeat)
        for i, s in enumerate(sections)
    )


class LyricVersionForm(forms.ModelForm):
    lyrics = LyricsField()

    class Meta:
        model = LyricVersion
        fields = ["song", "label", *VERSION_FIELDS]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial["lyrics"] = format_lyrics(self.instance.sections.all())

    def save_lyrics(self):
        """Save the sections. Call after the version itself is saved."""
        save_sections(self.instance, self.cleaned_data["lyrics"])


def _version_field(name):
    return LyricVersion._meta.get_field(name).formfield()


class SongForm(forms.ModelForm):
    """A song, with the lyrics and sources of its default version."""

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

    def save_version(self):
        """Save the default version and its sections. Call after the song is saved."""
        song = self.instance
        version = song.default_version or LyricVersion(song=song)
        for name in VERSION_FIELDS:
            setattr(version, name, self.cleaned_data[name])
        version.save()
        save_sections(version, self.cleaned_data["lyrics"])
        if song.default_version_id != version.pk:
            song.default_version = version
            song.save(update_fields=["default_version"])
