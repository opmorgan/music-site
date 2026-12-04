from django.shortcuts import get_object_or_404, render

from apps.songbooks.models import Collection

from .models import Song

# The home page groups, in order: (heading, collection slug).
HOME_GROUPS = [
    ("Featured songs", "featured"),
    ("Songs to learn", "learn"),
    ("Songs to review", "review"),
]


def home(request):
    collections = {c.slug: c for c in Collection.objects.site().filter(slug__in=[s for _, s in HOME_GROUPS])}
    groups = [
        {"heading": heading, "collection": collections[slug], "songs": collections[slug].public_songs()}
        for heading, slug in HOME_GROUPS
        if slug in collections
    ]
    return render(request, "home.html", {"groups": groups})


def song_list(request):
    return render(request, "songs/song_list.html", {"songs": Song.objects.public().with_lyrics()})


def song_detail(request, slug):
    song = get_object_or_404(Song.objects.public().with_lyrics(), slug=slug)
    return render(request, "songs/song_detail.html", {"song": song})
