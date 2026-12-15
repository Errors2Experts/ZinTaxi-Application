"""Booking lifecycle (FDS section 4): create -> auto-assign -> accept/decline -> trip steps -> complete.

All business rules live here so the web portal, the REST API (future mobile apps) and the
demo simulator share exactly the same behaviour.
"""
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.fleet.models import DriverProfile
from apps.fleet.services import register_wrong_vehicle
from apps.pricing.engine import calculate_fare, estimate_for_points
from apps.pricing.geo import bearing_deg, haversine_km
from apps.pricing.models import CityBoundary, SiteSettings

from .models import AssignmentLog, Booking, LocationPing, TripStatusLog
from .notify import notify, notify_admins

S = Booking.Status


def _log(booking, status, user=None, note=""):
    TripStatusLog.objects.create(booking=booking, status=status, by_user=user, note=note)


def _set_status(booking, status, user=None, note=""):
    booking.status = status
    booking.save(update_fields=["status"])
    _log(booking, status, user, note)


# ------------------------------------------------------------------ create ---
def create_booking(customer, pickup, drop, trip_type, passengers=1, notes="", pickup_time=None):
    """pickup / drop = dict(address, lat, lng). Runs the fare estimate, saves, then auto-assigns."""
    route, fare = estimate_for_points(
        trip_type, pickup["lat"], pickup["lng"], drop["lat"], drop["lng"],
        pickup_hour=(pickup_time or timezone.localtime()).hour,
    )
    with transaction.atomic():
        b = Booking.objects.create(
            customer=customer,
            pickup_address=pickup["address"][:255], pickup_lat=pickup["lat"], pickup_lng=pickup["lng"],
            drop_address=drop["address"][:255], drop_lat=drop["lat"], drop_lng=drop["lng"],
            trip_type=trip_type, passengers=passengers, notes=notes[:300], pickup_time=pickup_time,
            distance_km=route["distance_km"], duration_min=route["duration_min"], route_geometry=route["geometry"],
            inside_fraction=fare["inside_fraction"], estimated_fare=fare["total"], fare_breakdown=fare,
        )
        _log(b, S.REQUESTED, customer)
        notify(customer, "Booking received", f"Booking {b.code} created. Finding your driver...", "booking", b)
        notify_admins("New booking", f"{b.code}: {b.pickup_address} -> {b.drop_address}", "booking", b)
    if not SiteSettings.load().auto_assign_enabled:  # manual dispatch mode: the Admin picks the driver
        notify_admins("Assign a driver", f"{b.code}: automatic assignment is OFF - please assign a driver.", "booking", b)
        return b
    return auto_assign(b.pk)  # FR-V-05: nearest driver first (within the radius), Admin queue as fallback


# ------------------------------------------------------- auto-assignment ---
def candidate_drivers(booking, exclude_ids=()):
    """Available, unblocked drivers with a vehicle and a fresh GPS fix, nearest first (FR-V-05)."""
    site = SiteSettings.load()
    fresh = timezone.now() - timedelta(minutes=site.max_location_age_minutes)
    busy_ids = Booking.objects.filter(status__in=Booking.OPEN, driver__isnull=False).values_list("driver_id", flat=True)
    qs = (
        DriverProfile.objects.filter(
            status=DriverProfile.Status.AVAILABLE, is_blocked=False, user__is_active=True,
            approval_status=DriverProfile.Approval.APPROVED,
            last_lat__isnull=False, last_location_at__gte=fresh,
        )
        .exclude(id__in=list(busy_ids) + list(exclude_ids))
        .exclude(vehicle__isnull=True, current_vehicle__isnull=True)
        .select_related("user", "vehicle", "current_vehicle")
    )
    out = []
    for d in qs:
        km = haversine_km(booking.pickup_lat, booking.pickup_lng, d.last_lat, d.last_lng)
        if km <= float(site.search_radius_km):
            out.append((km, d))
    out.sort(key=lambda t: t[0])
    return out


