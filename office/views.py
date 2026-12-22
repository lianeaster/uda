from django.contrib.auth import views as auth_views
from django.shortcuts import redirect
from django.urls import reverse
from django.views.generic import TemplateView

from accounting import payroll
from core.models import FEED_SIZE, Post
from shop.models import Order, Product
from tasks.models import Task

from .access import OfficePageMixin, OfficeRequiredMixin, is_office_open, open_office
from .forms import OfficeLoginForm


class LoginView(OfficePageMixin, auth_views.LoginView):
    template_name = 'office/login.html'
    authentication_form = OfficeLoginForm

    def get(self, request, *args, **kwargs):
        if is_office_open(request):
            return redirect(self.get_success_url())
        return super().get(request, *args, **kwargs)

    def get_default_redirect_url(self):
        return reverse('office:home')

    def form_valid(self, form):
        response = super().form_valid(form)
        open_office(self.request)
        return response


class HomeView(OfficeRequiredMixin, TemplateView):
    """Тайли Офісу: задачі, бухгалтерія, сайт, магазин."""

    template_name = 'office/home.html'

    def get_context_data(self, **kwargs):
        payroll.sync_payday_tasks()
        tasks = Task.objects.for_user(self.request.user)
        return super().get_context_data(
            tasks_due=tasks.reminding().count(),
            tasks_overdue=tasks.overdue().count(),
            next_payout=payroll.statement(payroll.next_payday()),
            # Новини Академії: скільки зараз у стрічці й скільки лежить у чернетках.
            news_in_feed=Post.objects.feed().count(),
            news_drafts=Post.objects.filter(status=Post.Status.DRAFT).count(),
            news_feed_size=FEED_SIZE,
            # Магазин: число — нові замовлення, яких ще ніхто не взяв у роботу.
            orders_new=Order.objects.filter(status=Order.Status.NEW).count(),
            orders_unpaid=Order.objects.filter(status=Order.Status.CONFIRMED).count(),
            orders_to_ship=Order.objects.filter(status=Order.Status.PAID).count(),
            products_published=Product.objects.published().count(),
            products_total=Product.objects.count(),
            **kwargs)
