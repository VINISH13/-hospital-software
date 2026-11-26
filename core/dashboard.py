"""Role-specific dashboard statistics and panels.

`get_stats` powers both the server-rendered cards and the live JSON endpoint
the dashboard polls, so numbers stay in sync without page reloads.
"""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Count, F, Q, Sum
from django.urls import reverse
from django.utils import timezone

from appointments.models import Appointment
from billing.models import Invoice, Payment
from clinical.models import Admission, Bed, Prescription, Vitals
from laboratory.models import LabOrder
from patients.models import Patient
from pharmacy.models import Medicine

from . import roles as R


def _money(value):
    return f"{settings.HMS['CURRENCY']}{(value or 0):,.0f}"


def card(key, label, value, icon, tone="primary", link=""):
    return {"key": key, "label": label, "value": value, "icon": icon, "tone": tone, "link": link}


def get_stats(user):
    today = timezone.localdate()
    role = user.effective_role
    appts_today = Appointment.objects.filter(date=today).exclude(status=Appointment.Status.CANCELLED)
    pending_labs = LabOrder.objects.filter(status__in=LabOrder.PENDING_STATUSES)
    low_stock = Medicine.objects.filter(is_active=True, stock_quantity__lte=F("reorder_level"))
    collected_today = Payment.objects.filter(paid_at__date=today).aggregate(s=Sum("amount"))["s"]

    if role == R.ADMIN:
        return [
            card("patients", "Registered patients", Patient.objects.count(), "bi-people", "primary", "/patients/"),
            card("appts", "Appointments today", appts_today.count(), "bi-calendar2-check", "info", "/appointments/"),
            card("inpatients", "Inpatients", Admission.objects.filter(status=Admission.Status.ADMITTED).count(), "bi-hospital", "warning", "/clinical/admissions/"),
            card("beds", "Beds available", Bed.objects.filter(status=Bed.Status.AVAILABLE).count(), "bi-door-open", "success", "/clinical/wards/"),
            card("revenue", "Collected today", _money(collected_today), "bi-cash-stack", "success", "/billing/reports/"),
            card("labs", "Pending lab orders", pending_labs.count(), "bi-eyedropper", "danger", "/lab/orders/"),
            card("rx", "Pending prescriptions", Prescription.objects.filter(status=Prescription.Status.PENDING).count(), "bi-capsule", "warning", "/pharmacy/prescriptions/"),
            card("lowstock", "Low-stock medicines", low_stock.count(), "bi-exclamation-triangle", "danger", "/pharmacy/medicines/?filter=low"),
        ]
    if role == R.DOCTOR:
        mine = appts_today.filter(doctor=user)
        return [
            card("appts", "My appointments today", mine.count(), "bi-calendar2-check", "primary", "/appointments/"),
            card("waiting", "Waiting (checked in)", mine.filter(status=Appointment.Status.CHECKED_IN).count(), "bi-hourglass-split", "warning", "/appointments/?status=checked_in"),
            card("done", "Seen today", mine.filter(status=Appointment.Status.COMPLETED).count(), "bi-check2-circle", "success"),
            card("inpatients", "My inpatients", Admission.objects.filter(status=Admission.Status.ADMITTED, attending_doctor=user).count(), "bi-hospital", "info", "/clinical/admissions/?mine=1"),
            card("labs", "Lab results pending", pending_labs.filter(ordered_by=user).count(), "bi-eyedropper", "danger", "/lab/orders/"),
        ]
    if role == R.NURSE:
        return [
            card("inpatients", "Inpatients", Admission.objects.filter(status=Admission.Status.ADMITTED).count(), "bi-hospital", "primary", "/clinical/admissions/"),
            card("waiting", "Checked-in patients", appts_today.filter(status=Appointment.Status.CHECKED_IN).count(), "bi-hourglass-split", "warning", "/appointments/?status=checked_in"),
            card("vitals", "Vitals recorded today", Vitals.objects.filter(recorded_at__date=today).count(), "bi-heart-pulse", "danger"),
            card("beds", "Beds available", Bed.objects.filter(status=Bed.Status.AVAILABLE).count(), "bi-door-open", "success", "/clinical/wards/"),
        ]
    if role == R.RECEPTIONIST:
        return [
            card("appts", "Appointments today", appts_today.count(), "bi-calendar2-check", "primary", "/appointments/"),
            card("checkedin", "Checked in", appts_today.filter(status=Appointment.Status.CHECKED_IN).count(), "bi-person-check", "warning"),
            card("newpatients", "New registrations today", Patient.objects.filter(created_at__date=today).count(), "bi-person-plus", "info", "/patients/"),
            card("beds", "Beds available", Bed.objects.filter(status=Bed.Status.AVAILABLE).count(), "bi-door-open", "success", "/clinical/wards/"),
        ]
    if role == R.PHARMACIST:
        return [
            card("rx", "Pending prescriptions", Prescription.objects.filter(status=Prescription.Status.PENDING).count(), "bi-capsule", "warning", "/pharmacy/prescriptions/"),
            card("dispensed", "Dispensed today", Prescription.objects.filter(dispensed_at__date=today).count(), "bi-bag-check", "success"),
            card("lowstock", "Low-stock items", low_stock.count(), "bi-exclamation-triangle", "danger", "/pharmacy/medicines/?filter=low"),
            card("expiring", "Expiring ≤ 60 days", Medicine.objects.filter(expiry_date__lte=today + timedelta(days=60), stock_quantity__gt=0).count(), "bi-calendar-x", "info", "/pharmacy/medicines/?filter=expiring"),
        ]
    if role == R.LAB_TECH:
        return [
            card("toCollect", "Awaiting sample", pending_labs.filter(status=LabOrder.Status.ORDERED).count(), "bi-droplet", "warning", "/lab/orders/?status=ordered"),
            card("processing", "In process", pending_labs.exclude(status=LabOrder.Status.ORDERED).count(), "bi-gear", "primary", "/lab/orders/"),
            card("urgent", "Urgent / STAT pending", pending_labs.exclude(priority=LabOrder.Priority.ROUTINE).count(), "bi-lightning", "danger"),
            card("done", "Completed today", LabOrder.objects.filter(completed_at__date=today).count(), "bi-clipboard2-check", "success"),
        ]
    if role == R.ACCOUNTANT:
        active = Invoice.objects.exclude(status=Invoice.Status.CANCELLED)
        return [
            card("collected", "Collected today", _money(collected_today), "bi-cash-stack", "success", "/billing/reports/"),
            card("outstanding", "Outstanding balance", _money(active.aggregate(s=Sum("balance"))["s"]), "bi-hourglass", "danger", "/billing/invoices/?payment=outstanding"),
            card("open", "Open invoices", active.filter(status=Invoice.Status.OPEN).count(), "bi-receipt", "info", "/billing/invoices/?status=open"),
            card("month", "Collected this month", _money(Payment.objects.filter(paid_at__date__gte=today.replace(day=1)).aggregate(s=Sum("amount"))["s"]), "bi-graph-up-arrow", "primary", "/billing/reports/"),
        ]
    # patient
    patient = getattr(user, "patient_profile", None)
    if patient is None:
        return []
    return [
        card("upcoming", "Upcoming appointments", patient.appointments.filter(date__gte=today, status__in=Appointment.ACTIVE_STATUSES).count(), "bi-calendar-heart", "primary", "/appointments/mine/"),
        card("results", "Lab results available", patient.lab_orders.filter(status=LabOrder.Status.COMPLETED).count(), "bi-clipboard2-pulse", "info", "/patients/my-records/"),
        card("rx", "Prescriptions", patient.prescriptions.count(), "bi-capsule", "success", "/patients/my-records/"),
        card("due", "Amount due", _money(patient.invoices.exclude(status=Invoice.Status.CANCELLED).aggregate(s=Sum("balance"))["s"]), "bi-wallet2", "danger", "/billing/my-bills/"),
    ]


