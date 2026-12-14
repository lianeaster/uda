from django.contrib import admin

from .models import Material


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    list_display = ('title', 'category', 'access', 'original_name', 'uploaded_at', 'uploaded_by')
    list_filter = ('category', 'access')
    search_fields = ('title', 'description', 'original_name')
    readonly_fields = ('file', 'original_name', 'size', 'uploaded_at', 'uploaded_by')
