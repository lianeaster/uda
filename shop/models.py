import re

from django.core.signing import BadSignature, Signer
from django.db import models
from django.db.models.functions import Coalesce
from django.urls import reverse

PAY_SIGNER = Signer(sep='.', salt='shop.order.pay')


class CategoryQuerySet(models.QuerySet):
    def departments(self):
        return self.filter(parent=None)

    def tree(self):
        """Розділ, під ним його категорії, далі наступний розділ — для списків."""
        return self.select_related('parent').order_by(
            Coalesce('parent__position', 'position'), Coalesce('parent__name', 'name'),
            models.F('parent').asc(nulls_first=True), 'position', 'name')


class Category(models.Model):
    """Розділ магазину (обладнання, дріжджі, мерч) або категорія всередині нього.

    Два рівні: без `parent` — розділ, велика плитка вгорі каталогу; з ним —
    категорія (шкарпетки в мерчі), фільтр у своєму розділі. Розділ видно й
    порожнім — із запрошенням запитати менеджера; порожню категорію — ні.
    """

    class Icon(models.TextChoices):
        BAG = 'ic-bag', 'Сумка'
        STILL = 'ic-still', 'Перегінний куб'
        FERMENT = 'ic-ferment', 'Бродіння'
        FLASK = 'ic-flask', 'Колба'
        LAB = 'ic-lab', 'Лабораторія'
        GRAIN = 'ic-grain', 'Зерно'
        CASK = 'ic-cask', 'Бочка'
        BOTANICAL = 'ic-botanical', 'Ботанікали'

    name = models.CharField('Назва', max_length=60, unique=True)
    slug = models.SlugField('Адреса', max_length=60, unique=True,
                            help_text='Латиницею, через дефіс: /academy/shop/?category=<адреса>')
    parent = models.ForeignKey('self', on_delete=models.PROTECT, null=True, blank=True,
                               related_name='children', verbose_name='Розділ',
                               help_text='Порожньо — це сам розділ магазину, як «Обладнання».')
    position = models.PositiveIntegerField('Порядок', default=0,
                                           help_text='Менше — лівіше на сайті.')
    # Решта — лише для розділу; у категорії ці поля нічого не змінюють.
    text = models.CharField('Опис розділу', max_length=200, blank=True,
                            help_text='Лише для розділу: одне речення на плитці.')
    icon = models.CharField('Піктограма розділу', max_length=20, choices=Icon.choices, default=Icon.BAG)
    objects = CategoryQuerySet.as_manager()

    class Meta:
        ordering = ['position', 'name']
        verbose_name = 'Категорія'
        verbose_name_plural = 'Категорії'

    def __str__(self):
        return f'{self.parent.name} › {self.name}' if self.parent_id else self.name

    @property
    def department(self):
        return self.parent if self.parent_id else self


class ProductQuerySet(models.QuerySet):
    def published(self):
        return self.filter(is_published=True)


# Кома між цифрами («0,5 кг») — десяткова, варіантів не розділяє.
OPTION_SEPARATOR = re.compile(r'(?<!\d),|,(?!\d)|[;\n]')


def parse_options(text):
    """«500 г = 480, 10 кг = 7200» → [('500 г', 480), ('10 кг', 7200)].

    Без «= ціна» — None: варіант коштує стільки, скільки товар.
    """
    options = []
    for part in OPTION_SEPARATOR.split(text):
        label, _, price = part.partition('=')
        if label.strip():
            digits = re.sub(r'\s', '', price)
            options.append((label.strip(), int(digits) if digits.isdecimal() else None))
    return options


