from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.forms import modelformset_factory
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.accounts.decorators import admin_required
from apps.bookings import services
from apps.bookings.models import AssignmentLog, Booking, LocationPing, MessageLog
from apps.fleet.models import DriverDocument, DriverProfile, Vehicle, WrongVehicleEvent
from apps.fleet.services import apply_due_blocks, expiring_licences, unblock_driver, verify_document
from apps.pricing.geo import haversine_km
from apps.pricing.models import CityBoundary, FareRule, SiteSettings

from .forms import (AssignForm, BookingExtrasForm, CityForm, DocumentReviewForm, DriverForm, FareRuleForm, SiteSettingsForm,
                    VehicleForm)

User = get_user_model()


def _page(request, qs, per=15):
    return Paginator(qs, per).get_page(request.GET.get("page"))


def _qs(request, drop=("page",)):
    p = request.GET.copy()
    for k in drop:
        p.pop(k, None)
    s = p.urlencode()
    return s + "&" if s else ""


# ------------------------------------------------------------- dashboard ---
@admin_required
def home(request):
    apply_due_blocks()
    services.expire_stale_assignments()
    today = timezone.localdate()
    B = Booking.objects
    drivers = DriverProfile.objects.filter(user__is_active=True)
    rev_days = []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        tot = B.filter(status="completed", completed_at__date=d).aggregate(s=Sum("final_fare"))["s"] or 0
        rev_days.append({"label": d.strftime("%a %d"), "value": float(tot)})
    mx = max([r["value"] for r in rev_days] + [1])
    for r in rev_days:
        r["pct"] = round(r["value"] / mx * 100)
    outcomes = Counter(AssignmentLog.objects.filter(at__date=today).values_list("outcome", flat=True))
    ctx = {
        "stats": {
            "today": B.filter(created_at__date=today).count(),
            "active": B.filter(status__in=Booking.ACTIVE).count(),
            "queue": B.filter(status__in=Booking.QUEUE).count(),
            "available": drivers.filter(status="available", is_blocked=False).count(),
            "busy": drivers.filter(status="busy").count(),
            "offline": drivers.filter(status="offline").count(),
            "docs": DriverDocument.objects.filter(status="pending").count(),
            "apps": DriverProfile.objects.filter(approval_status="pending").count(),
            "fees_due": services.fee_summary()["due"],
            "pending_blocks": WrongVehicleEvent.objects.filter(applied=False, resolved=False).count(),
            "blocked": drivers.filter(is_blocked=True).count(),
            "expiring": expiring_licences().count(),
            "revenue": B.filter(status="completed", completed_at__date=today).aggregate(s=Sum("final_fare"))["s"] or 0,
        },
        "rev_days": rev_days,
        "outcomes": {"auto": outcomes["auto"], "manual": outcomes["manual"], "no_driver": outcomes["no_driver"], "declined": outcomes["declined"] + outcomes["timeout"]},
        "recent": B.select_related("customer", "driver__user")[:8],
        "queue_list": B.filter(status__in=Booking.QUEUE).select_related("customer")[:5],
    }
    return render(request, "portal/admin/dashboard.html", ctx)


@admin_required
def live(request):
    qs = DriverProfile.objects.filter(user__is_active=True)
    return render(request, "portal/admin/live.html", {
        "n_active": qs.exclude(status="offline").exclude(last_lat=None).count(),
        "n_noloc": qs.exclude(status="offline").filter(last_lat=None).count(),
        "n_off": qs.filter(status="offline").count(),
    })


# -------------------------------------------------------------- bookings ---
@admin_required
def bookings(request):
    g = request.GET
    qs = Booking.objects.select_related("customer", "driver__user", "vehicle")
    if g.get("status") == "queue":
        qs = qs.filter(status__in=Booking.QUEUE)
    elif g.get("status"):
        qs = qs.filter(status=g["status"])
    if g.get("trip_type"):
        qs = qs.filter(trip_type=g["trip_type"])
    if g.get("driver"):
        qs = qs.filter(driver_id=g["driver"])
    if g.get("vehicle"):
        qs = qs.filter(vehicle_id=g["vehicle"])
    if g.get("date_from"):
        qs = qs.filter(created_at__date__gte=g["date_from"])
    if g.get("date_to"):
        qs = qs.filter(created_at__date__lte=g["date_to"])
    if g.get("q"):
        qs = qs.filter(Q(code__icontains=g["q"]) | Q(customer__first_name__icontains=g["q"]) | Q(customer__phone__icontains=g["q"]) | Q(pickup_address__icontains=g["q"]) | Q(drop_address__icontains=g["q"]))
    return render(request, "portal/admin/bookings.html", {
        "page": _page(request, qs), "qs": _qs(request), "g": g, "statuses": Booking.Status.choices, "trip_types": Booking.TripType.choices,
        "drivers": DriverProfile.objects.select_related("user"), "vehicles": Vehicle.objects.all(),
    })


