"""Driver rules: ID blocking (FR-V-06/07), unblocking (FR-A-15), expiry reminders (FR-D-06),
document verification (FR-A-08)."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.pricing.models import SiteSettings

from .models import DriverDocument, DriverProfile, WrongVehicleEvent


# ---------------------------------------------------------------- blocking ---
def register_wrong_vehicle(driver, booking, vehicle_used):
    """Start the countdown. Only one open countdown per Driver is kept (the earliest counts)."""
    if vehicle_used is None or driver.vehicle_id == vehicle_used.id:
        return None
    if driver.wrong_vehicle_events.filter(resolved=False, applied=False).exists():
        return None
    days = SiteSettings.load().blocking_days
    ev = WrongVehicleEvent.objects.create(
        driver=driver, booking=booking, vehicle_used=vehicle_used, block_at=timezone.now() + timedelta(days=days)
    )
    from apps.bookings.notify import notify, notify_admins

    notify(
        driver.user, "Wrong vehicle recorded",
        f"You completed a trip using {vehicle_used.registration_number}, which is not associated with you. "
        f"Your ID will be blocked in {days} days unless the Admin clears it.", "block",
    )
    notify_admins("Wrong-vehicle attendance", f"{driver} used {vehicle_used.registration_number}. Auto-block in {days} days.", "block")
    return ev


@transaction.atomic
def apply_due_blocks(now=None):
    """Block every Driver whose countdown has expired. Called by login, dashboards and `process_blocks`."""
    now = now or timezone.now()
    due = WrongVehicleEvent.objects.select_for_update().filter(applied=False, resolved=False, block_at__lte=now)
    count = 0
    from apps.bookings.notify import notify, notify_admins

    for ev in due.select_related("driver__user", "vehicle_used"):
        d = ev.driver
        d.is_blocked = True
        d.blocked_at = now
        d.blocked_reason = f"Auto-blocked: attended a trip with {ev.vehicle_used} (not associated)."
        d.status = DriverProfile.Status.OFFLINE
        d.save(update_fields=["is_blocked", "blocked_at", "blocked_reason", "status"])
        ev.applied = True
        ev.save(update_fields=["applied"])
        notify(d.user, "Your ID is blocked", d.blocked_reason + " Please contact the Admin.", "block")
        notify_admins("Driver ID auto-blocked", f"{d} - {d.blocked_reason}", "block")
        count += 1
    return count


def unblock_driver(driver):
    driver.is_blocked = False
    driver.blocked_at = None
    driver.blocked_reason = ""
    driver.save(update_fields=["is_blocked", "blocked_at", "blocked_reason"])
    driver.wrong_vehicle_events.filter(resolved=False).update(resolved=True)


def driver_block_reason(user):
    """Message shown to a blocked Driver, or None."""
    prof = getattr(user, "driver_profile", None)
    if prof and prof.is_blocked:
        return "Your Driver ID is blocked. Please contact the Admin to unblock it."
    if not user.is_active:
        return "Your account is deactivated. Please contact the Admin."
    return None


# --------------------------------------------------------- licence expiry ---
def expiring_licences(days=None):
    days = days if days is not None else SiteSettings.load().expiry_reminder_days
    limit = timezone.localdate() + timedelta(days=days)
    return DriverProfile.objects.filter(license_expiry__isnull=False, license_expiry__lte=limit).select_related("user").order_by("license_expiry")


def send_expiry_reminders():
    """Idempotent per day: one reminder per Driver per day (also notifies the Admin)."""
    from apps.bookings.models import Notification
    from apps.bookings.notify import notify, notify_admins

    today = timezone.localdate()
    sent = 0
    for d in expiring_licences():
        key = f"expiry-{d.id}-{today.isoformat()}"
        if Notification.objects.filter(dedupe_key=key).exists():
            continue
        left = d.license_days_left
        msg = f"Licence of {d} expires on {d.license_expiry:%d %b %Y} ({'EXPIRED' if left < 0 else f'{left} days left'})."
        notify(d.user, "Licence expiry reminder", msg, "expiry", dedupe_key=key)
        notify_admins("Licence expiry approaching", msg, "expiry", dedupe_key=key + "-admin")
        sent += 1
    return sent


# ------------------------------------------------------------- documents ---
def verify_document(doc, admin_user, approve, number="", expiry=None, remarks=""):
    from apps.bookings.notify import notify

    doc.status = DriverDocument.Status.VERIFIED if approve else DriverDocument.Status.REJECTED
    if number:
        doc.doc_number = number
    if expiry:
        doc.expiry_date = expiry
    doc.remarks = remarks
    doc.verified_by = admin_user
    doc.verified_at = timezone.now()
    doc.save()
    if approve and doc.doc_type == DriverDocument.Type.LICENCE:
        d = doc.driver
        if doc.doc_number:
            d.license_number = doc.doc_number
        if doc.expiry_date:
            d.license_expiry = doc.expiry_date
        d.save(update_fields=["license_number", "license_expiry"])
    notify(
        doc.driver.user,
        f"Document {'verified' if approve else 'rejected'}",
        f"Your {doc.get_doc_type_display()} was {'verified' if approve else 'rejected'}." + (f" Reason: {remarks}" if remarks and not approve else ""),
        "document",
    )
