from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.views import View

from accounts.mixins import UserManagementRequiredMixin

from .forms import MaterialEditForm, MaterialForm
from .models import Material

ICONS = {
    Material.Category.PROGRAM: 'ic-checklist',
    Material.Category.LITERATURE: 'ic-news',
    Material.Category.VIDEO: 'ic-play',
}


def _is_xhr(request):
    return request.headers.get('X-Requested-With') == 'XMLHttpRequest'


class MaterialListView(LoginRequiredMixin, View):
    """Три розділи — програми, література, відео. Кожен бачить те, що йому відкрито;
    менеджмент ще й додає, змінює й видаляє."""

    template_name = 'materials/material_list.html'

    def get(self, request, form=None):
        user = request.user
        materials = Material.objects.visible_to(user).select_related('uploaded_by')
        by_category = {value: [] for value in Material.Category.values}
        for material in materials:
            by_category[material.category].append(material)
        context = {
            'sections': [{
                'category': value,
                'label': label,
                'icon': ICONS[value],
                'items': by_category[value],
            } for value, label in Material.Category.choices],
            'total': len(materials),
            # Позначку доступу варто показувати лише тому, хто бачить більше одного рівня.
            'show_access': len(Material.levels_for(user)) > 1,
            'max_size': settings.LEARNING_FILE_MAX_SIZE,
        }
        if user.can_manage_users:
            context['form'] = form or MaterialForm(actor=user)
        return render(request, self.template_name, context)


class MaterialCreateView(UserManagementRequiredMixin, View):
    def post(self, request):
        form = MaterialForm(request.POST, request.FILES, actor=request.user)
        if not form.is_valid():
            if _is_xhr(request):
                errors = [str(e) for errors in form.errors.values() for e in errors]
                return JsonResponse({'errors': errors}, status=400)
            return MaterialListView().get(request, form=form)
        material = form.save()
        messages.success(request, f'«{material.title}» додано до розділу «{material.get_category_display()}».')
        target = f'{reverse("materials:list")}#{material.category}'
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
        return redirect(f'{reverse("materials:list")}#{material.category}')


class MaterialDeleteView(UserManagementRequiredMixin, View):
    def post(self, request, pk):
        material = get_object_or_404(Material, pk=pk)
        material.delete()   # файл із диска прибирає сигнал у models.py
        messages.success(request, f'«{material.title}» видалено.')
        return redirect(f'{reverse("materials:list")}#{material.category}')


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
    """Відео у плеєрі з водяним знаком: ПІБ, логін і дата того, хто дивиться.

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
            'mark': f'{user.display_name} · {user.username} · {timezone.localdate():%d.%m.%Y}',
            'tiles': range(9),
            'can_download': material.can_download(user),
        })
