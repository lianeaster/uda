"""Магазин на сайті Академії дистиляції — обладнання, дріжджі, мерч: каталог, картка товару, кошик.

Замовлення лягає на платформу (`/shop/`). Далі два шляхи: оплатити карткою
одразу через WayForPay (`shop.wayforpay`, коли ключі задано) — замовлення
стає «Оплаченим» само; або чекати дзвінка менеджера й платити за IBAN на
рахунок ФОП (`shop.content`). Хто не хоче заповнювати форму, може подзвонити
або надіслати кошик листом — обидва шляхи стоять поруч із формою.
"""

import json
import logging

from urllib.parse import quote

from django.contrib import messages
from django.db import transaction
from django.db.models import Case, Count, Q, When
from django.http import HttpResponseBadRequest, JsonResponse, QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.content import CONTACTS

from .cart import Cart
from . import content, novaposhta, wayforpay
from .forms import AddToCartForm, CatalogFilterForm, OrderForm
from .models import Category, Order, OrderItem, Product

log = logging.getLogger(__name__)

SHOP_TITLE = 'Магазин Академії'
LAST_ORDER_KEY = 'shop_last_order'

# Як іде замовлення — однаково на сторінці каталогу й у кошику.
STEPS_ONLINE = [
    {'icon': 'ic-checklist', 'title': 'Оформіть замовлення',
     'text': 'Кошик, ім\'я, телефон і відділення Нової пошти — без реєстрації.'},
    {'icon': 'ic-ledger', 'title': 'Оплатіть',
     'text': 'Карткою, Apple Pay чи Google Pay одразу на сайті — або за IBAN після дзвінка менеджера.'},
    {'icon': 'ic-phone', 'title': 'Підтвердимо',
     'text': 'Оплату карткою бачимо одразу; якщо щось уточнити — зателефонуємо в робочий час.'},
    {'icon': 'ic-bag', 'title': 'Отримайте',
     'text': f'Відправимо Новою поштою протягом {content.SHIP_WITHIN_DAYS} робочих днів після оплати '
             'або заберете в Академії.'},
]

STEPS = [
    {'icon': 'ic-checklist', 'title': 'Оформіть замовлення',
     'text': 'Кошик, ім\'я, телефон і відділення Нової пошти — без реєстрації й без оплати на сайті.'},
    {'icon': 'ic-phone', 'title': 'Менеджер зателефонує',
     'text': 'У робочий час підтвердимо наявність і суму замовлення.'},
    {'icon': 'ic-ledger', 'title': 'Оплата за IBAN',
     'text': 'Переказ на рахунок ФОП з будь-якого банку; у призначенні — номер замовлення.'},
    {'icon': 'ic-bag', 'title': 'Отримайте',
     'text': f'Відправимо Новою поштою протягом {content.SHIP_WITHIN_DAYS} робочих днів після оплати '
             'або заберете в Академії.'},
]


def payment_context():
    """Як платити — для блоку «Оплата й доставка» на всіх сторінках магазину."""
    online = wayforpay.enabled()
    return {
        'online_payment': online,
        'payment_points': content.PAYMENT_POINTS_ONLINE if online else content.PAYMENT_POINTS,
        'steps': STEPS_ONLINE if online else STEPS,
    }


def last_order(request):
    """Замовлення, яке цей відвідувач щойно зробив, — лише його номер і оплату показуємо."""
    return Order.objects.filter(pk=request.session.get(LAST_ORDER_KEY)).first()


def mail_order_link(lines):
    """mailto: на пошту Академії з кошиком у листі — для тих, хто не любить форм."""
    address = CONTACTS['emails']['distillation']['address']
    body = ['Добрий день! Хочу замовити:', '']
    for line in lines:
        size = f', {line.size}' if line.size else ''
        body.append(f'— {line.product.name}{size} × {line.quantity}')
    body += ['', "Ім'я:", 'Телефон:', 'Місто й відділення Нової пошти:']
    return f'mailto:{address}?subject={quote("Замовлення з магазину")}&body={quote(chr(10).join(body))}'


def _with(params, **changes):
    """Рядок запиту з поточних фільтрів зі зміненими полями (None — прибрати)."""
    query = params.copy()
    for name, value in changes.items():
        query.pop(name, None)
        if value:
            query[name] = value
    return '?' + query.urlencode() if query else '?'


