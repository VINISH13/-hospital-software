from datetime import date as date_cls
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core import roles
from core.permissions import role_required
from core.services import audit, notify

from .forms import DiscountForm, InvoiceCreateForm, InvoiceItemForm, PaymentForm
from .models import Invoice, InvoiceItem, Payment

BILLING_ROLES = (roles.ACCOUNTANT, roles.RECEPTIONIST)


@role_required(*BILLING_ROLES)
def invoice_list(request):
    qs = Invoice.objects.select_related("patient")
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(patient__mrn__icontains=q)
                       | Q(patient__first_name__icontains=q) | Q(patient__last_name__icontains=q))
    status = request.GET.get("status", "")
    if status:
        qs = qs.filter(status=status)
    pay = request.GET.get("payment", "")
    if pay == "outstanding":
        qs = qs.filter(balance__gt=0).exclude(status=Invoice.Status.CANCELLED)
    elif pay == "paid":
        qs = qs.filter(balance__lte=0, total__gt=0)
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    return render(request, "billing/invoice_list.html", {
        "page_obj": page, "invoices": page.object_list, "q": q, "status": status, "payment": pay,
        "status_choices": Invoice.Status.choices,
    })


@login_required
def my_invoices(request):
    patient = getattr(request.user, "patient_profile", None)
    if patient is None:
        return redirect("core:dashboard")
    invoices = patient.invoices.exclude(status=Invoice.Status.CANCELLED)
    return render(request, "billing/invoice_list.html", {"invoices": invoices, "portal": True})


@role_required(*BILLING_ROLES)
def invoice_create(request):
    initial = {"patient": request.GET.get("patient")} if request.GET.get("patient") else {}
    form = InvoiceCreateForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        inv = Invoice.objects.create(patient=form.cleaned_data["patient"], notes=form.cleaned_data["notes"],
                                     created_by=request.user)
        audit(request, "create", inv)
        return redirect("billing:invoice_detail", pk=inv.pk)
    return render(request, "generic_form.html", {"form": form, "page_title": "New invoice", "submit_label": "Create"})


def _can_view(user, invoice):
    return user.has_role(*BILLING_ROLES) or invoice.patient.user_id == user.pk


@login_required
def invoice_detail(request, pk):
    inv = get_object_or_404(Invoice.objects.select_related("patient", "created_by"), pk=pk)
    if not _can_view(request.user, inv):
        raise PermissionDenied
    staff = request.user.has_role(*BILLING_ROLES)
    return render(request, "billing/invoice_detail.html", {
        "inv": inv,
        "items": inv.items.all(),
        "payments": inv.payments.select_related("received_by"),
        "staff": staff,
        "item_form": InvoiceItemForm(prefix="item") if staff and inv.is_editable else None,
        "discount_form": DiscountForm(instance=inv, prefix="disc") if staff and inv.is_editable else None,
        "payment_form": PaymentForm(invoice=inv, prefix="pay") if staff and inv.status != Invoice.Status.CANCELLED and inv.balance > 0 else None,
    })


@login_required
def invoice_print(request, pk):
    inv = get_object_or_404(Invoice.objects.select_related("patient"), pk=pk)
    if not _can_view(request.user, inv):
        raise PermissionDenied
    return render(request, "billing/invoice_print.html", {"inv": inv, "items": inv.items.all(), "payments": inv.payments.all()})


