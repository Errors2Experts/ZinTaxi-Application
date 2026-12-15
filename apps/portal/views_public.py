import json

from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.templatetags.static import static
from django.views.decorators.cache import never_cache

from apps.accounts.forms import ProfileForm
from apps.bookings.notify import notify_admins
from apps.pricing.models import SiteSettings


def landing(request):
    return render(request, "landing.html")


def demo(request):
    return render(request, "demo.html")


def home(request):
    """Send each role to its own start page."""
    u = request.user
    if not u.is_authenticated:
        return redirect("portal:landing")
    return redirect({"customer": "portal:customer_home", "driver": "portal:driver_home", "admin": "portal:admin_home"}[u.role])


def fuel(request):
    return redirect(SiteSettings.load().fuel_price_url)  # FR-D-11 / FR-A-16: navigation link only


def profile(request):
    if not request.user.is_authenticated:
        return redirect("accounts:login")
    form = ProfileForm(request.POST or None, request.FILES or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile updated.")
        return redirect("portal:profile")
    return render(request, "portal/profile.html", {"form": form})


def notifications(request):
    if not request.user.is_authenticated:
        return redirect("accounts:login")
    items = list(request.user.notifications.all()[:60])
    resp = render(request, "portal/notifications.html", {"items": items})
    request.user.notifications.filter(is_read=False).update(is_read=True)
    return resp


@never_cache
def manifest(request):
    s = SiteSettings.load()
    data = {
        "name": f"{s.company_name} - Taxi",
        "short_name": s.company_name,
        "description": "Book a taxi, track it live, manage trips.",
        "start_url": "/home/",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "#14171c",
        "theme_color": "#FFC400",
        "icons": [
            {"src": static("img/icon-192.png"), "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
            {"src": static("img/icon-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
        ],
        "shortcuts": [{"name": "Book a taxi", "url": "/customer/book/"}, {"name": "Driver dashboard", "url": "/driver/"}],
    }
    return HttpResponse(json.dumps(data), content_type="application/manifest+json")


def service_worker(request):
    """Served from the site root so it controls the whole scope."""
    js = (settings.BASE_DIR / "static" / "js" / "sw.js").read_text()
    resp = HttpResponse(js, content_type="application/javascript")
    resp["Service-Worker-Allowed"] = "/"
    resp["Cache-Control"] = "no-cache"
    return resp


def offline(request):
    return render(request, "offline.html")


def driver_apply(request):
    """Public 'Drive with us' application (needs Admin approval before any ride is assigned)."""
    from .forms import DriverApplyForm

    form = DriverApplyForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        prof = form.save()
        notify_admins("New driver application", f"{prof.user.display_name} ({prof.user.phone}) applied with {prof.vehicle.registration_number}. Please review.", "application")
        try:
            from apps.bookings.messaging import send_direct

            name = SiteSettings.load().company_name
            send_direct(prof.user, prof.user.phone, f"Hi {prof.user.first_name}, thank you for applying to drive with *{name}*. Your application is under review. We will WhatsApp you once the Admin approves it.",
                        subject=f"{name} - application received", email=prof.user.email)
        except Exception:
            pass
        return redirect("portal:driver_apply_done")
    return render(request, "registration/driver_apply.html", {"form": form})


def driver_apply_done(request):
    return render(request, "registration/driver_apply_done.html")
