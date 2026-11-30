"""Керування магазином на платформі: замовлення й товари.

Поки що це розділ навчальної платформи — потім магазин переїде у свою
адмінку. Доступ — як до всіх грошей на платформі: менеджер і супер-адмін.
"""

from django.contrib import messages
from django.db.models import Count, Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from django.views.generic import CreateView, ListView, UpdateView

from accounts.mixins import UserManagementRequiredMixin

from .forms import OrderManageForm, ProductForm, ProductPhotoForm
from .models import Order, OrderItem, Product, ProductPhoto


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
        return render(request, self.template_name, {'order': order, 'form': form})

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


class ProductListView(UserManagementRequiredMixin, ListView):
    template_name = 'shop/manage/product_list.html'
    context_object_name = 'products'

    def get_queryset(self):
        return Product.objects.annotate(ordered=Count('order_items'))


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
