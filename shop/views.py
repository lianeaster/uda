"""Магазин мерча на сайті Академії дистиляції: каталог, картка товару, кошик.

Онлайн-оплати поки немає. Замовлення — це заявка з кошиком: вона лягає на
платформу (`/shop/`), а менеджер зв'язується з людиною так, як вона попросила,
і домовляється про оплату й доставку. Хто не хоче заповнювати форму, може
подзвонити або надіслати кошик листом — обидва шляхи стоять поруч із формою.
"""

from urllib.parse import quote

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from core.content import CONTACTS

from .cart import Cart
from .forms import AddToCartForm, OrderForm
from .models import Order, OrderItem, Product

SHOP_TITLE = 'Мерч Академії'
LAST_ORDER_KEY = 'shop_last_order'

# Як іде замовлення — однаково на сторінці каталогу й у кошику.
STEPS = [
    {'icon': 'ic-bag', 'title': 'Оберіть',
     'text': 'Додайте в кошик потрібне: розмір, кількість — і скільки пар на подарунок.'},
    {'icon': 'ic-card', 'title': 'Залиште контакти',
     'text': 'Ім\'я, телефон і як вам зручніше: дзвінок, Viber, Telegram чи лист.'},
    {'icon': 'ic-people', 'title': 'Менеджер підтвердить',
     'text': 'Зв\'яжемося в робочий час, підтвердимо наявність і домовимося про оплату й доставку.'},
]


def mail_order_link(lines):
    """mailto: на пошту Академії з кошиком у листі — для тих, хто не любить форм."""
    address = CONTACTS['emails']['distillation']['address']
    body = ['Добрий день! Хочу замовити:', '']
    for line in lines:
        size = f', розмір {line.size}' if line.size else ''
        body.append(f'— {line.product.name}{size} × {line.quantity}')
    body += ['', "Ім'я:", 'Телефон:', 'Доставка (місто й відділення Нової пошти):']
    return f'mailto:{address}?subject={quote("Замовлення мерчу")}&body={quote(chr(10).join(body))}'


class CatalogView(View):
    template_name = 'shop/catalog.html'

    def get(self, request):
        return render(request, self.template_name, {
            'page_title': f'{SHOP_TITLE} — Українська Академія Дистиляції',
            'page_description': 'Мерч Української Академії Дистиляції для своїх: '
                                'замовлення через сайт, телефоном або листом.',
            'products': Product.objects.published(),
            'steps': STEPS,
        })


class ProductView(View):
    template_name = 'shop/product.html'

    def _product(self, slug):
        return get_object_or_404(Product.objects.published().prefetch_related('photos'), slug=slug)

    def _render(self, request, product, form):
        others = Product.objects.published().exclude(pk=product.pk)[:3]
        return render(request, self.template_name, {
            'page_title': f'{product.name} — {SHOP_TITLE}',
            'page_description': product.summary,
            # Прев'ю посилання на товар — його фото, а не загальна картинка Академії.
            'page_image': product.image.url,
            'product': product,
            'form': form,
            'others': others,
            'mail_link': mail_order_link([]),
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
            **extra,
        })

    def get(self, request):
        order = None
        if 'done' in request.GET:
            # Номер показуємо лише тому, хто це замовлення щойно зробив.
            order = Order.objects.filter(pk=request.session.get(LAST_ORDER_KEY)).first()
        return self._render(request, OrderForm(), order=order)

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
