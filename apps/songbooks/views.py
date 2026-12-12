from django.shortcuts import get_object_or_404, render

from .models import Collection


def collection_list(request):
    """/tags/: links to every public site collection, like Hugo's taxonomy page."""
    return render(request, "songbooks/collection_list.html", {"collections": Collection.objects.site()})


def collection_detail(request, slug):
    collection = get_object_or_404(Collection.objects.site(), slug=slug)
    return render(request, "songbooks/collection_detail.html",
                  {"collection": collection, "songs": collection.public_songs(request.user)})
