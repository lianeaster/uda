"""Три розділи магазину — обладнання, дріжджі, мерч.

Досі магазин продавав лише мерч, тож усі наявні категорії (і товари без
категорії) переїжджають у розділ «Мерч». Якщо категорію з такою назвою чи
адресою вже завели на платформі, розділом стає вона.
"""

from django.db import migrations
from django.db.models import Q

DEPARTMENTS = [
    {'name': 'Обладнання', 'slug': 'obladnannya', 'icon': 'ic-still',
     'text': 'Для перегонки, бродіння й витримки.', 'payment_as': 'обладнання для дистиляції'},
    {'name': 'Дріжджі', 'slug': 'drizhdzhi', 'icon': 'ic-ferment',
     'text': 'Для зернових, фруктових і цукрових браг.', 'payment_as': 'дріжджі'},
    {'name': 'Мерч', 'slug': 'merch', 'icon': 'ic-bag',
     'text': 'Речі з символікою Академії.', 'payment_as': 'сувенірну продукцію'},
]


def forward(apps, schema_editor):
    Category = apps.get_model('shop', 'Category')
    Product = apps.get_model('shop', 'Product')
    departments = []
    for position, data in enumerate(DEPARTMENTS):
        category = (Category.objects.filter(Q(name=data['name']) | Q(slug=data['slug'])).first()
                    or Category(name=data['name'], slug=data['slug']))
        for field in ('icon', 'text', 'payment_as'):
            setattr(category, field, data[field])
        category.position = position
        category.save()
        departments.append(category)
    merch = departments[-1]
    Category.objects.filter(parent=None).exclude(pk__in=[c.pk for c in departments]).update(parent=merch)
    Product.objects.filter(category=None).update(category=merch)


def backward(apps, schema_editor):
    """Категорії знову в один ряд; порожні розділи прибираємо."""
    Category = apps.get_model('shop', 'Category')
    Category.objects.update(parent=None)
    Category.objects.filter(slug__in=[d['slug'] for d in DEPARTMENTS], products=None).delete()


class Migration(migrations.Migration):
    dependencies = [('shop', '0008_departments_options_specs')]

    operations = [migrations.RunPython(forward, backward)]