def get_panels(user):
    """Lists shown under the stat cards, per role."""
    today = timezone.localdate()
    role = user.effective_role
    ctx = {}
    if role in (R.ADMIN, R.RECEPTIONIST, R.DOCTOR, R.NURSE):
        appts = Appointment.objects.filter(date=today).select_related("patient", "doctor").order_by("time")
        if role == R.DOCTOR:
            appts = appts.filter(doctor=user).exclude(status=Appointment.Status.CANCELLED)
        if role == R.NURSE:
            appts = appts.filter(status=Appointment.Status.CHECKED_IN)
        ctx["appointments"] = appts[:12]
    if role in (R.ADMIN, R.DOCTOR, R.NURSE):
        adm = Admission.objects.filter(status=Admission.Status.ADMITTED).select_related("patient", "bed__ward", "attending_doctor")
        if role == R.DOCTOR:
            adm = adm.filter(attending_doctor=user)
        ctx["admissions"] = adm[:8]
    if role == R.DOCTOR:
        ctx["lab_results"] = LabOrder.objects.filter(ordered_by=user, status=LabOrder.Status.COMPLETED).select_related("patient", "test")[:6]
    if role in (R.ADMIN, R.PHARMACIST):
        ctx["low_stock"] = Medicine.objects.filter(is_active=True, stock_quantity__lte=F("reorder_level"))[:8]
    if role == R.PHARMACIST:
        ctx["prescriptions"] = Prescription.objects.filter(status=Prescription.Status.PENDING).select_related("patient", "doctor")[:10]
    if role == R.LAB_TECH:
        ctx["lab_orders"] = LabOrder.objects.filter(status__in=LabOrder.PENDING_STATUSES).select_related("patient", "test")[:12]
    if role in (R.ADMIN, R.ACCOUNTANT):
        ctx["recent_payments"] = Payment.objects.select_related("invoice__patient")[:8]
    if role == R.ACCOUNTANT:
        ctx["outstanding"] = Invoice.objects.exclude(status=Invoice.Status.CANCELLED).filter(balance__gt=0).select_related("patient").order_by("-balance")[:8]
    if role in (R.ADMIN, R.RECEPTIONIST):
        ctx["new_patients"] = Patient.objects.all()[:6]
    if role == R.RECEPTIONIST:
        # Front-desk extras: today's full list, waiting queue and the next 7 days.
        ctx["appointments"] = (
            Appointment.objects.filter(date=today).select_related("patient", "doctor").order_by("time")[:25]
        )
        today_active = Appointment.objects.filter(date=today).select_related("patient", "doctor")
        ctx["in_consultation"] = today_active.filter(status=Appointment.Status.IN_CONSULTATION).order_by("doctor__first_name")
        ctx["waiting"] = today_active.filter(status=Appointment.Status.CHECKED_IN).order_by("checked_in_at", "token_number")
        ctx["upcoming"] = (
            Appointment.objects.filter(date__gt=today, date__lte=today + timedelta(days=7),
                                       status=Appointment.Status.SCHEDULED)
            .select_related("patient", "doctor").order_by("date", "time")[:10]
        )
    if role == R.PATIENT:
        patient = getattr(user, "patient_profile", None)
        if patient:
            ctx["patient"] = patient
            ctx["upcoming"] = patient.appointments.filter(date__gte=today, status__in=Appointment.ACTIVE_STATUSES).select_related("doctor").order_by("date", "time")[:5]
            ctx["results"] = patient.lab_orders.filter(status=LabOrder.Status.COMPLETED).select_related("test")[:5]
            ctx["bills"] = patient.invoices.exclude(status=Invoice.Status.CANCELLED).filter(balance__gt=0)[:5]
    return ctx


