"""In-system notifications (FDS 5.5). Created here, pushed to open screens over the WebSocket (consumers.py) and
copied to WhatsApp + e-mail (messaging.py). Every caller in the project goes through notify()."""
from django.contrib.auth import get_user_model

from .messaging import dispatch
from .models import Notification


def notify(user, title, message, kind="info", booking=None, dedupe_key=""):
    if user is None:
        return None
    n = Notification.objects.create(
        user=user, title=title[:120], message=message[:300], kind=kind, booking=booking, dedupe_key=dedupe_key
    )
    dispatch(n)  # WhatsApp + e-mail copy (background); the browser gets it instantly over the WebSocket
    return n


def notify_admins(title, message, kind="info", booking=None, dedupe_key=""):
    User = get_user_model()
    for admin in User.objects.filter(role="admin", is_active=True):
        notify(admin, title, message, kind, booking, dedupe_key)