class CatalogView(View):
    """Каталог: розділи — плитками, категорії обраного розділу — посиланнями,
    решта фільтрів і сортування — формою.

    Усе в адресі (`?category=…&sort=cheap&stock=1`), тож відфільтрованим
    каталогом можна поділитися; `category` — і розділ, і категорія в ньому.
    Розділи видно завжди (у порожньому — «запитайте менеджера»), категорії —
    лише з опублікованими товарами: порожній фільтр нічого б не знайшов.
    """

    template_name = 'shop/catalog.html'

    def get(self, request):
        form = CatalogFilterForm(request.GET)
        published = Product.objects.published()
        products = form.apply(published.select_related('category'))
        params = request.GET.copy()
        slug = form.cleaned_data.get('category') or ''
        category = Category.objects.select_related('parent').filter(slug=slug).first()
        department = category.department if category else None

        # Скільки товарів у кожній категорії; у розділу — свої плюс його категорій.
        rows = list(Category.objects.annotate(
            own=Count('products', filter=Q(products__is_published=True))))
        counts = {c.pk: c.own + sum(k.own for k in rows if k.parent_id == c.pk) for c in rows}
        inside = [c for c in rows if department and c.parent_id == department.pk and counts[c.pk]]
        if slug:
            total = counts.get(category.pk, 0) if category else 0
        else:
            total = published.count()
        title = f'{category.name} — {SHOP_TITLE}' if category else SHOP_TITLE
        return render(request, self.template_name, {
            'page_title': f'{title} — Українська Академія Дистиляції',
            'page_description': (department and department.text)
                                or 'Обладнання для дистиляції, дріжджі та мерч Української Академії Дистиляції.',
            'products': products,
            'total': total,
            'form': form,
            'category': category,
            'department': department,
            'reset_url': _with(QueryDict(), category=slug),
            'departments': [
                {'name': c.name, 'text': c.text, 'icon': c.icon, 'count': counts[c.pk],
                 'url': _with(QueryDict(), category=c.slug), 'active': c == department}
                for c in rows if c.parent_id is None],
            'categories': [
                {'name': 'Усі', 'url': _with(params, category=department.slug),
                 'active': category == department, 'count': counts[department.pk]},
                *({'name': c.name, 'url': _with(params, category=c.slug),
                   'active': c == category, 'count': counts[c.pk]} for c in inside),
            ] if inside else [],
            'mail_link': mail_order_link([]),
            **payment_context(),
        })


class ProductView(View):
    template_name = 'shop/product.html'

    def _product(self, slug):
        return get_object_or_404(Product.objects.published().select_related('category__parent').prefetch_related('photos'), slug=slug)

    def _render(self, request, product, form):
        # З того самого розділу, спершу з тієї ж категорії: до дріжджів — дріжджі, а не шкарпетки.
        others = (Product.objects.published().exclude(pk=product.pk).select_related('category')
                  .order_by(Case(When(category=product.category_id, then=0), default=1), 'position'))
        if product.category:
            department = product.category.department
            others = others.filter(Q(category=department) | Q(category__parent=department))
        return render(request, self.template_name, {
            'page_title': f'{product.name} — {SHOP_TITLE}',
            'page_description': product.summary,
            # Прев'ю посилання на товар — його фото, а не загальна картинка Академії.
            'page_image': product.image.url,
            'product': product,
            'form': form,
            'others': others[:4],
            'options': [{'tag': radio.tag(), 'label': label, 'price': price} for radio, (label, price)
                        in zip(form['size'] if 'size' in form.fields else [], product.options)],
            'mail_link': mail_order_link([]),
            **payment_context(),
        })

    def get(self, request, slug):
        product = self._product(slug)
        return self._render(request, product, AddToCartForm(product=product))

    def post(self, request, slug):
        product = self._product(slug)
        form = AddToCartForm(request.POST, product=product)
        if not form.is_valid():
            return self._render(request, product, form)
        Cart(request).add(product, form.cleaned_data.get('size', ''), form.cleaned_data['quantity'])
        messages.success(request, f'«{product.name}» — у кошику.')
        return redirect('shop:cart')


class CartView(View):
    """Кошик і форма замовлення на одній сторінці: менше кроків до заявки."""

    template_name = 'shop/cart.html'

    def _render(self, request, form, **extra):
        cart = Cart(request)
        lines = cart.lines()
        return render(request, self.template_name, {
            'page_title': f'Кошик — {SHOP_TITLE}',
            'lines': lines,
            'total': cart.total(lines),
            'form': form,
            'mail_link': mail_order_link(lines),
            **payment_context(),
            **extra,
        })

    def get(self, request):
        order, payment = None, {}
        if 'done' in request.GET:
            # Номер і реквізити показуємо лише тому, хто це замовлення щойно зробив.
            order = last_order(request)
            if order:
                payment = {'payee': content.PAYEE if content.has_payee() else None,
                           'purpose': content.purpose(order),
                           'pay_within': content.PAY_WITHIN_DAYS,
                           'delivery_cost': content.delivery_cost(order),
                           'shipping_note': content.shipping_note(order)}
        return self._render(request, OrderForm(), order=order, **payment)

    def post(self, request):
        """Зміна кількості чи «Прибрати» — ті самі рядки, без окремих адрес."""
        cart = Cart(request)
        for key in request.POST.getlist('key'):
            if 'remove' in request.POST and request.POST['remove'] == key:
                cart.update(key, 0)
                continue
            try:
                cart.update(key, int(request.POST.get(f'qty-{key}', '')))
            except ValueError:
                pass
        return redirect('shop:cart')


