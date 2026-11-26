from datetime import timedelta

from django.contrib import messages
from django.db import transaction
from django.db.models import F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from clinical.models import Prescription
from core import roles
from core.permissions import role_required
from core.services import audit

from .forms import MedicineForm, StockAdjustForm
from .models import Medicine, StockTransaction
from .services import DispenseError, dispense_prescription


@role_required(roles.PHARMACIST)
def medicine_list(request):
    qs = Medicine.objects.all()
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(generic_name__icontains=q) | Q(category__icontains=q))
    flt = request.GET.get("filter")
    if flt == "low":
        qs = qs.filter(stock_quantity__lte=F("reorder_level"), is_active=True)
    elif flt == "expiring":
        qs = qs.filter(expiry_date__lte=timezone.localdate() + timedelta(days=60), stock_quantity__gt=0)
    return render(request, "pharmacy/medicine_list.html", {"medicines": qs, "q": q, "filter": flt or ""})


@role_required(roles.PHARMACIST)
def medicine_form(request, pk=None):
    med = get_object_or_404(Medicine, pk=pk) if pk else None
    form = MedicineForm(request.POST or None, instance=med)
    if request.method == "POST" and form.is_valid():
        med = form.save()
        audit(request, "update" if pk else "create", med)
        messages.success(request, f"{med} saved.")
        return redirect("pharmacy:medicine_list")
    return render(request, "generic_form.html", {
        "form": form, "page_title": f"Edit {med}" if med else "Add medicine",
        "page_subtitle": "Opening stock is added afterwards with a stock-in entry." if not med else "",
        "cancel_url": reverse("pharmacy:medicine_list"),
    })


@role_required(roles.PHARMACIST)
def stock_adjust(request, pk):
    med = get_object_or_404(Medicine, pk=pk)
    form = StockAdjustForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        T = StockTransaction.Type
        qty = form.cleaned_data["quantity"]
        kind = form.cleaned_data["type"]
        signed = qty if kind in (T.PURCHASE, T.ADJUSTMENT) else -qty
        with transaction.atomic():
            med = Medicine.objects.select_for_update().get(pk=pk)
            if med.stock_quantity + signed < 0:
                form.add_error("quantity", f"Only {med.stock_quantity} units in stock.")
            else:
                med.stock_quantity += signed
                if form.cleaned_data["batch_number"]:
                    med.batch_number = form.cleaned_data["batch_number"]
                if form.cleaned_data["expiry_date"]:
                    med.expiry_date = form.cleaned_data["expiry_date"]
                med.save()
                StockTransaction.objects.create(medicine=med, type=kind, quantity=signed,
                                                reference=form.cleaned_data["reference"], user=request.user)
        if not form.errors:
            audit(request, "stock", med, f"{kind} {signed:+d} → {med.stock_quantity}")
            messages.success(request, f"Stock updated: {med} now has {med.stock_quantity} units.")
            return redirect("pharmacy:medicine_list")
    return render(request, "generic_form.html", {
        "form": form, "page_title": f"Stock entry – {med}",
        "page_subtitle": f"Current stock: {med.stock_quantity} units",
        "cancel_url": reverse("pharmacy:medicine_list"),
        "extra_table": med.transactions.select_related("user")[:15],
    })


@role_required(roles.PHARMACIST, roles.DOCTOR)
def prescription_list(request):
    status = request.GET.get("status", Prescription.Status.PENDING)
    qs = Prescription.objects.select_related("patient", "doctor").prefetch_related("items")
    if status:
        qs = qs.filter(status=status)
    return render(request, "pharmacy/prescription_list.html", {
        "prescriptions": qs[:200], "status": status, "status_choices": Prescription.Status.choices,
    })


@role_required(roles.PHARMACIST, roles.DOCTOR)
def prescription_detail(request, pk):
    rx = get_object_or_404(Prescription.objects.select_related("patient", "doctor", "dispensed_by"), pk=pk)
    items = list(rx.items.select_related("medicine"))
    for i in items:
        i.line_total = i.medicine.unit_price * i.quantity
    total = sum(i.line_total for i in items)
    return render(request, "pharmacy/prescription_detail.html", {"rx": rx, "items": items, "total": total})


@require_POST
@role_required(roles.PHARMACIST)
def prescription_dispense(request, pk):
    rx = get_object_or_404(Prescription, pk=pk)
    try:
        dispense_prescription(rx, request.user)
    except DispenseError as exc:
        messages.error(request, str(exc))
    else:
        audit(request, "dispense", rx)
        messages.success(request, f"{rx.code} dispensed and billed.")
    return redirect("pharmacy:prescription_detail", pk=pk)


@require_POST
@role_required(roles.PHARMACIST)
def prescription_cancel(request, pk):
    rx = get_object_or_404(Prescription, pk=pk, status=Prescription.Status.PENDING)
    rx.status = Prescription.Status.CANCELLED
    rx.save(update_fields=["status", "updated_at"])
    audit(request, "cancel", rx)
    messages.info(request, f"{rx.code} cancelled.")
    return redirect("pharmacy:prescription_list")
