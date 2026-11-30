"""Магазин мерча на сайті Академії дистиляції: каталог, картка товару, кошик.

Онлайн-оплати поки немає. Замовлення — це заявка з кошиком: вона лягає на
платформу (`/shop/`), менеджер дзвонить і підтверджує, людина платить за
IBAN на рахунок ФОП (`shop.content`), і після оплати замовлення їде. Хто не хоче заповнювати форму, може
подзвонити або надіслати кошик листом — обидва шляхи стоять поруч із формою.
"""

from urllib.parse import quote

from django.contrib import messages
from django.db import transaction
from django.db.models import Case, Count, Q, When
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from core.content import CONTACTS

from .cart import Cart
from . import content, novaposhta
from .forms import AddToCartForm, CatalogFilterForm, OrderForm
from .models import Category, Order, OrderItem, Product

SHOP_TITLE = 'Мерч Академії'
LAST_ORDER_KEY = 'shop_last_order'

# Як іде замовлення — однаково на сторінці каталогу й у кошику.
STEPS = [
    {'icon': 'ic-checklist', 'title': 'Оформіть замовлення',
     'text': 'Кошик, ім\'я, телефон і відділення Нової пошти — без реєстрації й без оплати на сайті.'},
    {'icon': 'ic-phone', 'title': 'Менеджер зателефонує',
     'text': 'У робочий час підтвердимо наявність, розмір і суму замовлення.'},
    {'icon': 'ic-ledger', 'title': 'Оплата за IBAN',
     'text': 'Переказ на рахунок ФОП з будь-якого банку; у призначенні — номер замовлення.'},
    {'icon': 'ic-bag', 'title': 'Отримайте',
     'text': f'Відправимо Новою поштою протягом {content.SHIP_WITHIN_DAYS} робочих днів після оплати '
             'або заберете в Академії.'},
]


def payment_context():
    """Як платити — для блоку «Оплата й доставка» на всіх сторінках магазину."""
    return {'payment_points': content.PAYMENT_POINTS}


def mail_order_link(lines):
    """mailto: на пошту Академії з кошиком у листі — для тих, хто не любить форм."""
    address = CONTACTS['emails']['distillation']['address']
    body = ['Добрий день! Хочу замовити:', '']
    for line in lines:
        size = f', розмір {line.size}' if line.size else ''
        body.append(f'— {line.product.name}{size} × {line.quantity}')
    body += ['', "Ім'я:", 'Телефон:', 'Місто й відділення Нової пошти:']
    return f'mailto:{address}?subject={quote("Замовлення мерчу")}&body={quote(chr(10).join(body))}'


def _with(params, **changes):
    """Рядок запиту з поточних фільтрів зі зміненими полями (None — прибрати)."""
    query = params.copy()
    for name, value in changes.items():
        query.pop(name, None)
        if value:
            query[name] = value
    return '?' + query.urlencode() if query else '?'


class CatalogView(View):
    """Каталог: категорії — посиланнями, решта фільтрів і сортування — формою.

    Усе в адресі (`?category=…&sort=cheap&stock=1`), тож відфільтрованим
    каталогом можна поділитися. Показуються лише категорії, у яких є
    опубліковані товари: порожній фільтр нічого б не знайшов.
    """

    template_name = 'shop/catalog.html'

    def get(self, request):
        form = CatalogFilterForm(request.GET)
        published = Product.objects.published()
        products = form.apply(published.select_related('category'))
        current = form.cleaned_data.get('category') or ''
        params = request.GET.copy()
        categories = Category.objects.annotate(
            published=Count('products', filter=Q(products__is_published=True))).filter(published__gt=0)
        return render(request, self.template_name, {
            'page_title': f'{SHOP_TITLE} — Українська Академія Дистиляції',
            'page_description': 'Мерч Української Академії Дистиляції для своїх: '
                                'замовлення через сайт, телефоном або листом.',
            'products': products,
            'total': published.count(),
            'form': form,
            'categories': [
                {'name': 'Усі', 'url': _with(params, category=None), 'active': not current,
                 'count': published.count()},
                *({'name': c.name, 'url': _with(params, category=c.slug),
                   'active': c.slug == current, 'count': c.published} for c in categories),
            ],
            'steps': STEPS,
            **payment_context(),
        })


class ProductView(View):
    template_name = 'shop/product.html'

    def _product(self, slug):
        return get_object_or_404(Product.objects.published().prefetch_related('photos'), slug=slug)

    def _render(self, request, product, form):
        # Спершу з тієї ж категорії, далі — решта мерчу.
        others = (Product.objects.published().exclude(pk=product.pk).select_related('category')
                  .order_by(Case(When(category=product.category_id, then=0), default=1), 'position'))[:4]
        return render(request, self.template_name, {
            'page_title': f'{product.name} — {SHOP_TITLE}',
            'page_description': product.summary,
            # Прев'ю посилання на товар — його фото, а не загальна картинка Академії.
            'page_image': product.image.url,
            'product': product,
            'form': form,
            'others': others,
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
            'steps': STEPS,
            'mail_link': mail_order_link(lines),
            **payment_context(),
            **extra,
        })

    def get(self, request):
        order, payment = None, {}
        if 'done' in request.GET:
            # Номер і реквізити показуємо лише тому, хто це замовлення щойно зробив.
            order = Order.objects.filter(pk=request.session.get(LAST_ORDER_KEY)).first()
            if order:
                payment = {'payee': content.PAYEE if content.has_payee() else None,
                           'purpose': content.purpose(order),
                           'pay_within': content.PAY_WITHIN_DAYS}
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
        return redirect(reverse('shop:cart') + '?done=1')


def nova_poshta_cities(request):
    """Підказки міста у формі замовлення: ?q=Льв."""
    found, ok = novaposhta.cities(request.GET.get('q', ''))
    return JsonResponse({'ok': ok, 'items': found})


def nova_poshta_warehouses(request):
    """Відділення й поштомати міста: ?city=<Ref>&q=12."""
    found, ok = novaposhta.warehouses(request.GET.get('city', ''), request.GET.get('q', ''))
    return JsonResponse({'ok': ok, 'items': found})
