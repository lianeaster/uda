"""Відомість переїхала на Адміністративну платформу, а посилань на неї ніде немає.

Задачі про виплати, поставлені раніше, вели на стару адресу `/accounting/` —
прибираємо посилання й пишемо в примітці, де тепер відомість.
"""

from django.db import migrations

OLD = 'Звірте відомість і проведіть виплату.'
NEW = 'Звірте відомість на Адміністративній платформі UFIC і проведіть виплату.'


def forward(apps, schema_editor):
    Task = apps.get_model('tasks', 'Task')
    for task in Task.objects.filter(key__startswith='payday:'):
        task.link = ''
        task.notes = task.notes.replace(OLD, NEW)
        task.save(update_fields=['link', 'notes'])


class Migration(migrations.Migration):

    dependencies = [
        ('tasks', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(forward, migrations.RunPython.noop),
    ]
