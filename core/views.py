import datetime as dt
from urllib.parse import urlencode

from django.http import Http404
from django.shortcuts import redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.views import View

from schedule import programs
from schedule.pricing import public_prices

from . import content, services
from .models import FEED_SIZE, Post
from .forms import ConstructorRequestForm, ContactRequestForm, ProjectRequestForm
from .lecturers import site_lecturers


def _next_intake():
    today = dt.date.today()
    year = today.year if today.month < 11 else today.year + 1
    return dt.date(year, 11, 15).strftime('%d.%m.%Y')


def course_url(course_id):
    """Адреса сторінки курсу; у майстер-класів сторінки немає — ''."""
    page = content.COURSE_PAGES.get(course_id)
    return reverse('core:course', args=[page['slug']]) if page else ''


def constructor_catalog():
    """Картки готових курсів за id з матриці: назва, опис, фото, сторінка."""
    def card(item, kind, text):
        return {
            'id': item['id'], 'kind': kind, 'title': item['title'], 'text': text,
            'image': static('img/' + item['image']) if item.get('image') else '',
            'icon': item.get('icon', ''),
            'url': course_url(item['id']),
        }
    flagship = content.FLAGSHIP
    return (
        [card(flagship, 'program', flagship['lead'])]
        + [card(c, 'workshop', c['short']) for c in content.COURSES]
        + [card(m, 'masterclass', m['text']) for m in content.MASTERCLASSES]
    )


def linked(courses):
    """Картки курсів з адресою їхньої сторінки (`url`)."""
    return [{**c, 'url': course_url(c['id'])} for c in courses]


# --- Академія як центр компетенцій: напрями, послуги, заявка на проєкт -------

def service_url(slug):
    return reverse('core:service', args=[slug])


def directions():
    """П'ять напрямів (`services.DIRECTIONS`) з адресами їхніх сторінок."""
    return [{**d, 'url': service_url(d['slug'])} for d in services.DIRECTIONS]


def tasks():
    """«З якими завданнями звертаються»: завдання й напрям, куди воно веде."""
    return [{'title': title, 'direction': {**services.DIRECTIONS_BY_SLUG[slug],
                                           'url': service_url(slug)}}
            for title, slug in services.TASKS]


def path():
    """Шість етапів від ідеї до виробництва; етап, за який відповідає один
    напрям, веде на його сторінку."""
    return [{'num': i, 'title': title, 'text': text, 'image': image, 'alt': alt,
             'url': service_url(slug) if slug else '',
             'brand': services.DIRECTIONS_BY_SLUG[slug]['brand'] if slug else ''}
            for i, (title, text, slug, image, alt) in enumerate(services.PATH, 1)]


def packages(codes=None):
    """Пакети з посиланням на форму цієї ж сторінки з уже обраним пакетом."""
    chosen = codes or [p['code'] for p in services.PACKAGES]
    return [{**services.PACKAGES_BY_CODE[code],
             'order_url': '?' + urlencode({'paket': code}) + '#proekt'}
            for code in chosen]


class ProjectFormMixin:
    """Сторінка з формою «Розкажіть нам про ваш проєкт» (якір `#proekt`).

    Форму можна відкрити з уже обраним завданням (`?zavdannya=equipment`) чи
    пакетом (`?paket=START`) — так ведуть плитки й кнопки пакетів, а сторінка
    напряму підставляє своє завдання сама. Після заявки — редирект на ту саму
    сторінку з подякою: оновлення не надсилає заявку вдруге.
    """

    page_label = ''

    def context(self, request, **kwargs):
        raise NotImplementedError

    def default_task(self, **kwargs):
        return ''

    def label(self, **kwargs):
        return self.page_label

    def project_form(self, request, **kwargs):
        initial = {'page': self.label(**kwargs)}
        package = services.PACKAGES_BY_CODE.get(request.GET.get('paket', ''))
        task = request.GET.get('zavdannya', '')
        if package:
            initial['package'] = package['code']
            task = task or package['task']
        task = task or self.default_task(**kwargs)
        if task in services.PROJECT_TASK_LABELS:
            initial['task'] = task
        return ProjectRequestForm(initial=initial)

    def get(self, request, **kwargs):
        ctx = self.context(request, **kwargs)
        ctx.update(project_form=self.project_form(request, **kwargs),
                   project_sent='done' in request.GET, order_steps=services.ORDER_STEPS)
        return render(request, self.template_name, ctx)

    def post(self, request, **kwargs):
        ctx = self.context(request, **kwargs)
        form = ProjectRequestForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect(request.path + '?done=1#proekt')
        ctx.update(project_form=form, order_steps=services.ORDER_STEPS)
        return render(request, self.template_name, ctx)


