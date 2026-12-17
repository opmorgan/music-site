from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.html import format_html

from apps.songbooks.views import collection_row
from apps.songs.models import Song, Visibility
from apps.songs.views import home_group


def profile(request, username):
    """/users/<username>/ (Profile, in the account menu): the user's public
    collections, then the songs they added that the viewer can see (all of
    them, for the user), as the home page shows its sections."""
    owner = get_object_or_404(get_user_model(), username=username)
    groups = []
    collections = owner.collections.filter(visibility=Visibility.PUBLIC)
    if collections:
        groups.append({"heading": "Public collections)", "url": "",
                       "rows": [collection_row(c, request.user, c.get_public_url()) for c in collections]})
    songs = Song.objects.filter(owner=owner).visible_to(request.user).with_lyrics(request.user)
    if songs.exists():
        # The heading is user_songs' (apps.songs.views), with the username in italics.
        groups.append(home_group(format_html("Songs added by <em>{}</em>", owner.username),
                                 reverse("user_songs", args=[owner.username]), songs))
    return render(request, "accounts/profile.html", {"owner": owner, "groups": groups})


@login_required
def account(request):
    """/accounts/ (Account, in the account menu): links to allauth's pages
    for managing email addresses and changing the password."""
    return render(request, "accounts/account.html")
