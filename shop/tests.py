import io
import json
import shutil
import tempfile
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from accounts.models import User
from office.testing import login_to_office
from schedule.templatetags.pricing import uah

from . import content, novaposhta, wayforpay
from .models import Category, Order, OrderItem, Product

MEDIA = tempfile.mkdtemp()


def photo(name='photo.jpg'):
    buffer = io.BytesIO()
    Image.new('RGB', (8, 8), '#f0a040').save(buffer, 'JPEG')
    return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/jpeg')


@override_settings(MEDIA_ROOT=MEDIA)
class ShopTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.socks = Product.objects.get(slug='shkarpetky-lyudy-svoi')
        cls.merch = Category.objects.get(slug='merch')
        cls.yeast = Category.objects.get(slug='yeast')
        cls.clothes = Category.objects.create(name='Одяг', slug='clothes', parent=cls.merch)
        cls.shirt = Product.objects.create(
            name='Футболка', slug='futbolka', summary='Бавовна', price=650, category=cls.clothes,
            sizes='S, M, L', image=photo(), is_published=True)
        cls.hidden = Product.objects.create(
            name='Келих', slug='kelykh', summary='Скоро', price=300, image=photo())
        cls.manager = User.objects.create_user('manager', password='pw', roles=[User.Role.MANAGER])
        cls.teacher = User.objects.create_user('teacher', password='pw', roles=[User.Role.TEACHER])

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def add(self, product, **data):
        return self.client.post(reverse('shop:product', args=[product.slug]), {'quantity': 1, **data})

    def checkout(self, **data):
        return self.client.post(reverse('shop:checkout'), {
            'name': 'Олена', 'phone': '+380671112233',
            'delivery': 'nova_poshta', 'np_city': 'Львів', 'np_city_ref': 'city-ref',
            'np_warehouse': 'Відділення №12', 'np_warehouse_ref': 'wh-ref', 'consent': 'on', **data})

    def test_first_product_is_the_socks(self):
        self.assertTrue(self.socks.is_published)
        self.assertTrue(self.socks.image.name.startswith('shop/'))
        self.assertEqual((self.socks.price, self.socks.category.name), (150, 'Шкарпетки'))

    def catalog(self, **params):
        response = self.client.get(reverse('shop:catalog'), params)
        return [p.slug for p in response.context['products']]

    def test_catalog_filters_by_category_stock_and_price(self):
        self.assertEqual(self.catalog(category='clothes'), ['futbolka'])
        self.assertEqual(self.catalog(category='socks'), [self.socks.slug])
        self.assertEqual(self.catalog(price_max=200), [self.socks.slug])
        self.assertEqual(self.catalog(price_min=200), ['futbolka'])
        Product.objects.filter(pk=self.shirt.pk).update(in_stock=False)
        self.assertEqual(self.catalog(stock='on'), [self.socks.slug])
        # Хибне значення фільтра просто не застосовується.
        self.assertEqual(len(self.catalog(price_min='багато')), 2)

    def test_catalog_sorts_by_price_with_unpriced_last(self):
        Product.objects.create(name='Кепка', slug='kepka', summary='-', image=photo(), is_published=True)
        self.assertEqual(self.catalog(sort='cheap'), [self.socks.slug, 'futbolka', 'kepka'])
        self.assertEqual(self.catalog(sort='dear'), ['futbolka', self.socks.slug, 'kepka'])

    def test_empty_categories_are_not_offered(self):
        Category.objects.create(name='Посуд', slug='tableware', parent=self.merch)
        page = self.client.get(reverse('shop:catalog'), {'category': 'merch'}).content.decode()
        self.assertIn('?category=clothes', page)
        self.assertNotIn('?category=tableware', page)

    def test_departments_hold_their_categories(self):
        self.assertEqual(self.socks.category.parent, self.merch)
        self.assertEqual(set(self.catalog(category='merch')), {self.socks.slug, 'futbolka'})
        response = self.client.get(reverse('shop:catalog'))
        self.assertEqual([(d['name'], d['count']) for d in response.context['departments']],
                         [('Обладнання', 0), ('Дріжджі', 0), ('Мерч', 2)])
        self.assertNotContains(response, 'Підберемо під запит')

    def test_unknown_category_shows_the_whole_shop(self):
        response = self.client.get(reverse('shop:catalog'), {'category': 'obladnannya'})
        self.assertRedirects(response, reverse('shop:catalog'))

    def test_empty_department_asks_to_call(self):
        response = self.client.get(reverse('shop:catalog'), {'category': 'equipment'})
        self.assertContains(response, 'Підберемо під запит')
        self.assertContains(response, 'tel:')

    def yeast_product(self, **fields):
        return Product.objects.create(**{
            'name': 'Дріжджі для віскі', 'slug': 'yeast', 'summary': '-', 'price': 90, 'category': self.yeast,
            'option_name': 'Фасування', 'sizes': '0,5 кг = 480, 10 кг = 7 200', 'specs': 'Температура: 28–32 °C',
            'image': photo(), 'is_published': True, **fields})

    def test_options_have_their_own_prices(self):
        yeast = self.yeast_product()
        self.assertEqual(yeast.options, [('0,5 кг', 480), ('10 кг', 7200)])
        page = self.client.get(yeast.get_absolute_url())
        self.assertContains(page, 'Фасування')
        self.assertContains(page, 'від 480 ₴')
        self.assertContains(page, '<dt>Температура</dt><dd>28–32 °C</dd>', html=True)
        self.add(yeast, size='10 кг', quantity=2)
        self.checkout()
        order = Order.objects.get()
        self.assertEqual((order.total, order.items.get().price), (14400, 7200))

    def test_removed_option_drops_out_of_the_cart(self):
        yeast = self.yeast_product()
        self.add(yeast, size='10 кг')
        Product.objects.filter(pk=yeast.pk).update(sizes='0,5 кг = 480')
        self.assertContains(self.client.get(reverse('shop:cart')), 'У кошику поки порожньо')

    def test_bulky_goods_go_with_agreed_delivery(self):
        self.add(self.socks)
        self.checkout(delivery='agreed')
        order = Order.objects.get()
        self.assertEqual((order.delivery, order.np_city), ('agreed', ''))
        self.assertIn('погодить менеджер', content.shipping_note(order))

    @override_settings(NOVA_POSHTA_ONLINE=True)
    def test_nova_poshta_suggestions_are_cached(self):
        cache.clear()
        answer = [{'Ref': 'r1', 'Description': 'Львів', 'AreaDescription': 'Львівська'}]
        with mock.patch.object(novaposhta, 'call', return_value=answer) as call:
            for _ in range(2):
                data = self.client.get(reverse('shop:np_cities'), {'q': 'Льв'}).json()
        self.assertEqual(data, {'ok': True, 'items': [{'ref': 'r1', 'name': 'Львів', 'area': 'Львівська'}]})
        self.assertEqual(call.call_count, 1)

    def test_nova_poshta_down_means_type_it_yourself(self):
        cache.clear()
        data = self.client.get(reverse('shop:np_warehouses'), {'city': 'r1'}).json()
        self.assertEqual(data, {'ok': False, 'items': []})

    def test_catalog_shows_only_published(self):
        page = self.client.get(reverse('shop:catalog')).content.decode()
        self.assertIn('Шкарпетки «Люди свої»', page)
        self.assertIn('Футболка', page)
        self.assertNotIn('Келих', page)
        self.assertEqual(self.client.get(reverse('shop:product', args=['kelykh'])).status_code, 404)

    def test_product_without_price_says_the_manager_will_name_it(self):
        Product.objects.filter(pk=self.socks.pk).update(price=None)
        page = self.client.get(reverse('shop:product', args=[self.socks.slug])).content.decode()
        self.assertIn('Ціну уточнить менеджер', page)

    def test_size_is_required_only_where_there_are_sizes(self):
        response = self.add(self.shirt)
        self.assertContains(response, 'Оберіть варіант.')
        self.assertRedirects(self.add(self.shirt, size='M'), reverse('shop:cart'))
        self.assertRedirects(self.add(self.socks), reverse('shop:cart'))
        self.assertEqual(self.client.session['shop_cart'], {f'{self.shirt.pk}|M': 1, f'{self.socks.pk}|': 1})

    def test_unknown_size_is_refused(self):
        self.assertEqual(self.add(self.shirt, size='XXL').status_code, 200)
        self.assertNotIn('shop_cart', self.client.session)

    def test_out_of_stock_cannot_be_ordered(self):
        Product.objects.filter(pk=self.shirt.pk).update(in_stock=False)
        self.assertEqual(self.add(self.shirt, size='M').status_code, 200)
        self.assertNotIn('shop_cart', self.client.session)

    def test_cart_quantity_and_removal(self):
        self.add(self.shirt, size='M')
        key = f'{self.shirt.pk}|M'
        self.client.post(reverse('shop:cart'), {'key': key, f'qty-{key}': '3'})
        self.assertEqual(self.client.session['shop_cart'][key], 3)
        self.assertContains(self.client.get(reverse('shop:cart')), f'{uah(1950)} ₴')
        self.client.post(reverse('shop:cart'), {'key': key, f'qty-{key}': '3', 'remove': key})
        self.assertEqual(self.client.session['shop_cart'], {})

    def test_menu_counts_what_is_in_the_cart(self):
        self.add(self.shirt, size='M', quantity=2)
        self.assertContains(self.client.get(reverse('core:home')), 'у кошику: 2')

    def test_checkout_saves_the_order_with_prices_of_that_day(self):
        self.add(self.shirt, size='L', quantity=2)
        response = self.checkout()
        self.assertRedirects(response, reverse('shop:cart') + '?done=1')
        order = Order.objects.get()
        self.assertEqual(order.total, 1300)
        self.assertEqual(order.status, Order.Status.NEW)
        item = order.items.get()
        self.assertEqual((item.name, item.size, item.quantity, item.price), ('Футболка', 'L', 2, 650))
        self.assertEqual(self.client.session['shop_cart'], {})
        self.assertContains(self.client.get(response.url), f'Замовлення №{order.pk}')
        # Ціна змінилася — замовлення пам'ятає ту, за якою замовляли.
        Product.objects.filter(pk=self.shirt.pk).update(price=900)
        item.refresh_from_db()
        self.assertEqual(item.subtotal, 1300)

    def test_order_with_unpriced_product_has_no_total(self):
        Product.objects.filter(pk=self.socks.pk).update(price=None)
        self.add(self.socks)
        self.checkout()
        self.assertIsNone(Order.objects.get().total)

    def test_nova_poshta_needs_a_city_and_a_branch_pickup_does_not(self):
        self.add(self.socks)
        response = self.checkout(np_warehouse='')
        self.assertContains(response, 'Оберіть відділення')
        self.assertFalse(Order.objects.exists())
        self.checkout(delivery='pickup')
        order = Order.objects.get()
        self.assertEqual((order.delivery, order.np_city, order.np_warehouse_ref), ('pickup', '', ''))

    def test_order_keeps_nova_poshta_refs(self):
        self.add(self.socks)
        self.checkout()
        order = Order.objects.get()
        self.assertEqual((order.np_city, order.np_city_ref, order.np_warehouse, order.np_warehouse_ref),
                         ('Львів', 'city-ref', 'Відділення №12', 'wh-ref'))
        self.assertEqual(order.total, 150)

    def test_empty_cart_is_not_an_order(self):
        self.assertRedirects(self.checkout(), reverse('shop:catalog'))
        self.assertFalse(Order.objects.exists())

    def test_unpublished_product_drops_out_of_the_cart(self):
        self.add(self.shirt, size='S')
        Product.objects.filter(pk=self.shirt.pk).update(is_published=False)
        self.assertContains(self.client.get(reverse('shop:cart')), 'У кошику поки порожньо')

    def test_mail_link_carries_the_cart(self):
        self.add(self.shirt, size='M')
        page = self.client.get(reverse('shop:cart')).content.decode()
        self.assertIn('mailto:distillation@ufic.com.ua?subject=', page)
        self.assertIn('%D0%A4%D1%83%D1%82%D0%B1%D0%BE%D0%BB%D0%BA%D0%B0', page)  # «Футболка»

    # --- платформа --------------------------------------------------------

    def test_only_management_runs_the_shop(self):
        self.client.force_login(self.teacher)
        names = ('shop_manage:order_list', 'shop_manage:product_list', 'shop_manage:product_add',
                 'shop_manage:category_list')
        for name in names:
            self.assertRedirects(self.client.get(reverse(name)),
                                 f"{reverse('office:login')}?next={reverse(name)}")
        login_to_office(self.client, self.manager)
        for name in names:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_office_shows_new_orders(self):
        Order.objects.create(name='Олена', phone='1')
        login_to_office(self.client, self.manager)
        page = self.client.get(reverse('office:home'))
        self.assertContains(page, 'title">Магазин<')
        self.assertEqual(page.context['orders_new'], 1)

    def test_manager_adds_a_product_with_photos(self):
        login_to_office(self.client, self.manager)
        response = self.client.post(reverse('shop_manage:product_add'), {
            'name': 'Кепка', 'slug': 'kepka', 'summary': 'Від сонця біля куба',
            'price': '450', 'option_name': 'Розмір', 'image': photo(), 'in_stock': 'on', 'is_published': 'on', 'position': 0})
        cap = Product.objects.get(slug='kepka')
        self.assertRedirects(response, reverse('shop_manage:product_edit', args=[cap.pk]))
        self.client.post(reverse('shop_manage:photo_add', args=[cap.pk]), {'image': photo('side.jpg')})
        self.assertEqual(len(cap.gallery), 2)
        self.assertContains(self.client.get(cap.get_absolute_url()), 'data-gallery-thumb', count=2)

    def test_product_form_checks_option_prices(self):
        login_to_office(self.client, self.manager)
        data = {'name': 'Куб', 'slug': 'kub', 'summary': 'Мідь', 'category': self.yeast.pk, 'price': '1',
                'option_name': "Об'єм", 'in_stock': 'on', 'position': 0}
        for sizes in ('30 л = дорого', '30 л = 900,50 л = 1200', '30 л, 30 л'):
            response = self.client.post(reverse('shop_manage:product_add'), {**data, 'sizes': sizes, 'image': photo()})
            self.assertIn('sizes', response.context['form'].errors, sizes)
        response = self.client.post(reverse('shop_manage:product_add'), {**data, 'price': '', 'image': photo()})
        self.assertIn('price', response.context['form'].errors)
        self.client.post(reverse('shop_manage:product_add'),
                         {**data, 'sizes': '50 л = 60000, 30 л = 42000', 'image': photo()})
        self.assertEqual(Product.objects.get(slug='kub').price, 42000)

    def test_department_with_categories_is_not_deleted_or_nested(self):
        login_to_office(self.client, self.manager)
        self.client.post(reverse('shop_manage:category_delete', args=[self.merch.pk]))
        self.assertTrue(Category.objects.filter(pk=self.merch.pk).exists())
        self.client.post(reverse('shop_manage:category_edit', args=[self.merch.pk]), {
            'name': 'Мерч', 'slug': 'merch', 'position': 2, 'icon': 'ic-bag', 'parent': self.yeast.pk})
        self.merch.refresh_from_db()
        self.assertIsNone(self.merch.parent)

    def test_new_category_form_asks_only_what_is_needed(self):
        login_to_office(self.client, self.manager)
        url = reverse('shop_manage:category_list')
        # Категорія: без розділу не додати; адресу приводимо до ладу самі, порядок — у кінець.
        data = {'kind': 'category', 'name': 'Чашки', 'slug': 'Tea Cups', 'text': 'зайве', 'icon': 'ic-still'}
        self.assertIn('parent', self.client.post(url, data).context['form'].errors)
        self.client.post(url, {**data, 'parent': self.merch.pk})
        cups = Category.objects.get(name='Чашки')
        self.assertEqual((cups.slug, cups.parent, cups.position, cups.text), ('tea-cups', self.merch, 1, ''))
        # Розділ: обраний до перемикання «У який розділ» не заважає.
        self.client.post(url, {'kind': 'department', 'name': 'Книги', 'slug': 'books', 'icon': 'ic-lab',
                               'text': 'Про дистиляцію', 'parent': self.merch.pk})
        books = Category.objects.get(slug='books')
        self.assertEqual((books.parent, books.position, books.icon), (None, 3, 'ic-lab'))
        errors = self.client.post(url, {**data, 'parent': self.merch.pk, 'name': 'Ще', 'slug': 'чашки'}).context['form'].errors
        self.assertIn('Напишіть англійською', str(errors['slug']))

    def test_plus_category_link_preselects_the_department(self):
        login_to_office(self.client, self.manager)
        page = self.client.get(reverse('shop_manage:category_list'), {'parent': self.yeast.pk})
        self.assertContains(page, f'name="parent" value="{self.yeast.pk}" id="id_parent_1" checked')

    def test_manager_moves_an_order_along(self):
        order = Order.objects.create(name='Олена', phone='1')
        login_to_office(self.client, self.manager)
        self.client.post(reverse('shop_manage:order_detail', args=[order.pk]),
                         {'status': 'sent', 'total': '600', 'manager_note': 'ТТН 2045'})
        order.refresh_from_db()
        self.assertEqual((order.status, order.total, order.manager_note), ('sent', 600, 'ТТН 2045'))

    def test_manager_deletes_a_test_order_with_its_lines(self):
        self.add(self.shirt, size='M')
        self.checkout()
        order = Order.objects.get()
        self.client.force_login(self.teacher)
        self.client.post(reverse('shop_manage:order_delete', args=[order.pk]))
        self.assertTrue(Order.objects.exists())
        login_to_office(self.client, self.manager)
        response = self.client.post(reverse('shop_manage:order_delete', args=[order.pk]))
        self.assertRedirects(response, reverse('shop_manage:order_list'))
        self.assertFalse(Order.objects.exists())
        self.assertFalse(OrderItem.objects.exists())
        self.assertTrue(Product.objects.filter(pk=self.shirt.pk).exists())

    def test_manager_deletes_marked_orders_at_once(self):
        first, second, kept = (Order.objects.create(name=n, phone='1') for n in 'abc')
        self.client.force_login(self.teacher)
        self.client.post(reverse('shop_manage:order_bulk_delete'), {'ids': [first.pk, second.pk]})
        self.assertEqual(Order.objects.count(), 3)
        login_to_office(self.client, self.manager)
        self.client.post(reverse('shop_manage:order_bulk_delete'), {'ids': [first.pk, second.pk, 'x']})
        self.assertEqual(list(Order.objects.all()), [kept])
        self.assertContains(self.client.get(reverse('shop_manage:order_list')), 'data-bulk-item')

    def test_deleting_a_product_keeps_its_orders(self):
        self.add(self.shirt, size='M')
        self.checkout()
        login_to_office(self.client, self.manager)
        self.client.post(reverse('shop_manage:product_delete', args=[self.shirt.pk]))
        item = Order.objects.get().items.get()
        self.assertIsNone(item.product)
        self.assertEqual(item.name, 'Футболка')

    def test_deleting_a_category_keeps_its_products(self):
        login_to_office(self.client, self.manager)
        self.client.post(reverse('shop_manage:category_list'), 
                         {'kind': 'category', 'name': 'Посуд', 'slug': 'tableware', 'parent': self.merch.pk})
        self.assertTrue(Category.objects.filter(slug='tableware').exists())
        self.client.post(reverse('shop_manage:category_delete', args=[self.clothes.pk]))
        self.shirt.refresh_from_db()
        self.assertIsNone(self.shirt.category)


