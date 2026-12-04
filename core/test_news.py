"""Новини Академії: стрічка на сайті, сторінка новини й редактор на платформі."""

import datetime as dt
import io
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.models import User

from .models import FEED_SIZE, Post
from .richtext import clean_html, excerpt, slug_from

MEDIA = tempfile.mkdtemp()


def photo(name='photo.jpg', size=(8, 8)):
    buffer = io.BytesIO()
    Image.new('RGB', size, '#a67c52').save(buffer, 'JPEG')
    return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/jpeg')


def published(title, days_ago=0, **fields):
    return Post.objects.create(title=title, body=f'<p>{title}: текст.</p>',
                               status=Post.Status.PUBLISHED,
                               published_at=timezone.now() - dt.timedelta(days=days_ago), **fields)


class RichTextTests(TestCase):
    def test_keeps_what_the_editor_makes(self):
        html = ('<h2>Набір</h2><p style="text-align: center">Старт <strong>15</strong> '
                '<em>листопада</em> <a href="https://ufic.com.ua">тут</a></p>'
                '<ul><li>одне</li></ul><blockquote>цитата</blockquote><hr>'
                '<img src="/media/news/text/a.jpg" alt="">')
        cleaned = clean_html(html)
        for piece in ('<h2>Набір</h2>', '<p style="text-align: center">', '<strong>15</strong>',
                      '<em>листопада</em>', 'target="_blank" rel="noopener noreferrer"',
                      '<ul><li>одне</li></ul>', '<blockquote>цитата</blockquote>', '<hr>',
                      '<img src="/media/news/text/a.jpg" alt="" loading="lazy">'):
            self.assertIn(piece, cleaned)

    def test_drops_scripts_handlers_and_foreign_styles(self):
        cleaned = clean_html(
            '<p onclick="x()" style="color:red;font-family:Comic Sans">Текст<script>alert(1)</script></p>'
            '<a href="javascript:alert(1)">клік</a><img src="x" onerror="alert(1)">'
            '<iframe src="https://evil.example/embed"></iframe><span class="MsoNormal">Word</span>')
        self.assertEqual(cleaned, '<p>Текст</p>клікWord')

    def test_any_youtube_link_becomes_a_privacy_friendly_player(self):
        cleaned = clean_html('<figure><iframe src="https://www.youtube.com/embed/61B4V7CIAh0?autoplay=1">'
                             '</iframe></figure>')
        self.assertIn('src="https://www.youtube-nocookie.com/embed/61B4V7CIAh0"', cleaned)

    def test_word_and_browser_markup_is_normalised(self):
        self.assertEqual(clean_html('<div><b>a</b></div><div><i>b</i></div><h1>c</h1>'),
                         '<p><strong>a</strong></p><p><em>b</em></p><h2>c</h2>')
        self.assertEqual(clean_html('<p>один<p>два'), '<p>один</p><p>два</p>')

    def test_slug_is_transliterated_from_ukrainian(self):
        self.assertEqual(slug_from('Новий набір «Майстра дистиляції» 2027'),
                         'novyi-nabir-maistra-dystyliatsii-2027')
        self.assertEqual(slug_from('!!!'), 'novyna')

    def test_excerpt_cuts_on_a_word(self):
        text = excerpt('<p>' + 'слово ' * 80 + '</p>', limit=50)
        self.assertTrue(text.endswith('слово…'))
        self.assertLessEqual(len(text), 51)


