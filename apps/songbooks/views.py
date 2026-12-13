from django.contrib.auth.views import redirect_to_login
from django.shortcuts import get_object_or_404, render

from .models import FEATURED_SLUG, PERSONAL_COLLECTIONS, Collection


def collection_rows(user):
    """For templates/partials/collection_list.html: every public site
    collection but featured (which the home page shows), then user's own,
    with how many songs user can see in each. (Later the user will put
    these in an order of their own.)"""
    collections = list(Collection.objects.site().exclude(slug=FEATURED_SLUG))
    if user.is_authenticated:
        collections += Collection.objects.personal(user).values()
    return [{"collection": c, "songs": c.songs_for(user).count()} for c in collections]


def collection_list(request):
    """/tags/ (Collections, in the navbar)."""
    return render(request, "songbooks/collection_list.html", {"rows": collection_rows(request.user)})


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
