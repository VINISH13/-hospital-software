from django import forms

from core.forms import StyledFormMixin
from patients.models import Patient

from .models import Invoice, InvoiceItem, Payment


class InvoiceCreateForm(StyledFormMixin, forms.Form):
    patient = forms.ModelChoiceField(queryset=Patient.objects.order_by("first_name", "last_name"))
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))


class InvoiceItemForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = InvoiceItem
        fields = ("category", "description", "quantity", "unit_price")


class DiscountForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Invoice
        fields = ("discount", "notes")
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}

    def clean_discount(self):
        discount = self.cleaned_data["discount"]
        if discount < 0 or discount > self.instance.subtotal:
            raise forms.ValidationError("Discount must be between 0 and the subtotal.")
        return discount


class PaymentForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Payment
        fields = ("amount", "method", "reference")

    def __init__(self, *args, invoice=None, **kwargs):
        self.invoice = invoice
        super().__init__(*args, **kwargs)
        if invoice is not None:
            self.fields["amount"].initial = invoice.balance

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount <= 0:
            raise forms.ValidationError("Amount must be positive.")
        if self.invoice is not None and amount > self.invoice.balance:
            raise forms.ValidationError(f"Amount exceeds the outstanding balance ({self.invoice.balance}).")
        return amount