@require_POST
@role_required(*BILLING_ROLES)
def invoice_action(request, pk, action):
    inv = get_object_or_404(Invoice, pk=pk)
    if action == "add_item" and inv.is_editable:
        form = InvoiceItemForm(request.POST, prefix="item")
        if form.is_valid():
            item = form.save(commit=False)
            item.invoice = inv
            item.save()
            messages.success(request, "Item added.")
        else:
            messages.error(request, "Check the item details.")
    elif action == "remove_item" and inv.is_editable:
        item = InvoiceItem.objects.filter(pk=request.POST.get("item"), invoice=inv).first()
        if item:
            item.delete()
            messages.info(request, "Item removed.")
    elif action == "discount" and inv.is_editable:
        form = DiscountForm(request.POST, instance=inv, prefix="disc")
        if form.is_valid():
            form.save()
            inv.recalculate()
            messages.success(request, "Discount applied.")
        else:
            messages.error(request, "; ".join(e for errs in form.errors.values() for e in errs))
    elif action == "pay" and inv.status != Invoice.Status.CANCELLED:
        form = PaymentForm(request.POST, invoice=inv, prefix="pay")
        if form.is_valid():
            payment = form.save(commit=False)
            payment.invoice, payment.received_by = inv, request.user
            payment.save()
            inv.refresh_from_db()
            if inv.patient.user:
                notify(inv.patient.user, "Payment received", f"{payment.receipt_number}: {payment.amount} for {inv.number}",
                       f"/billing/invoices/{inv.pk}/", "success")
            messages.success(request, f"Payment recorded ({payment.receipt_number}).")
        else:
            messages.error(request, "; ".join(e for errs in form.errors.values() for e in errs))
    elif action == "issue" and inv.is_editable:
        if not inv.items.exists():
            messages.error(request, "Cannot issue an empty invoice.")
        else:
            inv.status, inv.issued_at = Invoice.Status.ISSUED, timezone.now()
            inv.save(update_fields=["status", "issued_at", "updated_at"])
            if inv.patient.user:
                notify(inv.patient.user, "New bill issued", f"{inv.number}: balance {inv.balance}",
                       f"/billing/invoices/{inv.pk}/", "warning")
            messages.success(request, "Invoice finalised and issued.")
    elif action == "cancel" and inv.status != Invoice.Status.CANCELLED and inv.amount_paid == 0:
        inv.status = Invoice.Status.CANCELLED
        inv.save(update_fields=["status", "updated_at"])
        messages.info(request, "Invoice cancelled.")
    else:
        messages.error(request, "That action is not allowed for this invoice.")
        return redirect("billing:invoice_detail", pk=pk)
    audit(request, f"invoice_{action}", inv)
    return redirect("billing:invoice_detail", pk=pk)


@role_required(roles.ACCOUNTANT)
def reports(request):
    today = timezone.localdate()

    def parse(v, d):
        try:
            return date_cls.fromisoformat(v)
        except (TypeError, ValueError):
            return d

    start = parse(request.GET.get("start"), today.replace(day=1))
    end = parse(request.GET.get("end"), today)
    payments = Payment.objects.filter(paid_at__date__gte=start, paid_at__date__lte=end)
    items = InvoiceItem.objects.filter(created_at__date__gte=start, created_at__date__lte=end).exclude(
        invoice__status=Invoice.Status.CANCELLED)
    amount = ExpressionWrapper(F("quantity") * F("unit_price"), output_field=DecimalField(max_digits=14, decimal_places=2))

    by_category = list(items.values("category").annotate(total=Sum(amount), count=Count("id")).order_by("-total"))
    labels = dict(InvoiceItem.Category.choices)
    for row in by_category:
        row["label"] = labels.get(row["category"], row["category"])
    by_method = list(payments.values("method").annotate(total=Sum("amount"), count=Count("id")).order_by("-total"))
    methods = dict(Payment.Method.choices)
    for row in by_method:
        row["label"] = methods.get(row["method"], row["method"])
    daily = list(payments.annotate(day=TruncDate("paid_at")).values("day").annotate(total=Sum("amount")).order_by("day"))

    billed = sum((r["total"] or 0 for r in by_category), 0)
    collected = payments.aggregate(s=Sum("amount"))["s"] or 0
    outstanding = Invoice.objects.exclude(status=Invoice.Status.CANCELLED).aggregate(s=Sum("balance"))["s"] or 0
    for rows in (by_category, by_method, daily):
        peak = max((r["total"] or 0 for r in rows), default=0) or 1
        for r in rows:
            r["pct"] = round(float(r["total"] or 0) / float(peak) * 100)
    return render(request, "billing/reports.html", {
        "start": start, "end": end, "by_category": by_category, "by_method": by_method, "daily": daily,
        "billed": billed, "collected": collected, "outstanding": outstanding,
        "recent_payments": payments.select_related("invoice__patient", "received_by")[:15],
        "quick_ranges": [("Today", today, today), ("Last 7 days", today - timedelta(days=6), today),
                         ("This month", today.replace(day=1), today)],
    })
