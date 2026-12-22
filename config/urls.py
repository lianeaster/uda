from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from shop import views as shop_views

urlpatterns = [
    path('admin/', admin.site.urls),
    # WayForPay: адреси вписано в кабінеті мерчанта саме так — без слеша в кінці.
    path('api/payment/callback', shop_views.payment_callback, name='payment_callback'),
    path('payment/success', shop_views.payment_return, {'outcome': 'success'}, name='payment_success'),
    path('payment/failed', shop_views.payment_return, {'outcome': 'failed'}, name='payment_failed'),
    # Головна «парасолька» — Український центр харчових інновацій (UFIC).
    # Академія дистиляції — його підрозділ, тому живе під /academy/.
    path('', include('center.urls')),
    # Магазин — частина сайту Академії дистиляції.
    path('academy/shop/', include('shop.urls')),
    path('academy/', include('core.urls')),
    # Сторінки Академії до переїзду: посилання на них уже розійшлися
    # (соцмережі, листи), тож ведемо туди, де вони тепер. Якір #zayavka
    # браузер переносить сам.
    path('courses/', RedirectView.as_view(pattern_name='core:courses', permanent=True)),
    path('courses/<slug:slug>/', RedirectView.as_view(pattern_name='core:course', permanent=True)),
    path('lecturers/', RedirectView.as_view(pattern_name='core:lecturers', permanent=True)),
    path('', include('accounts.urls')),
    path('dashboard/', include('dashboard.urls')),
    path('schedule/', include('schedule.urls')),
    path('tasks/', include('tasks.urls')),
    path('materials/', include('materials.urls')),
    # Офіс: окремий вхід, посилань на неї немає ніде.
    path(f'{settings.OFFICE_PATH}/', include('office.urls')),
    path(f'{settings.OFFICE_PATH}/tasks/', include('office.tasks', namespace='office_tasks')),
    path(f'{settings.OFFICE_PATH}/accounting/', include('accounting.urls')),
    path(f'{settings.OFFICE_PATH}/shop/', include('shop.backoffice_urls')),
    path(f'{settings.OFFICE_PATH}/news/', include('core.newsroom_urls')),
]

# Фото карток лежать у MEDIA_ROOT. На проді їх віддає веб-сервер, у DEBUG —
# сам Django, інакше свіжозавантажене фото просто не показалося б.
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
