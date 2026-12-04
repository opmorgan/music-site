from django.conf import settings
from django.shortcuts import get_object_or_404, render

from apps.songbooks.models import Collection

from .models import Song, Visibility

# The home page groups, in order: (heading, collection slug).
HOME_GROUPS = [
    ("Featured songs", "featured"),
    ("Songs to learn", "learn"),
    ("Songs to review", "review"),
]


def site_collections():
    """Public collections of the import owner (featured, learn, review)."""
    return Collection.objects.filter(
        owner__username=settings.IMPORT_OWNER_USERNAME, visibility=Visibility.PUBLIC
    )


def home(request):
    collections = {c.slug: c for c in site_collections().filter(slug__in=[s for _, s in HOME_GROUPS])}
    groups = []
    for heading, slug in HOME_GROUPS:
        if slug in collections:
            collection = collections[slug]
            songs = collection.songs.public().with_lyrics().order_by("title")
            groups.append({"heading": heading, "collection": collection, "songs": songs})
    return render(request, "home.html", {"groups": groups})


def song_list(request):
    songs = Song.objects.public().with_lyrics().order_by("title")
    return render(request, "songs/song_list.html", {"songs": songs})


def song_detail(request, slug):
    song = get_object_or_404(Song.objects.public().with_lyrics(), slug=slug)
    return render(request, "songs/song_detail.html", {"song": song})