@admin_required
def booking_new(request):
    return render(request, "portal/customer/book.html", {
        "trip_types": FareRule.TripType.choices, "admin_mode": True,
        "customers": User.objects.filter(role="customer", is_active=True).order_by("first_name"),
    })


@admin_required
def booking_detail(request, pk):
    b = get_object_or_404(Booking.objects.select_related("customer", "driver__user", "vehicle"), pk=pk)
    if request.method == "POST":
        act = request.POST.get("action")
        try:
            if act == "assign":
                d = get_object_or_404(DriverProfile, pk=request.POST.get("driver"))
                v = Vehicle.objects.filter(pk=request.POST.get("vehicle")).first() if request.POST.get("vehicle") else None
                services.manual_assign(b, d, request.user, v)
                messages.success(request, f"{b.code} assigned to {d}.")
            elif act == "status":
                services.advance_status(b, request.user, request.POST.get("to"))
                messages.success(request, "Status updated.")
            elif act == "cancel":
                services.cancel_booking(b, request.user)
                messages.success(request, "Booking cancelled.")
            elif act == "extras":
                f = BookingExtrasForm(request.POST)
                if f.is_valid():
                    for k in ("waiting_minutes", "extra_stops", "toll", "parking", "permit"):
                        v = f.cleaned_data.get(k)
                        setattr(b, k, v if v is not None else 0)
                    b.admin_notes = f.cleaned_data["admin_notes"]
                    b.save()
                    if b.status == "completed":
                        services.recompute_final_fare(b)
                    messages.success(request, "Charges saved." + (" Final fare recalculated." if b.status == "completed" else ""))
        except (ValidationError, PermissionDenied) as e:
            messages.error(request, " ".join(getattr(e, "messages", [str(e)])))
        return redirect("portal:admin_booking", pk=b.pk)
    cands = []
    radius = float(SiteSettings.load().search_radius_km)
    for d in DriverProfile.objects.filter(user__is_active=True, approval_status="approved").select_related("user", "vehicle", "current_vehicle"):
        km = haversine_km(b.pickup_lat, b.pickup_lng, d.last_lat, d.last_lng) if d.has_location else None
        busy = Booking.objects.filter(driver=d, status__in=Booking.OPEN).exclude(pk=b.pk).exists()
        cands.append({"d": d, "km": km, "busy": busy, "near": km is not None and km <= radius})
    cands.sort(key=lambda c: (c["d"].is_blocked, c["d"].status != "available", c["busy"], c["km"] if c["km"] is not None else 9999))
    extras = BookingExtrasForm(initial={"waiting_minutes": b.waiting_minutes, "extra_stops": b.extra_stops, "toll": b.toll, "parking": b.parking, "permit": b.permit, "admin_notes": b.admin_notes})
    return render(request, "portal/admin/booking_detail.html", {
        "b": b, "cands": cands, "extras": extras, "vehicles": Vehicle.objects.filter(status="active"),
        "radius": radius, "auto_on": SiteSettings.load().auto_assign_enabled,
        "log": b.status_log.all(), "alog": b.assignment_log.select_related("driver__user")[:10],
        "flow": [(s, Booking.Status(s).label) for s in Booking.FLOW],
    })


@admin_required
def assignment_log(request):
    qs = AssignmentLog.objects.select_related("booking", "driver__user")
    if request.GET.get("outcome"):
        qs = qs.filter(outcome=request.GET["outcome"])
    return render(request, "portal/admin/assignment_log.html", {"page": _page(request, qs, 20), "qs": _qs(request), "outcomes": AssignmentLog.Outcome.choices, "g": request.GET})


# ----------------------------------------------------- people & vehicles ---
@admin_required
def customers(request):
    if request.method == "POST":
        u = get_object_or_404(User, pk=request.POST.get("id"), role="customer")
        u.is_active = not u.is_active
        u.save(update_fields=["is_active"])
        messages.success(request, f"{u.display_name} {'activated' if u.is_active else 'deactivated'}.")
        return redirect(request.get_full_path())
    qs = User.objects.filter(role="customer").annotate(n=Count("bookings")).order_by("-date_joined")
    q = request.GET.get("q")
    if q:
        qs = qs.filter(Q(first_name__icontains=q) | Q(phone__icontains=q) | Q(email__icontains=q))
    return render(request, "portal/admin/customers.html", {"page": _page(request, qs), "qs": _qs(request), "q": q or ""})


