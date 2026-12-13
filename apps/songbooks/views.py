from django.contrib.auth.views import redirect_to_login
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from apps.songs.models import Song, Visibility

from .models import FEATURED_SLUG, PERSONAL_COLLECTIONS, Collection


def collection_row(collection, user, url=None):
    """One row for templates/partials/collection_list.html: the collection's
    name, link (url, or else its own) and how many of its songs user can see."""
    return {"name": collection.name, "url": url or collection.get_absolute_url(),
            "songs": collection.songs_for(user).count()}


def collection_rows(user):
    """Every public site collection but featured (which the home page
    shows), then user's own. (Later the user will put these in an order of
    their own.)"""
    collections = list(Collection.objects.site().exclude(slug=FEATURED_SLUG))
    if user.is_authenticated:
        collections += Collection.objects.personal(user).values()
    return [collection_row(c, user) for c in collections]


def song_list_rows(user):
    """Rows, as collection_rows gives, for the lists of songs that aren't
    collections: all songs; for a user, also all public songs and the songs
    they added. (For a visitor, all songs are the public ones.)"""
    rows = [{"name": "All songs", "url": reverse("song_list"), "songs": Song.objects.visible_to(user).count()}]
    if user.is_authenticated:
        rows += [
            {"name": "All public songs", "url": reverse("public_song_list"),
             "songs": Song.objects.public().count()},
            {"name": f"Songs added by {user.username}", "url": reverse("user_songs", args=[user.username]),
             "songs": Song.objects.filter(owner=user).count()},
        ]
    return rows


def collections_page_rows(user):
    """What the Collections page lists: the collections, then the song lists."""
    return collection_rows(user) + song_list_rows(user)


def collection_list(request):
    """/tags/ (Collections, in the navbar)."""
    return render(request, "songbooks/collection_list.html", {"rows": collections_page_rows(request.user)})


def collection_detail(request, slug):
    """A site collection, or for PERSONAL_COLLECTIONS (/tags/learn/, ...),
    the user's own, which visitors are asked to sign in for."""
    if slug in PERSONAL_COLLECTIONS:
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        collection = Collection.objects.personal(request.user)[slug]
    else:
        collection = get_object_or_404(Collection.objects.site(), slug=slug)
    return render(request, "songbooks/collection_detail.html",
                  {"collection": collection, "songs": collection.songs_for(request.user)})


def user_collection(request, username, slug):
    """/users/<username>/tags/<slug>/: a user's collection, if it's public
    (or it's the viewer's own); the profile page links here."""
    collection = get_object_or_404(Collection, owner__username=username, slug=slug)
    if collection.visibility != Visibility.PUBLIC and collection.owner != request.user:
        raise Http404
    return render(request, "songbooks/collection_detail.html",
                  {"collection": collection, "songs": collection.songs_for(request.user)})
