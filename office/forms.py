from django import forms

from accounts.forms import LoginForm


class OfficeLoginForm(LoginForm):
    """Той самий логін і пароль, але пускає лише менеджера й супер-адміна."""

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.can_manage_users:
            raise forms.ValidationError(
                'Цей логін не має доступу до Адміністративної платформи.', code='no_office_access')
