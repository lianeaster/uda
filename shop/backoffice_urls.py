from django.urls import path

from . import backoffice as views

app_name = 'shop_manage'

urlpatterns = [
    path('', views.OrderListView.as_view(), name='order_list'),
    path('orders/<int:pk>/', views.OrderDetailView.as_view(), name='order_detail'),
    path('products/', views.ProductListView.as_view(), name='product_list'),
    path('products/add/', views.ProductCreateView.as_view(), name='product_add'),
    path('products/<int:pk>/edit/', views.ProductUpdateView.as_view(), name='product_edit'),
    path('products/<int:pk>/delete/', views.ProductDeleteView.as_view(), name='product_delete'),
    path('products/<int:pk>/photos/', views.ProductPhotoAddView.as_view(), name='photo_add'),
    path('photos/<int:pk>/delete/', views.ProductPhotoDeleteView.as_view(), name='photo_delete'),
]
