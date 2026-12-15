"""REST API v1. Used by the web portal's live screens today, and by the native
Customer / Driver / Admin apps in the future (token auth: `Authorization: Token <key>`)."""
from datetime import datetime
from functools import wraps

from django.contrib.auth import authenticate, get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status as http
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.accounts.forms import CustomerRegisterForm
from apps.bookings import services
from apps.bookings.models import Booking, Notification
from apps.fleet.models import DriverProfile, Vehicle
from apps.fleet.services import apply_due_blocks, driver_block_reason
from apps.fleet.upi import payment_payload
from apps.pricing.engine import estimate_for_points
from apps.pricing.geo import haversine_km
from apps.pricing.models import CityBoundary, FareRule, SiteSettings

from .permissions import IsAdminRole, IsCustomer, IsDriver
from .serializers import booking_dict, driver_dict, track_dict

User = get_user_model()


def safe(view):
    """Turn business-rule errors into clean 400 responses."""

    @wraps(view)
    def wrapper(*a, **kw):
        try:
            return view(*a, **kw)
        except DjangoValidationError as e:
            return Response({"detail": " ".join(e.messages)}, status=http.HTTP_400_BAD_REQUEST)

    return wrapper


def _point(data, key):
    p = data.get(key) or {}
    try:
        lat, lng = float(p["lat"]), float(p["lng"])
    except (KeyError, TypeError, ValueError):
        raise DjangoValidationError(f"'{key}' needs lat and lng.")
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise DjangoValidationError(f"'{key}' is not a valid location.")
    return {"address": str(p.get("address") or "Selected location"), "lat": lat, "lng": lng}


# ------------------------------------------------------------------ public ---
@api_view(["GET"])
@permission_classes([AllowAny])
def config(request):
    s = SiteSettings.load()
    from django.conf import settings

    return Response({
        "company": s.company_name,
        "city": CityBoundary.load().as_dict(),
        "tile_url": settings.MAP_TILE_URL,
        "trip_types": [{"value": v, "label": l} for v, l in FareRule.TripType.choices],
        "fuel_price_url": s.fuel_price_url,
        "allow_customer_cancel": s.allow_customer_cancel,
        "search_radius_km": float(s.search_radius_km),
    })


@api_view(["POST"])
@permission_classes([AllowAny])
@safe
def fare_estimate(request):
    d = request.data
    trip_type = d.get("trip_type", "local")
    if trip_type not in dict(FareRule.TripType.choices):
        raise DjangoValidationError("Invalid trip type.")
    p, q = _point(d, "pickup"), _point(d, "drop")
    route, fare = estimate_for_points(trip_type, p["lat"], p["lng"], q["lat"], q["lng"], pickup_hour=timezone.localtime().hour)
    return Response({"route": route, "fare": fare})


# -------------------------------------------------------------------- auth ---
@api_view(["POST"])
@permission_classes([AllowAny])
def auth_login(request):
    user = authenticate(request, username=request.data.get("username"), password=request.data.get("password"))
    if not user:
        return Response({"detail": "Wrong login details."}, status=http.HTTP_401_UNAUTHORIZED)
    apply_due_blocks()
    if user.role == "driver" and driver_block_reason(user):
        return Response({"detail": driver_block_reason(user)}, status=http.HTTP_403_FORBIDDEN)
    token, _ = Token.objects.get_or_create(user=user)
    return Response({"token": token.key, "user": _me(user)})


@api_view(["POST"])
@permission_classes([AllowAny])
def auth_register(request):
    form = CustomerRegisterForm({
        "first_name": request.data.get("name", ""), "phone": request.data.get("phone", ""), "email": request.data.get("email", ""),
        "password1": request.data.get("password", ""), "password2": request.data.get("password", ""),
    })
    if not form.is_valid():
        return Response({"errors": form.errors}, status=http.HTTP_400_BAD_REQUEST)
    user = form.save()
    token, _ = Token.objects.get_or_create(user=user)
    return Response({"token": token.key, "user": _me(user)}, status=http.HTTP_201_CREATED)


