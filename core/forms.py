import io
import os
import uuid

from django import forms
from django.core import validators
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps

from . import richtext, services
from .models import ContactRequest, Post

# Фото з телефона — 4000 px і кілька мегабайтів; сайтові досить 1600.
MAX_SIDE = 1600


def web_image(upload):
    """Фото, зменшене для сайту, під новим випадковим іменем (без теки).

    Повертає ContentFile; GIF лишається як є, бо зменшення вбило б анімацію.
    Поворот із EXIF застосовуємо до пікселів: інакше фото з телефона лягло б
    на бік.
    """
    ext = os.path.splitext(upload.name)[1].lower()
    name = uuid.uuid4().hex[:12]
    if ext == '.gif':
        return ContentFile(upload.read(), name=name + '.gif')
    upload.seek(0)
    image = ImageOps.exif_transpose(Image.open(upload))
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    buffer = io.BytesIO()
    if image.mode in ('RGBA', 'LA', 'P') and ext == '.png':
        image.save(buffer, 'PNG', optimize=True)
        name += '.png'
    else:
        image.convert('RGB').save(buffer, 'JPEG', quality=85, optimize=True, progressive=True)
        name += '.jpg'
    return ContentFile(buffer.getvalue(), name=name)


class ContactRequestForm(forms.ModelForm):
    consent = forms.BooleanField(label='Погоджуюсь з політикою конфіденційності', required=True)

    class Meta:
        model = ContactRequest
        fields = ['name', 'phone', 'email', 'interest']
        labels = {
            'name': "Ім'я",
            'phone': 'Телефон',
            'email': 'Email',
            'interest': 'Що вас цікавить',
        }
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': "Ваше ім'я"}),
            'phone': forms.TextInput(attrs={'type': 'tel', 'placeholder': '+380'}),
            'email': forms.EmailInput(attrs={'placeholder': 'you@mail.com'}),
            'interest': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Курс, консультація, власна дистилерія…',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['email'].required = False
        self.fields['interest'].required = False


class ConstructorRequestForm(ContactRequestForm):
    """Запис на курс із конструктора: та сама заявка плюс те, що він підібрав.

    `interest` (обраний курс) і `details` (відповіді й програма) заповнює
    сторінка, людина їх не бачить. `state` у базу не йде — це відповіді в
    стислому вигляді, щоб після помилки у формі показати той самий результат.
    """

    state = forms.CharField(required=False, max_length=600, widget=forms.HiddenInput)

    class Meta(ContactRequestForm.Meta):
        fields = ['name', 'phone', 'email', 'interest', 'details']
        widgets = {
            **ContactRequestForm.Meta.widgets,
            'interest': forms.HiddenInput,
            'details': forms.HiddenInput,
        }

    def clean_details(self):
        # Текст складає скрипт, але надіслати можна будь-що — обрізаємо.
        return self.cleaned_data['details'][:4000]

    def save(self, commit=True):
        self.instance.source = ContactRequest.Source.CONSTRUCTOR
        if not self.instance.interest:
            self.instance.interest = 'Конструктор курсів'
        return super().save(commit)


