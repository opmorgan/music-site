from django.shortcuts import get_object_or_404, render

from apps.songs.views import site_collections


def collection_list(request):
    """/tags/: links to every public site collection, like Hugo's taxonomy page."""
    return render(request, "songbooks/collection_list.html", {"collections": site_collections().order_by("name")})


def collection_detail(request, slug):
    collection = get_object_or_404(site_collections(), slug=slug)
    songs = collection.songs.public().with_lyrics().order_by("title")
    return render(request, "songbooks/collection_detail.html", {"collection": collection, "songs": songs})
