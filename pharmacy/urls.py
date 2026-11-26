from django.urls import path

from . import views

app_name = "pharmacy"

urlpatterns = [
    path("medicines/", views.medicine_list, name="medicine_list"),
    path("medicines/new/", views.medicine_form, name="medicine_create"),
    path("medicines/<int:pk>/edit/", views.medicine_form, name="medicine_update"),
    path("medicines/<int:pk>/stock/", views.stock_adjust, name="stock_adjust"),
    path("prescriptions/", views.prescription_list, name="prescription_list"),
    path("prescriptions/<int:pk>/", views.prescription_detail, name="prescription_detail"),
    path("prescriptions/<int:pk>/dispense/", views.prescription_dispense, name="prescription_dispense"),
    path("prescriptions/<int:pk>/cancel/", views.prescription_cancel, name="prescription_cancel"),
]
