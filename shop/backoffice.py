"""Керування магазином на платформі: замовлення й товари.

Поки що це розділ навчальної платформи — потім магазин переїде у свою
адмінку. Доступ — як до всіх грошей на платформі: менеджер і супер-адмін.
"""

from django.contrib import messages
from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from django.views.generic import CreateView, ListView, UpdateView

from accounts.mixins import UserManagementRequiredMixin

from .content import client_message
from .forms import CategoryForm, OrderManageForm, ProductForm, ProductPhotoForm
from .models import Category, Order, OrderItem, Product, ProductPhoto


class OrderListView(UserManagementRequiredMixin, ListView):
    template_name = 'shop/manage/order_list.html'
    context_object_name = 'orders'

    def get_queryset(self):
        return Order.objects.prefetch_related(
            Prefetch('items', queryset=OrderItem.objects.order_by('pk')))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['new_count'] = Order.objects.filter(status=Order.Status.NEW).count()
        return context


class OrderDetailView(UserManagementRequiredMixin, View):
    template_name = 'shop/manage/order_detail.html'

    def _render(self, request, order, form):
        return render(request, self.template_name, {
            'order': order, 'form': form,
            # Готовий текст із сумою й посиланням на оплату — скопіювати у Viber чи SMS.
            'client_message': client_message(order, request.build_absolute_uri(
                reverse('shop:order_link', args=[order.pay_token]))),
        })

    def get(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        return self._render(request, order, OrderManageForm(instance=order))

    def post(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        form = OrderManageForm(request.POST, instance=order)
        if not form.is_valid():
            return self._render(request, order, form)
        form.save()
        messages.success(request, f'Замовлення №{order.pk}: {order.get_status_display().lower()}.')
        return redirect('shop_manage:order_detail', pk=order.pk)


class OrderDeleteView(UserManagementRequiredMixin, View):
    """Видалити замовлення назовсім — разом із його рядками. Поки магазин
    тестуємо, так прибирають пробні; справжні краще «Скасувати»."""

    def post(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        order.delete()
        messages.success(request, f'Замовлення №{pk} видалено.')
        return redirect('shop_manage:order_list')


class OrderBulkDeleteView(UserManagementRequiredMixin, View):
    """Видалити кілька замовлень, позначених у списку."""

    def post(self, request):
        ids = [int(pk) for pk in request.POST.getlist('ids') if pk.isdigit()]
        orders = Order.objects.filter(pk__in=ids)
        numbers = ', '.join(f'№{pk}' for pk in sorted(orders.values_list('pk', flat=True)))
        if numbers:
            orders.delete()
            messages.success(request, f'Видалено замовлення: {numbers}.')
        else:
            messages.error(request, 'Не позначено жодного замовлення.')
        return redirect('shop_manage:order_list')


class ProductListView(UserManagementRequiredMixin, ListView):
    template_name = 'shop/manage/product_list.html'
    context_object_name = 'products'

    def get_queryset(self):
        return Product.objects.select_related('category__parent').annotate(ordered=Count('order_items'))


class ProductCreateView(UserManagementRequiredMixin, CreateView):
    model = Product
    form_class = ProductForm
    template_name = 'shop/manage/product_form.html'

    def get_success_url(self):
        messages.success(self.request, f'Товар «{self.object.name}» додано. Тут же можна додати ще фото.')
        return reverse('shop_manage:product_edit', args=[self.object.pk])


class ProductUpdateView(UserManagementRequiredMixin, UpdateView):
    model = Product
    form_class = ProductForm
    template_name = 'shop/manage/product_form.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['photo_form'] = kwargs.get('photo_form') or ProductPhotoForm()
        return context

    def get_success_url(self):
        messages.success(self.request, f'Товар «{self.object.name}» збережено.')
        return reverse('shop_manage:product_edit', args=[self.object.pk])


class ProductDeleteView(UserManagementRequiredMixin, View):
    def post(self, request, pk):
        product = get_object_or_404(Product, pk=pk)
        product.delete()
        # Рядки замовлень лишаються: назва й ціна в них записані окремо.
        messages.success(request, f'Товар «{product.name}» видалено. Замовлення з ним лишилися.')
        return redirect('shop_manage:product_list')


class ProductPhotoAddView(UserManagementRequiredMixin, View):
    def post(self, request, pk):
        product = get_object_or_404(Product, pk=pk)
        form = ProductPhotoForm(request.POST, request.FILES)
        if not form.is_valid():
            view = ProductUpdateView(request=request, kwargs={'pk': pk}, object=product)
            return render(request, ProductUpdateView.template_name, view.get_context_data(
                form=ProductForm(instance=product), photo_form=form))
        photo = form.save(commit=False)
        photo.product = product
        photo.position = product.photos.count() + 1
        photo.save()
        messages.success(request, 'Фото додано.')
        return redirect('shop_manage:product_edit', pk=product.pk)


class ProductPhotoDeleteView(UserManagementRequiredMixin, View):
    def post(self, request, pk):
        photo = get_object_or_404(ProductPhoto, pk=pk)
        photo.delete()
        messages.success(request, 'Фото прибрано.')
        return redirect('shop_manage:product_edit', pk=photo.product_id)


class CategoryListView(UserManagementRequiredMixin, View):
    """Категорії: таблиця й форма додавання під нею — їх небагато."""

    template_name = 'shop/manage/category_list.html'

    def _render(self, request, form):
        categories = Category.objects.tree().annotate(
            total=Count('products', distinct=True),
            published=Count('products', filter=Q(products__is_published=True), distinct=True))
        return render(request, self.template_name, {'categories': categories, 'form': form})

    def get(self, request):
        return self._render(request, CategoryForm())

    def post(self, request):
        form = CategoryForm(request.POST)
        if not form.is_valid():
            return self._render(request, form)
        category = form.save()
        messages.success(request, f'Категорію «{category.name}» додано.')
        return redirect('shop_manage:category_list')


class CategoryUpdateView(UserManagementRequiredMixin, UpdateView):
    model = Category
    form_class = CategoryForm
    template_name = 'shop/manage/category_form.html'

    def get_success_url(self):
        messages.success(self.request, f'Категорію «{self.object.name}» збережено.')
        return reverse('shop_manage:category_list')


class CategoryDeleteView(UserManagementRequiredMixin, View):
    def post(self, request, pk):
        category = get_object_or_404(Category, pk=pk)
        if category.children.exists():
            messages.error(request, f'У розділі «{category.name}» є категорії — спершу перенесіть чи видаліть їх.')
            return redirect('shop_manage:category_list')
        category.delete()
        messages.success(request, f'Категорію «{category.name}» видалено. Її товари лишилися без категорії.')
        return redirect('shop_manage:category_list')
