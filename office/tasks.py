"""«Мої задачі» в Офісі — ті самі задачі, що й на навчальній платформі.

Адреси мають ту саму назву застосунку (`tasks`), але свій простір імен
(`office_tasks`), тож `{% url 'tasks:done' %}` у спільному шаблоні сам веде
туди, де людина зараз працює.
"""

from django.urls import path

from tasks import views

from .access import OfficeRequiredMixin


class OfficeTaskMixin(OfficeRequiredMixin):
    base_template = 'office/base.html'
    in_office = True


class TaskListView(OfficeTaskMixin, views.TaskListView):
    pass


class TaskCreateView(OfficeTaskMixin, views.TaskCreateView):
    pass


class TaskDoneView(OfficeTaskMixin, views.TaskDoneView):
    pass


class TaskDeleteView(OfficeTaskMixin, views.TaskDeleteView):
    pass


app_name = 'tasks'

urlpatterns = [
    path('', TaskListView.as_view(), name='list'),
    path('add/', TaskCreateView.as_view(), name='add'),
    path('<int:pk>/done/', TaskDoneView.as_view(), name='done'),
    path('<int:pk>/delete/', TaskDeleteView.as_view(), name='delete'),
]
