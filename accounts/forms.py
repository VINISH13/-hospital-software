from django import forms
from django.conf import settings
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordChangeForm,
    SetPasswordForm,
    UserCreationForm,
)
from django.core.cache import cache
from django.core.exceptions import ValidationError

from core import roles
from core.forms import DateInput, StyledFormMixin, TimeInput
from patients.models import Patient

from .models import DoctorProfile, User


class SecureLoginForm(StyledFormMixin, AuthenticationForm):
    """Login form with brute-force protection (per-username lockout)."""

    def clean(self):
        username = (self.data.get("username") or "").strip().lower()
        key = f"login-fail:{username}"
        cfg = settings.HMS
        if username and cache.get(key, 0) >= cfg["LOGIN_MAX_ATTEMPTS"]:
            raise ValidationError(
                "Too many failed sign-in attempts. This account is locked for 15 minutes.", code="locked"
            )
        try:
            cleaned = super().clean()
        except ValidationError:
            cache.set(key, cache.get(key, 0) + 1, cfg["LOGIN_LOCKOUT_SECONDS"])
            raise
        cache.delete(key)
        return cleaned


class StyledPasswordChangeForm(StyledFormMixin, PasswordChangeForm):
    pass


class StyledSetPasswordForm(StyledFormMixin, SetPasswordForm):
    pass


class StaffCreateForm(StyledFormMixin, UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "last_name", "email", "phone", "role")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["role"].choices = [c for c in roles.CHOICES if c[0] != roles.PATIENT]
        for name in ("first_name", "last_name", "email"):
            self.fields[name].required = True


class StaffUpdateForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "phone", "role", "is_active")


class ProfileForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "phone")


class DoctorProfileForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = DoctorProfile
        exclude = ("user",)
        widgets = {"available_from": TimeInput(), "available_to": TimeInput()}

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("available_from"), cleaned.get("available_to")
        if start and end and start >= end:
            raise ValidationError("Availability end time must be after the start time.")
        return cleaned


class PatientSignupForm(StyledFormMixin, UserCreationForm):
    """Self-registration for the patient portal; creates the User and Patient record."""

    gender = forms.ChoiceField(choices=Patient.Gender.choices)
    date_of_birth = forms.DateField(widget=DateInput())
    phone = forms.CharField(max_length=20)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "last_name", "email", "phone")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("first_name", "last_name", "email"):
            self.fields[name].required = True

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = roles.PATIENT
        user.phone = self.cleaned_data["phone"]
        user.save()
        Patient.objects.create(
            user=user,
            first_name=user.first_name,
            last_name=user.last_name,
            email=user.email,
            phone=user.phone,
            gender=self.cleaned_data["gender"],
            date_of_birth=self.cleaned_data["date_of_birth"],
        )
        return user