# ---------------------------------------------------------------------------
# Visual insights (charts) and hero section
# ---------------------------------------------------------------------------
APPT_STATUS_STYLE = [
    # (status, label, css tone, icon)
    (Appointment.Status.SCHEDULED, "Scheduled", "blue", "bi-calendar-event"),
    (Appointment.Status.CHECKED_IN, "Waiting", "amber", "bi-hourglass-split"),
    (Appointment.Status.IN_CONSULTATION, "With doctor", "violet", "bi-person-workspace"),
    (Appointment.Status.COMPLETED, "Completed", "green", "bi-check2-circle"),
    (Appointment.Status.NO_SHOW, "No show", "red", "bi-person-x"),
    (Appointment.Status.CANCELLED, "Cancelled", "gray", "bi-x-circle"),
]


def _nice_ceiling(peak):
    for step in (4, 6, 8, 10, 12, 16, 20, 30, 40, 50, 60, 80, 100, 150, 200, 300, 400, 500, 1000):
        if peak <= step:
            return step
    return peak + (-peak % 100)


def greeting():
    hour = timezone.localtime().hour
    return "Good morning" if hour < 12 else "Good afternoon" if hour < 17 else "Good evening"


def get_quick_actions(user):
    role = user.effective_role
    actions = {
        R.RECEPTIONIST: [
            ("Register patient", "bi-person-plus", "patients:create", True),
            ("Book appointment", "bi-calendar-plus", "appointments:create", False),
            ("Find patient", "bi-search", "patients:list", False),
            ("Admit patient", "bi-hospital", "clinical:admission_create", False),
            ("Billing desk", "bi-receipt", "billing:invoice_list", False),
            ("Queue display", "bi-display", "appointments:queue", False),
        ],
        R.DOCTOR: [
            ("My OPD list", "bi-clipboard2-pulse", "appointments:list", True),
            ("Find patient", "bi-search", "patients:list", False),
            ("Order lab tests", "bi-eyedropper", "laboratory:order_create", False),
            ("My inpatients", "bi-hospital", "clinical:admission_list", False),
        ],
        R.NURSE: [
            ("Checked-in patients", "bi-hourglass-split", "appointments:list", True),
            ("Inpatients", "bi-hospital", "clinical:admission_list", False),
            ("Bed board", "bi-door-open", "clinical:ward_list", False),
            ("Find patient", "bi-search", "patients:list", False),
        ],
        R.ADMIN: [
            ("Register patient", "bi-person-plus", "patients:create", True),
            ("Book appointment", "bi-calendar-plus", "appointments:create", False),
            ("Add staff", "bi-person-badge", "accounts:user_create", False),
            ("Reports", "bi-graph-up-arrow", "billing:reports", False),
            ("Bed board", "bi-door-open", "clinical:ward_list", False),
        ],
    }.get(role, [])
    return [{"label": l, "icon": i, "url": reverse(n), "primary": p} for l, i, n, p in actions]