class HomeView(ProjectFormMixin, View):
    template_name = 'core/home.html'
    page_label = 'Головна'

    def context(self, request):
        return {
            # Заголовок і опис — тут, а не в шаблоні: той самий рядок іде і в
            # <title>, і в прев'ю посилання (див. `templates/base.html`).
            'page_title': 'Українська Академія Дистиляції — створюємо майбутнє індустрії напоїв',
            'page_description': content.DESCRIPTION,
            'about': services.ABOUT,
            'motto': services.MOTTO,
            'directions': directions(),
            'tasks': tasks(),
            'path': path(),
            'path_note': services.PATH_NOTE,
            'compare': services.COMPARE,
            # Смуга великих цифр під першим екраном — рахуємо з даних, а не пишемо.
            'numbers': [
                (len(services.DIRECTIONS), 'напрямів — від консалтингу до освіти'),
                (len(services.PATH), 'етапів від ідеї до виробництва'),
                (len(content.COURSES), 'майстерень і курсів — і флагманський «Майстер дистиляції»'),
                (len(content.PARTNERS), 'партнерів галузі'),
            ],
            'next_intake': _next_intake(),
            'flagship': linked([content.FLAGSHIP])[0],
            'promo_video': content.PROMO_VIDEO,
            'courses': linked(content.COURSES[:4]),
            # Усі лектори — стрічкою, що повільно пливе (див. home.html).
            'lecturers': lecturer_cards(site_lecturers()),
            'testimonial_videos': content.TESTIMONIAL_VIDEOS,
            'partners': content.PARTNERS,
            # Стрічка — три найсвіжіші новини; старші сходять самі.
            'news': Post.objects.feed(),
            # Герой головної — конструктор курсів; заявку з нього приймає
            # ConstructorView, тут лише форма й картки.
            'catalog': constructor_catalog(),
            'prices': public_prices(),
            'form': ConstructorRequestForm(),
            'graduates': graduate_photos(),
        }


class AboutView(ProjectFormMixin, View):
    """Про Академію: хто ми, місія, бачення, цінності."""

    template_name = 'core/about.html'
    page_label = 'Про Академію'

    def context(self, request):
        return {
            'page_title': 'Про Академію — Українська Академія Дистиляції',
            'page_description': services.ABOUT['lead'],
            'about': services.ABOUT,
            'motto': services.MOTTO,
            'directions': directions(),
            'partners': content.PARTNERS,
        }


class ServicesView(ProjectFormMixin, View):
    """Послуги: п'ять напрямів, завдання, шлях від ідеї до виробництва, пакети."""

    template_name = 'core/services.html'
    page_label = 'Послуги'

    def context(self, request):
        return {
            'page_title': 'Послуги — Українська Академія Дистиляції',
            'page_description': (
                'Консалтинг, технологічне проєктування, підбір обладнання, розробка '
                'напоїв і професійна освіта — від ідеї до виробництва.'
            ),
            'motto': services.MOTTO,
            'directions': directions(),
            'tasks': tasks(),
            'path': path(),
            'path_note': services.PATH_NOTE,
            'packages': packages(),
        }


