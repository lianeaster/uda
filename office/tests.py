from django.apps import apps
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from center import content
from tasks.models import Task

from .testing import login_to_office


class OfficeAccessTests(TestCase):
    """Адміністративна платформа: свій вхід, лише керування, жодних посилань на неї."""

    @classmethod
    def setUpTestData(cls):
        def user(username, *roles, **extra):
            return User.objects.create_user(username, password='pw', roles=roles, **extra)

        cls.admin = user('admin', User.Role.SUPER_ADMIN, is_staff=True, is_superuser=True)
        cls.manager = user('manager', User.Role.MANAGER)
        cls.teacher = user('teacher', User.Role.TEACHER)
        cls.student = user('student', User.Role.STUDENT)
        cls.home = reverse('office:home')
        cls.login = reverse('office:login')
        cls.pages = [cls.home, reverse('accounting:payroll'), reverse('news_manage:list'),
                     reverse('news_manage:add'), reverse('shop_manage:order_list'),
                     reverse('shop_manage:product_list'), reverse('shop_manage:category_list')]

    def sign_in(self, username, **data):
        return self.client.post(self.login, {'username': username, 'password': 'pw', **data})

    def assertAsksForPassword(self, url):
        self.assertRedirects(self.client.get(url), f'{self.login}?next={url}')

    def test_every_page_asks_for_a_password(self):
        for url in self.pages:
            with self.subTest(url=url):
                self.assertAsksForPassword(url)

    def test_management_signs_in_and_works(self):
        for username in ('admin', 'manager'):
            self.client.logout()
            self.assertRedirects(self.sign_in(username), self.home)
            for url in self.pages:
                with self.subTest(user=username, url=url):
                    self.assertEqual(self.client.get(url).status_code, 200)

    def test_sign_in_returns_to_the_page_one_was_heading_to(self):
        url = reverse('shop_manage:order_list')
        self.assertRedirects(self.sign_in('manager', next=url), url)
        # Уже ввійшли — форми входу не показуємо.
        self.assertRedirects(self.client.get(self.login), self.home)

    def test_teachers_and_students_are_not_let_in(self):
        for username in ('teacher', 'student'):
            with self.subTest(user=username):
                self.assertContains(self.sign_in(username), 'не має доступу')
                self.assertNotIn('_auth_user_id', self.client.session)
                self.client.force_login(getattr(self, username))
                for url in self.pages:
                    self.assertAsksForPassword(url)
                self.client.logout()

    def test_the_learning_platform_sign_in_does_not_open_the_office(self):
        self.client.post(reverse('accounts:login'), {'username': 'manager', 'password': 'pw'})
        self.assertEqual(self.client.get(reverse('dashboard:home')).status_code, 200)
        self.assertAsksForPassword(self.home)
        page = self.client.get(self.login).content.decode()
        self.assertNotIn(reverse('shop_manage:order_list'), page)
        self.assertNotIn('account-menu', page)

    def test_another_person_in_the_same_browser_signs_in_again(self):
        self.sign_in('admin')
        self.client.post(reverse('accounts:logout'))
        self.client.force_login(self.manager)
        self.assertAsksForPassword(self.home)

    def test_losing_the_role_closes_the_office_at_once(self):
        self.sign_in('manager')
        self.manager.set_roles([User.Role.TEACHER])
        self.assertAsksForPassword(self.home)

    def test_a_stale_post_does_not_run_and_leads_home_after_sign_in(self):
        self.client.force_login(self.manager)
        response = self.client.post(reverse('shop_manage:order_bulk_delete'), {'ids': ['1']})
        self.assertRedirects(response, f'{self.login}?next={self.home}')

    def test_sign_out_leads_back_to_the_office_sign_in(self):
        self.sign_in('manager')
        self.assertContains(self.client.get(self.home), f'name="next" value="{self.login}"')
        self.assertRedirects(self.client.post(reverse('accounts:logout'), {'next': self.login}), self.login)

    def test_search_engines_and_caches_stay_out(self):
        login_to_office(self.client, self.manager)
        for response in (self.client.get(self.home), self.client.get(reverse('accounting:payroll'))):
            self.assertEqual(response['X-Robots-Tag'], 'noindex, nofollow')
            self.assertIn('no-store', response['Cache-Control'])
        self.client.logout()
        page = self.client.get(self.login)
        self.assertEqual(page['X-Robots-Tag'], 'noindex, nofollow')
        self.assertNotContains(page, 'og:title')
        self.assertContains(page, content.OFFICE_NAME)

    def test_only_the_super_admin_sees_the_system_section(self):
        for user, expected in ((self.admin, True), (self.manager, False)):
            login_to_office(self.client, user)
            page = self.client.get(self.home).content.decode()
            self.assertEqual(reverse('admin:index') in page, expected)
            for title in ('Бухгалтерія', 'Сайт Академії', 'Магазин'):
                self.assertIn(f'<h2 class="tile-group-title">{title}</h2>', page)

    def test_nothing_outside_links_to_the_office(self):
        """Навіть супер-адмінові, який щойно був на Адміністративній платформі."""
        login_to_office(self.client, self.admin)
        urls = [reverse(name) for name in (
            'center:home', 'center:food_academy', 'core:home', 'core:services', 'shop:catalog', 'shop:cart',
            'dashboard:home', 'dashboard:competencies', 'schedule:home', 'tasks:list', 'materials:list',
            'accounts:person_list', 'accounts:user_list', 'accounts:account')]
        for url in urls:
            with self.subTest(url=url):
                page = self.client.get(url)
                self.assertEqual(page.status_code, 200)
                self.assertNotContains(page, f'href="{self.home}')
                self.assertNotContains(page, 'href="/admin/')

    def test_old_addresses_are_gone_and_do_not_give_the_new_one_away(self):
        login_to_office(self.client, self.admin)
        for url in ('/accounting/', '/shop/', '/shop/products/', '/academy-news/'):
            self.assertEqual(self.client.get(url).status_code, 404)


class PaydayTaskMigrationTests(TestCase):
    def test_old_payday_tasks_lose_the_link_and_keep_everything_else(self):
        from importlib import import_module

        migration = import_module('tasks.migrations.0002_payday_tasks_without_links')
        payday = Task.objects.create(
            key='payday:2026-10-15', title='Виплата', due_date='2026-10-15',
            notes=f'За заняття 01.10–15.10.2026. {migration.OLD}', link='/accounting/?payday=2026-10-15')
        own = Task.objects.create(title='Своя', due_date='2026-10-15', link='/schedule/')
        migration.forward(apps, None)
        payday.refresh_from_db()
        own.refresh_from_db()
        self.assertEqual((payday.link, payday.notes),
                         ('', f'За заняття 01.10–15.10.2026. {migration.NEW}'))
        self.assertEqual(own.link, '/schedule/')