def get_insights(user):
    role = user.effective_role
    if role not in (R.ADMIN, R.RECEPTIONIST, R.DOCTOR, R.NURSE):
        return {}
    today = timezone.localdate()
    appts = Appointment.objects.all()
    if role == R.DOCTOR:
        appts = appts.filter(doctor=user)

    # 1. Appointment volume: last 7 days + next 6 days (cancelled excluded)
    start, end = today - timedelta(days=6), today + timedelta(days=6)
    counts = dict(
        appts.exclude(status=Appointment.Status.CANCELLED).filter(date__range=(start, end))
        .order_by().values_list("date").annotate(c=Count("id"))
    )
    days = [start + timedelta(days=i) for i in range(13)]
    peak = max(counts.get(d, 0) for d in days)
    scale = _nice_ceiling(peak)
    trend = [{
        "date": d, "count": counts.get(d, 0), "pct": round(counts.get(d, 0) / scale * 100, 1),
        "is_today": d == today, "future": d > today,
    } for d in days]
    past_total = sum(t["count"] for t in trend if not t["future"])

    # 2. Today's appointments by status
    by_status = dict(appts.filter(date=today).order_by().values_list("status").annotate(c=Count("id")))
    today_total = sum(by_status.values())
    status_rows = [{
        "label": label, "tone": tone, "icon": icon, "count": by_status.get(code, 0),
        "pct": round(by_status.get(code, 0) / today_total * 100, 1) if today_total else 0,
    } for code, label, tone, icon in APPT_STATUS_STYLE]

    # 3. Bed occupancy
    from clinical.models import Ward
    beds = Bed.objects.aggregate(
        total=Count("id"),
        occupied=Count("id", filter=Q(status=Bed.Status.OCCUPIED)),
        available=Count("id", filter=Q(status=Bed.Status.AVAILABLE)),
        maintenance=Count("id", filter=Q(status=Bed.Status.MAINTENANCE)),
    )
    occ_pct = round(beds["occupied"] / beds["total"] * 100) if beds["total"] else 0
    ring_c = 2 * 3.14159 * 52
    wards = Ward.objects.annotate(
        total=Count("beds"), occupied=Count("beds", filter=Q(beds__status=Bed.Status.OCCUPIED))
    ).order_by("name")
    for w in wards:
        w.pct = round(w.occupied / w.total * 100) if w.total else 0

    # 4. Doctors on duty today
    doctors = []
    if role != R.DOCTOR:
        per_doc = {
            row["doctor"]: row for row in
            Appointment.objects.filter(date=today).exclude(status=Appointment.Status.CANCELLED).order_by()
            .values("doctor").annotate(
                total=Count("id"),
                waiting=Count("id", filter=Q(status=Appointment.Status.CHECKED_IN)),
                now=Count("id", filter=Q(status=Appointment.Status.IN_CONSULTATION)),
                done=Count("id", filter=Q(status=Appointment.Status.COMPLETED)),
            )
        }
        now_t = timezone.localtime().time()
        for d in get_user_model().objects.doctors().select_related("doctor_profile__department"):
            row = per_doc.get(d.pk, {"total": 0, "waiting": 0, "now": 0, "done": 0})
            prof = getattr(d, "doctor_profile", None)
            on_duty = bool(prof and prof.available_from <= now_t < prof.available_to)
            if row["now"]:
                state = ("In consultation", "violet")
            elif on_duty:
                state = ("Available", "green")
            else:
                state = ("Off duty", "gray")
            doctors.append({
                "user": d, "profile": prof, "state": state[0], "tone": state[1], **row,
                "progress": round(row["done"] / row["total"] * 100) if row["total"] else 0,
            })

    return {
        "trend": trend, "trend_scale": scale, "trend_mid": scale // 2, "trend_past_total": past_total,
        "status_rows": status_rows, "today_total": today_total,
        "beds": beds, "occ_pct": occ_pct, "ring_c": round(ring_c, 2),
        "ring_dash": round(ring_c * occ_pct / 100, 2), "wards": wards,
        "doctors": doctors,
    }
