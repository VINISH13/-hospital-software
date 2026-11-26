from django.urls import path

from . import views

app_name = "clinical"

urlpatterns = [
    path("patients/<int:patient_pk>/vitals/", views.vitals_create, name="vitals_create"),
    path("patients/<int:patient_pk>/consult/", views.consultation_create, name="consultation_create"),
    path("consultations/<int:pk>/", views.consultation_detail, name="consultation_detail"),
    path("admissions/", views.admission_list, name="admission_list"),
    path("admissions/new/", views.admission_create, name="admission_create"),
    path("admissions/<int:pk>/", views.admission_detail, name="admission_detail"),
    path("admissions/<int:pk>/discharge/", views.admission_discharge, name="admission_discharge"),
    path("wards/", views.ward_list, name="ward_list"),
    path("wards/new/", views.ward_form, name="ward_create"),
    path("wards/<int:pk>/edit/", views.ward_form, name="ward_update"),
    path("wards/<int:ward_pk>/beds/add/", views.bed_add, name="bed_add"),
    path("beds/<int:pk>/maintenance/", views.bed_toggle_maintenance, name="bed_toggle"),
]
