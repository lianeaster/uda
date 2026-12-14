from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import render
from django.views import View
from django.views.generic import TemplateView

from accounting import payroll
from accounts.mixins import UserManagementRequiredMixin
from accounts.models import User
from core.models import FEED_SIZE, Post
from materials.models import Material
from schedule.models import Course, Enrollment, Group, ScheduleEntry, Subject
from shop.models import Order, Product
from tasks.models import Task


class DashboardView(LoginRequiredMixin, View):
    """The tiles are the role's whole map of the platform.

    A manager or super-admin gets every tile. A teacher gets the same minus
    «Викладачі», and their «Групи» / «Студенти» counts are scoped to the
    groups where they actually teach — the catalogue (courses, subjects) is
    the same for everyone.
    """

    template_name = 'dashboard/home.html'

    def get(self, request):
        user = request.user
        # Картка є в кожного, тож тайл бачать усі роли — відрізняється лише
        # те, скільки чужих карток людині видно (`User.objects.visible_to`).
        context = {
            'people_count': User.objects.visible_to(user).count(),
            # Матеріали теж є в кожного — число лише тих, що людині відкриті.
            'material_count': Material.objects.visible_to(user).count(),
        }

        # «Мої задачі» є в кожного. Число — те, про що вже час нагадувати;
        # прострочене окремим рядком, як нові рішення на тайлі пропозицій.
        if user.can_manage_users:
            payroll.sync_payday_tasks()
        tasks = Task.objects.for_user(user)
        context.update({
            'tasks_due': tasks.reminding().count(),
            'tasks_overdue': tasks.overdue().count(),
        })
        if user.can_manage_users:
            context['next_payout'] = payroll.statement(payroll.next_payday())
            # Магазин мерча: число — нові замовлення, яких ще ніхто не взяв у роботу.
            context.update({
                'orders_new': Order.objects.filter(status=Order.Status.NEW).count(),
                'orders_unpaid': Order.objects.filter(status=Order.Status.CONFIRMED).count(),
                'orders_to_ship': Order.objects.filter(status=Order.Status.PAID).count(),
                'products_published': Product.objects.published().count(),
                'products_total': Product.objects.count(),
                # Новини Академії: скільки зараз у стрічці й скільки лежить у чернетках.
                'news_in_feed': Post.objects.feed().count(),
                'news_drafts': Post.objects.filter(status=Post.Status.DRAFT).count(),
                'news_feed_size': FEED_SIZE,
            })

        if user.is_student and not (user.can_manage_users or user.is_teacher):
            # Група — єдиний шлях студента до своїх предметів і викладачів.
            own = Group.objects.for_person(user)
            context.update({
                'student_tiles': True,
                'group_total': own.count(),
                'group_active': own.active().count(),
            })

        if user.can_manage_users or user.is_teacher:
            groups = Group.objects.all() if user.can_manage_users else Group.objects.for_person(user)
            enrollments = (
                Enrollment.objects.all() if user.can_manage_users
                else Enrollment.objects.for_teacher(user)
            )
            context.update({
                'show_tiles': True,
                # Хто лише викладає — бачить свої групи/студентів/предмети.
                # Хто ще й керує, для того керування головне: тайли рахують усе,
                # а звузити до свого можна вже на самій сторінці.
                'own_scope': user.is_teacher and not user.can_manage_users,
                'group_total': groups.count(),
                'group_active': groups.active().count(),
                'student_count': enrollments.active().values('student_id').distinct().count(),
                'course_count': Course.objects.count(),
                # Каталог предметів однаковий для всіх, але викладачеві на
                # тайлі цікаві свої — саме на них веде посилання.
                'subject_count': (
                    Subject.objects.count() if user.can_manage_users
                    else user.subjects.count()
                ),
                'subject_total': Subject.objects.count(),
            })
            # Доля пропозицій: менеджмент бачить, що чекає на його розгляд,
            # викладач — скільки його слотів ще без відповіді. Новина про
            # вже ухвалене рішення показується авторові, доки він її не відкрив.
            proposals = ScheduleEntry.objects.proposals()
            mine = proposals.by_author(user)
            context.update({
                'proposals_pending': (
                    proposals.awaiting_review().count() if user.can_manage_users
                    else mine.awaiting_review().count()
                ),
                'proposals_news': mine.unseen_decisions().count(),
            })
            if user.can_manage_users:
                context['teacher_count'] = User.objects.with_role(User.Role.TEACHER).count()

        return render(request, self.template_name, context)


class CompetencyMatrixView(UserManagementRequiredMixin, TemplateView):
    """Матриця компетенцій — спільна база для всіх курсів Академії.

    Лише для керування (супер-адмін, менеджер): з неї складають курси, а не
    навчаються. Схема живе в static/js/competencies.js, дані — у
    static/js/competency-data.js (їх же читає конструктор курсів на сайті);
    сторінка — оболонка.
    """

    template_name = 'dashboard/competencies.html'
