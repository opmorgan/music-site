from django import forms
from django.utils.text import slugify

from .models import FEATURED_SLUG, Collection


class CollectionForm(forms.ModelForm):
    """A collection's name, description and visibility (the collection
    editor), or its name alone (Manage collections)."""

    class Meta:
        model = Collection
        fields = ["name", "description", "visibility"]
        widgets = {"description": forms.Textarea(attrs={"rows": 2}), "visibility": forms.RadioSelect}

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        # "featured" is the site's (FEATURED_SLUG).
        if slugify(name) == FEATURED_SLUG and not (self.instance.pk and self.instance.is_featured):
            raise forms.ValidationError("That name is reserved for the site's Featured songs. Please choose another name.")
        return name


# Manage collections: each of the user's collections' names, in order.
# Without JavaScript the order is a number beside each; with it
# (js/collection_manage.js), arrows move the rows.
ManageCollectionsFormSet = forms.modelformset_factory(
    Collection, form=CollectionForm, fields=["name"], extra=0, can_order=True, edit_only=True)
