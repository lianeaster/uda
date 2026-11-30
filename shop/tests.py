import io
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from accounts.models import User
from schedule.templatetags.pricing import uah

from .models import Order, Product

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
        cls.shirt = Product.objects.create(
            name='Футболка', slug='futbolka', summary='Бавовна', price=650,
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
            'name': 'Олена', 'phone': '+380671112233', 'contact_via': 'phone',
            'delivery': 'nova_poshta', 'address': 'Львів, №12', 'consent': 'on', **data})

    def test_first_product_is_the_socks(self):
        self.assertTrue(self.socks.is_published)
        self.assertTrue(self.socks.image.name.startswith('shop/'))

    def test_catalog_shows_only_published(self):
        page = self.client.get(reverse('shop:catalog')).content.decode()
        self.assertIn('Шкарпетки «Люди свої»', page)
        self.assertIn('Футболка', page)
        self.assertNotIn('Келих', page)
        self.assertEqual(self.client.get(reverse('shop:product', args=['kelykh'])).status_code, 404)

    def test_product_without_price_says_the_manager_will_name_it(self):
        page = self.client.get(reverse('shop:product', args=[self.socks.slug])).content.decode()
        self.assertIn('Ціну уточнить менеджер', page)

    def test_size_is_required_only_where_there_are_sizes(self):
        response = self.add(self.shirt)
        self.assertContains(response, 'Оберіть розмір.')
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
        self.add(self.socks)
        self.checkout()
        self.assertIsNone(Order.objects.get().total)

    def test_nova_poshta_needs_an_address_pickup_does_not(self):
        self.add(self.socks)
        response = self.checkout(address='')
        self.assertContains(response, 'Вкажіть місто й відділення')
        self.assertFalse(Order.objects.exists())
        self.checkout(address='', delivery='pickup')
        self.assertEqual(Order.objects.get().delivery, 'pickup')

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
        for name in ('shop_manage:order_list', 'shop_manage:product_list', 'shop_manage:product_add'):
            self.assertRedirects(self.client.get(reverse(name)), reverse('dashboard:home'))
        self.client.force_login(self.manager)
        for name in ('shop_manage:order_list', 'shop_manage:product_list', 'shop_manage:product_add'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_dashboard_shows_new_orders_to_management(self):
        Order.objects.create(name='Олена', phone='1')
        self.client.force_login(self.manager)
        page = self.client.get(reverse('dashboard:home')).content.decode()
        self.assertIn('Магазин мерча', page)
        self.client.force_login(self.teacher)
        self.assertNotIn('Магазин мерча', self.client.get(reverse('dashboard:home')).content.decode())

    def test_manager_adds_a_product_with_photos(self):
        self.client.force_login(self.manager)
        response = self.client.post(reverse('shop_manage:product_add'), {
            'name': 'Кепка', 'slug': 'kepka', 'summary': 'Від сонця біля куба',
            'price': '450', 'image': photo(), 'in_stock': 'on', 'is_published': 'on', 'position': 0})
        cap = Product.objects.get(slug='kepka')
        self.assertRedirects(response, reverse('shop_manage:product_edit', args=[cap.pk]))
        self.client.post(reverse('shop_manage:photo_add', args=[cap.pk]), {'image': photo('side.jpg')})
        self.assertEqual(len(cap.gallery), 2)
        self.assertContains(self.client.get(cap.get_absolute_url()), 'data-gallery-thumb', count=2)

    def test_manager_moves_an_order_along(self):
        order = Order.objects.create(name='Олена', phone='1')
        self.client.force_login(self.manager)
        self.client.post(reverse('shop_manage:order_detail', args=[order.pk]),
                         {'status': 'sent', 'total': '600', 'manager_note': 'ТТН 2045'})
        order.refresh_from_db()
        self.assertEqual((order.status, order.total, order.manager_note), ('sent', 600, 'ТТН 2045'))

    def test_deleting_a_product_keeps_its_orders(self):
        self.add(self.shirt, size='M')
        self.checkout()
        self.client.force_login(self.manager)
        self.client.post(reverse('shop_manage:product_delete', args=[self.shirt.pk]))
        item = Order.objects.get().items.get()
        self.assertIsNone(item.product)
        self.assertEqual(item.name, 'Футболка')
