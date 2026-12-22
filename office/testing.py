"""Помічник для тестів сторінок, що живуть на Адміністративній платформі."""

from .access import SESSION_KEY


def login_to_office(client, user):
    """`force_login`, але з уже введеним паролем Адміністративної платформи."""
    client.force_login(user)
    session = client.session
    session[SESSION_KEY] = user.pk
    session.save()
