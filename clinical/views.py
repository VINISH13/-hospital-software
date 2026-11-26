from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from appointments.models import Appointment
from billing.models import InvoiceItem
from billing.services import add_charge
from core import roles
from core.permissions import role_required
from core.services import audit, notify, notify_roles
from laboratory.services import create_lab_order
from patients.models import Patient

from .forms import (
    AdmissionForm,
    ConsultationForm,
    DischargeForm,
    LabRequestForm,
    NursingNoteForm,
    PrescriptionItemFormSet,
    VitalsForm,
    WardForm,
)
from .models import Admission, Bed, Consultation, Prescription, PrescriptionItem, Ward

IPD_ROLES = (roles.DOCTOR, roles.NURSE, roles.RECEPTIONIST)


# ---------------------------------------------------------------- vitals
@role_required(roles.NURSE, roles.DOCTOR)
def vitals_create(request, patient_pk):
    patient = get_object_or_404(Patient, pk=patient_pk)
    appointment = Appointment.objects.filter(pk=request.GET.get("appointment"), patient=patient).first()
    form = VitalsForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        vitals = form.save(commit=False)
        vitals.patient, vitals.appointment, vitals.recorded_by = patient, appointment, request.user
        vitals.save()
        audit(request, "create", vitals)
        if appointment:
            notify(appointment.doctor, "Vitals recorded", f"{patient.full_name}: {vitals.bp or '-'} BP, SpO₂ {vitals.spo2 or '-'}%",
                   reverse("patients:detail", args=[patient.pk]))
        if vitals.alerts:
            admission = patient.admissions.filter(status=Admission.Status.ADMITTED).first()
            doctor = admission.attending_doctor if admission else (appointment.doctor if appointment else None)
            notify(doctor, f"Abnormal vitals – {patient.full_name}", ", ".join(vitals.alerts),
                   reverse("patients:detail", args=[patient.pk]), "danger")
        messages.success(request, "Vitals recorded.")
        return redirect("patients:detail", pk=patient.pk)
    return render(request, "generic_form.html", {
        "form": form, "page_title": f"Record vitals – {patient.full_name}", "page_subtitle": patient.mrn,
        "cancel_url": reverse("patients:detail", args=[patient.pk]),
    })


# ---------------------------------------------------------------- consultations
@role_required(roles.DOCTOR)
def consultation_create(request, patient_pk):
    patient = get_object_or_404(Patient, pk=patient_pk)
    appointment = Appointment.objects.filter(pk=request.GET.get("appointment"), patient=patient).first()
    if appointment and hasattr(appointment, "consultation"):
        messages.info(request, "This appointment already has a consultation.")
        return redirect("clinical:consultation_detail", pk=appointment.consultation.pk)

    form = ConsultationForm(request.POST or None, prefix="c")
    formset = PrescriptionItemFormSet(request.POST or None, queryset=PrescriptionItem.objects.none(), prefix="rx")
    lab_form = LabRequestForm(request.POST or None, prefix="lab")

    if request.method == "POST" and form.is_valid() and formset.is_valid() and lab_form.is_valid():
        with transaction.atomic():
            consultation = form.save(commit=False)
            consultation.patient, consultation.doctor, consultation.appointment = patient, request.user, appointment
            consultation.save()

            items = [f.save(commit=False) for f in formset.forms if f.has_changed() and f.cleaned_data.get("medicine")]
            if items:
                rx = Prescription.objects.create(patient=patient, doctor=request.user, consultation=consultation)
                for item in items:
                    item.prescription = rx
                    item.save()
                notify_roles(roles.PHARMACIST, "New prescription", f"{rx.code} for {patient.full_name} ({len(items)} items)",
                             reverse("pharmacy:prescription_detail", args=[rx.pk]))

            for test in lab_form.cleaned_data["tests"]:
                create_lab_order(patient=patient, test=test, ordered_by=request.user,
                                 priority=lab_form.cleaned_data["priority"], consultation=consultation)

            fee = getattr(getattr(request.user, "doctor_profile", None), "consultation_fee", None)
            if fee:
                add_charge(patient, InvoiceItem.Category.CONSULTATION, f"Consultation – {request.user}", fee, user=request.user)

            if appointment:
                appointment.status = Appointment.Status.COMPLETED
                appointment.save(update_fields=["status", "updated_at"])

        audit(request, "create", consultation)
        if patient.user:
            notify(patient.user, "Consultation summary available", f"Diagnosis: {consultation.diagnosis[:80]}",
                   reverse("clinical:consultation_detail", args=[consultation.pk]), "success")
        messages.success(request, "Consultation saved.")
        if form.cleaned_data.get("admit_patient"):
            return redirect(reverse("clinical:admission_create") + f"?patient={patient.pk}")
        return redirect("clinical:consultation_detail", pk=consultation.pk)

    return render(request, "clinical/consultation_form.html", {
        "patient": patient, "appointment": appointment, "form": form, "formset": formset, "lab_form": lab_form,
        "latest_vitals": patient.vitals.first(),
        "history": patient.consultations.select_related("doctor")[:5],
    })


