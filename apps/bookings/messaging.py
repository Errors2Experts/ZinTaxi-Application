"""WhatsApp + e-mail delivery of notifications.

Every in-app notification is also sent to the user's WhatsApp number and e-mail address (if the Admin has these
channels switched on in Configuration). Delivery runs in a background thread after the database commit, so a slow or
failing provider can never delay or break a booking. Every attempt is stored in MessageLog.

WhatsApp providers (env WHATSAPP_PROVIDER):
  console - nothing is sent; the text is only logged (default, for demos)
  meta    - WhatsApp Business Cloud API (needs META_WA_TOKEN + META_WA_PHONE_NUMBER_ID; for business-initiated
            messages Meta requires an approved template: set META_WA_TEMPLATE with a single {{1}} body variable)
  twilio  - Twilio WhatsApp (TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN / TWILIO_WHATSAPP_FROM)
"""
import logging
import re
from concurrent.futures import ThreadPoolExecutor

import requests
from django.conf import settings
from django.core.mail import send_mail
from django.db import close_old_connections, transaction

from apps.pricing.models import SiteSettings

from .models import MessageLog

log = logging.getLogger("ziptaxi.messaging")
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="zt-msg")


def normalize_phone(raw):
    """Return digits-only international number (e.g. 919876543210) or ''."""
    digits = re.sub(r"\D", "", raw or "")
    if not digits:
        return ""
    cc = getattr(settings, "DEFAULT_COUNTRY_CODE", "91")
    if len(digits) == 10:
        return cc + digits
    if len(digits) == 11 and digits.startswith("0"):
        return cc + digits[1:]
    return digits


def build_text(n, site):
    link = ""
    if n.booking_id:
        link = f"\n{settings.SITE_URL}/customer/bookings/{n.booking_id}/" if n.user.role == "customer" else f"\n{settings.SITE_URL}/"
    return f"*{site.company_name}* - {n.title}\n{n.message}{link}"


# --------------------------------------------------------------- providers --
def _send_whatsapp(number, text):
    prov = settings.WHATSAPP_PROVIDER
    if prov == "meta":
        url = f"https://graph.facebook.com/v20.0/{settings.META_WA_PHONE_NUMBER_ID}/messages"
        if settings.META_WA_TEMPLATE:
            payload = {"messaging_product": "whatsapp", "to": number, "type": "template", "template": {
                "name": settings.META_WA_TEMPLATE, "language": {"code": settings.META_WA_TEMPLATE_LANG},
                "components": [{"type": "body", "parameters": [{"type": "text", "text": text.replace("\n", " | ")[:1000]}]}]}}
        else:
            payload = {"messaging_product": "whatsapp", "to": number, "type": "text", "text": {"body": text, "preview_url": True}}
        r = requests.post(url, json=payload, headers={"Authorization": f"Bearer {settings.META_WA_TOKEN}"}, timeout=15)
        if r.status_code >= 300:
            raise RuntimeError(f"Meta {r.status_code}: {r.text[:200]}")
        return MessageLog.State.SENT, "meta", ""
    if prov == "twilio":
        r = requests.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{settings.TWILIO_ACCOUNT_SID}/Messages.json",
            data={"From": settings.TWILIO_WHATSAPP_FROM, "To": f"whatsapp:+{number}", "Body": text},
            auth=(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN), timeout=15)
        if r.status_code >= 300:
            raise RuntimeError(f"Twilio {r.status_code}: {r.text[:200]}")
        return MessageLog.State.SENT, "twilio", ""
    log.info("[WhatsApp:console] to +%s\n%s", number, text)
    return MessageLog.State.LOGGED, "console", "WHATSAPP_PROVIDER=console - set meta or twilio to really send"


def _send_email(address, subject, text):
    send_mail(subject, text.replace("*", ""), settings.DEFAULT_FROM_EMAIL, [address], fail_silently=False)
    backend = settings.EMAIL_BACKEND.rsplit(".", 2)[-2]
    if backend == "console":
        return MessageLog.State.LOGGED, backend, "EMAIL_BACKEND=console - configure SMTP to really send"
    return MessageLog.State.SENT, backend, ""


# ------------------------------------------------------------------ public --
def _deliver(notification_id):
    from .models import Notification
    close_old_connections()
    try:
        n = Notification.objects.select_related("user").get(pk=notification_id)
        site, user = SiteSettings.load(), n.user
        if user.role == "admin" and not site.external_to_admins:
            return
        text = build_text(n, site)
        if site.send_whatsapp:
            number = normalize_phone(user.phone)
            if number:
                _attempt(user, n, MessageLog.Channel.WHATSAPP, "+" + number, text, lambda: _send_whatsapp(number, text))
        if site.send_email and user.email:
            subject = f"{site.company_name}: {n.title}"
            _attempt(user, n, MessageLog.Channel.EMAIL, user.email, text, lambda: _send_email(user.email, subject, text))
    except Exception:  # never let messaging break anything
        log.exception("deliver failed for notification %s", notification_id)
    finally:
        close_old_connections()


def _attempt(user, n, channel, to, body, fn):
    try:
        state, provider, detail = fn()
    except Exception as e:  # noqa: BLE001
        state, provider, detail = MessageLog.State.FAILED, "", str(e)[:300]
        log.warning("%s to %s failed: %s", channel, to, e)
    MessageLog.objects.create(user=user, notification=n, channel=channel, to=to, body=body, state=state,
                              provider=provider, detail=detail)


def dispatch(notification):
    """Called right after a Notification is created."""
    nid = notification.pk
    if getattr(settings, "MESSAGING_ASYNC", True):
        transaction.on_commit(lambda: _pool.submit(_deliver, nid))
    else:
        _deliver(nid)


def send_direct(user, phone, text, subject="", email=""):
    """Send a one-off message (e.g. login OTP) to WhatsApp (+ optional e-mail) outside the notification flow."""
    def job():
        close_old_connections()
        try:
            number = normalize_phone(phone)
            if number:
                _attempt(user, None, MessageLog.Channel.WHATSAPP, "+" + number, text, lambda: _send_whatsapp(number, text))
            if email:
                _attempt(user, None, MessageLog.Channel.EMAIL, email, text, lambda: _send_email(email, subject or "Zip Taxi", text))
        except Exception:
            log.exception("send_direct failed")
        finally:
            close_old_connections()
    if getattr(settings, "MESSAGING_ASYNC", True):
        _pool.submit(job)
    else:
        job()