def _me(u):
    return {"id": u.id, "name": u.display_name, "phone": u.phone, "email": u.email, "role": u.role, "photo": u.photo_url}


@api_view(["GET"])
def me(request):
    return Response(_me(request.user))


# ---------------------------------------------------------------- customer ---
@api_view(["GET"])
def nearby_taxis(request):
    """Anonymous positions of Available taxis around a point - powers the ambient 'cars nearby' animation."""
    try:
        lat, lng = float(request.query_params["lat"]), float(request.query_params["lng"])
    except (KeyError, ValueError):
        return Response({"detail": "lat and lng required"}, status=400)
    site = SiteSettings.load()
    from datetime import timedelta

    fresh = timezone.now() - timedelta(minutes=site.max_location_age_minutes)
    out = []
    for d in DriverProfile.objects.filter(status="available", is_blocked=False, last_lat__isnull=False, last_location_at__gte=fresh):
        km = haversine_km(lat, lng, d.last_lat, d.last_lng)
        if km <= float(site.search_radius_km) * 2:
            out.append({"id": d.id, "lat": d.last_lat, "lng": d.last_lng, "heading": d.last_heading, "km": round(km, 2)})
    return Response({"taxis": out})


@api_view(["GET", "POST"])
@safe
def bookings(request):
    u = request.user
    if request.method == "POST":
        if u.role not in ("customer", "admin"):
            return Response(status=403)
        d = request.data
        customer = u
        if u.role == "admin":
            customer = get_object_or_404(User, pk=d.get("customer_id"), role="customer")
        trip_type = d.get("trip_type", "local")
        if trip_type not in dict(FareRule.TripType.choices):
            raise DjangoValidationError("Invalid trip type.")
        pt = None
        if d.get("pickup_time"):
            pt = datetime.fromisoformat(str(d["pickup_time"]))
            pt = timezone.make_aware(pt) if timezone.is_naive(pt) else pt
        b = services.create_booking(
            customer, _point(d, "pickup"), _point(d, "drop"), trip_type,
            passengers=max(1, int(d.get("passengers") or 1)), notes=d.get("notes", ""), pickup_time=pt,
        )
        b.refresh_from_db()
        return Response(booking_dict(b), status=201)
    qs = Booking.objects.select_related("customer", "driver__user", "vehicle")
    if u.role == "customer":
        qs = qs.filter(customer=u)
    elif u.role == "driver":
        qs = qs.filter(driver__user=u)
    st = request.query_params.get("status")
    if st:
        qs = qs.filter(status__in=st.split(","))
    return Response([booking_dict(b) for b in qs[:100]])


def _get_booking(request, pk):
    b = get_object_or_404(Booking.objects.select_related("customer", "driver__user", "vehicle"), pk=pk)
    u = request.user
    ok = u.role == "admin" or b.customer_id == u.id or (u.role == "driver" and b.driver and b.driver.user_id == u.id)
    if not ok:
        from django.core.exceptions import PermissionDenied

        raise PermissionDenied()
    return b


@api_view(["GET"])
def booking_detail(request, pk):
    return Response(booking_dict(_get_booking(request, pk), include_route=True))


@api_view(["GET"])
def booking_track(request, pk):
    services.expire_stale_assignments()
    b = _get_booking(request, pk)
    b.refresh_from_db()
    return Response(track_dict(b))


@api_view(["POST"])
@permission_classes([IsCustomer])
@safe
def booking_waiting_answer(request, pk):
    b = _get_booking(request, pk)
    services.respond_waiting(b, request.user, bool(request.data.get("accept")))
    b.refresh_from_db()
    return Response(booking_dict(b))


@api_view(["POST"])
@safe
def booking_cancel(request, pk):
    b = _get_booking(request, pk)
    services.cancel_booking(b, request.user)
    return Response(booking_dict(b))