class ServiceView(ProjectFormMixin, View):
    """Сторінка напряму — повноцінна сторінка послуги, на яку можна вести рекламу.

    Відповідає на п'ять запитань: що ви робите, для кого, як працюєте, що я
    отримаю і як замовити (форма внизу вже з завданням цього напряму).
    """

    template_name = 'core/service.html'

    def _direction(self, slug):
        direction = services.DIRECTIONS_BY_SLUG.get(slug)
        if direction is None:
            raise Http404
        return direction

    def default_task(self, slug):
        return self._direction(slug)['task']

    def label(self, slug):
        return self._direction(slug)['brand']

    def context(self, request, slug):
        direction = self._direction(slug)
        ctx = {
            'page_title': f'{direction["heading"]} — Українська Академія Дистиляції',
            'page_description': f'{direction["lead"]} {direction["short"]}',
            'page_image': static('img/' + direction['image']),
            'direction': direction,
            # Заголовок — назва напряму мідною фольгою і решта звичайним текстом.
            'heading_rest': direction['heading'][len(direction['title']):],
            'packages': packages(direction['packages']),
            'others': [d for d in directions() if d['slug'] != slug],
        }
        if slug == 'education':
            ctx['programs'] = [
                {**p, 'url': reverse(p['link'][0], args=p['link'][1]) if 'link' in p else ''}
                for p in services.EDUCATION_PROGRAMS
            ]
            ctx['flagship'] = linked([content.FLAGSHIP])[0]
            ctx['next_intake'] = _next_intake()
        return ctx


class NewsView(View):
    """Сторінка новини. Відкривається, доки новина опублікована, — і тоді,
    коли зі стрічки на головній вона вже зійшла."""

    template_name = 'core/news.html'

    def get(self, request, slug):
        post = Post.objects.published().filter(slug=slug).first()
        if post is None:
            raise Http404
        return render(request, self.template_name, {
            'post': post,
            'page_title': f'{post.title} — Українська Академія Дистиляції',
            'page_description': post.excerpt,
            # У прев'ю посилання — лише своє фото: base.html дописує до нього домен.
            'page_image': post.image_url if post.image_url.startswith('/') else '',
            'others': Post.objects.published().exclude(pk=post.pk)[:FEED_SIZE - 1],
        })


class CoursesView(View):
    template_name = 'core/courses.html'

    def get(self, request):
        return render(request, self.template_name, {
            'page_title': 'Курси та майстерні — Українська Академія Дистиляції',
            'page_description': (
                'Сертифікаційна програма «Майстер дистиляції» та майстерні: зернові '
                'дистиляти, віскі, джин, витримка, сенсорний аналіз і хімія бродіння.'
            ),
            'next_intake': _next_intake(),
            'flagship': linked([content.FLAGSHIP])[0],
            'promo_video': content.PROMO_VIDEO,
            'courses': linked(content.COURSES),
            'masterclasses': content.MASTERCLASSES,
        })


# Нахили фотокарток по черзі — як знімки, розкладені на столі. Нахил іде з
# карткою, а не з її місцем у сітці: у стрічці на головній картки повторюються,
# і на шві повтору нахил не має перескакувати.
TILTS = ['-1.2deg', '1deg', '-0.4deg', '0.8deg']


def lecturer_cards(people):
    """Картки лекторів-фотокартки: прямокутний портрет і фото, що визирає з-під нього."""
    return [{**person,
             'portrait': person['photos'][0] if person['photos'] else '',
             'behind': person['photos'][1] if len(person['photos']) > 1 else '',
             'tilt': TILTS[i % len(TILTS)]}
            for i, person in enumerate(people)]


