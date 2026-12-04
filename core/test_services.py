"""Академія як центр компетенцій: «Про Академію», «Послуги», сторінки
напрямів і заявка «Розкажіть нам про ваш проєкт»."""

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from . import services
from .models import ContactRequest


def form_data(**extra):
    data = {'task': 'equipment', 'stage': services.PROJECT_STAGES[0],
            'description': 'Хочу дистилерію на 200 л', 'name': 'Олена',
            'contact': '+380 67 000 00 00', 'consent': 'on'}
    data.update(extra)
    return data


class PagesTests(TestCase):
    def test_pages_open_and_are_in_the_menu(self):
        home = self.client.get(reverse('core:home')).content.decode()
        for name in ('core:about', 'core:services'):
            with self.subTest(page=name):
                url = reverse(name)
                self.assertEqual(self.client.get(url).status_code, 200)
                self.assertIn(f'href="{url}"', home)

    def test_home_tells_the_new_story(self):
        page = self.client.get(reverse('core:home'))
        for text in ('Створюємо майбутнє', services.MOTTO, services.ABOUT['title'],
                     'З якими завданнями до нас звертаються', services.PATH_NOTE,
                     'Розкажіть нам про ваш проєкт'):
            self.assertContains(page, text)

    def test_home_leads_to_every_direction(self):
        page = self.client.get(reverse('core:home'))
        for d in services.DIRECTIONS:
            self.assertContains(page, f'href="{reverse("core:service", args=[d["slug"]])}"')

    def test_about_has_mission_vision_and_six_values(self):
        page = self.client.get(reverse('core:about'))
        self.assertContains(page, 'Місія')
        self.assertContains(page, 'Бачення')
        for value in services.ABOUT['values']:
            self.assertContains(page, value['title'])
        self.assertEqual(len(services.ABOUT['values']), 6)

    def test_services_page_lists_every_package(self):
        page = self.client.get(reverse('core:services'))
        for package in services.PACKAGES:
            self.assertContains(page, package['code'])
            self.assertIn(package['task'], services.PROJECT_TASK_LABELS)

    def test_every_task_leads_to_a_direction(self):
        for _title, slug in services.TASKS:
            self.assertIn(slug, services.DIRECTIONS_BY_SLUG)
        self.assertEqual(len(services.TASKS), 8)


class PhotosTests(TestCase):
    """Фото, які шаблони беруть за назвою з даних: зникне файл — буде дірка."""

    def test_every_compare_pair_has_both_photos(self):
        folder = settings.BASE_DIR / 'static/img/photo/compare'
        html = self.client.get(reverse('core:home')).content.decode()
        for pair in services.COMPARE:
            with self.subTest(pair=pair['slug']):
                for side in ('raw', 'product'):
                    self.assertTrue((folder / f"{side}-{pair['slug']}.jpg").exists())
                self.assertIn(f'data-pair="{pair["slug"]}"', html)

    def test_every_stage_has_a_photo(self):
        for title, text, slug, image, alt in services.PATH:
            with self.subTest(stage=title):
                self.assertTrue((settings.BASE_DIR / 'static/img' / image).exists())
                self.assertTrue(alt)
        html = self.client.get(reverse('core:services')).content.decode()
        self.assertEqual(html.count('class="u-story-img'), len(services.PATH))

    def test_footer_does_not_print_page_data(self):
        # У підвалі є місце для гасла сайту (`about`); дані сторінки з тим
        # самим ім'ям туди не потрапляють.
        for name in ('core:home', 'core:about'):
            with self.subTest(page=name):
                self.assertNotContains(self.client.get(reverse(name)), 'class="uf-about"')


class DirectionPageTests(TestCase):
    def test_every_direction_answers_five_questions(self):
        # Що ви робите, для кого, як працюєте, що я отримаю, як замовити.
        for d in services.DIRECTIONS:
            with self.subTest(direction=d['slug']):
                page = self.client.get(reverse('core:service', args=[d['slug']]))
                self.assertContains(page, d['heading'])
                for heading in ('Що ми робимо', 'Як ми працюємо', 'Що ви отримаєте',
                                'Як замовити послугу'):
                    self.assertContains(page, heading)
                self.assertContains(page, 'Для кого' if d['for_whom'] else 'для кого вони')
                for code in d['packages']:
                    self.assertIn(code, services.PACKAGES_BY_CODE)

    def test_form_comes_with_the_direction_task_chosen(self):
        page = self.client.get(reverse('core:service', args=['engineering'])).content.decode()
        self.assertRegex(page, r'value="design"[^>]*checked')

    def test_package_link_chooses_package_and_task(self):
        page = self.client.get(reverse('core:services') + '?paket=EQUIPMENT').content.decode()
        self.assertRegex(page, r'value="equipment"[^>]*checked')
        self.assertIn('name="package" value="EQUIPMENT"', page)

    def test_education_lists_its_programs(self):
        page = self.client.get(reverse('core:service', args=['education']))
        for program in services.EDUCATION_PROGRAMS:
            self.assertContains(page, program['title'])

    def test_preview_shows_the_direction_photo(self):
        page = self.client.get(reverse('core:service', args=['equipment']))
        self.assertContains(page, 'og:image" content="http://testserver/static/img/photo/distillery.jpg"')

    def test_unknown_direction_is_404(self):
        self.assertEqual(self.client.get('/academy/services/vino/').status_code, 404)


class ProjectRequestTests(TestCase):
    url = reverse('core:service', args=['equipment'])

    def test_request_is_saved_as_a_project(self):
        response = self.client.post(self.url, form_data(page='Academy Equipment', package='EQUIPMENT'))
        self.assertRedirects(response, self.url + '?done=1#proekt', fetch_redirect_response=False)
        enquiry = ContactRequest.objects.get()
        self.assertEqual(enquiry.source, ContactRequest.Source.PROJECT)
        self.assertEqual(enquiry.interest, 'Підбір обладнання')
        self.assertEqual(enquiry.phone, '+380 67 000 00 00')
        self.assertEqual(enquiry.email, '')
        for line in (services.PROJECT_STAGES[0], 'Пакет: EQUIPMENT',
                     'Сторінка: Academy Equipment', 'Хочу дистилерію на 200 л'):
            self.assertIn(line, enquiry.details)

    def test_thanks_after_request(self):
        self.assertContains(self.client.get(self.url + '?done=1'), 'Заявку отримали')

    def test_email_goes_to_email(self):
        self.client.post(reverse('core:home'), form_data(contact='olena@example.com'))
        enquiry = ContactRequest.objects.get()
        self.assertEqual((enquiry.email, enquiry.phone), ('olena@example.com', ''))

    def test_contact_must_be_a_phone_or_an_email(self):
        for contact in ('olena@', '12-34'):
            with self.subTest(contact=contact):
                page = self.client.post(self.url, form_data(contact=contact))
                self.assertEqual(page.status_code, 200)
        self.assertFalse(ContactRequest.objects.exists())

    def test_task_and_consent_are_required(self):
        data = form_data()
        del data['task'], data['consent']
        page = self.client.post(reverse('core:services'), data)
        self.assertContains(page, 'Оберіть завдання.')
        self.assertFalse(ContactRequest.objects.exists())

    def test_made_up_package_is_dropped(self):
        self.client.post(self.url, form_data(package='FREE'))
        self.assertNotIn('Пакет', ContactRequest.objects.get().details)
