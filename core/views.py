import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import DatabaseError
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from . import roles
from .dashboard import get_insights, get_panels, get_quick_actions, get_stats, greeting
from .forms import DepartmentForm
from .models import AuditLog, Department
from .permissions import role_required
from .reception import format_money, reception_cards, reception_metrics
from .services import audit

logger = logging.getLogger(__name__)


@login_required
def dashboard(request):
    stats = get_stats(request.user)
    extra_cards = []
    if request.user.effective_role == roles.RECEPTIONIST:
        try:
            extra_cards = reception_cards(reception_metrics())
        except DatabaseError:
            logger.exception("Could not load reception metrics")
            messages.warning(request, "Some front-desk statistics could not be loaded. They will retry automatically.")
    total_cards = len(stats) + len(extra_cards)
    return render(request, "core/dashboard.html", {
        "stats": stats,
        "reception_cards": extra_cards,
        "stat_col": "col-xl-3" if total_cards > 5 else "col-xl",
        "dash_role": request.user.effective_role,
        "greeting": greeting(),
        "quick_actions": get_quick_actions(request.user),
        **get_panels(request.user),
        **get_insights(request.user),
    })


@login_required
def api_stats(request):
    return JsonResponse({"stats": {c["key"]: c["value"] for c in get_stats(request.user)}})


@never_cache
@require_GET
def api_reception_stats(request):
    """Live front-desk statistics for today. Receptionists only (administrators hold every role).

    200 -> {"date", "generated_at", "waiting_patients", ..., "stats": {card_key: display_value}}
    401 -> not signed in, 403 -> wrong role, 405 -> not GET, 503 -> database unavailable.
    """
    user = request.user
    if not user.is_authenticated:
        return JsonResponse({"error": "Authentication required."}, status=401)
    if not user.has_role(roles.RECEPTIONIST):
        return JsonResponse({"error": "Only reception staff can view these statistics."}, status=403)
    try:
        m = reception_metrics()
    except DatabaseError:
        logger.exception("Reception metrics query failed")
        return JsonResponse({"error": "Statistics are temporarily unavailable. Please retry."}, status=503)
    return JsonResponse({
        "date": m["date"].isoformat(),
        "generated_at": timezone.localtime().isoformat(timespec="seconds"),
        "waiting_patients": m["waiting_patients"],
        "completed_consultations": m["completed_consultations"],
        "cancelled_appointments": m["cancelled_appointments"],
        "todays_collection": {"amount": str(m["todays_collection"]), "display": format_money(m["todays_collection"])},
        # Flat key -> display value map consumed by the dashboard cards (same keys as data-stat).
        "stats": {c["key"]: c["value"] for c in reception_cards(m)},
    })


@login_required
def api_notifications(request):
    """Polled by every page for real-time alerts. `after` returns only newer items."""
    qs = request.user.notifications.all()
    try:
        after = int(request.GET.get("after", 0))
    except ValueError:
        after = 0
    items = qs.filter(pk__gt=after)[:10] if after else qs[:10]
    return JsonResponse({
        "unread": qs.filter(is_read=False).count(),
        "items": [n.as_dict() for n in items],
    })


@require_POST
@login_required
def api_notifications_read(request):
    qs = request.user.notifications.filter(is_read=False)
    if request.POST.get("id"):
        qs = qs.filter(pk=request.POST["id"])
    qs.update(is_read=True)
    return JsonResponse({"ok": True, "unread": request.user.notifications.filter(is_read=False).count()})


@login_required
def notification_list(request):
    page = Paginator(request.user.notifications.all(), 30).get_page(request.GET.get("page"))
    return render(request, "core/notification_list.html", {"page_obj": page})


@login_required
def notification_open(request, pk):
    n = get_object_or_404(request.user.notifications, pk=pk)
    if not n.is_read:
        n.is_read = True
        n.save(update_fields=["is_read"])
    safe = n.link and url_has_allowed_host_and_scheme(n.link, allowed_hosts={request.get_host()})
    return redirect(n.link if safe else reverse("core:notification_list"))


@role_required(roles.ADMIN)
def department_list(request):
    return render(request, "core/department_list.html", {"departments": Department.objects.all()})


@role_required(roles.ADMIN)
def department_form(request, pk=None):
    dept = get_object_or_404(Department, pk=pk) if pk else None
    form = DepartmentForm(request.POST or None, instance=dept)
    if request.method == "POST" and form.is_valid():
        dept = form.save()
        audit(request, "update" if pk else "create", dept)
        messages.success(request, f"Department '{dept}' saved.")
        return redirect("core:department_list")
    return render(request, "generic_form.html", {
        "form": form, "page_title": "Edit department" if dept else "Add department",
        "cancel_url": reverse("core:department_list"),
    })


@role_required(roles.ADMIN)
def audit_log(request):
    qs = AuditLog.objects.select_related("user")
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(description__icontains=q) | Q(user__username__icontains=q) | Q(action__icontains=q))
    page = Paginator(qs, 50).get_page(request.GET.get("page"))
    return render(request, "core/audit_log.html", {"page_obj": page, "q": q})
