from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.views.generic import CreateView, ListView, UpdateView

from core import roles
from core.permissions import PageMixin, RoleRequiredMixin
from core.services import audit

from .forms import PatientForm
from .models import Patient

VIEW_ROLES = roles.STAFF
EDIT_ROLES = (roles.RECEPTIONIST, roles.DOCTOR, roles.NURSE)


class PatientListView(RoleRequiredMixin, ListView):
    allowed_roles = VIEW_ROLES
    template_name = "patients/patient_list.html"
    paginate_by = 20

    def get_queryset(self):
        qs = Patient.objects.all()
        q = self.request.GET.get("q", "").strip()
        if q:
            qs = qs.filter(
                Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(mrn__icontains=q)
                | Q(phone__icontains=q) | Q(email__icontains=q)
            )
        return qs


class PatientCreateView(RoleRequiredMixin, PageMixin, CreateView):
    allowed_roles = EDIT_ROLES
    model = Patient
    form_class = PatientForm
    template_name = "generic_form.html"
    page_title = "Register new patient"
    page_subtitle = "A unique Medical Record Number (MRN) is generated automatically."
    submit_label = "Register patient"
    cancel_url = reverse_lazy("patients:list")

    def form_valid(self, form):
        form.instance.registered_by = self.request.user
        patient = form.save()
        audit(self.request, "create", patient, f"Registered patient {patient}")
        messages.success(self.request, f"Patient registered with MRN {patient.mrn}.")
        return redirect("patients:detail", pk=patient.pk)


class PatientUpdateView(RoleRequiredMixin, PageMixin, UpdateView):
    allowed_roles = EDIT_ROLES
    model = Patient
    form_class = PatientForm
    template_name = "generic_form.html"
    submit_label = "Save changes"

    def get_context_data(self, **kwargs):
        kwargs["page_title"] = f"Edit {self.object.full_name}"
        kwargs["cancel_url"] = reverse("patients:detail", args=[self.object.pk])
        return super().get_context_data(**kwargs)

    def form_valid(self, form):
        patient = form.save()
        audit(self.request, "update", patient)
        messages.success(self.request, "Patient details updated.")
        return redirect("patients:detail", pk=patient.pk)


def _patient_record_context(patient):
    return {
        "patient": patient,
        "appointments": patient.appointments.select_related("doctor").order_by("-date", "-time")[:20],
        "vitals": patient.vitals.select_related("recorded_by")[:10],
        "consultations": patient.consultations.select_related("doctor")[:10],
        "prescriptions": patient.prescriptions.select_related("doctor").prefetch_related("items__medicine")[:10],
        "lab_orders": patient.lab_orders.select_related("test", "ordered_by")[:20],
        "admissions": patient.admissions.select_related("bed__ward", "attending_doctor")[:10],
        "invoices": patient.invoices.all()[:10],
    }


@login_required
def patient_detail(request, pk):
    if not request.user.has_role(*VIEW_ROLES):
        raise PermissionDenied
    patient = get_object_or_404(Patient, pk=pk)
    ctx = _patient_record_context(patient)
    ctx["can_edit"] = request.user.has_role(*EDIT_ROLES)
    return render(request, "patients/patient_detail.html", ctx)


@login_required
def my_records(request):
    patient = getattr(request.user, "patient_profile", None)
    if patient is None:
        messages.warning(request, "No patient record is linked to your account.")
        return redirect("core:dashboard")
    ctx = _patient_record_context(patient)
    ctx["portal"] = True
    return render(request, "patients/patient_detail.html", ctx)
