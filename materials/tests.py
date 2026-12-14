import shutil
import tempfile
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User

from .models import Material

ROOT = tempfile.mkdtemp(prefix='uda-learning-')


@override_settings(LEARNING_FILES_ROOT=Path(ROOT), LEARNING_FILES_ACCEL='')
class MaterialTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(ROOT, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        def user(username, *roles):
            return User.objects.create_user(username=username, password='pw', roles=roles)

        cls.admin = user('admin', User.Role.SUPER_ADMIN)
        cls.manager = user('manager', User.Role.MANAGER)
        cls.teacher = user('teacher', User.Role.TEACHER)
        cls.student = user('student', User.Role.STUDENT)
        cls.graduate_teacher = user('both', User.Role.TEACHER, User.Role.STUDENT)

    def upload(self, who, name='Програма курсу.pdf', category='programs', access='all', **extra):
        self.client.force_login(who)
        return self.client.post(reverse('materials:add'), {
            'file': SimpleUploadedFile(name, b'%PDF-1.4 test', content_type='application/pdf'),
            'category': category, 'access': access, 'title': '', 'description': '', **extra,
        }, **({'headers': {'X-Requested-With': 'XMLHttpRequest'}} if extra.pop('xhr', False) else {}))

    def make(self, access, category='literature', name='Книга.pdf'):
        self.upload(self.manager, name=name, category=category, access=access)
        # Свіжий клієнт: повідомлення «додано» менеджера лежать у cookie й
        # інакше показалися б наступному, хто зайде з цього ж клієнта.
        self.client = self.client_class()
        return Material.objects.latest('pk')

    # --- хто що бачить ----------------------------------------------------

    def test_access_levels_by_role(self):
        everyone = self.make('all', name='a.pdf')
        staff = self.make('staff', name='b.pdf')
        managers = self.make('managers', name='c.pdf')

        def visible(who):
            return set(Material.objects.visible_to(who))

        self.assertEqual(visible(self.student), {everyone})
        self.assertEqual(visible(self.teacher), {everyone, staff})
        # Ролі додаються: випускниця-викладачка бачить як викладачка.
        self.assertEqual(visible(self.graduate_teacher), {everyone, staff})
        self.assertEqual(visible(self.manager), {everyone, staff, managers})
        self.assertEqual(visible(self.admin), {everyone, staff, managers})

    def test_student_cannot_open_a_staff_file_even_by_its_address(self):
        staff = self.make('staff')
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(staff.get_absolute_url()).status_code, 404)
        self.client.force_login(self.teacher)
        response = self.client.get(staff.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b''.join(response.streaming_content), b'%PDF-1.4 test')

    def test_anonymous_is_sent_to_login(self):
        material = self.make('all')
        self.client.logout()
        response = self.client.get(material.get_absolute_url())
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('accounts:login'), response['Location'])

    def test_list_shows_only_what_is_open_to_you(self):
        self.make('all', name='Для всіх.pdf')
        self.make('managers', name='Кошторис.pdf')
        self.client.force_login(self.student)
        page = self.client.get(reverse('materials:list')).content.decode()
        self.assertIn('Для всіх', page)
        self.assertNotIn('Кошторис', page)
        self.assertNotIn('Додати файл', page)

    # --- як відкривається -------------------------------------------------

    def test_pdf_opens_in_the_browser_and_downloads_on_request(self):
        material = self.make('all', name='Програма.pdf')
        self.client.force_login(self.student)
        opened = self.client.get(material.get_absolute_url())
        self.assertTrue(opened['Content-Disposition'].startswith('inline'))
        self.assertEqual(opened['Content-Type'], 'application/pdf')
        downloaded = self.client.get(material.download_url)
        self.assertTrue(downloaded['Content-Disposition'].startswith('attachment'))
        self.assertIn("filename*=utf-8''", downloaded['Content-Disposition'])

    def test_html_is_never_shown_inline(self):
        material = self.make('all', name='page.html')
        self.client.force_login(self.student)
        response = self.client.get(material.get_absolute_url())
        self.assertTrue(response['Content-Disposition'].startswith('attachment'))

    @override_settings(LEARNING_FILES_ACCEL='/_learning/')
    def test_on_production_nginx_serves_the_file(self):
        material = self.make('all', category='video', name='Лекція 1.mp4')
        self.client.force_login(self.student)
        response = self.client.get(material.get_absolute_url())
        self.assertEqual(response['X-Accel-Redirect'], f'/_learning/{material.file.name}')
        self.assertTrue(material.file.name.startswith('video/'))
        self.assertEqual(response['Content-Type'], 'video/mp4')
        self.assertEqual(response.content, b'')

    # --- керування --------------------------------------------------------

    def test_manager_upload_lands_in_its_category_folder(self):
        response = self.upload(self.manager, name='Програма курсу.pdf', category='programs')
        self.assertEqual(response.status_code, 302)
        material = Material.objects.get()
        self.assertEqual(material.title, 'Програма курсу')
        self.assertEqual(material.original_name, 'Програма курсу.pdf')
        self.assertEqual(material.uploaded_by, self.manager)
        self.assertEqual(material.size, len(b'%PDF-1.4 test'))
        on_disk = Path(ROOT) / material.file.name
        self.assertEqual(on_disk.parent.name, 'programs')
        self.assertTrue(on_disk.exists())

    def test_upload_from_the_page_script_answers_json(self):
        response = self.upload(self.manager, xhr=True)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['url'].endswith('#programs'))
        bad = self.upload(self.manager, category='nonsense', xhr=True)
        self.assertEqual(bad.status_code, 400)
        self.assertTrue(bad.json()['errors'])

    @override_settings(LEARNING_FILE_MAX_SIZE=5)
    def test_too_big_file_is_refused(self):
        self.upload(self.manager)
        self.assertFalse(Material.objects.exists())

    def test_teacher_and_student_cannot_add_or_delete(self):
        material = self.make('all')
        for who in (self.teacher, self.student):
            self.upload(who, name='чуже.pdf')
            self.client.post(reverse('materials:delete', args=[material.pk]))
            self.client.post(reverse('materials:edit', args=[material.pk]),
                             {'title': 'X', 'access': 'managers'})
        self.assertEqual(Material.objects.count(), 1)
        material.refresh_from_db()
        self.assertEqual(material.access, 'all')

    def test_manager_changes_who_sees_it(self):
        material = self.make('all')
        self.client.force_login(self.manager)
        self.client.post(reverse('materials:edit', args=[material.pk]),
                         {'title': 'Для своїх', 'access': 'staff', 'description': ''})
        material.refresh_from_db()
        self.assertEqual((material.title, material.access), ('Для своїх', 'staff'))
        self.assertNotIn(material, Material.objects.visible_to(self.student))

    def test_delete_removes_the_file_from_disk(self):
        material = self.make('all')
        on_disk = Path(ROOT) / material.file.name
        self.assertTrue(on_disk.exists())
        self.client.force_login(self.manager)
        self.client.post(reverse('materials:delete', args=[material.pk]))
        self.assertFalse(Material.objects.exists())
        self.assertFalse(on_disk.exists())

    def test_dashboard_tile_for_everyone(self):
        self.make('all')
        self.make('managers', name='x.pdf')
        self.client.force_login(self.student)
        response = self.client.get(reverse('dashboard:home'))
        self.assertContains(response, 'Навчальні матеріали')
        self.assertEqual(response.context['material_count'], 1)

    def test_manager_pages_render(self):
        material = self.make('staff')
        self.client.force_login(self.manager)
        page = self.client.get(reverse('materials:list'))
        self.assertContains(page, 'Додати файл')
        self.assertContains(page, 'для викладачів і менеджерів')
        self.assertContains(self.client.get(reverse('materials:edit', args=[material.pk])), 'Зберегти')

    # --- відео з водяним знаком ---------------------------------------------

    def video(self, access='all'):
        return self.make(access, category='video', name='Лекція 1.mp4')

    def test_video_plays_in_the_watermarked_player(self):
        material = self.video()
        self.student.first_name, self.student.last_name = 'Олена', 'Коваль'
        self.student.save()
        self.client.force_login(self.student)
        page = self.client.get(reverse('materials:watch', args=[material.pk]))
        self.assertContains(page, 'Коваль Олена · ')
        self.assertNotContains(page, 'Коваль Олена · student')
        self.assertContains(page, f'src="{material.get_absolute_url()}"')
        self.assertNotContains(page, 'Завантажити файл')
        listing = self.client.get(reverse('materials:list')).content.decode()
        self.assertIn(reverse('materials:watch', args=[material.pk]), listing)
        self.assertNotIn(material.download_url, listing)

    def test_student_cannot_take_the_video_file(self):
        material = self.video()
        watch = reverse('materials:watch', args=[material.pk])
        for who in (self.student, self.teacher):
            self.client.force_login(who)
            # «Завантажити» й адреса, відкрита у вкладці, — назад у плеєр.
            self.assertRedirects(self.client.get(material.download_url), watch)
            self.assertRedirects(
                self.client.get(material.get_absolute_url(), headers={'Sec-Fetch-Dest': 'document'}), watch)
            # А сам плеєр файл отримує.
            played = self.client.get(material.get_absolute_url(), headers={'Sec-Fetch-Dest': 'video'})
            self.assertEqual(played.status_code, 200)
            self.assertTrue(played['Content-Disposition'].startswith('inline'))

    def test_manager_still_downloads_the_video(self):
        material = self.video()
        self.client.force_login(self.manager)
        response = self.client.get(material.download_url, headers={'Sec-Fetch-Dest': 'document'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Disposition'].startswith('attachment'))
        self.assertContains(self.client.get(reverse('materials:watch', args=[material.pk])), 'Завантажити файл')

    def test_closed_video_has_no_player_either(self):
        material = self.video(access='managers')
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse('materials:watch', args=[material.pk])).status_code, 404)

    def test_not_a_video_goes_straight_to_the_file(self):
        material = self.make('all', name='Програма.pdf')
        self.client.force_login(self.student)
        self.assertRedirects(self.client.get(reverse('materials:watch', args=[material.pk])),
                             material.get_absolute_url(), fetch_redirect_response=False)
        self.assertEqual(self.client.get(material.download_url).status_code, 200)
