from django.urls import reverse

from billing.models import InvoiceItem
from billing.services import add_charge
from core import roles
from core.models import Notification
from core.services import notify_roles

from .models import LabOrder


def create_lab_order(*, patient, test, ordered_by, priority=LabOrder.Priority.ROUTINE, notes="", consultation=None):
    order = LabOrder.objects.create(
        patient=patient, test=test, ordered_by=ordered_by, priority=priority,
        clinical_notes=notes, consultation=consultation,
    )
    add_charge(patient, InvoiceItem.Category.LABORATORY, f"{test.name} ({order.code})", test.price, user=ordered_by)
    level = Notification.Level.DANGER if priority == LabOrder.Priority.STAT else (
        Notification.Level.WARNING if priority == LabOrder.Priority.URGENT else Notification.Level.INFO)
    notify_roles(roles.LAB_TECH, f"New {order.get_priority_display().lower()} lab order",
                 f"{test.name} for {patient.full_name}", reverse("laboratory:order_detail", args=[order.pk]), level)
    return order
