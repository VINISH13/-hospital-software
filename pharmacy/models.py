from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import TimeStampedModel


class Medicine(TimeStampedModel):
    class Form(models.TextChoices):
        TABLET = "tablet", "Tablet"
        CAPSULE = "capsule", "Capsule"
        SYRUP = "syrup", "Syrup"
        INJECTION = "injection", "Injection"
        OINTMENT = "ointment", "Ointment"
        DROPS = "drops", "Drops"
        INHALER = "inhaler", "Inhaler"
        OTHER = "other", "Other"

    name = models.CharField(max_length=120)
    generic_name = models.CharField(max_length=120, blank=True)
    category = models.CharField(max_length=80, blank=True, help_text="e.g. Antibiotic, Analgesic")
    form = models.CharField(max_length=20, choices=Form.choices, default=Form.TABLET)
    strength = models.CharField(max_length=40, blank=True, help_text="e.g. 500 mg")
    manufacturer = models.CharField(max_length=120, blank=True)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    stock_quantity = models.IntegerField(default=0)
    reorder_level = models.PositiveIntegerField(default=50)
    batch_number = models.CharField(max_length=40, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        unique_together = ("name", "strength", "form")

    def __str__(self):
        return f"{self.name} {self.strength}".strip()

    @property
    def is_low_stock(self):
        return self.stock_quantity <= self.reorder_level

    @property
    def is_expiring(self):
        return bool(self.expiry_date and self.expiry_date <= timezone.localdate() + timedelta(days=60))

    @property
    def is_expired(self):
        return bool(self.expiry_date and self.expiry_date < timezone.localdate())


class StockTransaction(models.Model):
    class Type(models.TextChoices):
        PURCHASE = "purchase", "Purchase / stock in"
        DISPENSE = "dispense", "Dispensed"
        ADJUSTMENT = "adjustment", "Adjustment"
        EXPIRED = "expired", "Expired / damaged"
        RETURN = "return", "Return to supplier"

    medicine = models.ForeignKey(Medicine, on_delete=models.CASCADE, related_name="transactions")
    type = models.CharField(max_length=20, choices=Type.choices)
    quantity = models.IntegerField(help_text="Positive adds stock, negative removes it.")
    reference = models.CharField(max_length=120, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