def auto_assign(booking_id):
    """Try to give the Booking to the nearest available Driver; otherwise leave it in the Admin queue."""
    with transaction.atomic():
        b = Booking.objects.select_for_update().get(pk=booking_id)
        if b.status != S.REQUESTED:
            return b
        cands = candidate_drivers(b, exclude_ids=b.declined_driver_ids)
        if not cands:
            AssignmentLog.objects.create(booking=b, outcome=AssignmentLog.Outcome.NO_DRIVER, note=f"No available driver within {SiteSettings.load().search_radius_km} km")
            notify_admins("Manual assignment needed", f"{b.code}: no nearby driver available.", "booking", b)
            return b
        km, d = cands[0]
        site = SiteSettings.load()
        b.driver = d
        b.vehicle = d.vehicle_in_use
        b.assignment_mode = "auto"
        b.assigned_at = timezone.now()
        b.assignment_deadline = timezone.now() + timedelta(seconds=site.accept_timeout_seconds)
        b.save(update_fields=["driver", "vehicle", "assignment_mode", "assigned_at", "assignment_deadline"])
        _set_status(b, S.AUTO_ASSIGNED, None, f"Nearest driver {d} ({km:.1f} km)")
        AssignmentLog.objects.create(booking=b, driver=d, outcome=AssignmentLog.Outcome.AUTO, distance_km=round(km, 2))
        notify(d.user, "New trip request", f"{b.code}: pickup {b.pickup_address} ({km:.1f} km away). Please accept.", "assignment", b)
        notify(b.customer, "Driver found", f"{d.user.display_name} is assigned to {b.code}. Waiting for confirmation.", "assignment", b)
    return b


def expire_stale_assignments():
    """Auto-assigned drivers that never answered -> Admin queue. Called lazily from polling endpoints."""
    n = 0
    now = timezone.now()
    for b in Booking.objects.filter(status=S.AUTO_ASSIGNED, assignment_deadline__lt=now):
        _release_to_queue(b, AssignmentLog.Outcome.TIMEOUT, "Driver did not respond in time", None)
        n += 1
    return n


def _release_to_queue(b, outcome, note, user):
    d = b.driver
    if d:
        b.declined_driver_ids = list(b.declined_driver_ids) + [d.id]
        if d.status == DriverProfile.Status.BUSY:
            d.status = DriverProfile.Status.AVAILABLE
            d.save(update_fields=["status"])
    AssignmentLog.objects.create(booking=b, driver=d, outcome=outcome, note=note)
    b.driver = None
    b.vehicle = None
    b.assignment_deadline = None
    b.save(update_fields=["driver", "vehicle", "assignment_deadline", "declined_driver_ids"])
    _set_status(b, S.DECLINED, user, note)
    notify_admins("Driver declined / no response", f"{b.code} returned to the Admin queue. {note}", "booking", b)
    notify(b.customer, "Finding another driver", f"We are arranging another driver for {b.code}.", "booking", b)


# --------------------------------------------------------- manual assign ---
@transaction.atomic
def manual_assign(booking, driver, admin_user, vehicle=None):
    """FR-A-05 - only Admin; works for queue bookings and re-assignment of open ones."""
    if booking.status in (S.COMPLETED, S.CANCELLED):
        raise ValidationError("This booking is already closed.")
    if driver.is_blocked:
        raise ValidationError("This driver is blocked.")
    if not driver.is_approved:
        raise ValidationError("This driver's application is not approved yet.")
    if booking.driver and booking.driver_id != driver.id:
        old = booking.driver
        if old.status == DriverProfile.Status.BUSY:
            old.status = DriverProfile.Status.AVAILABLE
            old.save(update_fields=["status"])
        notify(old.user, "Trip re-assigned", f"{booking.code} was given to another driver.", "assignment", booking)
    booking.driver = driver
    booking.vehicle = vehicle or driver.vehicle_in_use
    booking.assignment_mode = "manual"
    booking.assigned_at = timezone.now()
    booking.assignment_deadline = None
    booking.save(update_fields=["driver", "vehicle", "assignment_mode", "assigned_at", "assignment_deadline"])
    driver.status = DriverProfile.Status.BUSY
    driver.save(update_fields=["status"])
    km = haversine_km(booking.pickup_lat, booking.pickup_lng, driver.last_lat, driver.last_lng) if driver.has_location else None
    AssignmentLog.objects.create(booking=booking, driver=driver, outcome=AssignmentLog.Outcome.MANUAL, distance_km=round(km, 2) if km else None, note=f"By {admin_user}")
    if booking.status in (S.REQUESTED, S.DECLINED, S.AUTO_ASSIGNED):
        _set_status(booking, S.ASSIGNED, admin_user, "Manually assigned")
    notify(driver.user, "Trip assigned", f"{booking.code}: pickup {booking.pickup_address}.", "assignment", booking)
    notify(booking.customer, "Driver assigned", f"{driver.user.display_name} will pick you up ({booking.code}).", "assignment", booking)
    return booking


# ----------------------------------------------------------- driver steps ---
def _own(booking, driver):
    if booking.driver_id != driver.id:
        raise PermissionDenied("This booking is not assigned to you.")  # FR-D-03


