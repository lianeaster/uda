"""Перший товар магазину — шкарпетки «Люди свої».

Фото товарів — медіа (їх вантажать на платформі), а `media/` не в git. Тож
фото першого товару лежить у статиці й копіюється в медіа тут же; якщо
файл там уже є, просто беремо його.
"""

from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.core.files.storage import default_storage
from django.db import migrations

SLUG = 'shkarpetky-lyudy-svoi'
PHOTO = 'shop/socks-lyudy-svoi.jpg'
SOURCE = Path(settings.BASE_DIR) / 'static' / 'img' / PHOTO


def create(apps, schema_editor):
    Product = apps.get_model('shop', 'Product')
    if Product.objects.filter(slug=SLUG).exists():
        return
    if not default_storage.exists(PHOTO):
        with SOURCE.open('rb') as source:
            default_storage.save(PHOTO, File(source))
    Product.objects.create(
        name='Шкарпетки «Люди свої»',
        slug=SLUG,
        kind='Шкарпетки',
        summary=('Весь шлях дистиляту на одній парі: колоски, бродильні чани, '
                 'перегінний куб, бочки й пляшки. На манжеті — «Люди свої».'),
        description=(
            'Візерунок — виробництво, яке проходять студенти Академії: колоски зерна, '
            'бродильні чани з трубами, перегінний куб із лебединою шиєю, '
            'змійовик-холодильник, бочки для витримки й готові пляшки.\n\n'
            'Кремові, з помаранчевими манжетою, п\'ятою й носком. На манжеті — '
            '«Люди свої»: для тих, хто знає, що відбувається між колоском і пляшкою. '
            'Пара для себе, для колеги-дистилятора чи на подарунок випускнику.'
        ),
        image=PHOTO,
        is_published=True,
    )


def remove(apps, schema_editor):
    apps.get_model('shop', 'Product').objects.filter(slug=SLUG).delete()


class Migration(migrations.Migration):
    dependencies = [('shop', '0001_initial')]

    operations = [migrations.RunPython(create, remove)]
