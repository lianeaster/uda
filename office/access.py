"""Хто і як заходить на Адміністративну платформу UFIC.

Логіни ті самі, що й на навчальній платформі, а вхід — окремий: навіть
менеджер, який уже працює на навчальній, тут вводить пароль ще раз. Що він
його ввів, пам'ятає сесія — разом із тим, хто саме: увійде в тому ж браузері
інша людина, і вхід доведеться повторити.

Роль звіряється на кожному запиті, тож забрали в людини менеджерство —
платформа закрилася одразу, а не після виходу.
"""

from django.contrib.auth.views import redirect_to_login
from django.urls import reverse
from django.utils.cache import add_never_cache_headers

SESSION_KEY = 'office_user'


def open_office(request):
    request.session[SESSION_KEY] = request.user.pk


def is_office_open(request):
    user = request.user
    return (user.is_authenticated and user.can_manage_users
            and request.session.get(SESSION_KEY) == user.pk)


class OfficePageMixin:
    """Сторінки, яких немає для пошуковиків і кешів, — зокрема й сам вхід."""

    def dispatch(self, request, *args, **kwargs):
        response = super().dispatch(request, *args, **kwargs)
        response['X-Robots-Tag'] = 'noindex, nofollow'
        add_never_cache_headers(response)
        return response


class OfficeRequiredMixin(OfficePageMixin):
    """Кожна сторінка Адміністративної платформи, крім входу."""

    def dispatch(self, request, *args, **kwargs):
        if not is_office_open(request):
            # Після входу повертаємо туди, куди йшли; адреси, що приймають
            # лише POST (видалити, завантажити), відкрити потім не можна.
            target = request.get_full_path() if request.method == 'GET' else reverse('office:home')
            return redirect_to_login(target, reverse('office:login'))
        return super().dispatch(request, *args, **kwargs)
