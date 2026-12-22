"""Прибирає з платформи лекторів, яких зняли з сайту Академії (12.12.2026).

Борис Єгіазарян і Ельза Сагура пішли з `core.content.LECTURERS`, а їхні
акаунти викладачів завів `import_lecturers`. Акаунт без жодних слідів роботи
видаляємо разом із фото картки. Якщо ж людина вже веде предмет у групі чи
ставила заняття в розклад, видалити не можна (і не варто — це історія
навчання): такий акаунт лише вимикаємо й знімаємо роль «Викладач».
"""

from django.db import migrations

DEPARTED = {
    'boris-egiazaryan': ('Борис', 'Єгіазарян'),
    'elza-sagura': ('Ельза', 'Сагура'),
}


def accounts(User):
    for username, (first_name, last_name) in DEPARTED.items():
        found = User.objects.filter(username=username)
        if not found.exists():
            # Могли завести вручну під іншим логіном — шукаємо серед викладачів.
            found = User.objects.filter(first_name=first_name, last_name=last_name,
                                        role_links__role='teacher').distinct()
        yield from found


def remove(apps, schema_editor):
    User = apps.get_model('accounts', 'User')
    for user in list(accounts(User)):
        has_history = (user.group_subjects.exists()
                       or user.created_schedule_entries.exists())
        if has_history:
            user.is_active = False
            user.save(update_fields=['is_active'])
            user.role_links.filter(role='teacher').delete()
            continue
        if user.photo:
            user.photo.delete(save=False)
        user.delete()


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0004_teacher_hourly_rate'),
        ('schedule', '0021_merge_duplicate_subjects'),
        ('tasks', '0001_initial'),
        ('core', '0009_contactrequest_project_source'),
    ]

    operations = [
        migrations.RunPython(remove, migrations.RunPython.noop),
    ]