# ------------------------------------------------------------------ driver ---
@api_view(["GET"])
@permission_classes([IsDriver])
def driver_me(request):
    d = request.user.driver_profile
    data = driver_dict(d)
    data["vehicles"] = [{"id": v.id, "registration": v.registration_number} for v in Vehicle.objects.filter(status="active")]
    data["current_vehicle_id"] = d.current_vehicle_id
    data["upi_id"] = d.upi_id
    return Response(data)


@api_view(["POST"])
@permission_classes([IsDriver])
@safe
def driver_status(request):
    st = request.data.get("status")
    if st not in dict(DriverProfile.Status.choices):
        raise DjangoValidationError("Invalid status.")
    d = request.user.driver_profile
    if not d.is_approved and st != "offline":
        raise DjangoValidationError("Your application is not approved yet. You will be able to go online once the Admin approves it.")
    if Booking.objects.filter(driver=d, status__in=Booking.OPEN).exists() and st == "offline":
        raise DjangoValidationError("Finish or decline your current trip first.")
    d.status = st
    d.save(update_fields=["status"])
    return Response(driver_dict(d))


@api_view(["POST"])
@permission_classes([IsDriver])
@safe
def driver_vehicle(request):
    d = request.user.driver_profile
    vid = request.data.get("vehicle_id")
    d.current_vehicle = get_object_or_404(Vehicle, pk=vid, status="active") if vid else None
    d.save(update_fields=["current_vehicle"])
    return Response(driver_dict(d))


@api_view(["POST"])
@permission_classes([IsDriver])
@safe
def driver_location(request):
    try:
        lat, lng = float(request.data["lat"]), float(request.data["lng"])
    except (KeyError, ValueError, TypeError):
        raise DjangoValidationError("lat and lng required")
    hd = request.data.get("heading")
    prof = request.user.driver_profile
    if prof.status == "offline" and not Booking.objects.filter(driver=prof, status__in=Booking.OPEN).exists():
        return Response({"ok": False, "detail": "You are offline - location is not shared."})  # privacy: no GPS while offline
    services.record_location(request.user.driver_profile, lat, lng, float(hd) if hd not in (None, "") else None, float(request.data.get("speed") or 0))
    d = request.user.driver_profile
    d.refresh_from_db()
    return Response({"ok": True, "inside_city": d.is_inside_city, "heading": d.last_heading})


@api_view(["GET"])
@permission_classes([IsDriver])
def driver_trips(request):
    services.expire_stale_assignments()
    d = request.user.driver_profile
    cur = Booking.objects.filter(driver=d, status__in=Booking.OPEN).select_related("customer", "vehicle").order_by("assigned_at")
    last_done = Booking.objects.filter(driver=d, status="completed").select_related("customer", "vehicle").order_by("-completed_at")[:10]
    return Response({
        "current": [booking_dict(b, include_route=True) for b in cur],
        "recent": [booking_dict(b) for b in last_done],
        "driver": driver_dict(d),
    })


@api_view(["POST"])
@permission_classes([IsDriver])
@safe
def driver_trip_action(request, pk, action):
    d = request.user.driver_profile
    b = get_object_or_404(Booking.objects.select_related("customer", "driver__user", "vehicle"), pk=pk)
    if b.driver_id != d.id:
        return Response({"detail": "This booking is not assigned to you."}, status=403)
    if action == "accept":
        services.driver_accept(b, d)
    elif action == "decline":
        services.driver_decline(b, d)
    elif action == "advance":
        services.advance_status(b, request.user)
    elif action == "wait_request":
        services.request_waiting(b, d)
    elif action == "pay_cod":
        services.record_payment(b, d, "cod")
    elif action == "pay_upi":
        services.record_payment(b, d, "upi")
    elif action == "waiting_start":
        services.start_waiting(b, d)
    elif action == "waiting_stop":
        services.stop_waiting(b, d)
    else:
        return Response({"detail": "Unknown action."}, status=400)
    b.refresh_from_db()
    return Response(booking_dict(b, include_route=True))