def graduate_photos(course_id=None):
    """Фото пляшок випускників; з `course_id` — лише тих, хто пройшов цей курс.

    Бренди йдуть по черзі, щоб дві пляшки одного виробника не стояли поруч.
    """
    graduates = [g for g in content.GRADUATES if course_id is None or course_id in g['courses']]
    queues = [[{'src': 'graduates/' + src, 'image': static('img/graduates/' + src),
                'brand': g['brand'], 'url': g['link'][1]}
               for src, _source in g['photos']] for g in graduates]
    photos = []
    while any(queues):
        for queue in queues:
            if queue:
                photos.append(queue.pop(0))
    for i, photo in enumerate(photos):
        photo['tilt'] = TILTS[i % len(TILTS)]
    return photos


def master_plan():
    """План «Майстра» — модулі й предмети його програми, як у графіку групи."""
    for code, name, module_format, items in programs.MODULES:
        yield (f'Модуль {code}. {name.rstrip(".")} · {module_format}',
               [subject for _code, subject, _lecturers, _hours in items])


class CourseView(View):
    """Сторінка одного курсу Академії: опис, програма, лектори й запис.

    Дані — `content.COURSE_PAGES` і картка курсу з `content.COURSES` /
    `FLAGSHIP`. Заявка йде в ту саму таблицю, що й консультації, а курс у ній
    підписує сервер, не форма.
    """

    template_name = 'core/course.html'
    slugs = {page['slug']: course_id for course_id, page in content.COURSE_PAGES.items()}

    def _course(self, slug):
        course_id = self.slugs.get(slug)
        if course_id is None:
            raise Http404
        page = content.COURSE_PAGES[course_id]
        lecturers = {person['slug']: person for person in site_lecturers()}
        if course_id == content.FLAGSHIP['id']:
            card, name, kind = content.FLAGSHIP, programs.COURSE, 'Сертифікаційна програма'
            course_format, start, plan = 'Онлайн / Офлайн', _next_intake(), list(master_plan())
        else:
            card = next(c for c in content.COURSES if c['id'] == course_id)
            name, kind, course_format = card['title'], card['tag'], card['format']
            # Дата зі старого сайту, що вже минула, — не старт наступного потоку.
            start = page.get('start')
            start = start.strftime('%d.%m.%Y') if start and start >= dt.date.today() else None
            plan = page.get('plan', [])
        return {
            **page, 'id': course_id, 'name': name, 'kind': kind, 'format': course_format,
            'start': start, 'plan': plan, 'image': card['image'], 'lead': card.get('text', card.get('lead')),
            'price_eur': card['price_eur'], 'early_bird_eur': card.get('early_bird_eur'),
            'lecturers': lecturer_cards([lecturers[s] for s in page['lecturers'] if s in lecturers]),
            'audience': page.get('audience', content.AUDIENCE),
        }

    def _context(self, course, **extra):
        others = [c for c in content.COURSES if c['id'] != course['id']][:3]
        ctx = {
            'page_title': f'{course["name"]} — Українська Академія Дистиляції',
            'page_description': course['lead'],
            'course': course,
            # Кілька фото — щоб блок був доказом, а не ще однією галереєю.
            'graduates': graduate_photos(course['id'])[:5],
            'others': linked(others),
            'form': ContactRequestForm(),
        }
        ctx.update(extra)
        return ctx

    def get(self, request, slug):
        course = self._course(slug)
        return render(request, self.template_name,
                      self._context(course, submitted='done' in request.GET))

    def post(self, request, slug):
        course = self._course(slug)
        form = ContactRequestForm(request.POST)
        if form.is_valid():
            enquiry = form.save(commit=False)
            enquiry.interest = f'Запис на курс «{course["name"]}»'
            enquiry.save()
            # Як і в конструкторі: оновлення подяки не надсилає заявку вдруге.
            return redirect(reverse('core:course', args=[slug]) + '?done=1#zayavka')
        return render(request, self.template_name, self._context(course, form=form))


