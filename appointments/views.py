from datetime import date as date_cls

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core import roles
from core.permissions import role_required
from core.services import audit
from patients.models import Patient

from . import services
from .forms import AppointmentForm
from .models import Appointment

DESK_ROLES = (roles.RECEPTIONIST, roles.DOCTOR, roles.NURSE)


def _parse_date(value, default=None):
    try:
        return date_cls.fromisoformat(value)
    except (TypeError, ValueError):
        return default


@role_required(*DESK_ROLES)
def appointment_list(request):
    selected = _parse_date(request.GET.get("date"), timezone.localdate())
    qs = Appointment.objects.filter(date=selected).select_related("patient", "doctor")
    doctors = get_user_model().objects.doctors()
    doctor_id = request.GET.get("doctor")
    if request.user.role == roles.DOCTOR and doctor_id is None:
        doctor_id = str(request.user.pk)
    if doctor_id:
        qs = qs.filter(doctor_id=doctor_id)
    status = request.GET.get("status")
    if status:
        qs = qs.filter(status=status)
    return render(request, "appointments/appointment_list.html", {
        "appointments": qs.order_by("time"),
        "selected_date": selected,
        "doctors": doctors,
        "doctor_id": doctor_id or "",
        "status": status or "",
        "status_choices": Appointment.Status.choices,
    })


@role_required(roles.RECEPTIONIST, roles.DOCTOR, roles.NURSE)
def appointment_create(request):
    initial = {"date": timezone.localdate()}
    if request.GET.get("patient"):
        initial["patient"] = request.GET["patient"]
    if request.user.role == roles.DOCTOR:
        initial["doctor"] = request.user.pk
    form = AppointmentForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            appt = services.book_appointment(booked_by=request.user, **form.cleaned_data)
        except IntegrityError:
            form.add_error("time", "That slot was just taken. Please pick another.")
        else:
            audit(request, "create", appt, f"Booked appointment {appt}")
            messages.success(request, f"Appointment booked. Token #{appt.token_number}.")
            return redirect(reverse("appointments:list") + f"?date={appt.date:%Y-%m-%d}&doctor={appt.doctor_id}")
    return render(request, "appointments/appointment_form.html", {"form": form, "page_title": "Book appointment"})


@login_required
def book(request):
    """Patient self-service booking."""
    patient = getattr(request.user, "patient_profile", None)
    if patient is None:
        messages.warning(request, "Only patients with a linked record can book online.")
        return redirect("core:dashboard")
    form = AppointmentForm(request.POST or None, include_patient=False, initial={"date": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        try:
            appt = services.book_appointment(patient=patient, booked_by=request.user, **form.cleaned_data)
        except IntegrityError:
            form.add_error("time", "That slot was just taken. Please pick another.")
        else:
            audit(request, "create", appt, "Patient self-booked appointment")
            messages.success(request, f"Appointment confirmed for {appt.date:%d %b} at {appt.time:%H:%M}.")
            return redirect("appointments:my")
    return render(request, "appointments/appointment_form.html", {"form": form, "page_title": "Book an appointment"})


@login_required
def my_appointments(request):
    patient = getattr(request.user, "patient_profile", None)
    if patient is None:
        return redirect("core:dashboard")
    today = timezone.localdate()
    qs = patient.appointments.select_related("doctor__doctor_profile")
    return render(request, "appointments/my_appointments.html", {
        "upcoming": qs.filter(date__gte=today, status__in=Appointment.ACTIVE_STATUSES).order_by("date", "time"),
        "past": qs.exclude(date__gte=today, status__in=Appointment.ACTIVE_STATUSES).order_by("-date", "-time")[:30],
    })


@require_POST
@login_required
def appointment_action(request, pk, action):
    appt = get_object_or_404(Appointment.objects.select_related("patient", "doctor"), pk=pk)
    user = request.user
    is_owner_patient = appt.patient.user_id == user.pk
    S = Appointment.Status

    if action == "check_in" and user.has_role(roles.RECEPTIONIST, roles.NURSE) and appt.status == S.SCHEDULED:
        services.check_in(appt, user)
        messages.success(request, f"{appt.patient.full_name} checked in (token #{appt.token_number}).")
    elif action == "start" and user.has_role(roles.DOCTOR) and appt.status in (S.SCHEDULED, S.CHECKED_IN):
        appt.status = S.IN_CONSULTATION
        appt.save(update_fields=["status", "updated_at"])
        return redirect(reverse("clinical:consultation_create", args=[appt.patient_id]) + f"?appointment={appt.pk}")
    elif action == "cancel" and appt.is_active and (user.has_role(*DESK_ROLES) or is_owner_patient):
        services.cancel(appt, user)
        messages.info(request, "Appointment cancelled.")
    elif action == "no_show" and user.has_role(*DESK_ROLES) and appt.status == S.SCHEDULED:
        appt.status = S.NO_SHOW
        appt.save(update_fields=["status", "updated_at"])
        messages.info(request, "Marked as no-show.")
    else:
        raise PermissionDenied
    audit(request, action, appt)
    return redirect(request.POST.get("next") or reverse("appointments:list"))


@login_required
def slots_api(request):
    doctor = get_object_or_404(get_user_model(), pk=request.GET.get("doctor"), role=roles.DOCTOR)
    day = _parse_date(request.GET.get("date"))
    if day is None:
        return JsonResponse({"slots": []})
    profile = getattr(doctor, "doctor_profile", None)
    return JsonResponse({
        "slots": [t.strftime("%H:%M") for t in services.available_slots(doctor, day)],
        "fee": str(profile.consultation_fee) if profile else None,
        "specialization": profile.specialization if profile else "",
    })


@role_required(*DESK_ROLES)
def queue(request):
    return render(request, "appointments/queue.html", {"doctors": get_user_model().objects.doctors()})


@role_required(*DESK_ROLES)
def queue_api(request):
    today = timezone.localdate()
    qs = (
        Appointment.objects.filter(date=today, status__in=Appointment.ACTIVE_STATUSES)
        .select_related("patient", "doctor").order_by("doctor__first_name", "token_number")
    )
    if request.GET.get("doctor"):
        qs = qs.filter(doctor_id=request.GET["doctor"])
    data = {}
    for a in qs:
        col = data.setdefault(a.doctor_id, {"doctor": str(a.doctor), "now": None, "waiting": [], "scheduled": 0})
        entry = {"token": a.token_number, "patient": f"{a.patient.first_name} {a.patient.last_name[:1]}.", "time": a.time.strftime("%H:%M")}
        if a.status == Appointment.Status.IN_CONSULTATION:
            col["now"] = entry
        elif a.status == Appointment.Status.CHECKED_IN:
            col["waiting"].append(entry)
        else:
            col["scheduled"] += 1
    return JsonResponse({"updated": timezone.localtime().strftime("%H:%M:%S"), "doctors": list(data.values())})
