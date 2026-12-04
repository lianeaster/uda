"""Дрібні фільтри шаблонів сайту Центру."""

from django import template
from django.utils.html import format_html

register = template.Library()


@register.filter
def gold(text, phrase):
    """Обгортає `phrase` у `text` золотим `<span class="u-gold-text">`.

    Заголовки кінокадрів: «…харчових інновацій» → останні два слова золотом.
    Якщо фрази в тексті немає, повертає текст як є — сторінка не ламається
    через розбіжність у текстах.
    """
    text = str(text)
    if not phrase or phrase not in text:
        return text
    before, _, after = text.partition(phrase)
    return format_html('{}<span class="u-gold-text">{}</span>{}', before, phrase, after)
