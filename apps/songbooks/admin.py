from django.contrib import admin

from apps.songs.admin import ImportedReadOnlyMixin

from .models import Collection, CollectionItem


class CollectionItemInline(ImportedReadOnlyMixin, admin.TabularInline):
    model = CollectionItem
    fields = ["order", "song", "version"]
    autocomplete_fields = ["song"]
    extra = 0

    def imported(self, obj):
        return obj.is_imported  # obj is the parent Collection


@admin.register(Collection)
class CollectionAdmin(ImportedReadOnlyMixin, admin.ModelAdmin):
    list_display = ["name", "slug", "owner", "visibility", "is_imported"]
    list_filter = ["visibility", "owner"]
    prepopulated_fields = {"slug": ["name"]}
    inlines = [CollectionItemInline]

    def imported(self, obj):
        return obj.is_imported

    @admin.display(boolean=True, description="Imported")
    def is_imported(self, obj):
        return obj.is_imported
