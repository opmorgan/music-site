from django.contrib.auth.views import redirect_to_login
from django.shortcuts import get_object_or_404, render

from .models import PERSONAL_COLLECTIONS, Collection


def collection_list(request):
    """/tags/: links to every public site collection, like Hugo's taxonomy
    page, then the user's own collections."""
    collections = list(Collection.objects.site())
    if request.user.is_authenticated:
        collections += Collection.objects.personal(request.user).values()
    return render(request, "songbooks/collection_list.html", {"collections": collections})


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