class Product(models.Model):
    """Товар магазину Академії дистиляції — те, що бачить картка на сайті.

    Товари заводять на платформі (`/shop/products/`), а не в коді: асортимент
    міняється частіше, ніж сайт. На сайт потрапляють лише опубліковані.
    """

    name = models.CharField('Назва', max_length=200)
    slug = models.SlugField('Адреса', max_length=120, unique=True,
                            help_text='Латиницею, через дефіс: /academy/shop/<адреса>/')
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='products', verbose_name='Категорія')
    summary = models.CharField('Коротко', max_length=300,
                               help_text='Одне-два речення для картки в каталозі.')
    description = models.TextField('Опис', blank=True,
                                   help_text='Абзаци — через порожній рядок.')
    # Порожня ціна — не помилка: товар уже можна показати, а ціну назве менеджер.
    price = models.PositiveIntegerField('Ціна, грн', null=True, blank=True,
                                        help_text='Порожньо — на сайті «Ціну уточнить менеджер». Якщо ціна є '
                                                  'в кожного варіанта, сюди сама стане найменша.')
    option_name = models.CharField('Що обирає покупець', max_length=40, default='Розмір',
                                   help_text='Назва вибору: «Розмір», «Фасування», «Об\'єм», «Модель».')
    sizes = models.CharField('Варіанти', max_length=300, blank=True,
                             help_text='Через кому з пробілом: «36–40, 41–45» або з цінами — «500 г = 480, '
                                       '10 кг = 7200». Порожньо — нічого не питаємо.')
    specs = models.TextField('Характеристики', blank=True,
                             help_text='Кожна з нового рядка: «Матеріал: харчова сталь AISI 304».')
    image = models.ImageField('Головне фото', upload_to='shop/')
    in_stock = models.BooleanField('Є в наявності', default=True,
                                   help_text='Без позначки товар видно, але замовити його не можна.')
    is_published = models.BooleanField('Опубліковано', default=False)
    position = models.PositiveIntegerField('Порядок', default=0,
                                           help_text='Менше — вище в каталозі.')
    created_at = models.DateTimeField(auto_now_add=True)

    objects = ProductQuerySet.as_manager()

    class Meta:
        ordering = ['position', '-pk']
        verbose_name = 'Товар'
        verbose_name_plural = 'Товари'

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse('shop:product', args=[self.slug])

    @property
    def options(self):
        """Варіанти з ціною кожного: своя або загальна ціна товару."""
        return [(label, self.price if price is None else price)
                for label, price in parse_options(self.sizes)]

    @property
    def size_list(self):
        return [label for label, _price in self.options]

    def price_for(self, size=''):
        return dict(self.options).get(size, self.price)

    @property
    def has_price_range(self):
        """Варіанти коштують по-різному — на картці «від …»."""
        return len({price for _label, price in self.options}) > 1

    @property
    def price_from(self):
        prices = [price for _label, price in self.options if price is not None]
        return min(prices) if prices else self.price

    @property
    def spec_list(self):
        """[(назва, значення)]; рядок без двокрапки — значення без назви."""
        rows = []
        for line in self.specs.splitlines():
            name, colon, value = line.partition(':')
            if line.strip():
                rows.append((name.strip(), value.strip()) if colon else ('', line.strip()))
        return rows

    @property
    def paragraphs(self):
        return [p.strip() for p in self.description.split('\n\n') if p.strip()]

    @property
    def gallery(self):
        """Головне фото першим, далі додаткові — як їх гортає картка товару."""
        return [self.image, *(photo.image for photo in self.photos.all())]


