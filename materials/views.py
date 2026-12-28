from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import ProtectedError
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.views import View

from accounts.mixins import UserManagementRequiredMixin

from .forms import FolderForm, MaterialEditForm, MaterialForm
from .models import Folder, FolderTree, Material, name_key


def _is_xhr(request):
    return request.headers.get('X-Requested-With') == 'XMLHttpRequest'


def _folder_url(folder):
    return folder.get_absolute_url() if folder else reverse('materials:list')


class MaterialListView(LoginRequiredMixin, View):
    """Одна папка: що в ній лежить і шлях до неї. Без `pk` — верхній рівень.

    Кожен бачить те, що йому відкрито; менеджмент ще й додає файли та папки,
    змінює, переносить і видаляє.
    """

    template_name = 'materials/material_list.html'

    def get(self, request, pk=None):
        return self.render_page(request, pk)

    def render_page(self, request, pk=None, form=None, folder_form=None):
        user = request.user
        tree = FolderTree(user)
        if pk is not None and pk not in tree.visible:
            raise Http404('Такої папки немає.')
        path = tree.path(pk)
        files = Material.objects.visible_to(user).filter(folder=pk).select_related('uploaded_by')
        context = {
            'folder': path[-1] if path else None,
            'crumbs': path[:-1],
            'folders': tree.children(pk),
            'files': sorted(files, key=lambda material: name_key(material.title)),
            # Позначку доступу варто показувати лише тому, хто бачить більше одного рівня.
            'show_access': len(Material.levels_for(user)) > 1,
            'max_size': settings.LEARNING_FILE_MAX_SIZE,
        }
        if user.can_manage_users:
            context['form'] = form or MaterialForm(actor=user, initial={'folder': pk})
            context['folder_form'] = folder_form or FolderForm(initial={'parent': pk}, prefix='new')
        return render(request, self.template_name, context)


class FolderCreateView(UserManagementRequiredMixin, View):
    def post(self, request):
        form = FolderForm(request.POST, prefix='new')
        if not form.is_valid():
            parent = form.cleaned_data.get('parent')
            return MaterialListView().render_page(
                request, parent.pk if parent else None, folder_form=form)
        folder = form.save()
        messages.success(request, f'Папку «{folder.name}» створено.')
        return redirect(_folder_url(folder.parent))


class FolderEditView(UserManagementRequiredMixin, View):
    """Перейменувати папку чи перенести її в іншу — разом з усім, що всередині."""

    template_name = 'materials/folder_form.html'

    def _render(self, request, pk, form):
        # Назва з бази: у `form.instance` після помилки вже лежить введена.
        return render(request, self.template_name, {'folder': Folder.objects.get(pk=pk), 'form': form})

    def get(self, request, pk):
        return self._render(request, pk, FolderForm(instance=get_object_or_404(Folder, pk=pk)))

    def post(self, request, pk):
        form = FolderForm(request.POST, instance=get_object_or_404(Folder, pk=pk))
        if not form.is_valid():
            return self._render(request, pk, form)
        folder = form.save()
        messages.success(request, f'Папку «{folder.name}» збережено.')
        return redirect(folder)


class FolderDeleteView(UserManagementRequiredMixin, View):
    """Видаляється лише порожня: разом із папкою файли назавжди не зникають."""

    def post(self, request, pk):
        folder = get_object_or_404(Folder, pk=pk)
        try:
            folder.delete()
        except ProtectedError:
            messages.error(request, f'Папка «{folder.name}» не порожня — спершу перенесіть чи видаліть те, що в ній.')
            return redirect(folder)
        messages.success(request, f'Папку «{folder.name}» видалено.')
        return redirect(_folder_url(folder.parent))


