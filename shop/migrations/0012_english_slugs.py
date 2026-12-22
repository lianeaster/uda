"""Адреси розділів і категорій — англійськими словами, а не транслітом.

`shkarpetky` і `kalendari` завели раніше (календарі — на платформі, тож
локально їх може й не бути). Зайняту адресу не чіпаємо.
"""

from django.db import migrations

SLUGS = {
    'obladnannya': 'equipment',
    'drizhdzhi': 'yeast',
    'shkarpetky': 'socks',
    'kalendari': 'calendars',
}


def rename(apps, slugs):
    Category = apps.get_model('shop', 'Category')
    for old, new in slugs.items():
        if not Category.objects.filter(slug=new).exists():
            Category.objects.filter(slug=old).update(slug=new)


def forward(apps, schema_editor):
    rename(apps, SLUGS)


def backward(apps, schema_editor):
    rename(apps, {new: old for old, new in SLUGS.items()})


class Migration(migrations.Migration):
    dependencies = [('shop', '0011_price_help_text')]

    operations = [migrations.RunPython(forward, backward)]
