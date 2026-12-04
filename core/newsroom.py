"""Новини Академії дистиляції на платформі: список і редактор.

Редактор — як у Blogger: назва зверху, текст на «аркуші» з панеллю
форматування, збоку налаштування (обкладинка, короткий опис, дата, посилання),
угорі «Попередній перегляд» і «Опублікувати». Поки що це розділ навчальної
платформи — як і магазин. Доступ — менеджер і супер-адмін.
"""

from django.contrib import messages
from django.core.files.storage import default_storage
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View
from django.views.generic import ListView

from accounts.mixins import UserManagementRequiredMixin

from .forms import PostForm, PostImageForm, web_image
from .models import FEED_SIZE, Post
from .richtext import clean_html

# Що робить кожна кнопка вгорі редактора (`name="action"`).
PUBLISH, SAVE, UNPUBLISH = 'publish', 'save', 'unpublish'


class PostListView(UserManagementRequiredMixin, ListView):
    template_name = 'core/manage/post_list.html'
    context_object_name = 'posts'

    def get_queryset(self):
        return Post.objects.select_related('author')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['feed_ids'] = set(Post.objects.feed().values_list('pk', flat=True))
        context['feed_size'] = FEED_SIZE
        return context


class PostEditView(UserManagementRequiredMixin, View):
    """Нова новина (без `pk`) або вже наявна — та сама сторінка."""

    template_name = 'core/manage/post_form.html'

    def _post(self, pk):
        return get_object_or_404(Post, pk=pk) if pk else Post(author=self.request.user)

    def _render(self, request, post, form):
        return render(request, self.template_name, {
            'post': post, 'form': form,
            # Те, що на «аркуші»: після помилки — щойно надіслане, очищене.
            'body_html': clean_html(form['body'].value() or ''),
            'in_feed': post.pk in set(Post.objects.feed().values_list('pk', flat=True)),
            'feed_size': FEED_SIZE,
        })

    def get(self, request, pk=None):
        post = self._post(pk)
        return self._render(request, post, PostForm(instance=post))

    def post(self, request, pk=None):
        post = self._post(pk)
        was_published = post.status == Post.Status.PUBLISHED
        form = PostForm(request.POST, request.FILES, instance=post)
        if not form.is_valid():
            messages.error(request, 'Не збережено — гляньте на позначені поля.')
            return self._render(request, post, form)

        action = request.POST.get('action', SAVE)
        if action == PUBLISH:
            post.status = Post.Status.PUBLISHED
        elif action == UNPUBLISH:
            post.status = Post.Status.DRAFT
        if post.status == Post.Status.PUBLISHED and not post.published_at:
            post.published_at = timezone.now()
        form.save()

        if post.is_scheduled:
            when = timezone.localtime(post.published_at).strftime('%d.%m.%Y о %H:%M')
            messages.success(request, f'«{post.title}» з’явиться на сайті {when}.')
        elif post.status == Post.Status.PUBLISHED:
            messages.success(request, f'«{post.title}» {"оновлено" if was_published else "опубліковано"}.')
        elif was_published:
            messages.success(request, f'«{post.title}» знято з сайту — тепер це чернетка.')
        else:
            messages.success(request, 'Чернетку збережено.')
        return redirect('news_manage:edit', pk=post.pk)


class PostPreviewView(UserManagementRequiredMixin, View):
    """Сторінка новини так, як її побачать на сайті, — з того, що зараз у
    редакторі, без збереження. Нове фото обкладинки сюди не потрапляє, доки
    його не збережено (файл ще ніде не лежить)."""

    def post(self, request, pk=None):
        original = get_object_or_404(Post, pk=pk) if pk else Post()
        form = PostForm(request.POST, instance=Post(cover=original.cover))
        form.is_valid()
        post = form.instance
        post.cover = original.cover
        post.body = form.cleaned_data.get('body', '')
        post.published_at = post.published_at or original.published_at or timezone.now()
        return render(request, 'core/news.html', {
            'post': post, 'preview': True,
            'page_title': post.title or 'Без назви',
            'others': Post.objects.published().exclude(pk=original.pk)[:FEED_SIZE - 1],
        })


class PostDeleteView(UserManagementRequiredMixin, View):
    def post(self, request, pk):
        post = get_object_or_404(Post, pk=pk)
        post.delete()
        messages.success(request, f'Новину «{post.title}» видалено.')
        return redirect('news_manage:list')


class PostImageUploadView(UserManagementRequiredMixin, View):
    """Фото в текст: редактор шле файл, у відповідь — його адреса."""

    def post(self, request):
        form = PostImageForm(request.POST, request.FILES)
        if not form.is_valid():
            return JsonResponse({'error': 'Це не схоже на фото. Підійдуть JPG, PNG, GIF чи WebP.'},
                                status=400)
        image = web_image(form.cleaned_data['image'])
        name = default_storage.save(f'news/text/{image.name}', image)
        return JsonResponse({'url': default_storage.url(name)})
