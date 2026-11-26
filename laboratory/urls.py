from django.urls import path

from . import views

app_name = "laboratory"

urlpatterns = [
    path("tests/", views.test_list, name="test_list"),
    path("tests/new/", views.test_form, name="test_create"),
    path("tests/<int:pk>/edit/", views.test_form, name="test_update"),
    path("orders/", views.order_list, name="order_list"),
    path("orders/new/", views.order_create, name="order_create"),
    path("orders/<int:pk>/", views.order_detail, name="order_detail"),
    path("orders/<int:pk>/<str:action>/", views.order_action, name="order_action"),
]