class ProductPhoto(models.Model):
    """Додаткове фото товару: на людині, зблизька, в упаковці."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='photos',
                                verbose_name='Товар')
    image = models.ImageField('Фото', upload_to='shop/')
    position = models.PositiveIntegerField('Порядок', default=0)

    class Meta:
        ordering = ['position', 'pk']
        verbose_name = 'Фото товару'
        verbose_name_plural = 'Фото товару'

    def __str__(self):
        return f'{self.product} · фото {self.pk}'


class Order(models.Model):
    """Замовлення з сайту. Оплата лише через WayForPay (`shop.wayforpay`):
    одразу після оформлення або за посиланням від менеджера (`pay_token`),
    коли суму треба спершу погодити. Щойно гроші надійшли, замовлення саме
    стає «Оплаченим» і їде до клієнта.

    Рядки замовлення зберігають назву й ціну на момент замовлення — товар
    потім можуть перейменувати, переоцінити чи прибрати з каталогу.
    """

    class Status(models.TextChoices):
        NEW = 'new', 'Нове'
        CONFIRMED = 'confirmed', 'Підтверджене'
        PAID = 'paid', 'Оплачене'
        SENT = 'sent', 'Відправлене'
        DONE = 'done', 'Виконане'
        CANCELLED = 'cancelled', 'Скасоване'

    class Delivery(models.TextChoices):
        NOVA_POSHTA = 'nova_poshta', 'Нова пошта'
        PICKUP = 'pickup', 'Заберу в Академії'
        # Куб чи мішок дріжджів у поштомат не поїде: перевізника, термін і
        # вартість погоджує менеджер.
        AGREED = 'agreed', 'Погодити з менеджером'

    name = models.CharField("Ім'я", max_length=200)
    phone = models.CharField('Телефон', max_length=50)
    email = models.EmailField('Email', blank=True)
    delivery = models.CharField('Доставка', max_length=20, choices=Delivery.choices,
                                default=Delivery.NOVA_POSHTA)
    # Нова пошта: назви — для людей, Ref — ідентифікатори з API Нової пошти,
    # за ними згодом можна буде створити накладну. Ref порожній, якщо місто
    # чи відділення вписали руками (API не відповів або без скрипта).
    np_city = models.CharField('Місто', max_length=200, blank=True)
    np_city_ref = models.CharField(max_length=36, blank=True)
    np_warehouse = models.CharField('Відділення чи поштомат', max_length=300, blank=True)
    np_warehouse_ref = models.CharField(max_length=36, blank=True)
    comment = models.TextField('Коментар', blank=True)
    # Сума на момент замовлення; порожньо, якщо в замовленні є товар без ціни.
    total = models.PositiveIntegerField('Сума, грн', null=True, blank=True)
    status = models.CharField('Статус', max_length=20, choices=Status.choices, default=Status.NEW)
    # Оплата карткою: останній номер платежу в WayForPay, його статус
    # (Approved, Declined, Pending…) і коли гроші надійшли. Порожньо — карткою
    # не платили.
    payment_reference = models.CharField('Платіж WayForPay', max_length=60, blank=True)
    payment_status = models.CharField('Статус платежу', max_length=30, blank=True)
    paid_at = models.DateTimeField('Оплачено карткою', null=True, blank=True)
    manager_note = models.TextField('Нотатка менеджера', blank=True,
                                    help_text='Видно лише на платформі: як оплатили, номер ТТН тощо.')
    created_at = models.DateTimeField('Створено', auto_now_add=True)
    updated_at = models.DateTimeField('Змінено', auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Замовлення'
        verbose_name_plural = 'Замовлення'

    def __str__(self):
        return f'Замовлення №{self.pk} — {self.name}'

    @property
    def is_open(self):
        return self.status in {self.Status.NEW, self.Status.CONFIRMED, self.Status.PAID}

    @property
    def is_paid(self):
        """Гроші надійшли — або менеджер сам поставив статус після оплати."""
        return bool(self.paid_at) or self.status in {self.Status.PAID, self.Status.SENT, self.Status.DONE}

    @property
    def pay_token(self):
        """Підписаний номер для посилання на оплату: чужого замовлення не вгадати."""
        return PAY_SIGNER.sign(self.pk)

    @classmethod
    def by_pay_token(cls, token):
        try:
            return cls.objects.filter(pk=PAY_SIGNER.unsign(token)).first()
        except BadSignature:
            return None

    @property
    def payable_online(self):
        """Чи можна заплатити карткою: є сума, ще не оплачено, не скасовано."""
        return (bool(self.total) and not self.paid_at
                and self.status in {self.Status.NEW, self.Status.CONFIRMED})

    @property
    def payment_pending(self):
        from .wayforpay import PENDING
        return not self.paid_at and self.payment_status in PENDING

    @property
    def item_count(self):
        return sum(item.quantity for item in self.items.all())


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='order_items')
    name = models.CharField('Товар', max_length=200)
    size = models.CharField('Варіант', max_length=40, blank=True)
    quantity = models.PositiveSmallIntegerField('Кількість', default=1)
    price = models.PositiveIntegerField('Ціна, грн', null=True, blank=True)

    class Meta:
        ordering = ['pk']
        verbose_name = 'Рядок замовлення'
        verbose_name_plural = 'Рядки замовлення'

    def __str__(self):
        return f'{self.name} × {self.quantity}'

    @property
    def subtotal(self):
        return None if self.price is None else self.price * self.quantity
