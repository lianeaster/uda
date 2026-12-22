from django.urls import path

from . import views

app_name = 'shop'

urlpatterns = [
    path('', views.CatalogView.as_view(), name='catalog'),
    path('cart/', views.CartView.as_view(), name='cart'),
    path('cart/checkout/', views.CheckoutView.as_view(), name='checkout'),
    path('cart/pay/', views.PayView.as_view(), name='pay'),
    path('order/<str:token>/', views.OrderLinkView.as_view(), name='order_link'),
    path('nova-poshta/cities/', views.nova_poshta_cities, name='np_cities'),
    path('nova-poshta/warehouses/', views.nova_poshta_warehouses, name='np_warehouses'),
    path('<slug:slug>/', views.ProductView.as_view(), name='product'),
]
