from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("api/stats/", views.api_stats, name="api_stats"),
    path("api/reception/stats/", views.api_reception_stats, name="api_reception_stats"),
    path("api/notifications/", views.api_notifications, name="api_notifications"),
    path("api/notifications/read/", views.api_notifications_read, name="api_notifications_read"),
    path("notifications/", views.notification_list, name="notification_list"),
    path("notifications/<int:pk>/", views.notification_open, name="notification_open"),
    path("departments/", views.department_list, name="department_list"),
    path("departments/new/", views.department_form, name="department_create"),
    path("departments/<int:pk>/edit/", views.department_form, name="department_update"),
    path("audit-log/", views.audit_log, name="audit_log"),
]
