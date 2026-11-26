from decimal import Decimal

from django.db import transaction

from .models import Invoice, InvoiceItem


@transaction.atomic
def add_charge(patient, category, description, unit_price, quantity=1, user=None):
    """Append a charge to the patient's open invoice (creating one if needed).

    Every clinical module bills through this function so charges are captured
    automatically at the point of service.
    """
    unit_price = Decimal(unit_price or 0)
    if unit_price <= 0 or quantity <= 0:
        return None
    invoice = (
        Invoice.objects.select_for_update()
        .filter(patient=patient, status=Invoice.Status.OPEN)
        .order_by("-created_at")
        .first()
    )
    if invoice is None:
        invoice = Invoice.objects.create(patient=patient, created_by=user)
    return InvoiceItem.objects.create(
        invoice=invoice, category=category, description=description[:255], quantity=quantity, unit_price=unit_price
    )
