from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.decorators import driver_required
from apps.bookings import services
from apps.bookings.models import Booking
from apps.pricing.models import SiteSettings
from apps.fleet import ocr
from apps.fleet.models import Vehicle

from .forms import DocumentUploadForm


@driver_required
def home(request):
    p = request.user.driver_profile
    if not p.is_approved:
        return render(request, "portal/driver/pending.html", {"p": p})
    return render(request, "portal/driver/home.html", {
        "p": p,
        "vehicles": Vehicle.objects.filter(status="active"),
        "expiry_left": p.license_days_left,
    })


@driver_required
def trips(request):
    p = request.user.driver_profile
    page = Paginator(Booking.objects.filter(driver=p).select_related("customer"), 12).get_page(request.GET.get("page"))
    return render(request, "portal/driver/trips.html", {"page": page, "qs": ""})


@driver_required
def trip(request, pk):
    b = get_object_or_404(Booking.objects.select_related("customer"), pk=pk, driver=request.user.driver_profile)
    flow = [("assigned", "Driver Assigned"), ("on_the_way", "On the way"), ("arrived", "Arrived at pickup"), ("started", "Journey ongoing"), ("completed", "Trip Completed")]
    keys = [k for k, _ in flow]
    cur = keys.index(b.status) if b.status in keys else 0
    steps = [{"label": l, "state": "done" if i < cur or b.status == "completed" else ("cur" if i == cur else "wait")} for i, (k, l) in enumerate(flow)]
    return render(request, "portal/driver/trip.html", {"b": b, "steps": steps})


@driver_required
def documents(request):
    p = request.user.driver_profile
    form = DocumentUploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        doc = form.save(commit=False)
        doc.driver = p
        doc.save()
        ocr.process_document(doc)  # OCR suggestions only - Admin verifies (FR-D-05)
        from apps.bookings.notify import notify_admins

        notify_admins("Document awaiting verification", f"{p} uploaded {doc.get_doc_type_display()}.", "document")
        messages.success(request, "Document uploaded. It will be checked by the Admin.")
        return redirect("portal:driver_documents")
    return render(request, "portal/driver/documents.html", {"form": form, "docs": p.documents.all(), "p": p})


@driver_required
def earnings(request):
    p = request.user.driver_profile
    done = Booking.objects.filter(driver=p, status="completed").order_by("-completed_at")
    from django.db.models import Sum

    gross = done.aggregate(t=Sum("final_fare"))["t"] or 0
    net = done.aggregate(t=Sum("driver_earning"))["t"] or 0
    return render(request, "portal/driver/earnings.html", {
        "p": p, "page": Paginator(done, 15).get_page(request.GET.get("page")), "fees": services.fee_summary(p),
        "gross": gross, "net": net, "site": SiteSettings.load(),
    })