# Логін на платформі, що не збігається зі slug картки лектора на сайті.
PLATFORM_LOGINS = {'manager': 'kateryna-kamysheva'}


def master_topics(login):
    """Предмети «Майстра», які веде лектор, — за графіком групи (`schedule.programs`).

    `login` — логін на платформі, а для лекторів із `content.LECTURERS` — slug картки.
    """
    for _code, _name, _format, items in programs.MODULES:
        for _subject_code, subject, signatures, _hours in items:
            logins = {programs.LECTURERS[s][0] for s in signatures}
            if login in {PLATFORM_LOGINS.get(name, name) for name in logins}:
                yield subject


class LecturerView(View):
    """Сторінка лектора: стос фото, біографія, курси, які веде, і теми в «Майстрі»."""

    template_name = 'core/lecturer.html'

    def get(self, request, slug):
        people = site_lecturers()
        at = next((i for i, person in enumerate(people) if person['slug'] == slug), None)
        if at is None:
            raise Http404
        person = people[at]
        courses = [c for c in [content.FLAGSHIP, *content.COURSES]
                   if slug in content.COURSE_PAGES[c['id']]['lecturers']]
        # Сусіди за списком, по колу: щоб з кожної сторінки вели інші.
        others = (people[at + 1:] + people[:at])[:4]
        return render(request, self.template_name, {
            'page_title': f'{person["name"]} — лектор Української Академії Дистиляції',
            'page_description': person['bio'] or f'{person["name"]} — {person["role"]}.',
            'person': person,
            'about': person['about'],
            # Стос фото: зверху портрет з картки, під ним — фото з джерел.
            'photos': person['photos'],
            'courses': linked(courses),
            'master_topics': list(master_topics(person['login'])),
            'others': lecturer_cards(others),
        })


class ConstructorView(View):
    """Конструктор курсів — публічний, без входу.

    Підбір рахує скрипт на матриці компетенцій (static/js/course-engine.js);
    звідси сторінка бере картки курсів із сайту, ціни з платформи
    (`schedule.pricing.public_prices`) і приймає заявку. Той
    самий віджет стоїть у героя головної й шле заявку сюди ж.
    """

    template_name = 'core/constructor.html'

    def _context(self, **extra):
        ctx = {
            'page_title': 'Конструктор курсів — Українська Академія Дистиляції',
            'page_description': (
                'Зберіть свій курс за хвилину: три запитання — і ви бачите '
                'індивідуальну програму та готові курси Академії з відсотком, '
                'наскільки вони вам підходять.'
            ),
            'catalog': constructor_catalog(),
            'prices': public_prices(),
            'form': ConstructorRequestForm(),
        }
        ctx.update(extra)
        return ctx

    def get(self, request):
        return render(request, self.template_name,
                      self._context(submitted='done' in request.GET))

    def post(self, request):
        form = ConstructorRequestForm(request.POST)
        if form.is_valid():
            form.save()
            # Редирект, а не сторінка у відповідь: оновлення подяки не має
            # надсилати заявку вдруге.
            return redirect(reverse('core:constructor') + '?done=1')
        return render(request, self.template_name, self._context(form=form))


class LecturersView(View):
    template_name = 'core/lecturers.html'

    def _context(self, **extra):
        ctx = {
            'page_title': 'Лектори — Українська Академія Дистиляції',
            'page_description': (
                'Технологи, науковці, крафтові виробники, сомельє та юристи галузі — '
                'ті, хто читає курси Академії.'
            ),
            'lecturers': lecturer_cards(site_lecturers()),
            'form': ContactRequestForm(),
        }
        ctx.update(extra)
        return ctx

    def get(self, request):
        return render(request, self.template_name, self._context())

    def post(self, request):
        form = ContactRequestForm(request.POST)
        if form.is_valid():
            form.save()
            return render(request, self.template_name, self._context(submitted=True))
        return render(request, self.template_name, self._context(form=form))
