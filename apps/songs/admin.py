from django.contrib import admin
from django.db import transaction

from apps.songbooks.models import CollectionItem

from .forms import VERSION_FIELDS, LyricVersionForm, SongForm
from .models import LyricVersion, Song
from .search import rebuild_after_commit


class RebuildSearchIndexMixin:
    """Rebuild the search index after a change, so search finds it."""

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        rebuild_after_commit()

    def delete_model(self, request, obj):
        super().delete_model(request, obj)
        rebuild_after_commit()

    def delete_queryset(self, request, queryset):
        super().delete_queryset(request, queryset)
        rebuild_after_commit()


class CollectionItemInline(admin.TabularInline):
    """The song's collections (Learn, Review, ...), from the song's page."""

    model = CollectionItem
    fields = ["collection", "order"]
    extra = 0
    verbose_name = "collection"
    verbose_name_plural = "collections"


@admin.register(Song)
class SongAdmin(RebuildSearchIndexMixin, admin.ModelAdmin):
    form = SongForm
    list_display = ["title", "slug", "kind", "visibility", "owner", "updated_at"]
    list_filter = ["visibility", "kind", "owner"]
    search_fields = ["title", "slug"]
    prepopulated_fields = {"slug": ["title"]}
    fieldsets = [
        (None, {"fields": ["title", "slug", "kind", "visibility", "owner", "license", "created"]}),
        ("Lyrics", {"fields": ["lyrics"]}),
        ("Where the words came from", {"fields": VERSION_FIELDS}),
    ]
    inlines = [CollectionItemInline]

    def get_changeform_initial_data(self, request):
        return {"owner": request.user.pk, **super().get_changeform_initial_data(request)}

    def save_model(self, request, obj, form, change):
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)
        form.save_version()


@admin.register(LyricVersion)
class LyricVersionAdmin(RebuildSearchIndexMixin, admin.ModelAdmin):
    """Every version of every song. The song page edits its default version."""

    form = LyricVersionForm
    list_display = ["__str__", "label", "performed_by", "source"]
    search_fields = ["song__title", "label"]
    fields = ["song", "owner", "label", "lyrics", *VERSION_FIELDS]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        form.save_lyrics()
        obj.song.updated_by = request.user
        obj.song.save(update_fields=["updated_at", "updated_by"])  # the song's "last updated" date

    @transaction.atomic
    def delete_model(self, request, obj):
        super().delete_model(request, obj)
        obj.song.ensure_default_version()

    @transaction.atomic
    def delete_queryset(self, request, queryset):
        songs = list(Song.objects.filter(versions__in=queryset).distinct())
        super().delete_queryset(request, queryset)
        for song in songs:
            song.ensure_default_version()
