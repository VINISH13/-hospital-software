from django import forms

from core.forms import DateInput, StyledFormMixin

from .models import Patient


class PatientForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Patient
        exclude = ("user", "mrn", "registered_by")
        widgets = {"date_of_birth": DateInput()}