class CheckoutView(View):
    def post(self, request):
        cart = Cart(request)
        lines = cart.lines()
        form = OrderForm(request.POST)
        if not lines:
            messages.error(request, 'Кошик порожній — спершу оберіть товар.')
            return redirect('shop:catalog')
        if not form.is_valid():
            return CartView()._render(request, form)
        with transaction.atomic():
            order = form.save(commit=False)
            order.total = cart.total(lines)
            order.save()
            OrderItem.objects.bulk_create([
                OrderItem(order=order, product=line.product, name=line.product.name,
                          size=line.size, quantity=line.quantity, price=line.price)
                for line in lines
            ])
        cart.clear()
        request.session[LAST_ORDER_KEY] = order.pk
        # Редирект, а не сторінка у відповідь: оновлення подяки не має
        # надсилати замовлення вдруге.
        if request.POST.get('pay') == 'card' and wayforpay.enabled() and order.payable_online:
            return redirect('shop:pay')
        return redirect(reverse('shop:cart') + '?done=1')


class PayView(View):
    """Перехід на оплату карткою: форма з підписаними полями, яку скрипт сам
    надсилає на WayForPay. Без скрипта — кнопка «Перейти до оплати».

    Кожен перехід — новий номер платежу: після відмови банку людина
    повертається на подяку й може спробувати ще раз.
    """

    def get(self, request):
        order = last_order(request)
        if not (order and wayforpay.enabled() and order.payable_online):
            return redirect(reverse('shop:cart') + '?done=1' if order else 'shop:catalog')
        reference = wayforpay.new_reference(order)
        order.payment_reference = reference
        order.save(update_fields=['payment_reference', 'updated_at'])
        return render(request, 'shop/pay.html', {
            'page_title': f'Оплата замовлення №{order.pk} — {SHOP_TITLE}',
            'order': order,
            'pay_url': wayforpay.PAY_URL,
            'fields': wayforpay.purchase_fields(
                order, reference, request.build_absolute_uri(reverse('payment_callback'))),
        })


def _callback_data(request):
    """Тіло колбека — JSON. Деякі шлюзи шлють його як form-data з JSON у ключі."""
    for raw in (request.body, *request.POST.keys()):
        try:
            data = json.loads(raw, parse_float=str)
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            return data
    return None


@csrf_exempt
@require_POST
def payment_callback(request):
    """serviceUrl: WayForPay повідомляє результат платежу. Лише тут гроші
    стають «Оплаченим» замовленням — і лише з правильним підписом."""
    data = _callback_data(request)
    if not data or not wayforpay.verify(data):
        log.warning('WayForPay: колбек без правильного підпису: %s', (data or {}).get('orderReference'))
        return HttpResponseBadRequest('bad signature')
    reference = data.get('orderReference', '')
    order = Order.objects.filter(pk=wayforpay.order_pk(reference)).first()
    if order is None:
        # Замовлення видалили (пробне) — однаково підтверджуємо, щоб не слали повторно.
        log.warning('WayForPay: платіж %s (%s) без замовлення', reference, data.get('transactionStatus'))
    else:
        wayforpay.apply(order, data)
        log.info('WayForPay: замовлення №%s — %s', order.pk, data.get('transactionStatus'))
    return JsonResponse(wayforpay.accept(reference))


@csrf_exempt
def payment_return(request, outcome):
    """approvedUrl / declinedUrl: сюди WayForPay повертає людину після оплати.

    Статус беремо не з адреси, а з бази (його пише колбек) або питаємо
    WayForPay сам, якщо колбек ще в дорозі. Потім — на сторінку подяки.
    """
    if request.method == 'POST':
        # З чужого сайту POST приходить без нашої сесійної куки; GET-редирект її поверне.
        return redirect(request.path)
    order = last_order(request)
    if order is None:
        messages.info(request, 'Результат оплати надійде менеджеру — він зв\'яжеться з вами.')
        return redirect('shop:catalog')
    if not order.paid_at and order.payment_reference:
        try:
            wayforpay.apply(order, wayforpay.check_status(order.payment_reference))
        except wayforpay.Unavailable as error:
            log.warning('WayForPay: статус платежу %s не отримали: %s', order.payment_reference, error)
    if order.paid_at:
        messages.success(request, f'Оплату отримано — дякуємо! Замовлення №{order.pk} оплачене.')
    elif order.payment_pending or outcome == 'success':
        messages.info(request, 'Платіж обробляється. Щойно банк підтвердить його, замовлення стане оплаченим.')
    else:
        messages.error(request, 'Оплата не пройшла. Спробуйте ще раз або оплатіть за IBAN після дзвінка менеджера.')
    return redirect(reverse('shop:cart') + '?done=1')


def nova_poshta_cities(request):
    """Підказки міста у формі замовлення: ?q=Льв."""
    found, ok = novaposhta.cities(request.GET.get('q', ''))
    return JsonResponse({'ok': ok, 'items': found})


def nova_poshta_warehouses(request):
    """Відділення й поштомати міста: ?city=<Ref>&q=12."""
    found, ok = novaposhta.warehouses(request.GET.get('city', ''), request.GET.get('q', ''))
    return JsonResponse({'ok': ok, 'items': found})
