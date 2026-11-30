from django import forms

from .cart import MAX_QUANTITY
from .models import Order, Product, ProductPhoto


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
        fields = ['name', 'phone', 'email', 'contact_via', 'delivery', 'address', 'comment']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': "Ваше ім'я", 'autocomplete': 'name'}),
            'phone': forms.TextInput(attrs={'type': 'tel', 'placeholder': '+380', 'autocomplete': 'tel'}),
            'email': forms.EmailInput(attrs={'placeholder': 'you@mail.com', 'autocomplete': 'email'}),
            'contact_via': forms.RadioSelect,
            'delivery': forms.RadioSelect,
            'address': forms.TextInput(attrs={'placeholder': 'Львів, відділення №12'}),
            'comment': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Подарункове пакування, зручний час для дзвінка…'}),
        }

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('delivery') == Order.Delivery.NOVA_POSHTA and not cleaned.get('address'):
            self.add_error('address', 'Куди надіслати? Вкажіть місто й відділення Нової пошти.')
        if cleaned.get('contact_via') == Order.Contact.EMAIL and not cleaned.get('email'):
            self.add_error('email', 'Залиште email — ви просили написати саме туди.')
        return cleaned


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ['name', 'slug', 'kind', 'summary', 'description', 'price', 'sizes',
                  'image', 'in_stock', 'is_published', 'position']
        widgets = {
            'summary': forms.Textarea(attrs={'rows': 2}),
            'description': forms.Textarea(attrs={'rows': 6}),
        }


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
