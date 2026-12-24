from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models.functions import Lower
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.html import escape

from apps.songbooks.models import (FEATURED_SLUG, Collection, asks_to_share, collection_members, set_song_collections,
                                   song_audience)
from apps.songbooks.sharing import confirm_sharing
from apps.songbooks.views import collections_page_rows

from .forms import EditorForm
from .models import Song, Visibility, can_edit, can_edit_words
from .search import rebuild_after_commit
from .song_format import stanzas
from .templatetags.lyrics import truncate_at_word

# How many songs the home page shows from each group, before "see all".
HOME_SONGS = 15
# How many of the Collections page's rows the home page shows, before "see all".
HOME_COLLECTIONS = 12
# How many of the newest songs the home page shows.
HOME_RECENT = 12


def home_group(heading, url, songs, limit=HOME_SONGS):
    """A group for the home page: its first limit songs, and whether
    there are more (for a "see all" link to url)."""
    songs = list(songs[:limit + 1])
    return {"heading": heading, "url": url, "songs": songs[:limit], "more": len(songs) > limit}


def recent_songs(user):
    """The songs user can see, the ones added last first."""
    return Song.objects.visible_to(user).with_lyrics(user).order_by("-created", "-pk")


def home(request):
    """The site's featured songs; for a user, the Collections page's first
    HOME_COLLECTIONS rows; then the HOME_RECENT songs added last."""
    groups = []
    featured = Collection.objects.featured()
    if featured:
        groups.append(home_group(featured.name, featured.get_absolute_url(), featured.songs_for(request.user)))
    if request.user.is_authenticated:
        # The heading is the Collections page's (templates/songbooks/collection_list.html).
        rows = collections_page_rows(request.user)
        groups.append({"heading": "Collections", "url": reverse("collection_list"),
                       "rows": rows[:HOME_COLLECTIONS], "more": len(rows) > HOME_COLLECTIONS})
    # The heading is recent_song_list's.
    groups.append(home_group("Recently added", reverse("recent_song_list"), recent_songs(request.user),
                             limit=HOME_RECENT))
    return render(request, "home.html", {"groups": groups})


def song_list(request):
    """/songs/: every song the viewer can see."""
    return render(request, "songs/song_list.html", {
        "heading": "All songs",
        "songs": Song.objects.visible_to(request.user).with_lyrics(request.user),
    })


def song_index(request):
    """/songs/all.json: every song the viewer can see, by title, for the
    search boxes to list before anything is typed (js/search.js,
    data-all-url). Each is shaped like a Pagefind result, so
    the box shows it as one: the excerpt is its first line, escaped."""
    songs = Song.objects.visible_to(request.user).with_lyrics(request.user).order_by(Lower("title"), "pk")
    return JsonResponse([{
        "url": song.get_absolute_url(),
        "meta": {"title": song.display_title, "song_id": str(song.pk)},
        "excerpt": escape(truncate_at_word(song.preview_text)),
    } for song in songs], safe=False)


def recent_song_list(request):
    """/songs/recent/: every song the viewer can see, the ones added last first."""
    return render(request, "songs/song_list.html", {
        "heading": "Recently added",
        "songs": recent_songs(request.user),
    })


def public_song_list(request):
    """/songs/public/: every public song."""
    return render(request, "songs/song_list.html", {
        "heading": "All public songs",
        "songs": Song.objects.public().with_lyrics(request.user),
    })


def user_songs(request, username):
    """/users/<username>/songs/: the songs a user added (owns) that the
    viewer can see: all of them, for the user."""
    owner = get_object_or_404(get_user_model(), username=username)
    return render(request, "songs/song_list.html", {
        "heading": f"Songs added by {owner.username}",
        "songs": Song.objects.filter(owner=owner).visible_to(request.user).with_lyrics(request.user),
    })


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
    modified = date_format(timezone.localtime(song.updated_at), "F j, Y")
    if song.updated_by and song.updated_by.username != settings.SITE_OWNER_USERNAME:
        info.append(("last modified by", song.updated_by.username, modified, ""))
    else:
        info.append(("last modified", modified, None, ""))
    info.append(("visibility", song.get_visibility_display(), None, "visibility"))
    return [row for row in info if row[1]]