@login_required
def consultation_detail(request, pk):
    c = get_object_or_404(Consultation.objects.select_related("patient", "doctor"), pk=pk)
    if not (request.user.has_role(*roles.STAFF) or c.patient.user_id == request.user.pk):
        raise PermissionDenied
    return render(request, "clinical/consultation_detail.html", {
        "c": c,
        "prescriptions": c.prescriptions.prefetch_related("items__medicine"),
        "lab_orders": c.lab_orders.select_related("test"),
    })


# ---------------------------------------------------------------- admissions (IPD)
@role_required(*IPD_ROLES)
def admission_list(request):
    status = request.GET.get("status", Admission.Status.ADMITTED)
    qs = Admission.objects.select_related("patient", "bed__ward", "attending_doctor")
    if status:
        qs = qs.filter(status=status)
    if request.user.role == roles.DOCTOR and request.GET.get("mine"):
        qs = qs.filter(attending_doctor=request.user)
    return render(request, "clinical/admission_list.html", {"admissions": qs[:200], "status": status,
                                                           "status_choices": Admission.Status.choices})


@role_required(roles.DOCTOR, roles.RECEPTIONIST, roles.NURSE)
def admission_create(request):
    initial = {}
    if request.GET.get("patient"):
        initial["patient"] = request.GET["patient"]
    if request.user.role == roles.DOCTOR:
        initial["attending_doctor"] = request.user.pk
    form = AdmissionForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            bed = Bed.objects.select_for_update().get(pk=form.cleaned_data["bed"].pk)
            if bed.status != Bed.Status.AVAILABLE:
                form.add_error("bed", "This bed was just taken.")
            else:
                admission = form.save(commit=False)
                admission.admitted_by = request.user
                admission.save()
                bed.status = Bed.Status.OCCUPIED
                bed.save(update_fields=["status"])
        if not form.errors:
            audit(request, "create", admission, f"Admitted {admission.patient} to {admission.bed}")
            link = reverse("clinical:admission_detail", args=[admission.pk])
            notify(admission.attending_doctor, "New inpatient", f"{admission.patient.full_name} → {admission.bed}", link)
            notify_roles(roles.NURSE, "New admission", f"{admission.patient.full_name} → {admission.bed}", link)
            messages.success(request, f"Patient admitted to {admission.bed}.")
            return redirect(link)
    return render(request, "generic_form.html", {
        "form": form, "page_title": "Admit patient", "page_subtitle": "Only available beds are listed.",
        "submit_label": "Admit", "cancel_url": reverse("clinical:admission_list"),
    })


@role_required(*IPD_ROLES)
def admission_detail(request, pk):
    admission = get_object_or_404(Admission.objects.select_related("patient", "bed__ward", "attending_doctor"), pk=pk)
    note_form = NursingNoteForm(request.POST or None)
    if request.method == "POST":
        if not request.user.has_role(roles.NURSE, roles.DOCTOR):
            raise PermissionDenied
        if note_form.is_valid():
            note = note_form.save(commit=False)
            note.admission, note.author = admission, request.user
            note.save()
            messages.success(request, "Note added.")
            return redirect("clinical:admission_detail", pk=pk)
    return render(request, "clinical/admission_detail.html", {
        "a": admission,
        "notes": admission.nursing_notes.select_related("author"),
        "vitals": admission.patient.vitals.filter(recorded_at__gte=admission.admitted_at)[:20],
        "note_form": note_form,
        "discharge_form": DischargeForm(instance=admission),
    })


