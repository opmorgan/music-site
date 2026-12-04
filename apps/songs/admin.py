from django.contrib import admin

from .models import LyricVersion, Section, Song


class ImportedReadOnlyMixin:
    """Show imported objects read-only: the next import would overwrite any change.

    Subclasses define imported(obj), true when obj comes from the markdown.
    """

    def imported(self, obj):
        raise NotImplementedError

    def has_change_permission(self, request, obj=None):
        if obj is not None and self.imported(obj):
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and self.imported(obj):
            return False
        return super().has_delete_permission(request, obj)

    def has_add_permission(self, request, obj=None):
        # For inlines, obj is the parent object.
        if obj is not None and self.imported(obj):
            return False
        return super().has_add_permission(request, obj) if obj is not None else super().has_add_permission(request)


class LyricVersionInline(ImportedReadOnlyMixin, admin.TabularInline):
    model = LyricVersion
    fields = ["label", "source", "performed_by", "added_by"]
    extra = 0
    show_change_link = True

    def imported(self, obj):
        return obj.is_imported  # obj is the parent Song


@admin.register(Song)
class SongAdmin(ImportedReadOnlyMixin, admin.ModelAdmin):
    list_display = ["title", "slug", "kind", "visibility", "owner", "is_imported", "updated_at"]
    list_filter = ["visibility", "kind", "owner"]
    search_fields = ["title", "slug"]
    prepopulated_fields = {"slug": ["title"]}
    inlines = [LyricVersionInline]

    def imported(self, obj):
        return obj.is_imported

    @admin.display(boolean=True, description="Imported")
    def is_imported(self, obj):
        return obj.is_imported


class SectionInline(ImportedReadOnlyMixin, admin.TabularInline):
    model = Section
    fields = ["order", "type", "is_repeat", "text"]
    extra = 0

    def imported(self, obj):
        return obj.song.is_imported  # obj is the parent LyricVersion


@admin.register(LyricVersion)
class LyricVersionAdmin(ImportedReadOnlyMixin, admin.ModelAdmin):
    list_display = ["__str__", "label", "performed_by", "source"]
    search_fields = ["song__title", "label"]
    inlines = [SectionInline]

    def imported(self, obj):
        return obj.song.is_imported
