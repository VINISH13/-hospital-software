from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, PasswordChangeView
from django.contrib.messages.views import SuccessMessageMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.views.generic import CreateView, ListView, UpdateView

from core import roles
from core.permissions import PageMixin, RoleRequiredMixin, role_required
from core.services import audit

from .forms import (
    DoctorProfileForm,
    PatientSignupForm,
    ProfileForm,
    SecureLoginForm,
    StaffCreateForm,
    StaffUpdateForm,
    StyledPasswordChangeForm,
    StyledSetPasswordForm,
)
from .models import DoctorProfile, User


class HMSLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = SecureLoginForm
    redirect_authenticated_user = True


def signup(request):
    if request.user.is_authenticated:
        return redirect("core:dashboard")
    form = PatientSignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Welcome! Your patient account has been created.")
        return redirect("core:dashboard")
    return render(request, "accounts/signup.html", {"form": form})


@login_required
def profile(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile updated.")
        return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {"form": form})


class HMSPasswordChangeView(SuccessMessageMixin, PageMixin, PasswordChangeView):
    template_name = "generic_form.html"
    form_class = StyledPasswordChangeForm
    success_url = reverse_lazy("accounts:profile")
    success_message = "Your password has been changed."
    page_title = "Change password"
    submit_label = "Update password"
    cancel_url = reverse_lazy("accounts:profile")


class UserListView(RoleRequiredMixin, ListView):
    allowed_roles = (roles.ADMIN,)
    template_name = "accounts/user_list.html"
    paginate_by = 20

    def get_queryset(self):
        qs = User.objects.all().order_by("role", "first_name")
        q = self.request.GET.get("q", "").strip()
        role = self.request.GET.get("role", "")
        if q:
            qs = qs.filter(Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(email__icontains=q))
        if role:
            qs = qs.filter(role=role)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["role_choices"] = roles.CHOICES
        return ctx


class UserCreateView(RoleRequiredMixin, PageMixin, CreateView):
    allowed_roles = (roles.ADMIN,)
    model = User
    form_class = StaffCreateForm
    template_name = "generic_form.html"
    page_title = "Add staff member"
    page_subtitle = "Create a login for a hospital employee."
    submit_label = "Create account"
    cancel_url = reverse_lazy("accounts:user_list")

    def form_valid(self, form):
        user = form.save()
        audit(self.request, "create", user, f"Created {user.get_role_display()} account {user.username}")
        messages.success(self.request, f"Account '{user.username}' created.")
        if user.role == roles.DOCTOR:
            DoctorProfile.objects.get_or_create(user=user)
            messages.info(self.request, "Complete the doctor's profile (department, fee, availability).")
            return redirect("accounts:doctor_profile", pk=user.pk)
        return redirect("accounts:user_list")


class UserUpdateView(RoleRequiredMixin, PageMixin, UpdateView):
    allowed_roles = (roles.ADMIN,)
    model = User
    form_class = StaffUpdateForm
    template_name = "generic_form.html"
    submit_label = "Save changes"
    cancel_url = reverse_lazy("accounts:user_list")

    def get_context_data(self, **kwargs):
        kwargs["page_title"] = f"Edit {self.object.get_full_name() or self.object.username}"
        return super().get_context_data(**kwargs)

    def form_valid(self, form):
        user = form.save()
        if user.role == roles.DOCTOR:
            DoctorProfile.objects.get_or_create(user=user)
        audit(self.request, "update", user, f"Updated account {user.username}")
        messages.success(self.request, "Account updated.")
        return redirect("accounts:user_list")


@role_required(roles.ADMIN)
def user_set_password(request, pk):
    target = get_object_or_404(User, pk=pk)
    form = StyledSetPasswordForm(target, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        audit(request, "password_reset", target, f"Password reset for {target.username}")
        messages.success(request, f"Password reset for {target.username}.")
        return redirect("accounts:user_list")
    return render(request, "generic_form.html", {
        "form": form,
        "page_title": f"Reset password – {target.username}",
        "submit_label": "Set password",
        "cancel_url": reverse("accounts:user_list"),
    })


@login_required
def doctor_profile(request, pk):
    doctor = get_object_or_404(User, pk=pk, role=roles.DOCTOR)
    if not (request.user.is_hospital_admin or request.user == doctor):
        raise PermissionDenied
    prof, _ = DoctorProfile.objects.get_or_create(user=doctor)
    form = DoctorProfileForm(request.POST or None, instance=prof)
    if request.method == "POST" and form.is_valid():
        form.save()
        audit(request, "update", prof, f"Updated doctor profile for {doctor}")
        messages.success(request, "Doctor profile saved.")
        return redirect("accounts:user_list" if request.user.is_hospital_admin else "accounts:profile")
    return render(request, "generic_form.html", {
        "form": form,
        "page_title": f"Doctor profile – {doctor}",
        "page_subtitle": "Department, consultation fee and OPD availability (used for appointment slots).",
        "cancel_url": reverse("accounts:user_list"),
    })