@admin_required
def drivers(request):
    apply_due_blocks()
    qs = DriverProfile.objects.select_related("user", "vehicle")
    q = request.GET.get("q")
    if q:
        qs = qs.filter(Q(user__first_name__icontains=q) | Q(user__phone__icontains=q) | Q(vehicle__registration_number__icontains=q))
    if request.GET.get("status"):
        qs = qs.filter(status=request.GET["status"])
    return render(request, "portal/admin/drivers.html", {"page": _page(request, qs), "qs": _qs(request), "q": q or "", "g": request.GET})


@admin_required
def driver_form(request, pk=None):
    inst = get_object_or_404(DriverProfile, pk=pk) if pk else None
    form = DriverForm(request.POST or None, request.FILES or None, instance=inst)
    if request.method == "POST" and form.is_valid():
        prof = form.save()
        messages.success(request, f"Driver {prof} saved.")
        return redirect("portal:admin_drivers")
    return render(request, "portal/admin/driver_form.html", {"form": form, "inst": inst})


@admin_required
def vehicles(request):
    qs = Vehicle.objects.prefetch_related("drivers__user")
    return render(request, "portal/admin/vehicles.html", {"vehicles": qs})


@admin_required
def vehicle_form(request, pk=None):
    inst = get_object_or_404(Vehicle, pk=pk) if pk else None
    form = VehicleForm(request.POST or None, instance=inst)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Vehicle saved.")
        return redirect("portal:admin_vehicles")
    return render(request, "portal/admin/vehicle_form.html", {"form": form, "inst": inst})


# ---------------------------------------------------- documents & blocks ---
@admin_required
def documents(request):
    st = request.GET.get("status", "pending")
    docs = DriverDocument.objects.select_related("driver__user")
    if st != "all":
        docs = docs.filter(status=st)
    return render(request, "portal/admin/documents.html", {
        "docs": docs[:60], "status": st, "expiring": expiring_licences(), "days": SiteSettings.load().expiry_reminder_days,
        "today": timezone.localdate(),
        "n_drivers": DriverProfile.objects.count(),
        "n_pending": DriverDocument.objects.filter(status="pending").count(),
        "n_apps": DriverProfile.objects.filter(approval_status="pending").count(),
        "n_verified": DriverDocument.objects.filter(status="verified").count(),
    })


@admin_required
def document_review(request, pk):
    doc = get_object_or_404(DriverDocument.objects.select_related("driver__user"), pk=pk)
    form = DocumentReviewForm(request.POST or None, initial={"doc_number": doc.doc_number, "expiry_date": doc.expiry_date, "remarks": doc.remarks})
    if request.method == "POST" and form.is_valid():
        approve = request.POST.get("decision") == "approve"
        verify_document(doc, request.user, approve, form.cleaned_data["doc_number"], form.cleaned_data["expiry_date"], form.cleaned_data["remarks"])
        messages.success(request, f"Document {'verified' if approve else 'rejected'}.")
        return redirect("portal:admin_documents")
    is_image = doc.file.name.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"))
    return render(request, "portal/admin/document_review.html", {"doc": doc, "form": form, "is_image": is_image})


@admin_required
def blocked(request):
    apply_due_blocks()
    if request.method == "POST":
        d = get_object_or_404(DriverProfile, pk=request.POST.get("id"))
        unblock_driver(d)
        messages.success(request, f"{d} unblocked.")
        return redirect("portal:admin_blocked")
    return render(request, "portal/admin/blocked.html", {
        "blocked": DriverProfile.objects.filter(is_blocked=True).select_related("user", "vehicle"),
        "pending": WrongVehicleEvent.objects.filter(applied=False, resolved=False).select_related("driver__user", "vehicle_used", "booking"),
    })


@admin_required
def attendance(request):
    return render(request, "portal/admin/attendance.html")


