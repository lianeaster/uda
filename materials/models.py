"""Навчальні матеріали: папки й файли в них, як у файловому менеджері.

Файли лежать не в `MEDIA_ROOT`: медіа nginx віддає кожному, хто знає адресу,
а тут доступ залежить від ролі. Тож вони живуть в окремій папці
(`settings.LEARNING_FILES_ROOT`, на сервері — /srv/uda/learning/), і віддає їх
лише `MaterialFileView` після перевірки, кому що видно.

    learning/
        files/    усе, крім відео
        video/    відео — окремо, бо в щоденний бекап воно не йде

Папки, які бачить людина (`Folder`), — лише записи в базі: перейменувати чи
перенести їх можна, не чіпаючи диска. У `programs/` і `literature/` лежать
файли, додані до появи папок.

Назва файла на диску — випадкова (`3f9c….pdf`): справжню, з кирилицею й
пробілами, тримає `original_name`, з нею файл і завантажується. Так дві
«Програма.pdf» не перетруть одна одну, а адресу не вгадати.
"""

import mimetypes
import os
import re
import uuid
from collections import Counter
from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.urls import reverse


class LearningFileStorage(FileSystemStorage):
    """Папка навчальних файлів. Публічних адрес у неї немає — лише через view.

    Шлях читається з налаштувань щоразу, а не запам'ятовується при старті:
    так тести можуть підмінити його на тимчасову папку.
    """

    @property
    def base_location(self):
        return settings.LEARNING_FILES_ROOT

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    def url(self, name):
        raise ValueError('Навчальні файли не мають прямої адреси — лише Material.get_absolute_url().')


learning_storage = LearningFileStorage()


def get_learning_storage():
    return learning_storage


def upload_path(instance, filename):
    """`video/3f9c….mp4` — назва випадкова, розширення справжнє."""
    ext = Path(filename).suffix.lower()[:10]
    kind = mimetypes.guess_type(f'x{ext}')[0] or ''
    directory = 'video' if ext in PLAYS_IN_BROWSER or kind.startswith('video/') else 'files'
    return f'{directory}/{uuid.uuid4().hex}{ext}'


# Що браузер уміє показати сам — такі файли відкриваються у вкладці.
# Решта (docx, pptx, zip, html…) лише завантажується: відкритий «на місці»
# html чи svg з нашого домену міг би виконати чужий скрипт.
# Відео, яке браузер грає сам. Такі файли студенти й викладачі дивляться лише
# в плеєрі з водяним знаком (`MaterialWatchView`), а не завантажують.
PLAYS_IN_BROWSER = {'.mp4', '.m4v', '.webm', '.mov', '.ogv'}

OPENS_IN_BROWSER = {
    '.pdf', '.txt',
    '.jpg', '.jpeg', '.png', '.gif', '.webp',
    '.mp4', '.m4v', '.webm', '.mov', '.ogv',
    '.mp3', '.m4a', '.ogg', '.wav',
}


# Абетка для сортування: база ставить «і», «ї», «є» й «ґ» після «я».
_ALPHABET = {letter: f'{index:02}' for index, letter in
             enumerate('абвгґдеєжзиіїйклмнопрстуфхцчшщьюя')}


def name_key(name):
    """Порядок назв, як у файловому менеджері: «Лекція 2» — перед «Лекція 10»."""
    return [(0, int(part), '') if part[0] in '0123456789'
            else (1, 0, ''.join(f'я{_ALPHABET[c]}' if c in _ALPHABET else c for c in part))
            for part in re.findall(r'[0-9]+|[^0-9]+', name.lower())]


