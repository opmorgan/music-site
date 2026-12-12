from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.songbooks.models import Collection, CollectionItem

from .forms import EditorForm
from .models import Song, can_edit, can_edit_lyrics
from .search import rebuild_after_commit
from .song_format import stanzas

def home(request):
    """The site's featured songs, all songs, then the user's own collections
    (learn, review) that have songs in them."""
    groups = []
    featured = Collection.objects.site().filter(slug="featured").first()
    if featured:
        groups.append({"heading": featured.name, "url": featured.get_absolute_url(),
                       "songs": featured.songs_for(request.user)})
    # The heading is song_list's (templates/songs/song_list.html).
    groups.append({"heading": "All songs", "url": reverse("song_list"),
                   "songs": Song.objects.visible_to(request.user).with_lyrics(request.user)})
    if request.user.is_authenticated:
        for collection in Collection.objects.personal(request.user).values():
            songs = list(collection.songs_for(request.user))
            if songs:
                groups.append({"heading": collection.name, "url": collection.get_absolute_url(), "songs": songs})
    return render(request, "home.html", {"groups": groups})


def song_list(request):
    return render(request, "songs/song_list.html", {"songs": Song.objects.visible_to(request.user).with_lyrics(request.user)})


def _song_and_version(request, slug, version_id):
    """The song, and the version asked for (its default version if none)."""
    song = get_object_or_404(Song.objects.visible_to(request.user).with_lyrics(request.user), slug=slug)
    if version_id is None:
        return song, song.default_version
    return song, get_object_or_404(song.versions, pk=version_id)


def song_detail(request, slug, version_id=None):
    song, version = _song_and_version(request, slug, version_id)
    if request.user.is_authenticated:
        Collection.objects.personal(request.user)  # so their checkboxes are there
    collections = Collection.objects.editable_by(request.user)
    in_collections = set(song.collection_items.filter(collection__in=collections).values_list("collection", flat=True))
    return render(request, "songs/song_detail.html", {
        "song": song,
        "version": version,
        "stanzas": stanzas(version.sections.all()) if version else [],
        "can_edit": can_edit_lyrics(request.user, version.owner_id if version else song.owner_id),
        "collections": [(c, c.pk in in_collections) for c in collections],
    })


@login_required
def song_edit(request, slug=None, version_id=None):
    """The editor, for a new song (no slug) or for one version of a song."""
    song = version = None
    if slug:
        song, version = _song_and_version(request, slug, version_id)
        if not can_edit_lyrics(request.user, version.owner_id if version else song.owner_id):
            raise PermissionDenied
    can_edit_song = song is None or can_edit(request.user, song.owner_id)
    form = EditorForm(request.POST or None, song=song, version=version, can_edit_song=can_edit_song)
    if request.method == "POST" and form.is_valid():
        version = form.save(request.user)
        rebuild_after_commit({version.song.owner_id, version.owner_id})
        return redirect(version.get_absolute_url())
    return render(request, "songs/song_edit.html", {
        "form": form,
        "song": song,
        "cancel_url": version.get_absolute_url() if version else (song.get_absolute_url() if song else "/"),
    })


@login_required
@require_POST
def song_collections(request, slug):
    """Put the song in the checked collections and take it out of the rest."""
    song = get_object_or_404(Song.objects.visible_to(request.user), slug=slug)
    checked = set(request.POST.getlist("collection"))
    for collection in Collection.objects.editable_by(request.user):
        item = CollectionItem.objects.filter(collection=collection, song=song)
        if str(collection.pk) in checked and not item.exists():
            last = collection.items.order_by("-order").values_list("order", flat=True).first()
            CollectionItem.objects.create(collection=collection, song=song, order=(last or 0) + 1)
        elif str(collection.pk) not in checked and item.exists():
            item.delete()
        else:
            continue
        collection.save(update_fields=["updated_at"])
    # The page's script sends this in the background; without it, the form
    # posts and comes back to the song.
    if request.headers.get("X-Requested-With") == "fetch":
        return HttpResponse(status=204)
    return redirect(song.get_absolute_url())
