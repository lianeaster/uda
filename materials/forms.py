from pathlib import Path

from django import forms
from django.conf import settings
from django.template.defaultfilters import filesizeformat

from .models import Folder, FolderTree, Material

TOP = 'Верхній рівень'


class FolderForm(forms.ModelForm):
    """Нова папка або перейменування й перенесення наявної."""

    class Meta:
        model = Folder
        fields = ['name', 'parent']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['parent'].choices = [('', TOP), *FolderTree().choices(without=self.instance.pk)]

    def clean_name(self):
        return ' '.join(self.cleaned_data['name'].split())

    def clean_parent(self):
        parent = self.cleaned_data['parent']
        # Список на сторінці міг застаріти, а коло з папок зробило б їх недосяжними.
        if parent and self.instance.pk in [folder.pk for folder in FolderTree().path(parent.pk)]:
            raise forms.ValidationError('Папку не можна покласти в саму себе.')
        return parent

    def clean(self):
        cleaned = super().clean()
        name = cleaned.get('name')
        if name and 'parent' in cleaned:
            siblings = Folder.objects.filter(parent=cleaned['parent']).exclude(pk=self.instance.pk)
            if name.lower() in {other.lower() for other in siblings.values_list('name', flat=True)}:
                self.add_error('name', f'Папка «{name}» тут уже є.')
        return cleaned


class MaterialForm(forms.ModelForm):
    """Новий файл. Назву можна не писати — візьметься з назви файла."""

    class Meta:
        model = Material
        fields = ['file', 'folder', 'access', 'title', 'description']
        # Файл лягає в ту папку, яку зараз відкрито.
        widgets = {'description': forms.Textarea(attrs={'rows': 2}), 'folder': forms.HiddenInput}

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.actor = actor
        self.fields['title'].required = False
        self.fields['title'].help_text = 'Порожньо — як у назві файла.'

    def clean_file(self):
        upload = self.cleaned_data['file']
        limit = settings.LEARNING_FILE_MAX_SIZE
        if upload.size > limit:
            raise forms.ValidationError(
                f'Файл завеликий: {filesizeformat(upload.size)}, а можна до {filesizeformat(limit)}.')
        return upload

    def save(self, commit=True):
        material = super().save(commit=False)
        upload = self.cleaned_data['file']
        material.original_name = Path(upload.name).name[:255]
        material.size = upload.size
        material.title = material.title or Path(upload.name).stem[:200]
        material.uploaded_by = self.actor
        if commit:
            material.save()
        return material


class MaterialEditForm(forms.ModelForm):
    """Змінити підпис і доступ або перекласти в іншу папку. Інший файл — новий матеріал."""

    class Meta:
        model = Material
        fields = ['title', 'folder', 'access', 'description']
        widgets = {'description': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['folder'].choices = [('', TOP), *FolderTree().choices()]
