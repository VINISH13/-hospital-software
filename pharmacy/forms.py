from django import forms

from core.forms import DateInput, StyledFormMixin

from .models import Medicine, StockTransaction


class MedicineForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Medicine
        fields = ("name", "generic_name", "category", "form", "strength", "manufacturer", "unit_price",
                  "reorder_level", "batch_number", "expiry_date", "is_active")
        widgets = {"expiry_date": DateInput()}


class StockAdjustForm(StyledFormMixin, forms.Form):
    type = forms.ChoiceField(choices=[c for c in StockTransaction.Type.choices if c[0] != StockTransaction.Type.DISPENSE])
    quantity = forms.IntegerField(min_value=1)
    reference = forms.CharField(max_length=120, required=False, help_text="Supplier invoice / batch / reason")
    batch_number = forms.CharField(max_length=40, required=False)
    expiry_date = forms.DateField(required=False, widget=DateInput())
