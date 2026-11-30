from django.contrib import admin

from .models import Order, OrderItem, Product, ProductPhoto


class ProductPhotoInline(admin.TabularInline):
    model = ProductPhoto
    extra = 0


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'price', 'in_stock', 'is_published', 'position')
    list_editable = ('in_stock', 'is_published', 'position')
    prepopulated_fields = {'slug': ('name',)}
    inlines = [ProductPhotoInline]


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('pk', 'name', 'phone', 'total', 'delivery', 'status', 'created_at')
    list_filter = ('status', 'delivery')
    readonly_fields = ('created_at', 'updated_at')
    inlines = [OrderItemInline]
