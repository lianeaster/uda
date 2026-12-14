"""Навчальні матеріали: програми, література, відео.

Файли лежать не в `MEDIA_ROOT`: медіа nginx віддає кожному, хто знає адресу,
а тут доступ залежить від ролі. Тож вони живуть в окремій папці
(`settings.LEARNING_FILES_ROOT`, на сервері — /srv/uda/learning/), і віддає їх
лише `MaterialFileView` після перевірки, кому що видно.

    learning/
        programs/     навчальні програми
        literature/   доступна література
        video/        відео-файли

Назва файла на диску — випадкова (`3f9c….pdf`): справжню, з кирилицею й
пробілами, тримає `original_name`, з нею файл і завантажується. Так дві
«Програма.pdf» не перетруть одна одну, а адресу не вгадати.
"""

import mimetypes
import os
import uuid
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
    """`video/3f9c….mp4` — папка за розділом, назва випадкова, розширення справжнє."""
    ext = Path(filename).suffix.lower()[:10]
    return f'{instance.category}/{uuid.uuid4().hex}{ext}'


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


class MaterialQuerySet(models.QuerySet):
    def visible_to(self, user):
        return self.filter(access__in=Material.levels_for(user))


class Material(models.Model):
    class Category(models.TextChoices):
        # Значення — і назва папки на диску.
        PROGRAM = 'programs', 'Навчальні програми'
        LITERATURE = 'literature', 'Література'
        VIDEO = 'video', 'Відео'

    class Access(models.TextChoices):
        ALL = 'all', 'Для всіх'
        STAFF = 'staff', 'Для викладачів і менеджерів'
        MANAGERS = 'managers', 'Лише для менеджерів'

    title = models.CharField('Назва', max_length=200)
    description = models.TextField('Опис', blank=True)
    category = models.CharField('Розділ', max_length=20, choices=Category.choices)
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
        ordering = ['category', 'title']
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
