from django.conf import settings


def site(request):
    from apps.pricing.models import CityBoundary, SiteSettings

    unread = 0
    queue = 0
    if request.user.is_authenticated:
        unread = request.user.notifications.filter(is_read=False).count()
        if request.user.role == "admin":
            from apps.bookings.models import Booking

            queue = Booking.objects.filter(status__in=Booking.QUEUE).count()
    return {
        "SITE": SiteSettings.load(),
        "zt_config": {
            "tileUrl": settings.MAP_TILE_URL,
            "attribution": settings.MAP_TILE_ATTRIBUTION,
            "osrm": settings.OSRM_URL if settings.ROUTING_PROVIDER == "osrm" else "",
            "city": CityBoundary.load().as_dict(),
            "user": {"id": request.user.id, "role": request.user.role} if request.user.is_authenticated else None,
        },
        "unread_count": unread,
        "queue_count": queue,
        "debug": settings.DEBUG,
        "role_label": {"admin": "Admin Panel", "driver": "Driver Panel", "customer": "Customer"}.get(getattr(request.user, "role", ""), ""),
    }
