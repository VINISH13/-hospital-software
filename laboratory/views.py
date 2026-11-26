from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core import roles
from core.models import Notification
from core.permissions import role_required
from core.services import audit, notify

from .forms import LabOrderForm, LabResultForm, LabTestForm
from .models import LabOrder, LabTest
from .services import create_lab_order


@role_required(roles.LAB_TECH)
def test_list(request):
    return render(request, "laboratory/test_list.html", {"tests": LabTest.objects.all()})


@role_required(roles.LAB_TECH)
def test_form(request, pk=None):
    test = get_object_or_404(LabTest, pk=pk) if pk else None
    form = LabTestForm(request.POST or None, instance=test)
    if request.method == "POST" and form.is_valid():
        test = form.save()
        audit(request, "update" if pk else "create", test)
        messages.success(request, f"{test} saved.")
        return redirect("laboratory:test_list")
    return render(request, "generic_form.html", {
        "form": form, "page_title": f"Edit {test}" if test else "Add lab test", "cancel_url": reverse("laboratory:test_list"),
    })


@role_required(roles.LAB_TECH, roles.DOCTOR)
def order_list(request):
    status = request.GET.get("status", "pending")
    qs = LabOrder.objects.select_related("patient", "test", "ordered_by")
    if status == "pending":
        qs = qs.filter(status__in=LabOrder.PENDING_STATUSES)
    elif status:
        qs = qs.filter(status=status)
    if request.user.role == roles.DOCTOR:
        qs = qs.filter(ordered_by=request.user)
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(patient__first_name__icontains=q) | Q(patient__last_name__icontains=q)
                       | Q(patient__mrn__icontains=q) | Q(test__name__icontains=q))
    # STAT first, then urgent, then oldest
    qs = sorted(qs[:300], key=lambda o: ({"stat": 0, "urgent": 1}.get(o.priority, 2), o.created_at))
    return render(request, "laboratory/order_list.html", {
        "orders": qs, "status": status, "q": q, "status_choices": LabOrder.Status.choices,
    })


@role_required(roles.DOCTOR)
def order_create(request):
    initial = {"patient": request.GET.get("patient")} if request.GET.get("patient") else {}
    form = LabOrderForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        for test in d["tests"]:
            order = create_lab_order(patient=d["patient"], test=test, ordered_by=request.user,
                                     priority=d["priority"], notes=d["clinical_notes"])
            audit(request, "create", order)
        messages.success(request, f"{len(d['tests'])} lab test(s) ordered.")
        return redirect("patients:detail", pk=d["patient"].pk)
    return render(request, "generic_form.html", {
        "form": form, "page_title": "Order lab tests", "submit_label": "Place order",
        "cancel_url": reverse("laboratory:order_list"),
    })


@login_required
def order_detail(request, pk):
    order = get_object_or_404(LabOrder.objects.select_related("patient", "test", "ordered_by", "technician"), pk=pk)
    is_owner = order.patient.user_id == request.user.pk
    if not (request.user.has_role(roles.LAB_TECH, roles.DOCTOR, roles.NURSE) or is_owner):
        raise PermissionDenied
    if is_owner and order.status != LabOrder.Status.COMPLETED:
        messages.info(request, "Your result is not ready yet.")
        return redirect("patients:my_records")
    form = LabResultForm(instance=order) if request.user.has_role(roles.LAB_TECH) else None
    return render(request, "laboratory/order_detail.html", {"o": order, "form": form, "portal": is_owner})


@require_POST
@role_required(roles.LAB_TECH)
def order_action(request, pk, action):
    order = get_object_or_404(LabOrder, pk=pk)
    S = LabOrder.Status
    if action == "collect" and order.status == S.ORDERED:
        order.status, order.sample_collected_at, order.technician = S.SAMPLE_COLLECTED, timezone.now(), request.user
        order.save()
        messages.success(request, "Sample collected.")
    elif action == "process" and order.status == S.SAMPLE_COLLECTED:
        order.status, order.technician = S.PROCESSING, request.user
        order.save()
        messages.success(request, "Marked as processing.")
    elif action == "result" and order.status in (S.SAMPLE_COLLECTED, S.PROCESSING):
        form = LabResultForm(request.POST, instance=order)
        if not form.is_valid():
            messages.error(request, "Enter a result value.")
            return redirect("laboratory:order_detail", pk=pk)
        order = form.save(commit=False)
        order.status, order.completed_at, order.technician = S.COMPLETED, timezone.now(), request.user
        order.save()
        link = reverse("laboratory:order_detail", args=[order.pk])
        level = Notification.Level.DANGER if order.is_abnormal else Notification.Level.SUCCESS
        notify(order.ordered_by, f"{'ABNORMAL ' if order.is_abnormal else ''}Lab result ready",
               f"{order.test.name} for {order.patient.full_name}: {order.result_value} {order.test.unit}", link, level)
        if order.patient.user:
            notify(order.patient.user, "Lab result available", order.test.name, link, Notification.Level.SUCCESS)
        messages.success(request, "Result published.")
    elif action == "cancel" and order.status in LabOrder.PENDING_STATUSES:
        order.status = S.CANCELLED
        order.save()
        messages.info(request, "Order cancelled.")
    else:
        messages.error(request, "That action is not allowed in the current state.")
        return redirect("laboratory:order_detail", pk=pk)
    audit(request, action, order)
    return redirect("laboratory:order_detail", pk=pk)
