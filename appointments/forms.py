from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone

from core.forms import DateInput, StyledFormMixin, TimeInput
from patients.models import Patient

from .services import available_slots


class AppointmentForm(StyledFormMixin, forms.Form):
    patient = forms.ModelChoiceField(queryset=Patient.objects.order_by("first_name", "last_name"))
    doctor = forms.ModelChoiceField(queryset=None)
    date = forms.DateField(widget=DateInput())
    time = forms.TimeField(widget=TimeInput(), help_text="Pick one of the free slots shown below.")
    reason = forms.CharField(max_length=255, required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, include_patient=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["doctor"].queryset = (
            get_user_model().objects.doctors().select_related("doctor_profile__department")
        )
        self.fields["doctor"].label_from_instance = lambda d: (
            f"{d} – {d.doctor_profile.specialization}" if hasattr(d, "doctor_profile") else str(d)
        )
        if not include_patient:
            del self.fields["patient"]
        self.fields["date"].widget.attrs["min"] = timezone.localdate().isoformat()

    def clean(self):
        cleaned = super().clean()
        doctor, date, time = cleaned.get("doctor"), cleaned.get("date"), cleaned.get("time")
        if date and date < timezone.localdate():
            self.add_error("date", "Appointments cannot be booked in the past.")
        elif doctor and date and time and time.replace(second=0, microsecond=0) not in available_slots(doctor, date):
            self.add_error("time", "This slot is not available. Please choose one of the free slots.")
        return cleaned