@api_view(["GET"])
@permission_classes([IsDriver])
def driver_payment_qr(request, pk):
    d = request.user.driver_profile
    b = get_object_or_404(Booking, pk=pk, driver=d, status="completed")  # FR-D-10: only after completion
    return Response({"booking": b.code, **payment_payload(d, float(b.final_fare or 0))})


# ------------------------------------------------------------------- admin ---
@api_view(["GET"])
@permission_classes([IsAdminRole])
def admin_live(request):
    """All drivers + active trips for the live map (FR-A-07, FR-A-04)."""
    services.expire_stale_assignments()
    drivers = DriverProfile.objects.select_related("user", "vehicle", "current_vehicle").filter(user__is_active=True)
    active = {}
    for b in Booking.objects.filter(status__in=Booking.OPEN).select_related("customer", "driver"):
        if b.driver_id:
            active[b.driver_id] = b
    out = []
    for d in drivers:
        item = driver_dict(d)
        b = active.get(d.id)
        item["trip"] = {"code": b.code, "id": b.id, "status": b.status, "status_label": b.get_status_display(),
                        "pickup": [b.pickup_lat, b.pickup_lng], "drop": [b.drop_lat, b.drop_lng]} if b else None
        out.append(item)
    return Response({"drivers": out, "city": CityBoundary.load().as_dict(), "queue": Booking.objects.filter(status__in=Booking.QUEUE).count()})


@api_view(["GET"])
@permission_classes([IsAdminRole])
def admin_stats(request):
    today = timezone.localdate()
    qs = Booking.objects.all()
    return Response({
        "bookings_today": qs.filter(created_at__date=today).count(),
        "active_trips": qs.filter(status__in=Booking.ACTIVE).count(),
        "queue": qs.filter(status__in=Booking.QUEUE).count(),
        "drivers_available": DriverProfile.objects.filter(status="available", is_blocked=False).count(),
        "drivers_busy": DriverProfile.objects.filter(status="busy").count(),
        "pending_documents": __import__("apps.fleet.models", fromlist=["DriverDocument"]).DriverDocument.objects.filter(status="pending").count(),
        "revenue_today": float(sum((b.final_fare or 0) for b in qs.filter(status="completed", completed_at__date=today))),
    })


@api_view(["POST"])
@permission_classes([IsAdminRole])
@safe
def admin_assign(request, pk):
    b = get_object_or_404(Booking, pk=pk)
    d = get_object_or_404(DriverProfile, pk=request.data.get("driver_id"))
    v = get_object_or_404(Vehicle, pk=request.data["vehicle_id"]) if request.data.get("vehicle_id") else None
    services.manual_assign(b, d, request.user, v)
    b.refresh_from_db()
    return Response(booking_dict(b))


@api_view(["POST"])
@permission_classes([IsAdminRole])
@safe
def admin_set_status(request, pk):
    b = get_object_or_404(Booking, pk=pk)
    st = request.data.get("status")
    if st == "cancelled":
        services.cancel_booking(b, request.user)
    else:
        services.advance_status(b, request.user, st)
    b.refresh_from_db()
    return Response(booking_dict(b))


# ----------------------------------------------------------- notifications ---
@api_view(["GET"])
def notifications(request):
    qs = request.user.notifications.all()[:40]
    unread = request.user.notifications.filter(is_read=False).count()
    return Response({
        "unread": unread,
        "items": [{"id": n.id, "title": n.title, "message": n.message, "kind": n.kind, "is_read": n.is_read,
                   "booking_id": n.booking_id, "at": n.created_at.isoformat()} for n in qs],
    })


@api_view(["POST"])
def notifications_read(request):
    ids = request.data.get("ids")
    qs = request.user.notifications.filter(is_read=False)
    if ids:
        qs = qs.filter(id__in=ids)
    qs.update(is_read=True)
    return Response({"ok": True})
