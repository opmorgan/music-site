from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db.models import Max
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.songs.forms import unique_slug
from apps.songs.models import Song, Visibility, can_edit
from apps.songs.search import rebuild_after_commit

from .forms import CollectionForm, ManageCollectionsFormSet
from .models import (DEFAULT_COLLECTIONS, FEATURED_PUBLIC_ONLY, FEATURED_SLUG, RESERVED_SLUGS, Collection, add_song,
                     asks_to_share, can_hold, collection_members, put_in_order, remove_song)
from .sharing import pk_from, confirm_sharing


def collection_row(collection, user, owner=""):
    """One row for templates/partials/collection_list.html: the collection's
    name, link, how many of its songs user can see, and, for one shared with
    user, its owner."""
    return {"name": collection.name, "url": collection.get_absolute_url(),
            "songs": collection.songs_for(user).count(), "owner": owner}


def collection_rows(user):
    """Every public site collection but featured (which the home page
    shows), then user's own, then those shared with them, by name."""
    collections = list(Collection.objects.site().exclude(slug=FEATURED_SLUG))
    rows = [collection_row(c, user) for c in collections]
    if user.is_authenticated:
        rows += [collection_row(c, user) for c in user.collections.exclude(pk__in=[c.pk for c in collections])]
        shared = Collection.objects.shared_with(user).select_related("owner").order_by("name")
        rows += [collection_row(c, user, c.owner.username) for c in shared]
    return rows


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


def show_collection(request, collection):
    editable = Collection.objects.editable_by(request.user).filter(pk=collection.pk).exists()
    return render(request, "songbooks/collection_detail.html", {
        "collection": collection,
        "songs": collection.songs_for(request.user),
        "edit_url": reverse("collection_edit", args=[collection.pk]) if editable else "",
        # Only the owner shares it (models.Share).
        "can_share": collection.owner_id == request.user.pk,
    })


def collection_detail(request, slug):
    """/tags/<slug>/: a site collection. The old addresses of
    DEFAULT_COLLECTIONS (/tags/learn/, ...) lead to the user's own, if they
    still have it; visitors are asked to sign in first."""
    collection = Collection.objects.site().filter(slug=slug).first()
    if collection:
        return show_collection(request, collection)
    if slug in DEFAULT_COLLECTIONS:
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        own = request.user.collections.filter(slug=slug).first()
        if own:
            return redirect(own)
    raise Http404


def user_collection(request, username, slug):
    """/users/<username>/tags/<slug>/: a user's collection, if it's public
    (or it's the viewer's own); the profile page links here."""
    collection = get_object_or_404(Collection.objects.viewable_by(request.user), owner__username=username,
                                   slug=slug)
    return show_collection(request, collection)


def editable_collection(request, pk):
    return get_object_or_404(Collection.objects.editable_by(request.user), pk=pk)


def posted_songs(request):
    """The songs posted as songs=<song pk> that the user can see, in the
    order posted, each once."""
    ids = list(dict.fromkeys(pk_from(value) for value in request.POST.getlist("songs")))
    songs = Song.objects.visible_to(request.user).in_bulk(ids)
    return [songs[i] for i in ids if i in songs]


@login_required
def collection_edit(request, pk=None):
    """/tags/new/ (from the + and Collections menus) and /tags/<pk>/edit/:
    the collection's name, description and visibility, and its songs. A
    saved collection's songs are added and taken out at once, as the search
    box and − do (collection_songs). The songs are posted with the rest, in
    their order, as songs=<song pk>: Save puts a saved collection's in that
    order, and a new one's in."""
    collection = editable_collection(request, pk) if pk else Collection(owner=request.user)
    # The songs in the editor, in its order.
    listed = posted_songs(request)
    form = CollectionForm(request.POST or None, instance=collection)
    owns = can_edit(request.user, collection.owner_id)
    if not owns:
        # Someone it's shared with to edit: not its visibility (models.Share).
        del form.fields["visibility"]
    if request.method == "POST" and form.is_valid():
        if pk:
            form.save()
            put_in_order(collection, [song.pk for song in listed])
            return redirect(collection)
        collection = form.save(commit=False)
        collection.slug = unique_slug(collection.name, request.user.collections, RESERVED_SLUGS, "collection")
        collection.order = (request.user.collections.aggregate(m=Max("order"))["m"] or 0) + 1
        collection.save()
        # Shared with no one yet, it can hold any of them: there's no
        # sharing to confirm, and it isn't featured.
        for song in listed:
            add_song(collection, song, request.user)
        return redirect(collection)
    return render(request, "songbooks/collection_edit.html", {
        "form": form,
        "collection": collection if pk else None,
        "songs": collection.songs_for(request.user) if pk and request.method == "GET" else listed,
        "cancel_url": collection.get_absolute_url() if pk else reverse("collection_list"),
        "can_delete": pk and owns and not collection.is_featured,
    })


@login_required
def collection_songs(request, pk):
    """/tags/<pk>/songs/, from the collection editor: POST add=<song pk>
    or remove=<song pk>. The editor's script sends it in the background and
    gets 204; without it, the form posts and comes back to the editor."""
    collection = editable_collection(request, pk)
    if request.method == "POST":
        if "add" in request.POST:
            song = get_object_or_404(Song.objects.visible_to(request.user), pk=pk_from(request.POST["add"]))
            if not can_hold(collection, song):
                messages.error(request, FEATURED_PUBLIC_ONLY)
                return redirect("collection_edit", pk)
            if asks_to_share([collection], song, request.user) and not request.POST.get("confirm"):
                return confirm_sharing(request, reverse("collection_edit", args=[pk]))
            add_song(collection, song, request.user)
        elif "remove" in request.POST:
            song = get_object_or_404(collection.songs, pk=pk_from(request.POST["remove"]))
            remove_song(collection, song.pk)
        else:
            raise Http404
        if song.visibility != Visibility.PUBLIC:
            # The members' search may find it now, or no longer.
            rebuild_after_commit(collection_members(collection))
    if request.headers.get("X-Requested-With") == "fetch":
        return HttpResponse(status=204)
    return redirect("collection_edit", pk)


@login_required
def collection_delete(request, pk):
    """/tags/<pk>/delete/, from the editor and Manage collections: asks,
    then (on POST) deletes the collection. Its songs stay. Featured can't be
    deleted: the home page shows it."""
    collection = editable_collection(request, pk)
    if collection.is_featured or not can_edit(request.user, collection.owner_id):
        raise Http404
    # Back where they came from: the editor, or Manage collections.
    from_manage = request.GET.get("from") == "manage"
    back = reverse("collection_manage") if from_manage else reverse("collection_edit", args=[pk])
    if request.method == "POST":
        collection.delete()
        return redirect("collection_manage" if from_manage else "collection_list")
    return render(request, "songbooks/collection_delete.html", {"collection": collection, "cancel_url": back})


@login_required
def collection_manage(request):
    """/tags/manage/ (Manage collections, on the Collections page): the
    user's collections, to rename and put in order."""
    formset = ManageCollectionsFormSet(request.POST or None, queryset=request.user.collections.all())
    if request.method == "POST" and formset.is_valid():
        # Only the user's own: a form for any other collection (not in the
        # queryset) comes back as a new, empty one.
        for order, form in enumerate(f for f in formset.ordered_forms if f.instance.pk):
            form.instance.order = order
            form.save()
        return redirect("collection_list")
    return render(request, "songbooks/collection_manage.html", {"formset": formset})
