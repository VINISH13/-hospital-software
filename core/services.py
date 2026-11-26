"""Cross-module services: notifications and audit logging.

Every module calls these helpers instead of creating Notification/AuditLog rows
directly, so delivery can later be swapped (e.g. WebSockets, SMS, email)
in a single place.
"""
from django.contrib.auth import get_user_model

from .models import AuditLog, Notification


def notify(recipients, title, message="", link="", level=Notification.Level.INFO):
    User = get_user_model()
    if recipients is None:
        return
    if isinstance(recipients, User):
        recipients = [recipients]
    Notification.objects.bulk_create(
        [
            Notification(recipient=u, title=title[:150], message=message, link=link, level=level)
            for u in recipients
            if u is not None and u.is_active
        ]
    )


def notify_roles(roles, title, message="", link="", level=Notification.Level.INFO):
    User = get_user_model()
    if isinstance(roles, str):
        roles = [roles]
    notify(list(User.objects.filter(role__in=roles, is_active=True)), title, message, link, level)


def get_client_ip(request):
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def audit(request, action, obj=None, description="", user=None):
    if user is None and request is not None and request.user.is_authenticated:
        user = request.user
    AuditLog.objects.create(
        user=user,
        action=action,
        object_type=obj._meta.verbose_name.title() if obj is not None else "",
        object_id=str(obj.pk) if obj is not None else "",
        description=description or (str(obj) if obj is not None else ""),
        ip_address=get_client_ip(request),
    )
