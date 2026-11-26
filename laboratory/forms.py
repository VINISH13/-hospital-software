from django import forms

from core.forms import StyledFormMixin
from patients.models import Patient

from .models import LabOrder, LabTest


class LabTestForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = LabTest
        fields = "__all__"


class LabOrderForm(StyledFormMixin, forms.Form):
    patient = forms.ModelChoiceField(queryset=Patient.objects.order_by("first_name", "last_name"))
    tests = forms.ModelMultipleChoiceField(queryset=LabTest.objects.filter(is_active=True), widget=forms.CheckboxSelectMultiple)
    priority = forms.ChoiceField(choices=LabOrder.Priority.choices)
    clinical_notes = forms.CharField(max_length=255, required=False)


class LabResultForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = LabOrder
        fields = ("result_value", "result_notes", "is_abnormal")
        labels = {"is_abnormal": "Result is outside the normal range (alerts the doctor)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["result_value"].required = True
