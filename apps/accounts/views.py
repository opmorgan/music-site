from django import forms
from django.contrib.auth import get_user_model, logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.html import format_html

from apps.songbooks.views import collection_row
from apps.songs.models import LyricVersion, Song, Visibility
from apps.songs.search import rebuild_after_commit
from apps.songs.views import home_group

# What the user types to delete their account (delete_account).
DELETE_PHRASE = "DELETE ACCOUNT"


def profile(request, username):
    """/users/<username>/ (Profile, in the account menu): the user's public
    collections, then the songs they added that the viewer can see (all of
    them, for the user), as the home page shows its sections."""
    owner = get_object_or_404(get_user_model(), username=username)
    groups = []
    collections = owner.collections.filter(visibility=Visibility.PUBLIC)
    if collections:
        groups.append({"heading": "Public collections", "url": "",
                       "rows": [collection_row(c, request.user) for c in collections]})
    songs = Song.objects.filter(owner=owner).visible_to(request.user).with_lyrics(request.user)
    if songs.exists():
        # The heading is user_songs' (apps.songs.views), with the username in italics.
        groups.append(home_group(format_html("Songs added by <em>{}</em>", owner.username),
                                 reverse("user_songs", args=[owner.username]), songs))
    return render(request, "accounts/profile.html", {"owner": owner, "groups": groups})


@login_required
def account(request):
    """/accounts/ (Account, in the account menu): links to allauth's pages
    for managing email addresses and changing the password, and to delete
    the account."""
    return render(request, "accounts/account.html")


class DeleteAccountForm(forms.Form):
    """The phrase, and the user's password, so no one else at a signed-in
    computer can delete the account."""

    phrase = forms.CharField(label=f"If you're sure you want to delete your account, type \"{DELETE_PHRASE}\" below:", widget=forms.TextInput(attrs={
        "autocomplete": "off", "autocapitalize": "characters", "spellcheck": "false",
        "placeholder": DELETE_PHRASE}))
    password = forms.CharField(label="Password", strip=False,
                               widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_phrase(self):
        if self.cleaned_data["phrase"].strip() != DELETE_PHRASE:
            raise forms.ValidationError("Type DELETE ACCOUNT exactly as shown")
        return self.cleaned_data["phrase"]

    def clean_password(self):
        if not self.user.check_password(self.cleaned_data["password"]):
            raise forms.ValidationError("Incorrect password")
        return self.cleaned_data["password"]


def delete_users(users):
    """Delete users and everything that's theirs: their songs, with every
    version of them; their versions of other users' songs; and, with the
    users, their collections and what's shared with them. Songs and versions
    are kept from going with their owner (on_delete=PROTECT), so they go
    only from here (Delete account, and deleting users in the admin)."""
    users = list(users)
    with transaction.atomic():
        Song.objects.filter(owner__in=users).delete()
        others = list(Song.objects.filter(versions__owner__in=users).distinct())
        LyricVersion.objects.filter(owner__in=users).delete()
        for song in others:
            song.ensure_default_version()
        for user in users:
            user.delete()
    # Their songs leave the public index and everyone's private ones, and
    # their own private indexes go.
    rebuild_after_commit()


@login_required
def delete_account(request):
    """/accounts/delete/ (Delete account, on the Account page): the user
    types DELETE_PHRASE and their password, then deletes their account
    (delete_users), is signed out, and goes to the home page.
    js/delete_account.js keeps the button off until both are typed."""
    form = DeleteAccountForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = request.user
        logout(request)
        delete_users([user])
        return redirect("home")
    return render(request, "accounts/delete_account.html", {"form": form, "phrase": DELETE_PHRASE})