class MaterialCreateView(UserManagementRequiredMixin, View):
    def post(self, request):
        form = MaterialForm(request.POST, request.FILES, actor=request.user)
        if not form.is_valid():
            if _is_xhr(request):
                errors = [str(e) for errors in form.errors.values() for e in errors]
                return JsonResponse({'errors': errors}, status=400)
            folder = form.cleaned_data.get('folder')
            return MaterialListView().render_page(request, folder.pk if folder else None, form=form)
        material = form.save()
        messages.success(request, f'«{material.title}» додано.')
        target = material.folder_url
        if _is_xhr(request):
            return JsonResponse({'url': target})
        return redirect(target)


class MaterialEditView(UserManagementRequiredMixin, View):
    template_name = 'materials/material_form.html'

    def get(self, request, pk):
        material = get_object_or_404(Material, pk=pk)
        return render(request, self.template_name,
                      {'material': material, 'form': MaterialEditForm(instance=material)})

    def post(self, request, pk):
        material = get_object_or_404(Material, pk=pk)
        form = MaterialEditForm(request.POST, instance=material)
        if not form.is_valid():
            return render(request, self.template_name, {'material': material, 'form': form})
        form.save()
        messages.success(request, f'«{material.title}» збережено.')
        return redirect(material.folder_url)


class MaterialDeleteView(UserManagementRequiredMixin, View):
    def post(self, request, pk):
        material = get_object_or_404(Material, pk=pk)
        material.delete()   # файл із диска прибирає сигнал у models.py
        messages.success(request, f'«{material.title}» видалено.')
        return redirect(material.folder_url)


class MaterialFileView(LoginRequiredMixin, View):
    """Сам файл — лише тому, кому він відкритий.

    На проді Django лише перевіряє доступ, а файл віддає nginx через
    `X-Accel-Redirect` (internal-локація, див. deploy/nginx.conf): так відео
    перемотується (Range-запити), а воркер gunicorn не зайнятий хвилинами,
    поки хтось тягне гігабайт. Без `LEARNING_FILES_ACCEL` (розробка) віддає
    сам Django.

    Чужий файл — 404, а не 403: студентові не треба знати, що він існує.
    """

    def get(self, request, pk):
        material = get_object_or_404(Material.objects.visible_to(request.user), pk=pk)
        if material.is_video and not material.can_download(request.user):
            # Відео студент бачить лише в плеєрі з водяним знаком. Плеєр тягне
            # файл як `Sec-Fetch-Dest: video`; адреса, відкрита у вкладці
            # (`document`), чи «завантажити» ведуть назад у плеєр.
            if (request.GET.get('download') == '1'
                    or request.headers.get('Sec-Fetch-Dest') == 'document'):
                return redirect('materials:watch', pk=material.pk)
        as_attachment = request.GET.get('download') == '1' or not material.opens_in_browser
        accel = settings.LEARNING_FILES_ACCEL
        if accel:
            response = HttpResponse(content_type=material.content_type)
            response['X-Accel-Redirect'] = accel.rstrip('/') + '/' + quote(material.file.name)
        else:
            try:
                handle = material.file.open('rb')
            except FileNotFoundError:
                raise Http404('Файла немає на диску.')
            response = FileResponse(handle, content_type=material.content_type)
        response['Content-Disposition'] = content_disposition_header(
            as_attachment, material.original_name)
        response['Cache-Control'] = 'private, no-cache'
        return response


class MaterialWatchView(LoginRequiredMixin, View):
    """Відео у плеєрі з водяним знаком: ПІБ того, хто дивиться, і дата.

    Заборонити скриншот чи запис екрана браузер не дає нікому. Знак робить
    інше: будь-яка копія показує, хто її зробив. Кнопки плеєра свої — штатне
    «на весь екран» розгортає сам <video>, і знак лишився б позаду.
    """

    template_name = 'materials/material_watch.html'

    def get(self, request, pk):
        material = get_object_or_404(Material.objects.visible_to(request.user), pk=pk)
        if not material.is_video:
            return redirect(material.get_absolute_url())
        user = request.user
        return render(request, self.template_name, {
            'material': material,
            'mark': f'{user.display_name} · {timezone.localdate():%d.%m.%Y}',
            'tiles': range(9),
            'can_download': material.can_download(user),
        })
