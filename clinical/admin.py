from django.contrib import admin

from .models import Admission, Bed, Consultation, NursingNote, Prescription, PrescriptionItem, Vitals, Ward


class PrescriptionItemInline(admin.TabularInline):
    model = PrescriptionItem
    extra = 0


@admin.register(Prescription)
class PrescriptionAdmin(admin.ModelAdmin):
    list_display = ("id", "patient", "doctor", "status", "created_at")
    list_filter = ("status",)
    inlines = [PrescriptionItemInline]


class BedInline(admin.TabularInline):
    model = Bed
    extra = 0


@admin.register(Ward)
class WardAdmin(admin.ModelAdmin):
    list_display = ("name", "ward_type", "daily_charge")
    inlines = [BedInline]


admin.site.register(Vitals)
admin.site.register(Consultation)
admin.site.register(Admission)
admin.site.register(NursingNote)