@override_settings(MEDIA_ROOT=MEDIA)
class NewsFeedTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def test_home_shows_only_the_three_freshest(self):
        for n in range(5):
            published(f'Новина {n}', days_ago=n)
        Post.objects.create(title='Чернетка', body='<p>ще ні</p>')
        published('Завтрашня', days_ago=-1)
        news = list(self.client.get(reverse('core:home')).context['news'])
        self.assertEqual(FEED_SIZE, 3)
        self.assertEqual([p.title for p in news], ['Новина 0', 'Новина 1', 'Новина 2'])

    def test_old_news_leaves_the_feed_but_keeps_its_page(self):
        old = published('Стара', days_ago=10)
        for n in range(3):
            published(f'Свіжа {n}', days_ago=n)
        self.assertNotIn(old, self.client.get(reverse('core:home')).context['news'])
        self.assertContains(self.client.get(old.get_absolute_url()), 'Стара')

    def test_no_news_no_section(self):
        self.assertNotContains(self.client.get(reverse('core:home')), 'id="novyny"')

    def test_drafts_and_scheduled_are_not_on_the_site(self):
        draft = Post.objects.create(title='Чернетка', body='<p>x</p>')
        later = published('Пізніше', days_ago=-2)
        self.assertEqual(self.client.get(draft.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.get(later.get_absolute_url()).status_code, 404)

    def test_news_page_shows_the_text_and_others_from_the_feed(self):
        post = published('Відкрили набір', cover=photo())
        published('Інша новина', days_ago=1)
        page = self.client.get(reverse('core:news', args=[post.slug]))
        self.assertContains(page, '<h1>Відкрили набір</h1>', html=True)
        self.assertContains(page, '<p>Відкрили набір: текст.</p>', html=True)
        self.assertEqual([p.title for p in page.context['others']], ['Інша новина'])
        self.assertEqual(page.context['page_image'], post.cover.url)

    def test_card_takes_the_first_photo_from_the_text_without_a_cover(self):
        post = published('Без обкладинки')
        post.body = '<p>a</p><img src="/media/news/text/x.jpg" alt="">'
        post.save()
        self.assertEqual(post.image_url, '/media/news/text/x.jpg')

    def test_new_post_is_about_the_academy_unless_told_otherwise(self):
        self.assertEqual(Post.objects.create(title='x').rubric, Post.Rubric.ACADEMY)

    def test_slug_is_made_from_the_title_and_kept_unique(self):
        first = Post.objects.create(title='Дегустація')
        second = Post.objects.create(title='Дегустація')
        self.assertEqual((first.slug, second.slug), ('dehustatsiia', 'dehustatsiia-2'))


@override_settings(MEDIA_ROOT=MEDIA)
class NewsroomTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = User.objects.create_user('manager', password='pw', roles=[User.Role.MANAGER])
        cls.admin = User.objects.create_user('boss', password='pw', roles=[User.Role.SUPER_ADMIN])
        cls.teacher = User.objects.create_user('teacher', password='pw', roles=[User.Role.TEACHER])
        cls.student = User.objects.create_user('student', password='pw', roles=[User.Role.STUDENT])

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def form(self, **data):
        return {'title': 'Новий набір', 'body': '<p>Старт <b>15 листопада</b></p>', 'rubric': 'academy',
                'summary': '', 'published_at': '', 'slug': '', **data}

    def test_only_admins_and_managers_get_in(self):
        post = Post.objects.create(title='x')
        urls = [reverse('news_manage:list'), reverse('news_manage:add'),
                reverse('news_manage:edit', args=[post.pk])]
        for user in (self.teacher, self.student):
            self.client.force_login(user)
            for url in urls:
                self.assertRedirects(self.client.get(url), reverse('dashboard:home'),
                                     fetch_redirect_response=False)
            self.client.post(reverse('news_manage:delete', args=[post.pk]))
            self.assertTrue(Post.objects.filter(pk=post.pk).exists())
        self.client.logout()
        self.assertEqual(self.client.get(urls[0]).status_code, 302)
        for user in (self.manager, self.admin):
            self.client.force_login(user)
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_save_keeps_a_draft_and_publish_puts_it_on_the_site(self):
        self.client.force_login(self.manager)
        response = self.client.post(reverse('news_manage:add'), self.form(action='save'))
        post = Post.objects.get()
        self.assertRedirects(response, reverse('news_manage:edit', args=[post.pk]))
        self.assertEqual((post.status, post.published_at, post.author), ('draft', None, self.manager))
        self.assertEqual(post.body, '<p>Старт <strong>15 листопада</strong></p>')
        self.assertEqual(post.slug, 'novyi-nabir')

        self.client.post(reverse('news_manage:edit', args=[post.pk]), self.form(action='publish'))
        post.refresh_from_db()
        self.assertEqual(post.status, 'published')
        self.assertIsNotNone(post.published_at)
        self.assertIn(post, self.client.get(reverse('core:home')).context['news'])

        self.client.post(reverse('news_manage:edit', args=[post.pk]), self.form(action='unpublish'))
        post.refresh_from_db()
        self.assertEqual(post.status, 'draft')

    def test_rubric_is_chosen_in_the_editor_and_shown_on_the_card(self):
        self.client.force_login(self.manager)
        self.client.post(reverse('news_manage:add'), self.form(action='publish', rubric='industry',
                                                               title='Новий закон про крафт'))
        post = Post.objects.get()
        self.assertEqual(post.rubric, Post.Rubric.INDUSTRY)
        home = self.client.get(reverse('core:home'))
        self.assertContains(home, '<span class="news-rubric news-rubric-industry">Галузь</span>', html=True)
        self.assertContains(self.client.get(post.get_absolute_url()), 'news-rubric-industry')

    def test_future_date_schedules_the_post(self):
        self.client.force_login(self.manager)
        later = (timezone.localtime() + dt.timedelta(days=3)).strftime('%Y-%m-%dT%H:%M')
        self.client.post(reverse('news_manage:add'), self.form(action='publish', published_at=later))
        post = Post.objects.get()
        self.assertTrue(post.is_scheduled)
        self.assertNotIn(post, Post.objects.feed())

    def test_cover_is_shrunk_for_the_web(self):
        self.client.force_login(self.manager)
        self.client.post(reverse('news_manage:add'), {**self.form(action='save'), 'cover': photo(size=(3000, 2000))})
        cover = Image.open(Post.objects.get().cover.path)
        self.assertEqual(cover.size, (1600, 1067))

    def test_preview_renders_without_saving(self):
        self.client.force_login(self.manager)
        page = self.client.post(reverse('news_manage:preview_new'),
                                self.form(body='<p>Чорновик<script>x</script></p>'))
        self.assertContains(page, 'Попередній перегляд')
        self.assertContains(page, '<p>Чорновик</p>', html=True)
        self.assertNotContains(page, '<script>x</script>')
        self.assertFalse(Post.objects.exists())

    def test_photo_dropped_into_the_text_is_stored_and_returned(self):
        self.client.force_login(self.manager)
        response = self.client.post(reverse('news_manage:image_upload'), {'image': photo()})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['url'].startswith('/media/news/text/'))
        bad = self.client.post(reverse('news_manage:image_upload'),
                               {'image': SimpleUploadedFile('a.jpg', b'not an image')})
        self.assertEqual(bad.status_code, 400)

    def test_list_marks_which_posts_are_in_the_feed(self):
        old = published('Стара', days_ago=10)
        fresh = [published(f'Свіжа {n}', days_ago=n) for n in range(3)]
        self.client.force_login(self.manager)
        page = self.client.get(reverse('news_manage:list'))
        self.assertEqual(page.context['feed_ids'], {p.pk for p in fresh})
        self.assertNotIn(old.pk, page.context['feed_ids'])
        self.assertContains(page, 'поза стрічкою')

    def test_delete(self):
        post = published('Помилкова')
        self.client.force_login(self.manager)
        self.assertRedirects(self.client.post(reverse('news_manage:delete', args=[post.pk])),
                             reverse('news_manage:list'))
        self.assertFalse(Post.objects.exists())

    def test_dashboard_and_menu_lead_to_the_news(self):
        self.client.force_login(self.manager)
        page = self.client.get(reverse('dashboard:home'))
        self.assertContains(page, reverse('news_manage:list'))
        self.client.force_login(self.teacher)
        self.assertNotContains(self.client.get(reverse('dashboard:home')), reverse('news_manage:list'))