@transaction.atomic
def driver_accept(booking, driver):
    _own(booking, driver)
    if booking.status != S.AUTO_ASSIGNED:
        raise ValidationError("Nothing to accept for this booking.")
    driver.status = DriverProfile.Status.BUSY
    driver.save(update_fields=["status"])
    booking.assignment_deadline = None
    booking.save(update_fields=["assignment_deadline"])
    _set_status(booking, S.ASSIGNED, driver.user, "Driver accepted")
    notify(booking.customer, "Driver confirmed", f"{driver.user.display_name} accepted {booking.code}. Vehicle {booking.vehicle}.", "assignment", booking)
    return booking


@transaction.atomic
def driver_decline(booking, driver):
    _own(booking, driver)
    if booking.status not in (S.AUTO_ASSIGNED, S.ASSIGNED):
        raise ValidationError("You can only decline before heading to the pickup.")
    _release_to_queue(booking, AssignmentLog.Outcome.DECLINED, f"Declined by {driver}", driver.user)
    return booking


NEXT = {S.ASSIGNED: S.ON_THE_WAY, S.ON_THE_WAY: S.ARRIVED, S.ARRIVED: S.STARTED, S.STARTED: S.COMPLETED}
CUSTOMER_MESSAGES = {
    S.ON_THE_WAY: "Your driver is on the way.",
    S.ARRIVED: "Your driver has arrived at the pickup point.",
    S.STARTED: "Your trip has started. Have a safe journey!",
    S.COMPLETED: "Trip completed.",
}


@transaction.atomic
def advance_status(booking, user, to_status=None):
    """Driver may only take the next workflow step (FR-D-04). Admin may jump to any open step."""
    is_admin = user.role == "admin"
    if not is_admin:
        _own(booking, user.driver_profile)
    current = booking.status
    if current in (S.COMPLETED, S.CANCELLED):
        raise ValidationError("This trip is closed.")
    nxt = NEXT.get(current)
    to_status = to_status or nxt
    if not is_admin and to_status != nxt:
        raise ValidationError("Please follow the trip steps in order.")
    if to_status not in Booking.FLOW:
        raise ValidationError("Invalid status.")
    if not booking.driver:
        raise ValidationError("Assign a driver first.")
    if to_status == S.STARTED:
        if booking.wait_status == Booking.Wait.REQUESTED:
            raise ValidationError("Waiting for the customer to accept the waiting charge before the ride can start.")
        if booking.waiting_started_at:  # close the waiting timer when the ride starts
            stop_waiting(booking, booking.driver)
    if to_status == S.COMPLETED:
        return complete_trip(booking, user)
    _set_status(booking, to_status, user)
    notify(booking.customer, "Trip update", CUSTOMER_MESSAGES.get(to_status, to_status), "status", booking)
    notify_admins("Trip status", f"{booking.code}: {Booking.Status(to_status).label}", "status", booking)
    return booking


def start_waiting(booking, driver):
    _own(booking, driver)
    if booking.status not in (S.ARRIVED, S.STARTED):
        raise ValidationError("Waiting can be recorded after arriving at pickup.")
    if not booking.waiting_started_at:
        booking.waiting_started_at = timezone.now()
        booking.save(update_fields=["waiting_started_at"])
    return booking


def stop_waiting(booking, driver):
    _own(booking, driver)
    if booking.waiting_started_at:
        mins = (timezone.now() - booking.waiting_started_at).total_seconds() / 60
        booking.waiting_minutes = Decimal(str(round(float(booking.waiting_minutes) + mins, 1)))
        booking.waiting_started_at = None
        booking.save(update_fields=["waiting_minutes", "waiting_started_at"])
    return booking


def waiting_terms(booking):
    """Rate shown to the customer when the driver asks for waiting charges."""
    from apps.pricing.models import FareRule

    rule = FareRule.for_type(booking.trip_type)
    return {"rate_per_hour": float(rule.waiting_rate_per_hour), "free_minutes": int(rule.free_waiting_minutes),
            "rate_per_min": round(float(rule.waiting_rate_per_hour) / 60, 2)}


@transaction.atomic
def request_waiting(booking, driver):
    """Driver asks the customer to approve waiting charges (customer is late at the pickup)."""
    _own(booking, driver)
    if booking.status != S.ARRIVED:
        raise ValidationError("You can ask for waiting charges after you have arrived at the pickup.")
    if booking.wait_status == Booking.Wait.REQUESTED:
        raise ValidationError("Already waiting for the customer's answer.")
    t = waiting_terms(booking)
    booking.wait_status = Booking.Wait.REQUESTED
    booking.wait_requested_at = timezone.now()
    booking.save(update_fields=["wait_status", "wait_requested_at"])
    notify(booking.customer, "Waiting charge request",
           f"Your driver is waiting at the pickup. Waiting charge: Rs {t['rate_per_hour']:g}/hour after {t['free_minutes']} free min. Open the trip and tap OK to continue.",
           "waiting", booking)
    return booking


