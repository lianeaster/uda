from django.urls import path

from . import views

app_name = 'core'

urlpatterns = [
    path('', views.HomeView.as_view(), name='home'),
    path('about/', views.AboutView.as_view(), name='about'),
    path('services/', views.ServicesView.as_view(), name='services'),
    path('services/<slug:slug>/', views.ServiceView.as_view(), name='service'),
    path('courses/', views.CoursesView.as_view(), name='courses'),
    path('courses/<slug:slug>/', views.CourseView.as_view(), name='course'),
    path('news/<slug:slug>/', views.NewsView.as_view(), name='news'),
    path('constructor/', views.ConstructorView.as_view(), name='constructor'),
    path('lecturers/', views.LecturersView.as_view(), name='lecturers'),
    path('lecturers/<slug:slug>/', views.LecturerView.as_view(), name='lecturer'),
]
