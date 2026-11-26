"""Front-desk (receptionist) live metrics.

Single source of truth for the four reception widgets. Both the server-rendered
dashboard cards and the JSON endpoint the cards poll call `reception_metrics()`,
so the first paint and every live refresh use the same calculation.
"""
from decimal import Decimal

from django.conf import settings
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

from appointments.models import Appointment
from billing.models import Payment
from clinical.models import Consultation

ZERO = Decimal("0.00")


def reception_metrics(day=None):
    """Counts for `day` (defaults to today in the hospital's time zone)."""
    day = day or timezone.localdate()
    S = Appointment.Status

    # Checked in at the desk and not yet called in by the doctor.
    waiting = Appointment.objects.filter(date=day, status=S.CHECKED_IN).count()

    # OPD visits finished today, plus walk-in consultations that had no appointment.
    completed = (
        Appointment.objects.filter(date=day, status=S.COMPLETED).count()
        + Consultation.objects.filter(created_at__date=day, appointment__isnull=True).count()
    )

    # Appointments whose cancellation happened today (whatever date they were booked for).
    cancelled = Appointment.objects.filter(status=S.CANCELLED, cancelled_at__date=day).count()

    # Every payment recorded today. Payments are only stored after validation
    # (positive and not more than the invoice balance), so each row is money received.
    collection = Payment.objects.filter(paid_at__date=day, amount__gt=0).aggregate(s=Sum("amount"))["s"] or ZERO

    return {
        "date": day,
        "waiting_patients": waiting,
        "completed_consultations": completed,
        "cancelled_appointments": cancelled,
        "todays_collection": collection.quantize(Decimal("0.01")),
    }


def format_money(amount):
    return f"{settings.HMS['CURRENCY']}{amount:,.2f}"


def reception_cards(metrics):
    """Card definitions in the same shape as core.dashboard.card()."""
    appt_list = reverse("appointments:list")
    return [
        {"key": "waiting_patients", "label": "Waiting patients", "value": metrics["waiting_patients"],
         "icon": "bi-hourglass-split", "tone": "warning", "link": f"{appt_list}?status=checked_in"},
        {"key": "completed_consultations", "label": "Completed consultations", "value": metrics["completed_consultations"],
         "icon": "bi-clipboard2-check", "tone": "success", "link": f"{appt_list}?status=completed"},
        {"key": "cancelled_appointments", "label": "Cancelled appointments", "value": metrics["cancelled_appointments"],
         "icon": "bi-calendar-x", "tone": "danger", "link": f"{appt_list}?status=cancelled"},
        {"key": "todays_collection", "label": "Today's collection", "value": format_money(metrics["todays_collection"]),
         "icon": "bi-cash-stack", "tone": "primary", "link": reverse("billing:invoice_list")},
    ]
