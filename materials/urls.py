from django.urls import path

from . import views

app_name = 'materials'

urlpatterns = [
    path('', views.MaterialListView.as_view(), name='list'),
    path('folder/<int:pk>/', views.MaterialListView.as_view(), name='folder'),
    path('folder/add/', views.FolderCreateView.as_view(), name='folder_add'),
    path('folder/<int:pk>/edit/', views.FolderEditView.as_view(), name='folder_edit'),
    path('folder/<int:pk>/delete/', views.FolderDeleteView.as_view(), name='folder_delete'),
    # Адресу вписано в nginx (межа розміру файла) — папку форма шле полем.
    path('add/', views.MaterialCreateView.as_view(), name='add'),
    path('<int:pk>/', views.MaterialFileView.as_view(), name='open'),
    path('<int:pk>/watch/', views.MaterialWatchView.as_view(), name='watch'),
    path('<int:pk>/edit/', views.MaterialEditView.as_view(), name='edit'),
    path('<int:pk>/delete/', views.MaterialDeleteView.as_view(), name='delete'),
]
