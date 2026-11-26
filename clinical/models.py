from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from appointments.models import Appointment
from core.models import TimeStampedModel
from patients.models import Patient


class Vitals(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="vitals")
    appointment = models.ForeignKey(Appointment, null=True, blank=True, on_delete=models.SET_NULL, related_name="vitals")
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    temperature = models.DecimalField("Temperature (°C)", max_digits=4, decimal_places=1, null=True, blank=True)
    pulse = models.PositiveSmallIntegerField("Pulse (bpm)", null=True, blank=True)
    bp_systolic = models.PositiveSmallIntegerField("BP systolic (mmHg)", null=True, blank=True)
    bp_diastolic = models.PositiveSmallIntegerField("BP diastolic (mmHg)", null=True, blank=True)
    respiratory_rate = models.PositiveSmallIntegerField("Respiratory rate (/min)", null=True, blank=True)
    spo2 = models.PositiveSmallIntegerField("SpO₂ (%)", null=True, blank=True)
    weight = models.DecimalField("Weight (kg)", max_digits=5, decimal_places=1, null=True, blank=True)
    height = models.DecimalField("Height (cm)", max_digits=5, decimal_places=1, null=True, blank=True)
    notes = models.TextField(blank=True)
    recorded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-recorded_at"]
        verbose_name_plural = "vitals"

    def __str__(self):
        return f"Vitals for {self.patient.full_name} at {self.recorded_at:%d %b %H:%M}"

    @property
    def bp(self):
        if self.bp_systolic and self.bp_diastolic:
            return f"{self.bp_systolic}/{self.bp_diastolic}"
        return ""

    @property
    def bmi(self):
        if self.weight and self.height:
            m = self.height / Decimal(100)
            return round(self.weight / (m * m), 1)
        return None

    @property
    def alerts(self):
        """Simple early-warning flags shown in red in the UI."""
        flags = []
        if self.temperature and self.temperature >= Decimal("38.0"):
            flags.append("Fever")
        if self.spo2 and self.spo2 < 94:
            flags.append("Low SpO₂")
        if self.bp_systolic and (self.bp_systolic >= 140 or self.bp_systolic < 90):
            flags.append("Abnormal BP")
        if self.pulse and (self.pulse > 100 or self.pulse < 50):
            flags.append("Abnormal pulse")
        return flags


class Consultation(TimeStampedModel):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="consultations")
    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="consultations")
    appointment = models.OneToOneField(Appointment, null=True, blank=True, on_delete=models.SET_NULL, related_name="consultation")
    chief_complaint = models.TextField()
    examination = models.TextField("Examination findings", blank=True)
    diagnosis = models.TextField()
    advice = models.TextField("Advice / plan", blank=True)
    follow_up_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Consultation – {self.patient.full_name} ({self.created_at:%d %b %Y})"


class Prescription(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        DISPENSED = "dispensed", "Dispensed"
        CANCELLED = "cancelled", "Cancelled"

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="prescriptions")
    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="prescriptions")
    consultation = models.ForeignKey(Consultation, null=True, blank=True, on_delete=models.SET_NULL, related_name="prescriptions")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    dispensed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    dispensed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Rx-{self.pk:05d} for {self.patient.full_name}"

    @property
    def code(self):
        return f"RX-{self.pk:05d}"


class PrescriptionItem(models.Model):
    prescription = models.ForeignKey(Prescription, on_delete=models.CASCADE, related_name="items")
    medicine = models.ForeignKey("pharmacy.Medicine", on_delete=models.PROTECT, related_name="prescription_items")
    dosage = models.CharField(max_length=60, help_text="e.g. 1 tablet / 5 ml")
    frequency = models.CharField(max_length=60, help_text="e.g. 1-0-1 or twice daily")
    duration_days = models.PositiveSmallIntegerField("Days", default=5)
    quantity = models.PositiveIntegerField(default=10)
    instructions = models.CharField(max_length=150, blank=True, help_text="e.g. after food")

    def __str__(self):
        return f"{self.medicine} × {self.quantity}"


class Ward(models.Model):
    class WardType(models.TextChoices):
        GENERAL = "general", "General"
        SEMI_PRIVATE = "semi_private", "Semi-private"
        PRIVATE = "private", "Private"
        ICU = "icu", "ICU"
        MATERNITY = "maternity", "Maternity"
        PEDIATRIC = "pediatric", "Pediatric"

    name = models.CharField(max_length=80, unique=True)
    ward_type = models.CharField(max_length=20, choices=WardType.choices, default=WardType.GENERAL)
    floor = models.CharField(max_length=20, blank=True)
    daily_charge = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("1000.00"))

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Bed(models.Model):
    class Status(models.TextChoices):
        AVAILABLE = "available", "Available"
        OCCUPIED = "occupied", "Occupied"
        MAINTENANCE = "maintenance", "Maintenance"

    ward = models.ForeignKey(Ward, on_delete=models.CASCADE, related_name="beds")
    number = models.CharField(max_length=20)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.AVAILABLE, db_index=True)

    class Meta:
        ordering = ["ward__name", "number"]
        unique_together = ("ward", "number")

    def __str__(self):
        return f"{self.ward.name} / Bed {self.number}"


class Admission(TimeStampedModel):
    class Status(models.TextChoices):
        ADMITTED = "admitted", "Admitted"
        DISCHARGED = "discharged", "Discharged"

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="admissions")
    bed = models.ForeignKey(Bed, on_delete=models.PROTECT, related_name="admissions")
    attending_doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="inpatients",
                                         limit_choices_to={"role": "doctor", "is_active": True})
    reason = models.TextField("Reason for admission")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ADMITTED, db_index=True)
    admitted_at = models.DateTimeField(default=timezone.now)
    admitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    discharged_at = models.DateTimeField(null=True, blank=True)
    discharge_summary = models.TextField(blank=True)

    class Meta:
        ordering = ["-admitted_at"]

    def __str__(self):
        return f"IPD-{self.pk:05d} {self.patient.full_name}"

    @property
    def code(self):
        return f"IPD-{self.pk:05d}"

    @property
    def length_of_stay(self):
        end = self.discharged_at or timezone.now()
        return max(1, -(-int((end - self.admitted_at).total_seconds()) // 86400))  # ceil to whole days


class NursingNote(models.Model):
    admission = models.ForeignKey(Admission, on_delete=models.CASCADE, related_name="nursing_notes")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    note = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
