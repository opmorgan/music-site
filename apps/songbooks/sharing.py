"""Sharing songs and collections (models.Share): the owner's Sharing page,
the Invitations page (in the account menu), the user search that the
Sharing page's username box suggests from, and the question asked before a
private song is shared by putting it in a shared collection."""

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from apps.songs.models import Song
from apps.songs.search import rebuild_after_commit

from .models import Collection, Role, Share, private_songs_shared_by

User = get_user_model()

# How many usernames the search suggests.
USER_SUGGESTIONS = 10


def pk_from(value):
    """A pk posted in a form, or 404."""
    if not value or not value.isdigit():
        raise Http404
    return int(value)


def other_users(user):
    """The users user can share with: everyone else, but the site's own account."""
    return User.objects.filter(is_active=True).exclude(pk=user.pk).exclude(username=settings.SITE_OWNER_USERNAME)


class InviteForm(forms.Form):
    username = forms.CharField(max_length=150)
    role = forms.ChoiceField(choices=Role.choices, initial=Role.VIEW)

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner

    def clean_username(self):
        user = other_users(self.owner).filter(username=self.cleaned_data["username"].strip()).first()
        if user is None:
            raise forms.ValidationError("User not found")
        return user


def sharing_page(request, shared, back_url):
    """The Sharing page for shared, a song or a collection of request.user's:
    invite a user (to view or to edit), change what each may do, or take an
    invitation back (or their access, once accepted). Before a collection
    is shared, the owner is asked about the private songs that sharing it
    shares too."""
    key = "song" if isinstance(shared, Song) else "collection"
    shares = shared.shares.select_related("user")
    form = InviteForm(request.POST if "invite" in request.POST else None, owner=request.user)
    confirm = []  # the private songs to ask about
    if request.method == "POST":
        if "remove" in request.POST:
            share = get_object_or_404(shares, pk=pk_from(request.POST["remove"]))
            share.delete()
            rebuild_after_commit({share.user_id})  # so search no longer finds it
            return redirect(request.path)
        if "save" in request.POST:
            for share in shares:
                role = request.POST.get(f"role-{share.pk}")
                if role in Role.values and role != share.role:
                    share.role = role
                    share.save(update_fields=["role"])
            return redirect(back_url)
        if form.is_valid():
            if key == "collection" and not request.POST.get("confirm"):
                confirm = list(private_songs_shared_by(shared))
            if not confirm:
                share, _ = Share.objects.get_or_create(user=form.cleaned_data["username"], **{key: shared})
                share.role = form.cleaned_data["role"]
                if share.status == Share.Status.DECLINED:
                    share.status = Share.Status.PENDING  # invited again
                share.save()
                return redirect(request.path)
    return render(request, "songbooks/sharing.html", {
        "shared": shared,
        "shares": shares,
        "form": form,
        "roles": Role.choices,
        "confirm": confirm,
        "back_url": back_url,
    })


@login_required
def song_sharing(request, slug):
    """/songs/<slug>/sharing/, from the song page's menu: only its owner shares a song."""
    song = get_object_or_404(Song, slug=slug, owner=request.user)
    return sharing_page(request, song, song.get_absolute_url())


@login_required
def collection_sharing(request, pk):
    """/tags/<pk>/sharing/, from the collection's page: only its owner shares a collection."""
    collection = get_object_or_404(Collection, pk=pk, owner=request.user)
    return sharing_page(request, collection, collection.get_absolute_url())


@login_required
def user_search(request):
    """/sharing/users/?q=...: the usernames that contain q, for the Sharing
    page's username box (js/sharing.js)."""
    q = request.GET.get("q", "").strip()
    users = other_users(request.user).filter(username__icontains=q).order_by("username") if q else User.objects.none()
    return JsonResponse({"users": list(users.values_list("username", flat=True)[:USER_SUGGESTIONS])})


@login_required
def invitations(request):
    """/accounts/invitations/ (Invitations, in the account menu): what's
    been shared with the user and not yet accepted or declined. Accepting
    leads to it."""
    shares = request.user.shares.pending().select_related("song__owner", "collection__owner")
    if request.method == "POST":
        share = get_object_or_404(shares, pk=pk_from(request.POST.get("share")))
        if "accept" in request.POST:
            share.status = Share.Status.ACCEPTED
            share.save(update_fields=["status"])
            rebuild_after_commit({request.user.pk})  # so search finds it
            return redirect(share.shared)
        share.status = Share.Status.DECLINED
        share.save(update_fields=["status"])
        return redirect("invitations")
    return render(request, "songbooks/invitations.html", {"shares": shares})


def confirm_sharing(request, cancel_url):
    """Ask before a private song is shared by putting it in a shared
    collection (models.asks_to_share). The answer posts the same form again,
    with confirm=1. For the pages' scripts, which ask themselves, 409."""
    if request.headers.get("X-Requested-With") == "fetch":
        return JsonResponse({}, status=409)
    fields = [(name, value) for name, values in request.POST.lists() if name != "csrfmiddlewaretoken"
              for value in values]
    return render(request, "songbooks/confirm_sharing.html",
                  {"action": request.path, "fields": fields, "cancel_url": cancel_url})
