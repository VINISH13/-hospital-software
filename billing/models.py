from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from core.models import TimeStampedModel
from patients.models import Patient

ZERO = Decimal("0.00")


class Invoice(TimeStampedModel):
    class Status(models.TextChoices):
        OPEN = "open", "Open"          # still accumulating charges from OPD/IPD/pharmacy/lab
        ISSUED = "issued", "Issued"    # finalised and handed to the patient
        CANCELLED = "cancelled", "Cancelled"

    number = models.CharField(max_length=30, unique=True, null=True, editable=False)
    patient = models.ForeignKey(Patient, on_delete=models.PROTECT, related_name="invoices")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=ZERO)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=ZERO, editable=False)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=ZERO, editable=False)
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=ZERO, editable=False)
    balance = models.DecimalField(max_digits=12, decimal_places=2, default=ZERO, editable=False, db_index=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    issued_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.number} – {self.patient.full_name}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.number:
            self.number = f"INV{timezone.now():%y%m}-{self.pk:05d}"
            Invoice.objects.filter(pk=self.pk).update(number=self.number)

    def recalculate(self):
        self.subtotal = sum((i.amount for i in self.items.all()), ZERO)
        self.total = max(self.subtotal - self.discount, ZERO)
        self.amount_paid = self.payments.aggregate(s=Sum("amount"))["s"] or ZERO
        self.balance = self.total - self.amount_paid
        self.save(update_fields=["subtotal", "total", "amount_paid", "balance", "updated_at"])

    @property
    def payment_status(self):
        if self.total > 0 and self.balance <= 0:
            return "paid"
        if self.amount_paid > 0:
            return "partial"
        return "unpaid"

    @property
    def is_editable(self):
        return self.status == self.Status.OPEN


class InvoiceItem(models.Model):
    class Category(models.TextChoices):
        CONSULTATION = "consultation", "Consultation"
        PHARMACY = "pharmacy", "Pharmacy"
        LABORATORY = "laboratory", "Laboratory"
        ROOM = "room", "Room / bed"
        PROCEDURE = "procedure", "Procedure"
        OTHER = "other", "Other"

    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="items")
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.OTHER, db_index=True)
    description = models.CharField(max_length=255)
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    @property
    def amount(self):
        return self.unit_price * self.quantity

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self.invoice.recalculate()

    def delete(self, *args, **kwargs):
        invoice = self.invoice
        result = super().delete(*args, **kwargs)
        invoice.recalculate()
        return result


class Payment(models.Model):
    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        CARD = "card", "Card"
        UPI = "upi", "UPI"
        BANK = "bank", "Bank transfer"
        INSURANCE = "insurance", "Insurance"

    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    method = models.CharField(max_length=20, choices=Method.choices, default=Method.CASH)
    reference = models.CharField(max_length=120, blank=True)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    paid_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-paid_at"]

    @property
    def receipt_number(self):
        return f"RCPT-{self.pk:06d}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self.invoice.recalculate()
