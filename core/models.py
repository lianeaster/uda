from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from . import richtext


class ContactRequest(models.Model):
    """Заявка з публічного сайту — з Центру харчових інновацій чи з його академій.

    Одна таблиця на всі сайти: відповідають ті самі люди, а `source` каже,
    з якої форми прийшла заявка. Конструктор курсів — теж форма Академії, але
    окрема: до заявки він додає `details` — що людина обрала і яку програму
    їй склали. Форма Центру питає ще компанію, а в `details` кладе опис
    завдання.
    """

    class Source(models.TextChoices):
        ACADEMY = 'academy', 'Академія дистиляції'
        CENTER = 'center', 'Центр харчових інновацій'
        FOOD_ACADEMY = 'food', 'Академія харчових інновацій'
        CONSTRUCTOR = 'constructor', 'Конструктор курсів'
        # «Розкажіть нам про ваш проєкт» — заявка на послуги Академії
        # (консалтинг, проєктування, обладнання, розробка напоїв, навчання).
        PROJECT = 'project', 'Проєкт для Академії дистиляції'

    source = models.CharField('Звідки', max_length=20, choices=Source.choices,
                              default=Source.ACADEMY)
    name = models.CharField("Ім'я", max_length=200)
    phone = models.CharField('Телефон', max_length=50)
    company = models.CharField('Компанія', max_length=200, blank=True)
    email = models.EmailField('Email', blank=True)
    interest = models.CharField('Що вас цікавить', max_length=300, blank=True)
    # Конструктор пише сюди, що людина обрала й яку програму їй склали;
    # сторінка «Контакти» Центру — опис завдання своїми словами.
    details = models.TextField('Подробиці', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Заявка на консультацію'
        verbose_name_plural = 'Заявки на консультацію'

    def __str__(self):
        return f'{self.name} ({self.phone})'


# Скільки новин у стрічці на сайті Академії. Старші зі стрічки сходять самі,
# але їхні сторінки лишаються: посилання на них могли вже розійтися.
FEED_SIZE = 3


class PostQuerySet(models.QuerySet):
    def published(self):
        """Те, що вже на сайті: опубліковане, і його час настав."""
        return self.filter(status=Post.Status.PUBLISHED, published_at__lte=timezone.now())

    def feed(self):
        """Стрічка на головній Академії — найсвіжіші `FEED_SIZE`."""
        return self.published()[:FEED_SIZE]


class Post(models.Model):
    """Новина Академії дистиляції.

    Пишуть її на Адміністративній платформі (`office/`) у редакторі на кшталт Blogger,
    а не в коді. Текст — HTML, але лише той, що вміє редактор: решту
    відсіює `richtext.clean_html` при кожному збереженні.
    """

    class Status(models.TextChoices):
        DRAFT = 'draft', 'Чернетка'
        PUBLISHED = 'published', 'Опубліковано'

    # Стрічка одна на обидві: рубрика — підпис на картці, а не окремий розділ.
    class Rubric(models.TextChoices):
        ACADEMY = 'academy', 'Академія'
        INDUSTRY = 'industry', 'Галузь'

    title = models.CharField('Назва', max_length=200)
    rubric = models.CharField('Рубрика', max_length=20, choices=Rubric.choices,
                              default=Rubric.ACADEMY,
                              help_text='Про що новина: про саму Академію чи про галузь загалом.')
    slug = models.SlugField('Постійне посилання', max_length=120, unique=True, blank=True,
                            help_text='Латиницею, через дефіс. Порожньо — складеться з назви.')
    cover = models.ImageField('Обкладинка', upload_to='news/', blank=True,
                              help_text='Фото на картці в стрічці. Без нього — перше фото з тексту.')
    summary = models.CharField(
        'Короткий опис', max_length=300, blank=True,
        help_text='Одне-два речення під заголовком на картці в стрічці й на сторінці новини. '
                  'Порожньо — на картку піде початок тексту.')
    body = models.TextField('Текст', blank=True)
    status = models.CharField('Стан', max_length=20, choices=Status.choices, default=Status.DRAFT)
    published_at = models.DateTimeField(
        'Дата публікації', null=True, blank=True,
        help_text='Порожньо — мить публікації. Дата в майбутньому — новина з’явиться тоді.')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                               null=True, blank=True, related_name='posts', verbose_name='Автор')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = PostQuerySet.as_manager()

    class Meta:
        ordering = [models.F('published_at').desc(nulls_first=True), '-pk']
        verbose_name = 'Новина Академії'
        verbose_name_plural = 'Новини Академії'

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        self.body = richtext.clean_html(self.body)
        if not self.slug:
            self.slug = self._free_slug(richtext.slug_from(self.title))
        super().save(*args, **kwargs)

    def _free_slug(self, base):
        slug, n = base, 2
        while Post.objects.filter(slug=slug).exclude(pk=self.pk).exists():
            slug, n = f'{base}-{n}', n + 1
        return slug

    def get_absolute_url(self):
        return reverse('core:news', args=[self.slug])

    @property
    def is_scheduled(self):
        return (self.status == self.Status.PUBLISHED and self.published_at is not None
                and self.published_at > timezone.now())

    @property
    def excerpt(self):
        return self.summary or richtext.excerpt(self.body)

    @property
    def image_url(self):
        """Фото для картки й прев'ю посилання: обкладинка або перше з тексту."""
        if self.cover:
            return self.cover.url
        return richtext.first_image(self.body)
