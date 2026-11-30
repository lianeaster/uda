from django import forms
from django.db import models

from .cart import MAX_QUANTITY
from .models import Category, Order, Product, ProductPhoto


class AddToCartForm(forms.Form):
    """Розмір (якщо в товару є розміри) і кількість — з картки товару."""

    size = forms.ChoiceField(label='Розмір', widget=forms.RadioSelect, required=False)
    quantity = forms.IntegerField(label='Кількість', min_value=1, max_value=MAX_QUANTITY, initial=1,
                                  widget=forms.NumberInput(attrs={'inputmode': 'numeric'}))

    def __init__(self, *args, product, **kwargs):
        super().__init__(*args, **kwargs)
        self.product = product
        sizes = product.size_list
        if sizes:
            self.fields['size'].choices = [(size, size) for size in sizes]
            self.fields['size'].required = True
            self.fields['size'].error_messages['required'] = 'Оберіть розмір.'
        else:
            del self.fields['size']

    def clean(self):
        cleaned = super().clean()
        if not self.product.in_stock:
            raise forms.ValidationError('Цього товару зараз немає в наявності.')
        return cleaned


class OrderForm(forms.ModelForm):
    consent = forms.BooleanField(label='Погоджуюсь з політикою конфіденційності', required=True)

    class Meta:
        model = Order
        fields = ['name', 'phone', 'email', 'contact_via', 'delivery',
                  'np_city', 'np_city_ref', 'np_warehouse', 'np_warehouse_ref', 'comment']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': "Ваше ім'я", 'autocomplete': 'name'}),
            'phone': forms.TextInput(attrs={'type': 'tel', 'placeholder': '+380', 'autocomplete': 'tel'}),
            'email': forms.EmailInput(attrs={'placeholder': 'you@mail.com', 'autocomplete': 'email'}),
            'contact_via': forms.RadioSelect,
            'delivery': forms.RadioSelect,
            # Підказки з API Нової пошти малює static/js/shop.js; без нього — звичайні поля.
            'np_city': forms.TextInput(attrs={'placeholder': 'Почніть вводити: Львів', 'autocomplete': 'off'}),
            'np_city_ref': forms.HiddenInput,
            'np_warehouse': forms.TextInput(attrs={'placeholder': 'Номер чи вулиця', 'autocomplete': 'off'}),
            'np_warehouse_ref': forms.HiddenInput,
            'comment': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Подарункове пакування, зручний час для дзвінка…'}),
        }

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('delivery') == Order.Delivery.NOVA_POSHTA:
            if not cleaned.get('np_city'):
                self.add_error('np_city', 'Куди надіслати? Оберіть місто.')
            if not cleaned.get('np_warehouse'):
                self.add_error('np_warehouse', 'Оберіть відділення чи поштомат Нової пошти.')
        else:
            # Самовивіз: те, що встигли обрати до перемикання, у замовлення не йде.
            for field in ('np_city', 'np_city_ref', 'np_warehouse', 'np_warehouse_ref'):
                cleaned[field] = ''
        if cleaned.get('contact_via') == Order.Contact.EMAIL and not cleaned.get('email'):
            self.add_error('email', 'Залиште email — ви просили написати саме туди.')
        return cleaned


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ['name', 'slug', 'category', 'summary', 'description', 'price', 'sizes',
                  'image', 'in_stock', 'is_published', 'position']
        widgets = {
            'summary': forms.Textarea(attrs={'rows': 2}),
            'description': forms.Textarea(attrs={'rows': 6}),
        }


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ['name', 'slug', 'position']


class CatalogFilterForm(forms.Form):
    """Фільтри й сортування каталогу — з адреси (`?category=…&sort=…`).

    Хибне значення не ламає сторінку: поле просто не застосовується.
    """

    SORTS = {
        '': ('Спершу рекомендовані', ['position', '-pk']),
        'cheap': ('Спершу дешевші', [models.F('price').asc(nulls_last=True), 'position']),
        'dear': ('Спершу дорожчі', [models.F('price').desc(nulls_last=True), 'position']),
        'new': ('Спершу новинки', ['-created_at']),
    }

    category = forms.SlugField(required=False)
    sort = forms.ChoiceField(label='Сортування', required=False,
                             choices=[(key, label) for key, (label, _order) in SORTS.items()])
    stock = forms.BooleanField(label='Лише в наявності', required=False)
    price_min = forms.IntegerField(label='Ціна від', min_value=0, required=False,
                                   widget=forms.NumberInput(attrs={'placeholder': 'від', 'inputmode': 'numeric'}))
    price_max = forms.IntegerField(label='Ціна до', min_value=0, required=False,
                                   widget=forms.NumberInput(attrs={'placeholder': 'до', 'inputmode': 'numeric'}))

    def apply(self, products):
        # Після перевірки в cleaned_data лишаються лише правильні поля.
        self.is_valid()
        data = self.cleaned_data
        if data.get('category'):
            products = products.filter(category__slug=data['category'])
        if data.get('stock'):
            products = products.filter(in_stock=True)
        if data.get('price_min') is not None:
            products = products.filter(price__gte=data['price_min'])
        if data.get('price_max') is not None:
            products = products.filter(price__lte=data['price_max'])
        return products.order_by(*self.SORTS[data.get('sort') or ''][1])

    @property
    def is_filtered(self):
        return any(self.data.get(name) for name in ('category', 'stock', 'price_min', 'price_max'))


class ProductPhotoForm(forms.ModelForm):
    class Meta:
        model = ProductPhoto
        fields = ['image']
        labels = {'image': 'Додати фото'}


class OrderManageForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = ['status', 'total', 'manager_note']
        widgets = {'manager_note': forms.Textarea(attrs={'rows': 3})}
        help_texts = {'total': 'Порахована з цін на сайті; якщо ціни не було чи домовилися інакше — впишіть погоджену.'}
