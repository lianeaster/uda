from django.urls import path

from . import views

app_name = 'shop'

urlpatterns = [
    path('', views.CatalogView.as_view(), name='catalog'),
    path('cart/', views.CartView.as_view(), name='cart'),
    path('cart/checkout/', views.CheckoutView.as_view(), name='checkout'),
    path('<slug:slug>/', views.ProductView.as_view(), name='product'),
]
