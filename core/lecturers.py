"""Лектори на сайті Академії — активні викладачі платформи.

Стрічку на головній, сторінку «Лектори», особисті сторінки й лекторів курсу
складаємо тут щоразу з бази, тож роль «Викладач» і галочка «Активний» діють на сайті одразу.

Тексти й фото беремо з двох місць. Лектори, про яких сайт уже має вивірену
сторінку (`content.LECTURERS`), лишаються з нею й на своїй адресі — роль лише
вирішує, чи їх показувати. Решта викладачів виходять на сайт із тим, що самі
написали в картці: ім'я, фото, «Про мене».
"""

import re
from collections import defaultdict

from django.db.models import Q
from django.templatetags.static import static

from accounts.models import User
from materials.models import name_key

from . import content, richtext

ROLE = 'Лектор Академії'
BIO_LENGTH = 160


def site_lecturers():
    """Усі лектори сайту: спершу ті, що в `content.LECTURERS`, далі — за прізвищем."""
    accounts = list(
        User.objects.filter(
            Q(role_links__role=User.Role.TEACHER)
            | Q(username__in=content.LECTURERS_BY_SLUG)
            | Q(last_name__in=[p['name'].partition(' ')[2] for p in content.LECTURERS])
        ).distinct().with_roles())
    by_login = {user.username: user for user in accounts}
    by_name = defaultdict(list)
    for user in accounts:
        by_name[_same_name(user.get_full_name())].append(user)

    people, known = [], set()
    for person in content.LECTURERS:
        # Та сама людина може працювати на платформі під іншим логіном
        # (Катерина Камишева — `manager`), тому шукаємо і за логіном, і за ПІБ.
        own = [*by_name[_same_name(person['name'])]]
        if person['slug'] in by_login:
            own.append(by_login[person['slug']])
        known.update(user.pk for user in own)
        # Без облікового запису роль зняти ні з кого — людина лишається.
        if not own or any(user.is_active and (user.is_teacher or person.get('without_role'))
                          for user in own):
            people.append({**_from_content(person), 'user_ids': {user.pk for user in own}})

    taken = set(content.LECTURERS_BY_SLUG)
    newcomers = [user for user in accounts
                 if user.is_active and user.is_teacher and user.pk not in known
                 # «Расулов» без імені — ще не картка для сайту.
                 and user.first_name.strip() and user.last_name.strip()]
    for user in sorted(newcomers, key=lambda u: (name_key(u.last_name), name_key(u.first_name), u.pk)):
        person = _from_profile(user)
        if person['slug'] in taken:
            person['slug'] += f'-{user.pk}'
        taken.add(person['slug'])
        people.append(person)
    return people


def site_card(user):
    """Картка цієї людини на сайті або None, якщо її там немає."""
    return next((p for p in site_lecturers() if user.pk in p['user_ids']), None)


def _same_name(name):
    """ПІБ для порівняння: без огляду на регістр, пробіли й вид апострофа."""
    return ' '.join(re.sub("[’ʼ`]", "'", name).lower().split())


def _from_content(person):
    page = content.LECTURER_PAGES.get(person['slug'], {})
    gallery = ['lecturers/' + src for src, _source in page.get('gallery', [])]
    return {**person, 'login': person['slug'], 'curated': True,
            'about': page.get('about', [person['bio']]),
            'photos': [static('img/' + src) for src in [person['photo'], *gallery]]}


def _from_profile(user):
    name = f'{user.first_name.strip()} {user.last_name.strip()}'
    return {
        # Адреса — з імені, а не з логіна: логін на сайті світити ні до чого.
        'slug': richtext.slug_from(name), 'login': user.username,
        'name': name, 'role': ROLE, 'initials': user.initials,
        'bio': richtext.excerpt(user.about, BIO_LENGTH) if user.about else '',
        'about': [line.strip() for line in user.about.splitlines() if line.strip()],
        'photos': [user.photo.url] if user.photo else [],
        'user_ids': {user.pk},
    }
