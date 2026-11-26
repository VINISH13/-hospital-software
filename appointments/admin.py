from django.contrib import admin

from .models import Appointment


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ("date", "time", "token_number", "patient", "doctor", "status")
    list_filter = ("status", "date", "doctor")
    search_fields = ("patient__first_name", "patient__last_name", "patient__mrn")
    date_hierarchy = "date"