@require_POST
@role_required(roles.DOCTOR)
def admission_discharge(request, pk):
    admission = get_object_or_404(Admission, pk=pk, status=Admission.Status.ADMITTED)
    form = DischargeForm(request.POST, instance=admission)
    if not form.is_valid():
        messages.error(request, "A discharge summary is required.")
        return redirect("clinical:admission_detail", pk=pk)
    with transaction.atomic():
        admission = form.save(commit=False)
        admission.status = Admission.Status.DISCHARGED
        admission.discharged_at = timezone.now()
        admission.save()
        Bed.objects.filter(pk=admission.bed_id).update(status=Bed.Status.AVAILABLE)
        days = admission.length_of_stay
        add_charge(admission.patient, InvoiceItem.Category.ROOM,
                   f"{admission.bed.ward.name} ({admission.bed.ward.get_ward_type_display()}) – {days} day(s)",
                   admission.bed.ward.daily_charge, quantity=days, user=request.user)
    audit(request, "discharge", admission)
    notify_roles(roles.ACCOUNTANT, "Patient discharged – settle bill", f"{admission.patient.full_name} ({days} days)",
                 reverse("billing:invoice_list") + f"?q={admission.patient.mrn}")
    if admission.patient.user:
        notify(admission.patient.user, "You have been discharged", "Your discharge summary is available.",
               reverse("patients:my_records"), "success")
    messages.success(request, "Patient discharged and room charges billed.")
    return redirect("clinical:admission_detail", pk=pk)


# ---------------------------------------------------------------- wards & beds
@role_required(*IPD_ROLES)
def ward_list(request):
    wards = Ward.objects.prefetch_related("beds").annotate(
        total=Count("beds"),
        free=Count("beds", filter=Q(beds__status=Bed.Status.AVAILABLE)),
        occupied=Count("beds", filter=Q(beds__status=Bed.Status.OCCUPIED)),
    )
    occupants = {
        a.bed_id: a for a in Admission.objects.filter(status=Admission.Status.ADMITTED).select_related("patient")
    }
    for ward in wards:
        for bed in ward.beds.all():
            bed.current = occupants.get(bed.pk)
    return render(request, "clinical/ward_list.html", {"wards": wards})


@role_required(roles.ADMIN)
def ward_form(request, pk=None):
    ward = get_object_or_404(Ward, pk=pk) if pk else None
    form = WardForm(request.POST or None, instance=ward)
    if request.method == "POST" and form.is_valid():
        ward = form.save()
        count = form.cleaned_data.get("bed_count") or 0
        if count and pk is None:
            prefix = "".join(w[0] for w in ward.name.split()).upper()[:3]
            Bed.objects.bulk_create([Bed(ward=ward, number=f"{prefix}-{i:02d}") for i in range(1, count + 1)])
        audit(request, "update" if pk else "create", ward)
        messages.success(request, "Ward saved.")
        return redirect("clinical:ward_list")
    return render(request, "generic_form.html", {
        "form": form, "page_title": "Edit ward" if pk else "Add ward", "cancel_url": reverse("clinical:ward_list"),
    })


@require_POST
@role_required(roles.ADMIN)
def bed_add(request, ward_pk):
    ward = get_object_or_404(Ward, pk=ward_pk)
    number = request.POST.get("number", "").strip()
    if number and not ward.beds.filter(number=number).exists():
        Bed.objects.create(ward=ward, number=number)
        messages.success(request, f"Bed {number} added to {ward}.")
    else:
        messages.error(request, "Enter a unique bed number.")
    return redirect("clinical:ward_list")


@require_POST
@role_required(roles.ADMIN, roles.NURSE)
def bed_toggle_maintenance(request, pk):
    bed = get_object_or_404(Bed, pk=pk)
    if bed.status == Bed.Status.OCCUPIED:
        messages.error(request, "An occupied bed cannot be put under maintenance.")
    else:
        bed.status = Bed.Status.AVAILABLE if bed.status == Bed.Status.MAINTENANCE else Bed.Status.MAINTENANCE
        bed.save(update_fields=["status"])
        messages.info(request, f"{bed} is now {bed.get_status_display().lower()}.")
    return redirect("clinical:ward_list")