@override_settings(MEDIA_ROOT=MEDIA, WAYFORPAY_MERCHANT_ACCOUNT='test_merch', WAYFORPAY_SECRET_KEY='secret',
                   WAYFORPAY_DOMAIN='ufic.com.ua')
class WayForPayTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.socks = Product.objects.get(slug='shkarpetky-lyudy-svoi')

    def order_by_card(self, quantity=2):
        self.client.post(reverse('shop:product', args=[self.socks.slug]), {'quantity': quantity})
        response = self.client.post(reverse('shop:checkout'), {
            'name': 'Олена Петренко', 'phone': '067 111 22 33', 'delivery': 'pickup',
            'consent': 'on'})
        return response, Order.objects.get()

    def callback(self, order, status='Approved', amount=None, signature=None, reference=None):
        data = {'merchantAccount': 'test_merch', 'orderReference': reference or order.payment_reference,
                'amount': amount if amount is not None else order.total, 'currency': 'UAH',
                'authCode': '541963', 'cardPan': '41****8217', 'transactionStatus': status,
                'reasonCode': 1100}
        data['merchantSignature'] = signature or wayforpay.sign(*(data[k] for k in (
            'merchantAccount', 'orderReference', 'amount', 'currency', 'authCode', 'cardPan',
            'transactionStatus', 'reasonCode')))
        return self.client.post('/api/payment/callback', json.dumps(data), content_type='application/json')

    def test_card_checkout_goes_to_a_signed_wayforpay_form(self):
        response, order = self.order_by_card()
        self.assertRedirects(response, reverse('shop:pay'), fetch_redirect_response=False)
        page = self.client.get(reverse('shop:pay'))
        order.refresh_from_db()
        fields = dict(page.context['fields'])
        self.assertContains(page, 'action="https://secure.wayforpay.com/pay"')
        self.assertEqual(fields['orderReference'], order.payment_reference)
        self.assertTrue(order.payment_reference.startswith(f'UDA-{order.pk}-'))
        self.assertEqual((fields['amount'], fields['clientPhone'], fields['clientLastName']),
                         (300, '380671112233', 'Петренко'))
        self.assertEqual(fields['serviceUrl'], 'http://testserver/api/payment/callback')
        self.assertEqual(fields['merchantSignature'], wayforpay.sign(
            'test_merch', 'ufic.com.ua', order.payment_reference, fields['orderDate'], 300, 'UAH',
            self.socks.name, 2, 150))

    def test_approved_callback_marks_the_order_paid_and_answers_accept(self):
        _, order = self.order_by_card()
        self.client.get(reverse('shop:pay'))
        order.refresh_from_db()
        response = self.callback(order)
        answer = response.json()
        self.assertEqual((answer['orderReference'], answer['status']), (order.payment_reference, 'accept'))
        self.assertEqual(answer['signature'], wayforpay.sign(order.payment_reference, 'accept', answer['time']))
        order.refresh_from_db()
        self.assertEqual((order.status, order.payment_status), (Order.Status.PAID, 'Approved'))
        self.assertIsNotNone(order.paid_at)
        # Пізніша відмова іншої спроби оплачене не скасовує.
        self.callback(order, status='Declined', reference=f'UDA-{order.pk}-1')
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)
        self.assertContains(self.client.get(reverse('shop:cart') + '?done=1'), 'Замовлення оплачене')
        # Повернення коштів знімає «Оплачене».
        self.callback(order, status='Refunded')
        order.refresh_from_db()
        self.assertEqual((order.status, order.paid_at), (Order.Status.CONFIRMED, None))

    def test_total_agreed_by_the_manager_goes_as_one_line(self):
        _, order = self.order_by_card()
        Order.objects.filter(pk=order.pk).update(total=250)
        fields = self.client.get(reverse('shop:pay')).context['fields']
        self.assertEqual([v for k, v in fields if k in ('productName[]', 'productPrice[]', 'productCount[]')],
                         [f'Замовлення №{order.pk}, магазин Академії', 250, 1])

    def test_forged_or_short_callback_does_not_pay(self):
        _, order = self.order_by_card()
        self.client.get(reverse('shop:pay'))
        order.refresh_from_db()
        self.assertEqual(self.callback(order, signature='0' * 32).status_code, 400)
        self.callback(order, amount='1.00')
        order.refresh_from_db()
        self.assertIsNone(order.paid_at)
        self.assertEqual((order.status, order.payment_status), (Order.Status.NEW, 'AmountMismatch'))

    def test_return_page_asks_wayforpay_when_callback_is_late(self):
        _, order = self.order_by_card()
        self.client.get(reverse('shop:pay'))
        order.refresh_from_db()
        approved = {'orderReference': order.payment_reference, 'transactionStatus': 'Approved',
                    'amount': '300.00', 'currency': 'UAH'}
        with mock.patch.object(wayforpay, 'check_status', return_value=approved):
            response = self.client.post('/payment/success')
            self.assertRedirects(response, '/payment/success', fetch_redirect_response=False)
            response = self.client.get('/payment/success', follow=True)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)
        self.assertContains(response, 'Оплату отримано')

    def test_declined_payment_offers_to_try_again(self):
        _, order = self.order_by_card()
        self.client.get(reverse('shop:pay'))
        order.refresh_from_db()
        self.callback(order, status='Declined')
        response = self.client.get('/payment/failed', follow=True)
        self.assertContains(response, 'Оплата не пройшла')
        self.assertContains(response, reverse('shop:pay'))

    @override_settings(WAYFORPAY_SECRET_KEY='')
    def test_without_keys_there_is_no_card_payment(self):
        response, order = self.order_by_card()
        self.assertRedirects(response, reverse('shop:cart') + '?done=1', fetch_redirect_response=False)
        self.assertNotContains(self.client.get(response.url), 'Оплатити через')
        self.assertEqual(self.client.post('/api/payment/callback', '{}', content_type='application/json').status_code, 400)
