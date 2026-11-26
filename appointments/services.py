from datetime import datetime, time, timedelta

from django.db import transaction
from django.db.models import Max
from django.urls import reverse
from django.utils import timezone

from core import roles
from core.services import notify, notify_roles

from .models import Appointment


def available_slots(doctor, date):
    """Free appointment times for a doctor on a date, based on their profile availability."""
    profile = getattr(doctor, "doctor_profile", None)
    start = profile.available_from if profile else time(9, 0)
    end = profile.available_to if profile else time(17, 0)
    step = timedelta(minutes=(profile.slot_minutes if profile else 15) or 15)

    booked = set(
        Appointment.objects.filter(doctor=doctor, date=date)
        .exclude(status=Appointment.Status.CANCELLED)
        .values_list("time", flat=True)
    )
    now = timezone.localtime()
    slots = []
    cursor = datetime.combine(date, start)
    finish = datetime.combine(date, end)
    while cursor < finish:
        t = cursor.time()
        in_future = date > now.date() or (date == now.date() and t > now.time())
        if in_future and t not in booked:
            slots.append(t)
        cursor += step
    return slots


@transaction.atomic
def book_appointment(*, patient, doctor, date, time, reason="", booked_by=None):
    last = (
        Appointment.objects.select_for_update()
        .filter(doctor=doctor, date=date)
        .aggregate(m=Max("token_number"))["m"]
        or 0
    )
    profile = getattr(doctor, "doctor_profile", None)
    appt = Appointment.objects.create(
        patient=patient, doctor=doctor, date=date, time=time, reason=reason, booked_by=booked_by,
        token_number=last + 1, department=profile.department if profile else None,
    )
    notify(
        doctor, "New appointment booked",
        f"{patient.full_name} on {date:%d %b} at {time:%H:%M} (token #{appt.token_number})",
        reverse("appointments:list") + f"?date={date:%Y-%m-%d}",
    )
    if patient.user:
        notify(patient.user, "Appointment confirmed",
               f"With {doctor} on {date:%d %b %Y} at {time:%H:%M}. Token #{appt.token_number}.",
               reverse("appointments:my"), "success")
    return appt


def check_in(appt, user):
    appt.status = Appointment.Status.CHECKED_IN
    appt.checked_in_at = timezone.now()
    appt.save(update_fields=["status", "checked_in_at", "updated_at"])
    link = reverse("patients:detail", args=[appt.patient_id])
    notify(appt.doctor, "Patient checked in", f"{appt.patient.full_name} – token #{appt.token_number}", link)
    notify_roles(roles.NURSE, "Vitals needed", f"{appt.patient.full_name} checked in for {appt.doctor}",
                 reverse("clinical:vitals_create", args=[appt.patient_id]) + f"?appointment={appt.pk}")


def cancel(appt, user):
    appt.status = Appointment.Status.CANCELLED
    appt.cancelled_at = timezone.now()
    appt.save(update_fields=["status", "cancelled_at", "updated_at"])
    msg = f"{appt.patient.full_name} on {appt.date:%d %b} at {appt.time:%H:%M}"
    if user != appt.doctor:
        notify(appt.doctor, "Appointment cancelled", msg, reverse("appointments:list"), "warning")
    if appt.patient.user and appt.patient.user != user:
        notify(appt.patient.user, "Appointment cancelled", msg, reverse("appointments:my"), "warning")
