from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('materials', '0003_sections_to_folders'),
    ]

    operations = [
        # Типове значення — для відкату: колонка вертається до наявних рядків
        # порожньою, а розділи в неї вписує вже 0003.
        migrations.AlterField(
            model_name='material',
            name='category',
            field=models.CharField(default='', max_length=20, verbose_name='Розділ'),
        ),
        migrations.RemoveField(model_name='material', name='category'),
    ]
