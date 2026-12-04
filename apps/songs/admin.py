from django.contrib import admin

from .models import LyricVersion, Section, Song


class ImportedReadOnlyMixin:
    """Show imported objects read-only: the next import would overwrite any change.

    For an inline, the permission methods get the parent object, so the
    inline is read-only when its parent is imported.
    """

    def has_change_permission(self, request, obj=None):
        return not (obj and obj.is_imported) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return not (obj and obj.is_imported) and super().has_delete_permission(request, obj)

    def has_add_permission(self, request, obj=None):
        if obj is None:  # a ModelAdmin
            return super().has_add_permission(request)
        return not obj.is_imported and super().has_add_permission(request, obj)

    @admin.display(boolean=True, description="Imported")
    def imported(self, obj):
        return obj.is_imported


class LyricVersionInline(ImportedReadOnlyMixin, admin.TabularInline):
    model = LyricVersion
    fields = ["label", "source", "performed_by", "added_by"]
    extra = 0
    show_change_link = True


@admin.register(Song)
class SongAdmin(ImportedReadOnlyMixin, admin.ModelAdmin):
    list_display = ["title", "slug", "kind", "visibility", "owner", "imported", "updated_at"]
    list_filter = ["visibility", "kind", "owner"]
    search_fields = ["title", "slug"]
    prepopulated_fields = {"slug": ["title"]}
    inlines = [LyricVersionInline]


class SectionInline(ImportedReadOnlyMixin, admin.TabularInline):
    model = Section
    fields = ["order", "type", "is_repeat", "text"]
    extra = 0


@admin.register(LyricVersion)
class LyricVersionAdmin(ImportedReadOnlyMixin, admin.ModelAdmin):
    list_display = ["__str__", "label", "performed_by", "source"]
    search_fields = ["song__title", "label"]
    inlines = [SectionInline]
