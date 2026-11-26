from django.contrib import admin

from .models import LabOrder, LabTest


@admin.register(LabTest)
class LabTestAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "category", "price", "is_active")
    search_fields = ("code", "name")


@admin.register(LabOrder)
class LabOrderAdmin(admin.ModelAdmin):
    list_display = ("id", "patient", "test", "priority", "status", "created_at")
    list_filter = ("status", "priority")
