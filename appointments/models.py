from django.conf import settings
from django.db import models
from django.db.models import Q

from core.models import Department, TimeStampedModel
from patients.models import Patient


class Appointment(TimeStampedModel):
    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        CHECKED_IN = "checked_in", "Checked in"
        IN_CONSULTATION = "in_consultation", "In consultation"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"
        NO_SHOW = "no_show", "No show"

    ACTIVE_STATUSES = (Status.SCHEDULED, Status.CHECKED_IN, Status.IN_CONSULTATION)

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="appointments")
    doctor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="doctor_appointments",
        limit_choices_to={"role": "doctor", "is_active": True},
    )
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL)
    date = models.DateField(db_index=True)
    time = models.TimeField()
    token_number = models.PositiveIntegerField(default=0)
    reason = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SCHEDULED, db_index=True)
    booked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    checked_in_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["date", "time"]
        constraints = [
            models.UniqueConstraint(
                fields=["doctor", "date", "time"], condition=~Q(status="cancelled"), name="unique_active_doctor_slot"
            )
        ]

    def __str__(self):
        return f"{self.patient.full_name} with {self.doctor} on {self.date} {self.time:%H:%M}"

    @property
    def is_active(self):
        return self.status in self.ACTIVE_STATUSES
