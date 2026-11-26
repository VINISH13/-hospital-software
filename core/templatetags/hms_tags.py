from decimal import Decimal, InvalidOperation

from django import template
from django.conf import settings
from django.utils.html import format_html

register = template.Library()

STATUS_TONES = {
    # appointments
    "scheduled": "primary", "checked_in": "info", "in_consultation": "warning",
    "completed": "success", "cancelled": "secondary", "no_show": "dark",
    # prescriptions
    "pending": "warning", "dispensed": "success",
    # lab
    "ordered": "warning", "sample_collected": "info", "processing": "primary",
    "routine": "secondary", "urgent": "warning", "stat": "danger",
    # admissions & beds
    "admitted": "primary", "discharged": "success",
    "available": "success", "occupied": "danger", "maintenance": "secondary",
    # billing
    "open": "info", "issued": "primary", "paid": "success", "partial": "warning", "unpaid": "danger",
    # misc
    "active": "success", "inactive": "secondary",
}


@register.simple_tag
def status_badge(value, label=None):
    tone = STATUS_TONES.get(str(value), "secondary")
    text = label or str(value).replace("_", " ").title()
    return format_html('<span class="badge badge-soft-{}">{}</span>', tone, text)


@register.filter
def money(value):
    try:
        amount = Decimal(value or 0)
    except (InvalidOperation, TypeError):
        return value
    return f"{settings.HMS['CURRENCY']}{amount:,.2f}"


@register.simple_tag(takes_context=True)
def url_replace(context, **kwargs):
    """Rebuild the current query string, replacing the given parameters (used for pagination)."""
    query = context["request"].GET.copy()
    for key, value in kwargs.items():
        query[key] = value
    return query.urlencode()


@register.filter
def initials(user):
    name = (user.get_full_name() or user.username).split()
    return "".join(part[0] for part in name[:2]).upper()