class Folder(models.Model):
    """Папка в «Навчальних матеріалах»; `parent` порожній — лежить на верхньому рівні.

    Свого рівня доступу в неї немає: хто бачить файл, вирішує файл. Папку без
    жодного видимого файла (зокрема й глибше) людина не бачить узагалі — її
    назва теж може щось сказати. Менеджмент бачить усі (`FolderTree`).
    """

    name = models.CharField('Назва папки', max_length=120)
    parent = models.ForeignKey(
        'self', on_delete=models.PROTECT, null=True, blank=True,
        related_name='children', verbose_name='Де лежить',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'Папка матеріалів'
        verbose_name_plural = 'Папки матеріалів'

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse('materials:folder', args=[self.pk])


class FolderTree:
    """Усе дерево папок очима однієї людини — двома запитами на сторінку.

    Папок десятки, тож дерево простіше тримати в пам'яті, ніж ходити в базу
    за кожним рівнем.
    """

    def __init__(self, user=None):
        """`user=None` — усі папки без огляду на доступ (для форм менеджменту)."""
        self.folders = {folder.pk: folder for folder in Folder.objects.all()}
        self.files = Counter()
        if user is not None:
            self.files.update(Material.objects.visible_to(user).order_by()
                              .values_list('folder_id', flat=True))
        if user is None or user.can_manage_users:
            self.visible = set(self.folders)
        else:
            self.visible = {folder.pk for pk in self.files if pk for folder in self.path(pk)}

    def path(self, pk):
        """Папки від верхнього рівня до цієї включно."""
        path = []
        while pk:
            folder = self.folders[pk]
            path.append(folder)
            pk = folder.parent_id
        return path[::-1]

    def label(self, pk):
        return ' / '.join(folder.name for folder in self.path(pk))

    def children(self, pk=None):
        """Видимі папки всередині цієї; у кожної — скільки в ній папок і файлів."""
        inside = Counter(self.folders[key].parent_id for key in self.visible)
        children = [self.folders[key] for key in self.visible if self.folders[key].parent_id == pk]
        for folder in children:
            folder.folder_count, folder.file_count = inside[folder.pk], self.files[folder.pk]
        return sorted(children, key=lambda folder: name_key(folder.name))

    def choices(self, without=None):
        """Для списку «куди покласти»: повні шляхи. `without` — папка, яку саме
        переносять: у себе саму чи глибше в себе її не покладеш."""
        return [(key, self.label(key)) for key in sorted(
            (key for key in self.folders
             if without is None or without not in [folder.pk for folder in self.path(key)]),
            key=lambda key: [name_key(folder.name) for folder in self.path(key)])]


# Рід файла — його піктограма в списку: малюнок (`file-icons.html`) і колір
# (`.file-icon-*` у platform.css). Чого тут немає, те — «інший файл».
FILE_KINDS = {
    'pdf': '.pdf',
    'text': '.doc .docx .odt .rtf .pages .txt .md',
    'sheet': '.xls .xlsx .xlsm .ods .csv .numbers',
    'slides': '.ppt .pptx .ppsx .odp .key',
    'image': '.jpg .jpeg .png .gif .webp .heic .svg .bmp .tif .tiff',
    'video': '.mp4 .m4v .webm .mov .ogv .avi .mkv .wmv .mpg .mpeg',
    'audio': '.mp3 .m4a .ogg .wav .aac .flac',
    'book': '.epub .fb2 .mobi .djvu',
    'archive': '.zip .rar .7z .tar .gz',
}
KIND_BY_EXTENSION = {ext: kind for kind, exts in FILE_KINDS.items() for ext in exts.split()}


class MaterialQuerySet(models.QuerySet):
    def visible_to(self, user):
        return self.filter(access__in=Material.levels_for(user))


class Material(models.Model):
    class Access(models.TextChoices):
        ALL = 'all', 'Для всіх'
        STAFF = 'staff', 'Для викладачів і менеджерів'
        MANAGERS = 'managers', 'Лише для менеджерів'

    title = models.CharField('Назва', max_length=200)
    description = models.TextField('Опис', blank=True)
    folder = models.ForeignKey(
        Folder, on_delete=models.PROTECT, null=True, blank=True,
        related_name='materials', verbose_name='Папка',
    )
    access = models.CharField(
        'Хто бачить', max_length=20, choices=Access.choices, default=Access.ALL,
        help_text='«Для всіх» — студенти, викладачі й менеджери.',
    )
    file = models.FileField('Файл', storage=get_learning_storage, upload_to=upload_path,
                            max_length=255)
    original_name = models.CharField('Назва файла', max_length=255)
    size = models.PositiveBigIntegerField('Розмір, байт', default=0)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='uploaded_materials', verbose_name='Додав(ла)',
    )
    uploaded_at = models.DateTimeField('Додано', auto_now_add=True)

    objects = MaterialQuerySet.as_manager()

    class Meta:
        ordering = ['title']
        verbose_name = 'Навчальний матеріал'
        verbose_name_plural = 'Навчальні матеріали'

    def __str__(self):
        return self.title

    @classmethod
    def levels_for(cls, user):
        """Рівні доступу, відкриті цій людині. Ролі додаються: найширша перемагає."""
        if not user.is_authenticated:
            return []
        if user.can_manage_users:
            return [cls.Access.ALL, cls.Access.STAFF, cls.Access.MANAGERS]
        if user.is_teacher:
            return [cls.Access.ALL, cls.Access.STAFF]
        if user.is_student:
            return [cls.Access.ALL]
        return []

    def get_absolute_url(self):
        return reverse('materials:open', args=[self.pk])

    @property
    def download_url(self):
        return f'{self.get_absolute_url()}?download=1'

    @property
    def extension(self):
        return Path(self.original_name).suffix.lower()

    @property
    def folder_url(self):
        """Де файл лежить — туди вертаються з його сторінок."""
        return self.folder.get_absolute_url() if self.folder else reverse('materials:list')

    @property
    def kind(self):
        """Рід файла для піктограми: «pdf», «slides»…"""
        return KIND_BY_EXTENSION.get(self.extension, 'other')

    @property
    def kind_label(self):
        """Підпис на піктограмі: розширення без крапки, «PDF»."""
        return self.extension[1:5].upper() or 'ФАЙЛ'

    @property
    def is_video(self):
        return self.extension in PLAYS_IN_BROWSER

    @property
    def view_url(self):
        """Куди веде назва в списку: відео — у плеєр, решта — сам файл."""
        return reverse('materials:watch', args=[self.pk]) if self.is_video else self.get_absolute_url()

    def can_download(self, user):
        """Відео з водяним знаком забирати собі не можна — лише менеджменту."""
        return not self.is_video or user.can_manage_users

    @property
    def opens_in_browser(self):
        return self.extension in OPENS_IN_BROWSER

    @property
    def content_type(self):
        return mimetypes.guess_type(self.original_name)[0] or 'application/octet-stream'


@receiver(post_delete, sender=Material)
def _remove_file(sender, instance, **kwargs):
    """Запис зник — файл із диска теж. І з адмінки, і масовим видаленням."""
    if instance.file:
        instance.file.delete(save=False)
