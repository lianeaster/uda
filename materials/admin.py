from django.contrib import admin

from .models import Folder, Material


@admin.register(Folder)
class FolderAdmin(admin.ModelAdmin):
    list_display = ('name', 'parent')
    search_fields = ('name',)


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    list_display = ('title', 'folder', 'access', 'original_name', 'uploaded_at', 'uploaded_by')
    list_filter = ('access', 'folder')
    search_fields = ('title', 'description', 'original_name')
    readonly_fields = ('file', 'original_name', 'size', 'uploaded_at', 'uploaded_by')
