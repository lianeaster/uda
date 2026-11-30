"""Категорії замість поля «Що це», Нова пошта замість адреси одним рядком,
і ціна шкарпеток — 150 грн.

Кожне «Що це» стає категорією з такою назвою. Стара адреса переїжджає у
відділення: розібрати її на місто й відділення надійно не вийде, а
прочитає менеджер її й так. Ціну ставимо лише тоді, коли її ще ніхто не
вписав на платформі.
"""

from django.db import migrations
from django.utils.text import slugify

SOCKS = 'shkarpetky-lyudy-svoi'
SOCKS_PRICE = 150
# slugify не транслітерує кирилицю, тож адреси категорій, які вже знаємо, — тут.
KNOWN_SLUGS = {'Шкарпетки': 'shkarpetky'}


def forward(apps, schema_editor):
    Category = apps.get_model('shop', 'Category')
    Product = apps.get_model('shop', 'Product')
    Order = apps.get_model('shop', 'Order')

    for product in Product.objects.exclude(kind=''):
        name = product.kind.strip()
        slug = KNOWN_SLUGS.get(name) or slugify(name) or f'category-{product.pk}'
        category, _ = Category.objects.get_or_create(name=name, defaults={'slug': slug})
        product.category = category
        product.save(update_fields=['category'])

    for order in Order.objects.exclude(address=''):
        order.np_warehouse = order.address
        order.save(update_fields=['np_warehouse'])

    Product.objects.filter(slug=SOCKS, price__isnull=True).update(price=SOCKS_PRICE)


def backward(apps, schema_editor):
    Product = apps.get_model('shop', 'Product')
    Order = apps.get_model('shop', 'Order')
    for product in Product.objects.exclude(category=None).select_related('category'):
        product.kind = product.category.name
        product.save(update_fields=['kind'])
    for order in Order.objects.exclude(np_warehouse=''):
        order.address = ', '.join(part for part in (order.np_city, order.np_warehouse) if part)
        order.save(update_fields=['address'])


class Migration(migrations.Migration):
    dependencies = [('shop', '0003_categories_and_nova_poshta')]

    operations = [migrations.RunPython(forward, backward)]