class ProjectRequestForm(forms.Form):
    """«Розкажіть нам про ваш проєкт» — заявка на послуги Академії.

    Питає завдання (`services.PROJECT_TASKS`), стадію проєкту, опис і один
    контакт — телефон або пошту, як людині зручніше. Лягає в ту саму таблицю
    заявок (`ContactRequest`, джерело «Проєкт»): завдання — в `interest`,
    решта — в `details`. `package` і `page` людина не бачить: їх ставить
    сторінка (з якого пакета чи напряму прийшла заявка) — щоб менеджер знав,
    звідки людина, зокрема з реклами.
    """

    task = forms.ChoiceField(label='Яке завдання ви хочете вирішити?',
                             choices=services.PROJECT_TASKS, widget=forms.RadioSelect,
                             error_messages={'required': 'Оберіть завдання.'})
    stage = forms.ChoiceField(
        label='Стадія вашого проєкту', required=False,
        choices=[('', 'Оберіть стадію')] + [(s, s) for s in services.PROJECT_STAGES],
    )
    description = forms.CharField(
        label='Короткий опис завдання', required=False, max_length=4000,
        widget=forms.Textarea(attrs={'rows': 4,
                                     'placeholder': 'Розкажіть, над чим плануєте працювати…'}),
    )
    name = forms.CharField(label="Ваше ім'я", max_length=200,
                           widget=forms.TextInput(attrs={'placeholder': "Ім'я",
                                                         'autocomplete': 'name'}))
    contact = forms.CharField(label='Телефон або email', max_length=200,
                              widget=forms.TextInput(attrs={'placeholder': 'Ваші контакти'}))
    consent = forms.BooleanField(label='Погоджуюсь з політикою конфіденційності', required=True)
    package = forms.CharField(required=False, max_length=40, widget=forms.HiddenInput)
    page = forms.CharField(required=False, max_length=80, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ('task', 'stage', 'description', 'name', 'contact'):
            self.fields[name].widget.attrs.setdefault('id', f'proekt-{name}')

    def clean_contact(self):
        contact = self.cleaned_data['contact'].strip()
        if '@' in contact:
            try:
                validators.validate_email(contact)
            except ValidationError:
                raise ValidationError('Перевірте адресу пошти.')
        elif sum(ch.isdigit() for ch in contact) < 9:
            raise ValidationError('Вкажіть телефон або email, щоб ми могли відповісти.')
        return contact

    def clean_package(self):
        # Лише справжній пакет: поле приходить з адреси й форми, а не від нас.
        package = self.cleaned_data['package']
        return package if package in services.PACKAGES_BY_CODE else ''

    def save(self):
        data = self.cleaned_data
        contact = data['contact']
        is_email = '@' in contact
        lines = [f'Стадія проєкту: {data["stage"]}' if data['stage'] else '',
                 f'Пакет: {data["package"]}' if data['package'] else '',
                 f'Сторінка: {data["page"]}' if data['page'] else '']
        details = '\n'.join(line for line in lines if line)
        if data['description']:
            details = f'{details}\n\n{data["description"]}'.strip()
        return ContactRequest.objects.create(
            source=ContactRequest.Source.PROJECT,
            name=data['name'],
            phone='' if is_email else contact,
            email=contact if is_email else '',
            interest=services.PROJECT_TASK_LABELS[data['task']],
            details=details,
        )


class PostForm(forms.ModelForm):
    """Новина в редакторі: назва зверху, текст на «аркуші», решта — збоку.

    `body` — приховане поле: його заповнює редактор (`static/js/editor.js`)
    перед відправкою.
    """

    class Meta:
        model = Post
        fields = ['title', 'body', 'rubric', 'cover', 'summary', 'published_at', 'slug']
        widgets = {
            'title': forms.TextInput(attrs={'placeholder': 'Назва', 'autocomplete': 'off'}),
            'body': forms.Textarea(attrs={'hidden': True}),
            'rubric': forms.RadioSelect,
            'summary': forms.Textarea(attrs={'rows': 4}),
            'published_at': forms.DateTimeInput(attrs={'type': 'datetime-local'},
                                                format='%Y-%m-%dT%H:%M'),
            'slug': forms.TextInput(attrs={'placeholder': 'з назви'}),
        }

    def clean_body(self):
        return richtext.clean_html(self.cleaned_data['body'])

    def clean_slug(self):
        slug = self.cleaned_data['slug']
        return slug and richtext.slug_from(slug)

    def save(self, commit=True):
        cover = self.cleaned_data.get('cover')
        if cover and 'cover' in self.changed_data:
            self.instance.cover = web_image(cover)
        return super().save(commit)


class PostImageForm(forms.Form):
    """Фото, вставлене в текст новини."""

    image = forms.ImageField()
