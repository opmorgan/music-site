from django import template

register = template.Library()


@register.filter
def truncate_at_word(text, length=70):
    """Cut text to at most `length` characters at a word boundary and add "...".

    Matches Hugo's `truncate 70 "..."`, which the song previews used.
    (Django's truncatechars cuts in the middle of a word.)
    """
    length = int(length)
    if len(text) <= length:
        return text
    cut = text.rfind(" ", 0, length + 1)
    return (text[:cut] if cut > 0 else text[:length]) + "..."
