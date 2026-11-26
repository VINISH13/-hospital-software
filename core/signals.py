from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from .services import audit


@receiver(user_logged_in)
def on_login(sender, request, user, **kwargs):
    audit(request, "login", description=f"{user.username} signed in", user=user)


@receiver(user_logged_out)
def on_logout(sender, request, user, **kwargs):
    if user is not None:
        audit(request, "logout", description=f"{user.username} signed out", user=user)


@receiver(user_login_failed)
def on_login_failed(sender, credentials, request=None, **kwargs):
    audit(request, "login_failed", description=f"Failed sign-in for '{credentials.get('username', '')}'", user=None)