@transaction.atomic
def respond_waiting(booking, customer, accept):
    if booking.customer_id != customer.id:
        raise PermissionDenied()
    if booking.wait_status != Booking.Wait.REQUESTED:
        raise ValidationError("There is no waiting-charge request to answer.")
    d = booking.driver
    if accept:
        booking.wait_status = Booking.Wait.ACCEPTED
        booking.waiting_started_at = timezone.now()  # waiting is billed from now until the ride starts
        booking.save(update_fields=["wait_status", "waiting_started_at"])
        if d:
            notify(d.user, "Customer accepted", f"{booking.code}: customer agreed to the waiting charge. You can start the ride when ready.", "waiting", booking)
    else:
        booking.wait_status = Booking.Wait.DECLINED
        booking.save(update_fields=["wait_status"])
        if d:
            notify(d.user, "Customer declined waiting charge", f"{booking.code}: customer did not accept waiting charges. You may start the ride or call the customer.", "waiting", booking)
    return booking


def recompute_final_fare(booking):
    """Final fare = estimate rules + recorded waiting + approved extras (FR-F-07, FR-F-08)."""
    if booking.waiting_started_at:  # close a running wait timer
        mins = (timezone.now() - booking.waiting_started_at).total_seconds() / 60
        booking.waiting_minutes = Decimal(str(round(float(booking.waiting_minutes) + mins, 1)))
        booking.waiting_started_at = None
    fare = calculate_fare(
        booking.trip_type, float(booking.distance_km), booking.inside_fraction,
        waiting_minutes=booking.waiting_minutes, toll=booking.toll, parking=booking.parking, permit=booking.permit,
        extra_stops=booking.extra_stops, pickup_hour=timezone.localtime(booking.pickup_time or booking.created_at).hour,
    )
    booking.final_fare = Decimal(str(fare["total"]))
    booking.final_breakdown = fare
    booking.save(update_fields=["final_fare", "final_breakdown", "waiting_minutes", "waiting_started_at"])
    return fare


@transaction.atomic
def complete_trip(booking, user):
    d = booking.driver
    recompute_final_fare(booking)
    booking.completed_at = timezone.now()
    pct = SiteSettings.load().platform_fee_percent
    fare = booking.final_fare or Decimal("0")
    booking.platform_fee_percent = pct
    booking.platform_fee = (fare * pct / Decimal("100")).quantize(Decimal("0.01"))
    booking.driver_earning = fare - booking.platform_fee
    booking.fee_status = "due"
    booking.payment_status = "pending"
    booking.save(update_fields=["completed_at", "platform_fee_percent", "platform_fee", "driver_earning", "fee_status", "payment_status"])
    _set_status(booking, S.COMPLETED, user)
    if d:
        if d.status == DriverProfile.Status.BUSY:
            d.status = DriverProfile.Status.AVAILABLE
            d.save(update_fields=["status"])
        register_wrong_vehicle(d, booking, booking.vehicle)  # FR-V-06
    total = f"Rs {booking.final_fare}"
    notify(booking.customer, "Trip completed", f"{booking.code} fare: {total}. Thank you for riding with Zip Taxi!", "status", booking)
    if d:
        notify(d.user, "Trip completed", f"{booking.code} fare {total}. Choose how the customer paid - Cash (COD) or UPI. Platform fee due: Rs {booking.platform_fee}.", "status", booking)
    notify_admins("Trip completed", f"{booking.code} - {total}", "status", booking)
    return booking


@transaction.atomic
def cancel_booking(booking, user):
    if booking.status in (S.COMPLETED, S.CANCELLED):
        raise ValidationError("This booking is already closed.")
    if user.role == "customer":
        if booking.customer_id != user.id:
            raise PermissionDenied()
        if not SiteSettings.load().allow_customer_cancel:
            raise PermissionDenied("Cancellation is handled by the Admin. Please contact us.")
        if booking.status in (S.STARTED,):
            raise ValidationError("The trip has already started.")
    d = booking.driver
    _set_status(booking, S.CANCELLED, user)
    if d:
        if d.status == DriverProfile.Status.BUSY:
            d.status = DriverProfile.Status.AVAILABLE
            d.save(update_fields=["status"])
        notify(d.user, "Booking cancelled", f"{booking.code} was cancelled.", "booking", booking)
    notify(booking.customer, "Booking cancelled", f"{booking.code} was cancelled.", "booking", booking)
    notify_admins("Booking cancelled", booking.code, "booking", booking)
    return booking