def song_detail(request, slug, version_id=None):
    song, version = _song_and_version(request, slug, version_id)
    collections = Collection.objects.editable_by(request.user)
    if song.visibility != Visibility.PUBLIC:
        collections = collections.exclude(slug=FEATURED_SLUG, owner__username=settings.SITE_OWNER_USERNAME)
    in_collections = set(song.collection_items.filter(collection__in=collections).values_list("collection", flat=True))
    return render(request, "songs/song_detail.html", {
        "song": song,
        "version": version,
        "stanzas": stanzas(version.sections.all()) if version else [],
        "can_edit": can_edit_words(request.user, song, version),
        # Only the owner shares it (apps.songbooks Share).
        "can_share": request.user.is_authenticated and song.owner_id == request.user.pk,
        "collections": [(c, c.pk in in_collections) for c in collections],
        "info": song_info(song, version),
    })


@login_required
def song_edit(request, slug=None, version_id=None):
    """The editor, for a new song (no slug) or for one version of a song."""
    song = version = None
    if slug:
        song, version = _song_and_version(request, slug, version_id)
        if not can_edit_words(request.user, song, version):
            raise PermissionDenied
    form = EditorForm(request.POST or None, song=song, version=version, user=request.user)
    if request.method == "POST" and form.is_valid():
        version = form.save()
        rebuild_after_commit({version.song.owner_id, version.owner_id, *song_audience(version.song)})
        return redirect(version.get_absolute_url())
    return render(request, "songs/song_edit.html", {
        "form": form,
        "song": song,
        "version": version,
        "can_delete": song is not None and can_delete(request.user, song, version),
        "cancel_url": version.get_absolute_url() if version else (song.get_absolute_url() if song else "/"),
    })


def can_delete(user, song, version):
    """Whether user may delete this version of song: whoever may edit the
    song itself may, and so may the version's owner, unless it's the only
    version (the song would go with it)."""
    if can_edit(user, song.owner_id):
        return True
    return (version is not None and can_edit(user, version.owner_id)
            and song.versions.exclude(pk=version.pk).exists())


@login_required
def song_delete(request, slug, version_id=None):
    """/songs/<slug>/delete/ (the default version) or
    /songs/<slug>/versions/<id>/delete/, from the editor: asks, then (on
    POST) deletes that version. If it was the song's only version, the song
    goes too; if it was the default, the song's first other version becomes
    the default."""
    song, version = _song_and_version(request, slug, version_id)
    if not can_delete(request.user, song, version):
        raise PermissionDenied
    if request.method == "POST":
        owners = {song.owner_id, *song.versions.values_list("owner_id", flat=True), *song_audience(song)}
        if version and song.versions.exclude(pk=version.pk).exists():
            version.delete()
            song.ensure_default_version()
            next_url = song.get_absolute_url()
        else:
            song.delete()
            next_url = reverse("home")
        rebuild_after_commit(owners)  # so search no longer finds it
        return redirect(next_url)
    return render(request, "songs/song_delete.html", {
        "song": song,
        "version": version,
        "cancel_url": version.get_edit_url() if version else reverse("song_edit", args=[song.slug]),
    })


@login_required
def song_collections(request, slug):
    """Put the song in the checked collections and take it out of the rest.
    A GET (signing in after the session ran out leads here) just goes to the
    song."""
    song = get_object_or_404(Song.objects.visible_to(request.user), slug=slug)
    if request.method == "POST":
        collections = list(Collection.objects.editable_by(request.user))
        checked = request.POST.getlist("collection")
        if (asks_to_share([c for c in collections if str(c.pk) in checked], song, request.user)
                and not request.POST.get("confirm")):
            return confirm_sharing(request, song.get_absolute_url())
        set_song_collections(song, collections, checked, request.user)
        if song.visibility != Visibility.PUBLIC:
            # Their members' search may find it now, or no longer.
            rebuild_after_commit(set().union(*map(collection_members, collections)))
    # The page's script sends this in the background; without it, the form
    # posts and comes back to the song.
    if request.headers.get("X-Requested-With") == "fetch":
        return HttpResponse(status=204)
    return redirect(song.get_absolute_url())
