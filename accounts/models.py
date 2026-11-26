from datetime import time
from decimal import Decimal

from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.db import models

from core import roles
from core.models import Department


class UserManager(DjangoUserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", roles.ADMIN)
        return super().create_superuser(username, email, password, **extra_fields)

    def doctors(self):
        return self.filter(role=roles.DOCTOR, is_active=True)


class User(AbstractUser):
    role = models.CharField(max_length=20, choices=roles.CHOICES, default=roles.PATIENT, db_index=True)
    phone = models.CharField(max_length=20, blank=True)

    objects = UserManager()

    class Meta:
        ordering = ["first_name", "last_name", "username"]

    def __str__(self):
        name = self.get_full_name() or self.username
        return f"Dr. {name}" if self.role == roles.DOCTOR else name

    @property
    def is_hospital_admin(self):
        return self.is_superuser or self.role == roles.ADMIN

    @property
    def is_patient(self):
        return self.role == roles.PATIENT and not self.is_superuser

    @property
    def effective_role(self):
        return roles.ADMIN if self.is_hospital_admin else self.role

    def has_role(self, *allowed):
        """Administrators implicitly hold every role."""
        if self.is_hospital_admin:
            return True
        return self.role in allowed


class DoctorProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="doctor_profile")
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL, related_name="doctors")
    specialization = models.CharField(max_length=100, default="General Physician")
    qualification = models.CharField(max_length=150, blank=True)
    registration_number = models.CharField(max_length=50, blank=True)
    consultation_fee = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("500.00"))
    available_from = models.TimeField(default=time(9, 0))
    available_to = models.TimeField(default=time(17, 0))
    slot_minutes = models.PositiveSmallIntegerField(default=15)

    def __str__(self):
        return f"{self.user} – {self.specialization}"