# ---------------------------------------------------------------- location ---
def record_location(driver, lat, lng, heading=None, speed=0):
    """FR-D-08 / FR-V-08. Updates last position, Inside/Outside status and (during active trips) the history."""
    site = SiteSettings.load()
    active = Booking.objects.filter(driver=driver, status__in=Booking.ACTIVE).first()
    if not active and not site.track_available_drivers:
        return None
    if heading is None:
        heading = bearing_deg(driver.last_lat, driver.last_lng, lat, lng) if driver.has_location and (driver.last_lat, driver.last_lng) != (lat, lng) else driver.last_heading
    inside = CityBoundary.load().contains(lat, lng)
    driver.last_lat, driver.last_lng = lat, lng
    driver.last_heading = heading or 0
    driver.last_speed_kmph = speed or 0
    driver.last_location_at = timezone.now()
    driver.is_inside_city = inside
    driver.save(update_fields=["last_lat", "last_lng", "last_heading", "last_speed_kmph", "last_location_at", "is_inside_city"])
    if active:
        LocationPing.objects.create(driver=driver, booking=active, lat=lat, lng=lng, heading=driver.last_heading, speed_kmph=speed or 0, inside_city=inside)
    return driver


def eta_minutes(booking):
    """Rough ETA from the Driver's last fix to the next target (pickup, or drop once started)."""
    d = booking.driver
    if not d or not d.has_location:
        return None
    if booking.status == S.STARTED:
        tgt = (booking.drop_lat, booking.drop_lng)
    elif booking.status in (S.ASSIGNED, S.ON_THE_WAY, S.AUTO_ASSIGNED):
        tgt = (booking.pickup_lat, booking.pickup_lng)
    else:
        return 0 if booking.status == S.ARRIVED else None
    km = haversine_km(d.last_lat, d.last_lng, *tgt) * float(SiteSettings.load().road_factor)
    return max(1, round(km / SiteSettings.load().average_speed_kmph * 60))


# ------------------------------------------------------------ payment & fee ---
@transaction.atomic
def record_payment(booking, driver, method):
    """After the trip: the driver marks how the customer paid (COD or UPI)."""
    _own(booking, driver)
    if booking.status != S.COMPLETED:
        raise ValidationError("Payment can be recorded after the trip is completed.")
    if method not in (Booking.Pay.COD, Booking.Pay.UPI):
        raise ValidationError("Choose Cash (COD) or UPI.")
    if booking.payment_status == "paid":
        raise ValidationError("Payment is already recorded.")
    booking.payment_method = method
    booking.payment_status = "paid"
    booking.paid_at = timezone.now()
    booking.save(update_fields=["payment_method", "payment_status", "paid_at"])
    label = dict(Booking.Pay.choices)[method]
    notify(booking.customer, "Payment received", f"{booking.code}: Rs {booking.final_fare} paid by {label}. Thank you!", "status", booking)
    notify_admins("Payment recorded", f"{booking.code}: Rs {booking.final_fare} by {label}. Platform fee Rs {booking.platform_fee} due from {driver}.", "status", booking)
    return booking


def fee_summary(driver=None):
    """Totals for the Admin 'Platform fees' screen / driver wallet."""
    from django.db.models import Count, Sum

    qs = Booking.objects.filter(status=S.COMPLETED).exclude(fee_status="")
    if driver:
        qs = qs.filter(driver=driver)
    due = qs.filter(fee_status="due").aggregate(t=Sum("platform_fee"), n=Count("id"))
    paid = qs.filter(fee_status="paid").aggregate(t=Sum("platform_fee"))
    return {"due": due["t"] or Decimal("0"), "due_trips": due["n"], "paid": paid["t"] or Decimal("0")}


@transaction.atomic
def settle_fees(admin_user, driver=None, booking=None):
    """Admin marks platform fee(s) as received (all due trips of a driver, or one trip)."""
    qs = Booking.objects.filter(status=S.COMPLETED, fee_status="due")
    if booking:
        qs = qs.filter(pk=booking.pk)
    elif driver:
        qs = qs.filter(driver=driver)
    total = sum((b.platform_fee for b in qs), Decimal("0"))
    ids = list(qs.values_list("driver_id", flat=True).distinct())
    n = qs.update(fee_status="paid", fee_paid_at=timezone.now())
    for d in DriverProfile.objects.filter(pk__in=[i for i in ids if i]).select_related("user"):
        notify(d.user, "Platform fee received", f"Admin received your platform fee payment. Thank you!", "status")
    return n, total
