"""Папки в навчальних матеріалах. Файли в них розкладає 0003, старий розділ прибирає 0004:
PostgreSQL не дає змінювати таблицю в тій самій транзакції, де щойно правили її рядки."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('materials', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='Folder',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=120, verbose_name='Назва папки')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('parent', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='children', to='materials.folder', verbose_name='Де лежить')),
            ],
            options={
                'verbose_name': 'Папка матеріалів',
                'verbose_name_plural': 'Папки матеріалів',
                'ordering': ['name'],
            },
        ),
        migrations.AddField(
            model_name='material',
            name='folder',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='materials', to='materials.folder', verbose_name='Папка'),
        ),
        migrations.AlterModelOptions(
            name='material',
            options={'ordering': ['title'], 'verbose_name': 'Навчальний матеріал', 'verbose_name_plural': 'Навчальні матеріали'},
        ),
    ]
