"""Адміністративна платформа тепер зветься «Офіс UFIC» — і в нагадуваннях про виплати теж."""

from django.db import migrations

OLD = 'на Адміністративній платформі UFIC'
NEW = 'в Офісі UFIC'


def forward(apps, schema_editor):
    Task = apps.get_model('tasks', 'Task')
    for task in Task.objects.filter(key__startswith='payday:', notes__contains=OLD):
        task.notes = task.notes.replace(OLD, NEW)
        task.save(update_fields=['notes'])


class Migration(migrations.Migration):

    dependencies = [
        ('tasks', '0002_payday_tasks_without_links'),
    ]

    operations = [
        migrations.RunPython(forward, migrations.RunPython.noop),
    ]
