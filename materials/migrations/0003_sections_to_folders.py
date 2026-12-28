"""Три сталі розділи стають звичайними папками верхнього рівня — з тими самими файлами."""

from django.db import migrations

SECTIONS = [('programs', 'Навчальні програми'), ('literature', 'Література'), ('video', 'Відео')]


def sections_to_folders(apps, schema_editor):
    Folder = apps.get_model('materials', 'Folder')
    Material = apps.get_model('materials', 'Material')
    for category, name in SECTIONS:
        folder = Folder.objects.create(name=name)
        Material.objects.filter(category=category).update(folder=folder)


def folders_to_sections(apps, schema_editor):
    """Назад — за коренем: що було глибше чи в нових папках, стає літературою."""
    Folder = apps.get_model('materials', 'Folder')
    Material = apps.get_model('materials', 'Material')
    by_name = {name: category for category, name in SECTIONS}
    for material in Material.objects.select_related('folder'):
        folder = material.folder
        while folder is not None and folder.parent_id:
            folder = Folder.objects.get(pk=folder.parent_id)
        material.category = by_name.get(folder.name if folder else '', 'literature')
        material.save(update_fields=['category'])


class Migration(migrations.Migration):

    dependencies = [
        ('materials', '0002_folders'),
    ]

    operations = [
        migrations.RunPython(sections_to_folders, folders_to_sections),
    ]
