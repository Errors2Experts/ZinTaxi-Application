from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render

from apps.accounts.decorators import customer_required
from apps.bookings import services
from apps.bookings.models import Booking
from apps.pricing.models import FareRule


@customer_required
def book(request):
    return render(request, "portal/customer/book.html", {"trip_types": FareRule.TripType.choices})


@customer_required
def bookings(request):
    qs = Booking.objects.filter(customer=request.user).select_related("driver__user", "vehicle")
    st = request.GET.get("status", "")
    if st == "open":
        qs = qs.filter(status__in=Booking.OPEN + Booking.QUEUE)
    elif st:
        qs = qs.filter(status=st)
    page = Paginator(qs, 12).get_page(request.GET.get("page"))
    return render(request, "portal/customer/bookings.html", {"page": page, "status": st, "qs": f"status={st}&" if st else ""})


@customer_required
def booking_detail(request, pk):
    b = get_object_or_404(Booking.objects.select_related("driver__user", "vehicle"), pk=pk, customer=request.user)
    services.expire_stale_assignments()
    return render(request, "portal/customer/booking_detail.html", {"b": b})


@customer_required
def home(request):
    recent = list(Booking.objects.filter(customer=request.user).select_related("driver__user", "vehicle")[:5])
    active = next((b for b in recent if b.status in Booking.OPEN + Booking.QUEUE), None)
    return render(request, "portal/customer/home.html", {"recent": recent, "active": active, "trip_types": FareRule.TripType.choices})