# ----------------------------------------------------------- configuration ---
@admin_required
def config(request):
    FareFormSet = modelformset_factory(FareRule, form=FareRuleForm, extra=0)
    FareRule.ensure_all()
    fares = FareFormSet(request.POST if request.POST.get("which") == "fares" else None, queryset=FareRule.objects.order_by("id"), prefix="fare")
    city = CityForm(request.POST if request.POST.get("which") == "city" else None, instance=CityBoundary.load())
    site = SiteSettingsForm(request.POST if request.POST.get("which") == "site" else None, instance=SiteSettings.load())
    if request.method == "POST":
        w = request.POST.get("which")
        target = {"fares": fares, "city": city, "site": site}.get(w)
        if target is not None and target.is_valid():
            target.save()
            messages.success(request, "Configuration saved.")
            return redirect("portal:admin_config")
        messages.error(request, "Please fix the errors below.")
    return render(request, "portal/admin/config.html", {"fares": fares, "city": city, "site": site, "tab": request.POST.get("which") or request.GET.get("tab", "fares")})


# ----------------------------------------------------------------- reports ---
REPORTS = [("bookings", "Bookings"), ("revenue", "Fare & revenue"), ("utilisation", "Driver utilisation"), ("documents", "Documents & licence expiry"), ("location", "Location / city status")]


@admin_required
def reports(request):
    r = request.GET.get("r", "bookings")
    today = timezone.localdate()
    d_to = request.GET.get("to") or today.isoformat()
    d_from = request.GET.get("from") or (today - timedelta(days=29)).isoformat()
    qs = Booking.objects.filter(created_at__date__gte=d_from, created_at__date__lte=d_to)
    ctx = {"r": r, "reports": REPORTS, "d_from": d_from, "d_to": d_to}
    if r == "bookings":
        by_status = Counter(qs.values_list("status", flat=True))
        by_type = Counter(qs.values_list("trip_type", flat=True))
        per_day = defaultdict(int)
        for dt in qs.values_list("created_at", flat=True):
            per_day[timezone.localtime(dt).date().isoformat()] += 1
        mx = max(per_day.values() or [1])
        ctx.update(total=qs.count(), by_status=[(Booking.Status(k).label, v, k) for k, v in by_status.items()],
                   by_type=[(Booking.TripType(k).label, v) for k, v in by_type.items()],
                   per_day=[{"d": k, "n": v, "pct": round(v / mx * 100)} for k, v in sorted(per_day.items())],
                   by_driver=list(qs.exclude(driver=None).values("driver__user__first_name").annotate(n=Count("id")).order_by("-n")[:10]),
                   by_customer=list(qs.values("customer__first_name").annotate(n=Count("id")).order_by("-n")[:10]))
    elif r == "revenue":
        done = qs.filter(status="completed")
        agg = defaultdict(float)
        for b in done:
            for i in (b.final_breakdown or {}).get("items", []):
                agg[i["label"].split(" (")[0]] += i["amount"]
        total = done.aggregate(s=Sum("final_fare"))["s"] or Decimal(0)
        ctx.update(trips=done.count(), total=total, lines=sorted(agg.items(), key=lambda t: -abs(t[1])),
                   avg=(total / done.count()) if done.count() else 0)
    elif r == "utilisation":
        rows = []
        for d in DriverProfile.objects.select_related("user", "vehicle"):
            done = qs.filter(driver=d, status="completed")
            rows.append({"d": d, "trips": done.count(), "km": done.aggregate(s=Sum("distance_km"))["s"] or 0,
                         "fare": done.aggregate(s=Sum("final_fare"))["s"] or 0, "waiting": done.aggregate(s=Sum("waiting_minutes"))["s"] or 0})
        ctx["rows"] = sorted(rows, key=lambda x: -x["trips"])
    elif r == "documents":
        ctx.update(counts=Counter(DriverDocument.objects.values_list("status", flat=True)), expiring=expiring_licences(180), today=today,
                   docs=DriverDocument.objects.filter(status="pending").select_related("driver__user")[:30])
    elif r == "location":
        drv = DriverProfile.objects.select_related("user")
        ctx["inside"] = drv.filter(is_inside_city=True)
        ctx["outside"] = drv.filter(is_inside_city=False)
        ctx["unknown"] = drv.filter(is_inside_city__isnull=True)
        ctx["history"] = list(LocationPing.objects.filter(at__date__gte=d_from, at__date__lte=d_to).values("driver__user__first_name").annotate(
            total=Count("id"), inside=Count("id", filter=Q(inside_city=True)), outside=Count("id", filter=Q(inside_city=False))).order_by("-total"))
    return render(request, "portal/admin/reports.html", ctx)


