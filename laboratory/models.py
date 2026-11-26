from decimal import Decimal

from django.conf import settings
from django.db import models

from core.models import TimeStampedModel
from patients.models import Patient


class LabTest(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=120)
    category = models.CharField(max_length=80, blank=True, help_text="e.g. Haematology, Biochemistry")
    sample_type = models.CharField(max_length=60, blank=True, help_text="e.g. Blood, Urine")
    price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    normal_range = models.CharField(max_length=120, blank=True)
    unit = models.CharField(max_length=30, blank=True)
    turnaround_hours = models.PositiveSmallIntegerField(default=24)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.code})"


class LabOrder(TimeStampedModel):
    class Status(models.TextChoices):
        ORDERED = "ordered", "Ordered"
        SAMPLE_COLLECTED = "sample_collected", "Sample collected"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    class Priority(models.TextChoices):
        ROUTINE = "routine", "Routine"
        URGENT = "urgent", "Urgent"
        STAT = "stat", "STAT (emergency)"

    PENDING_STATUSES = (Status.ORDERED, Status.SAMPLE_COLLECTED, Status.PROCESSING)

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="lab_orders")
    test = models.ForeignKey(LabTest, on_delete=models.PROTECT, related_name="orders")
    consultation = models.ForeignKey("clinical.Consultation", null=True, blank=True, on_delete=models.SET_NULL, related_name="lab_orders")
    ordered_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="lab_orders")
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.ROUTINE)
    clinical_notes = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ORDERED, db_index=True)
    technician = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    sample_collected_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    result_value = models.CharField(max_length=255, blank=True)
    result_notes = models.TextField(blank=True)
    is_abnormal = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.code} {self.test.name} – {self.patient.full_name}"

    @property
    def code(self):
        return f"LAB-{self.pk:05d}"
