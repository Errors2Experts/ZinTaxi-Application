"""Single live Admin session. A second Admin sign-in needs an OTP (see views.admin_verify) and replaces the first."""
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect
from django.utils import timezone

from .models import AdminSession


def idle_limit():
    return timedelta(minutes=getattr(settings, "ADMIN_SESSION_IDLE_MINUTES", 15))


def other_active_session(session_key):
    return AdminSession.objects.filter(last_seen__gte=timezone.now() - idle_limit()).exclude(session_key=session_key).first()


def register_admin_session(request, user):
    """Make this browser the only live Admin session."""
    from django.contrib.sessions.models import Session

    if not request.session.session_key:
        request.session.save()
    key = request.session.session_key
    stale = AdminSession.objects.exclude(session_key=key)
    Session.objects.filter(session_key__in=list(stale.values_list("session_key", flat=True))).delete()
    stale.delete()
    AdminSession.objects.update_or_create(
        session_key=key,
        defaults={"user": user, "ip": request.META.get("REMOTE_ADDR") or None, "device": request.META.get("HTTP_USER_AGENT", "")[:160]},
    )


class AdminSessionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        u = getattr(request, "user", None)
        if u is not None and u.is_authenticated and u.role == "admin" and request.session.session_key:
            key = request.session.session_key
            rec = AdminSession.objects.filter(session_key=key).first()
            if rec:
                if timezone.now() - rec.last_seen > timedelta(seconds=45):
                    rec.save(update_fields=["last_seen"])  # auto_now touches last_seen
            elif other_active_session(key):
                logout(request)
                messages.warning(request, "You were signed out because the Admin signed in from another device.")
                return redirect("accounts:login")
            else:
                register_admin_session(request, u)
        return self.get_response(request)
