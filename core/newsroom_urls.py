from django.urls import path

from . import newsroom as views

app_name = 'news_manage'

urlpatterns = [
    path('', views.PostListView.as_view(), name='list'),
    path('new/', views.PostEditView.as_view(), name='add'),
    path('preview/', views.PostPreviewView.as_view(), name='preview_new'),
    path('images/', views.PostImageUploadView.as_view(), name='image_upload'),
    path('<int:pk>/', views.PostEditView.as_view(), name='edit'),
    path('<int:pk>/preview/', views.PostPreviewView.as_view(), name='preview'),
    path('<int:pk>/delete/', views.PostDeleteView.as_view(), name='delete'),
]
