from django.conf import settings
from django.contrib.auth import get_user_model

from apps.songbooks.models import Collection
from apps.songs.models import LyricVersion, Section, Song, Visibility


def make_song(slug, title=None, sections=(("verse", "A line"),), visibility=Visibility.PUBLIC):
    """A song with sections given as (type, text) pairs; empty text is a repeat."""
    owner, _ = get_user_model().objects.get_or_create(username="tester")
    song = Song.objects.create(title=title or slug.title(), slug=slug, owner=owner, visibility=visibility)
    song.default_version = LyricVersion.objects.create(song=song, owner=owner)
    song.save()
    Section.objects.bulk_create(
        Section(version=song.default_version, order=i, type=t, text=text, is_repeat=not text)
        for i, (t, text) in enumerate(sections)
    )
    return song


def make_site_collections(songs=()):
    """The site's featured, learn and review collections, each holding songs."""
    owner, _ = get_user_model().objects.get_or_create(username=settings.SITE_OWNER_USERNAME)
    collections = []
    for slug, name in (("featured", "Featured songs"), ("learn", "Songs to learn"), ("review", "Songs to review")):
        collection = Collection.objects.create(owner=owner, slug=slug, name=name, visibility=Visibility.PUBLIC)
        collection.songs.set(songs)
        collections.append(collection)
    return collections
