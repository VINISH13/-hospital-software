from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from billing.models import InvoiceItem
from billing.services import add_charge
from clinical.models import Prescription
from core import roles
from core.services import notify, notify_roles

from .models import Medicine, StockTransaction


class DispenseError(Exception):
    pass


@transaction.atomic
def dispense_prescription(rx: Prescription, user):
    rx = Prescription.objects.select_for_update().get(pk=rx.pk)
    if rx.status != Prescription.Status.PENDING:
        raise DispenseError("This prescription is not pending.")
    items = list(rx.items.select_related("medicine"))
    medicines = {m.pk: m for m in Medicine.objects.select_for_update().filter(pk__in=[i.medicine_id for i in items])}

    shortages = [
        f"{i.medicine} (need {i.quantity}, have {medicines[i.medicine_id].stock_quantity})"
        for i in items if medicines[i.medicine_id].stock_quantity < i.quantity
    ]
    if shortages:
        raise DispenseError("Insufficient stock: " + "; ".join(shortages))
    expired = [str(i.medicine) for i in items if medicines[i.medicine_id].is_expired]
    if expired:
        raise DispenseError("Expired stock: " + ", ".join(expired))

    low = []
    for item in items:
        med = medicines[item.medicine_id]
        med.stock_quantity -= item.quantity
        med.save(update_fields=["stock_quantity", "updated_at"])
        StockTransaction.objects.create(medicine=med, type=StockTransaction.Type.DISPENSE, quantity=-item.quantity,
                                        reference=rx.code, user=user)
        add_charge(rx.patient, InvoiceItem.Category.PHARMACY, f"{med} ({rx.code})", med.unit_price,
                   quantity=item.quantity, user=user)
        if med.is_low_stock:
            low.append(f"{med} ({med.stock_quantity} left)")

    rx.status = Prescription.Status.DISPENSED
    rx.dispensed_by = user
    rx.dispensed_at = timezone.now()
    rx.save(update_fields=["status", "dispensed_by", "dispensed_at", "updated_at"])

    if low:
        notify_roles(roles.PHARMACIST, "Low stock alert", ", ".join(low),
                     reverse("pharmacy:medicine_list") + "?filter=low", "warning")
    if rx.patient.user:
        notify(rx.patient.user, "Medicines ready", f"{rx.code} has been dispensed. Please collect from the pharmacy.",
               reverse("patients:my_records"), "success")
    return rx
