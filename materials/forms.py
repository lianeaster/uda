from pathlib import Path

from django import forms
from django.conf import settings
from django.template.defaultfilters import filesizeformat

from .models import Material


class MaterialForm(forms.ModelForm):
    """Новий файл. Назву можна не писати — візьметься з назви файла."""

    class Meta:
        model = Material
        fields = ['file', 'category', 'access', 'title', 'description']
        widgets = {'description': forms.Textarea(attrs={'rows': 2})}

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
    """Змінити підпис і доступ. Файл і розділ лишаються: інший файл — новий матеріал."""

    class Meta:
        model = Material
        fields = ['title', 'access', 'description']
        widgets = {'description': forms.Textarea(attrs={'rows': 3})}
