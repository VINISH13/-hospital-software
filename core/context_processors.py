from pathlib import Path

from django.conf import settings

from .navigation import build_navigation


_ASSETS = [Path(settings.BASE_DIR) / "static" / "css" / "app.css", Path(settings.BASE_DIR) / "static" / "js" / "app.js"]


def asset_version():
    """Changes whenever app.css / app.js change, so browsers never serve a stale copy."""
    try:
        return int(max(p.stat().st_mtime for p in _ASSETS))
    except OSError:
        return 1


def hms(request):
    cfg = settings.HMS
    ctx = {
        "ASSET_VERSION": asset_version(),
        "HOSPITAL_NAME": cfg["HOSPITAL_NAME"],
        "CURRENCY": cfg["CURRENCY"],
        "POLL_INTERVAL_MS": cfg["POLL_INTERVAL_MS"],
        "NAV_LAYOUT": cfg.get("NAV_LAYOUT", "side"),
    }
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        ctx["nav_sections"] = build_navigation(user, request.path)
        ctx["unread_notifications"] = user.notifications.filter(is_read=False).count()
    return ctx
