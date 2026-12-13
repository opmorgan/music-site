from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.formats import date_format
from django.views.decorators.http import require_POST

from apps.songbooks.models import FEATURED_SLUG, Collection, set_song_collections
from apps.songbooks.views import collection_rows

from .forms import EditorForm
from .models import Song, Visibility, can_edit, can_edit_lyrics
from .search import rebuild_after_commit
from .song_format import stanzas

# How many songs the home page shows from each group, before "see all".
HOME_SONGS = 15


def home_group(heading, url, songs):
    """A group for the home page: its first HOME_SONGS songs, and whether
    there are more (for a "see all" link to url)."""
    songs = list(songs[:HOME_SONGS + 1])
    return {"heading": heading, "url": url, "songs": songs[:HOME_SONGS], "more": len(songs) > HOME_SONGS}


def home(request):
    """The site's featured songs; for a user, a list of their collections
    (as on the Collections page); then all songs."""
    groups = []
    featured = Collection.objects.featured()
    if featured:
        groups.append(home_group(featured.name, featured.get_absolute_url(), featured.songs_for(request.user)))
    if request.user.is_authenticated:
        # The heading is the Collections page's (templates/songbooks/collection_list.html).
        groups.append({"heading": "Collections", "url": reverse("collection_list"),
                       "rows": collection_rows(request.user)})
    # The heading is song_list's (templates/songs/song_list.html).
    groups.append(home_group("All songs", reverse("song_list"),
                             Song.objects.visible_to(request.user).with_lyrics(request.user)))
    return render(request, "home.html", {"groups": groups})


def song_list(request):
    return render(request, "songs/song_list.html", {"songs": Song.objects.visible_to(request.user).with_lyrics(request.user)})


def _song_and_version(request, slug, version_id):
    """The song, and the version asked for (its default version if none)."""
    song = get_object_or_404(Song.objects.visible_to(request.user).with_lyrics(request.user), slug=slug)
    if version_id is None:
        return song, song.default_version
    return song, get_object_or_404(song.versions, pk=version_id)


def song_info(song, version):
    """(label, value, date, kind) for what the song page's menu says
    about the song, leaving out what's blank; date is for "last modified by
    <user> on <date>", the one row with two values. Each is its label, then
    its value on the same line, except notes (kind "below"), whose text
    goes under its label. Kind is the row's style (song-info__<kind> in
    main.css), or "". Contributed by is the version's "added by", or else its
    owner (unless that's the site account)."""
    contributed_by = ""
    if version:
        contributed_by = version.added_by or (
            version.owner.username if version.owner.username != settings.SITE_OWNER_USERNAME else "")
    info = [
        ("written by", song.written_by, None, ""),
        ("as performed by", version.performed_by if version else "", None, ""),
        ("source", version.source if version else "", None, ""),
        ("notes", version.notes if version else "", None, "below"),
        ("contributed by", contributed_by, None, ""),
    ]
    modified = date_format(song.updated_at, "F j, Y")
    if song.updated_by and song.updated_by.username != settings.SITE_OWNER_USERNAME:
        info.append(("last modified by", song.updated_by.username, modified, ""))
    else:
        info.append(("last modified", modified, None, ""))
    info.append(("visibility", song.get_visibility_display(), None, "visibility"))
    return [row for row in info if row[1]]


def song_detail(request, slug, version_id=None):
    song, version = _song_and_version(request, slug, version_id)
    if request.user.is_authenticated:
        Collection.objects.personal(request.user)  # so their checkboxes are there
    collections = Collection.objects.editable_by(request.user)
    if song.visibility != Visibility.PUBLIC:
        collections = collections.exclude(slug=FEATURED_SLUG, owner__username=settings.SITE_OWNER_USERNAME)
    in_collections = set(song.collection_items.filter(collection__in=collections).values_list("collection", flat=True))
    return render(request, "songs/song_detail.html", {
        "song": song,
        "version": version,
        "stanzas": stanzas(version.sections.all()) if version else [],
        "can_edit": can_edit_lyrics(request.user, version.owner_id if version else song.owner_id),
        "collections": [(c, c.pk in in_collections) for c in collections],
        "info": song_info(song, version),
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
    Collection.objects.personal(request.user)  # so their checkboxes are there
    form = EditorForm(request.POST or None, song=song, version=version, can_edit_song=can_edit_song,
                      user=request.user)
    if request.method == "POST" and form.is_valid():
        version = form.save()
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
    set_song_collections(song, Collection.objects.editable_by(request.user), request.POST.getlist("collection"))
    # The page's script sends this in the background; without it, the form
    # posts and comes back to the song.
    if request.headers.get("X-Requested-With") == "fetch":
        return HttpResponse(status=204)
    return redirect(song.get_absolute_url())
