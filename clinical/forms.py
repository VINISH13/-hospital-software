from django import forms
from django.contrib.auth import get_user_model

from core.forms import DateInput, StyledFormMixin
from laboratory.models import LabOrder, LabTest
from pharmacy.models import Medicine

from .models import Admission, Bed, Consultation, NursingNote, PrescriptionItem, Vitals, Ward


class VitalsForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Vitals
        fields = ("temperature", "pulse", "bp_systolic", "bp_diastolic", "respiratory_rate", "spo2", "weight", "height", "notes")


class ConsultationForm(StyledFormMixin, forms.ModelForm):
    admit_patient = forms.BooleanField(required=False, label="Admit this patient (IPD) after saving")

    class Meta:
        model = Consultation
        fields = ("chief_complaint", "examination", "diagnosis", "advice", "follow_up_date")
        widgets = {"follow_up_date": DateInput()}


class PrescriptionItemForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = PrescriptionItem
        fields = ("medicine", "dosage", "frequency", "duration_days", "quantity", "instructions")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["medicine"].queryset = Medicine.objects.filter(is_active=True)
        self.fields["medicine"].label_from_instance = lambda m: f"{m.name} {m.strength} ({m.stock_quantity} in stock)"
        for f in self.fields.values():
            f.help_text = ""


PrescriptionItemFormSet = forms.modelformset_factory(PrescriptionItem, form=PrescriptionItemForm, extra=1, can_delete=False)


class LabRequestForm(StyledFormMixin, forms.Form):
    tests = forms.ModelMultipleChoiceField(
        queryset=LabTest.objects.filter(is_active=True), required=False,
        widget=forms.CheckboxSelectMultiple, label="Order lab tests",
    )
    priority = forms.ChoiceField(choices=LabOrder.Priority.choices, initial=LabOrder.Priority.ROUTINE)


class AdmissionForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Admission
        fields = ("patient", "bed", "attending_doctor", "reason")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["bed"].queryset = Bed.objects.filter(status=Bed.Status.AVAILABLE).select_related("ward")
        self.fields["bed"].label_from_instance = lambda b: f"{b} – {b.ward.get_ward_type_display()}"
        self.fields["attending_doctor"].queryset = get_user_model().objects.doctors()

    def clean_patient(self):
        patient = self.cleaned_data["patient"]
        if patient.admissions.filter(status=Admission.Status.ADMITTED).exists():
            raise forms.ValidationError("This patient is already admitted.")
        return patient


class DischargeForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Admission
        fields = ("discharge_summary",)
        widgets = {"discharge_summary": forms.Textarea(attrs={"rows": 6})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["discharge_summary"].required = True


class NursingNoteForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = NursingNote
        fields = ("note",)
        widgets = {"note": forms.Textarea(attrs={"rows": 2, "placeholder": "Observation, medication given, care provided…"})}


class WardForm(StyledFormMixin, forms.ModelForm):
    bed_count = forms.IntegerField(min_value=0, max_value=200, required=False, initial=0,
                                   help_text="Number of beds to create now (new wards only).")

    class Meta:
        model = Ward
        fields = ("name", "ward_type", "floor", "daily_charge")
