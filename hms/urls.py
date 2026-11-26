from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "MediCore HMS – System Administration"
admin.site.site_title = "MediCore HMS"

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("", include("core.urls")),
    path("accounts/", include("accounts.urls")),
    path("patients/", include("patients.urls")),
    path("appointments/", include("appointments.urls")),
    path("clinical/", include("clinical.urls")),
    path("pharmacy/", include("pharmacy.urls")),
    path("lab/", include("laboratory.urls")),
    path("billing/", include("billing.urls")),
]