# ---------------------------------------------------- WhatsApp / e-mail log ---
@admin_required
def message_log(request):
    from django.conf import settings as dj
    from apps.bookings import messaging
    if request.method == "POST":
        phone, email = request.POST.get("phone", "").strip(), request.POST.get("email", "").strip()
        site = SiteSettings.load()
        text = f"*{site.company_name}* - Test message\nIf you can read this, WhatsApp / e-mail delivery works."
        if phone:
            n = messaging.normalize_phone(phone)
            messaging._attempt(request.user, None, MessageLog.Channel.WHATSAPP, "+" + n, text, lambda: messaging._send_whatsapp(n, text))
        if email:
            messaging._attempt(request.user, None, MessageLog.Channel.EMAIL, email, text,
                               lambda: messaging._send_email(email, f"{site.company_name}: test message", text))
        messages.success(request, "Test sent - see the result in the table below.")
        return redirect("portal:admin_messages")
    page = Paginator(MessageLog.objects.select_related("user"), 30).get_page(request.GET.get("page"))
    return render(request, "portal/admin/messages.html", {
        "page": page, "wa_provider": dj.WHATSAPP_PROVIDER, "email_backend": dj.EMAIL_BACKEND.rsplit(".", 2)[-2], "site": SiteSettings.load()})


@admin_required
def trips(request):
    qs = Booking.objects.exclude(status__in=["requested", "declined"]).select_related("customer", "driver__user", "vehicle")[:80]
    return render(request, "portal/admin/trips.html", {"trips": qs})


@admin_required
def more(request):
    return render(request, "portal/admin/more.html", {
        "docs": DriverDocument.objects.filter(status="pending").count(),
        "expiring": expiring_licences().count(),
    })


# ------------------------------------------------- driver applications ---
@admin_required
def applications(request):
    st = request.GET.get("status", "pending")
    qs = DriverProfile.objects.exclude(applied_at=None).select_related("user", "vehicle").prefetch_related("documents")
    if st != "all":
        qs = qs.filter(approval_status=st)
    counts = {k: DriverProfile.objects.exclude(applied_at=None).filter(approval_status=k).count() for k in ("pending", "approved", "rejected")}
    return render(request, "portal/admin/applications.html", {"apps": qs.order_by("-applied_at")[:60], "status": st, "counts": counts})


@admin_required
def application_action(request, pk):
    from django.http import HttpResponseNotAllowed

    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    d = get_object_or_404(DriverProfile, pk=pk)
    act = request.POST.get("action")
    name = SiteSettings.load().company_name
    from apps.bookings.messaging import send_direct
    from apps.bookings.notify import notify

    if act == "approve":
        d.approval_status, d.approved_at, d.approved_by, d.rejection_reason = "approved", timezone.now(), request.user, ""
        d.save(update_fields=["approval_status", "approved_at", "approved_by", "rejection_reason"])
        notify(d.user, "Application approved", f"Congratulations! Your {name} driver application is approved. Log in and go Available to receive rides.", "application")
        messages.success(request, f"{d} approved - they can now receive rides.")
    elif act == "reject":
        reason = request.POST.get("reason", "").strip()[:200] or "Details could not be verified."
        d.approval_status, d.rejection_reason = "rejected", reason
        d.status = "offline"
        d.save(update_fields=["approval_status", "rejection_reason", "status"])
        notify(d.user, "Application not approved", f"Your {name} driver application was not approved: {reason}", "application")
        messages.warning(request, f"{d} rejected.")
    return redirect(request.POST.get("next") or "portal:admin_applications")


# ------------------------------------------------------- platform fees ---
@admin_required
def fees(request):
    if request.method == "POST":
        did, bid = request.POST.get("driver"), request.POST.get("booking")
        if bid:
            n, tot = services.settle_fees(request.user, booking=get_object_or_404(Booking, pk=bid))
        else:
            n, tot = services.settle_fees(request.user, driver=get_object_or_404(DriverProfile, pk=did))
        messages.success(request, f"Marked {n} trip fee(s) as received (Rs {tot}).")
        return redirect("portal:admin_fees")
    rows = []
    for d in DriverProfile.objects.select_related("user"):
        s = services.fee_summary(d)
        if s["due"] or s["paid"]:
            rows.append({"d": d, **s})
    rows.sort(key=lambda r: -r["due"])
    recent = Booking.objects.filter(status="completed").exclude(fee_status="").select_related("driver__user").order_by("-completed_at")[:25]
    return render(request, "portal/admin/fees.html", {"rows": rows, "total": services.fee_summary(), "recent": recent, "site": SiteSettings.load()})
