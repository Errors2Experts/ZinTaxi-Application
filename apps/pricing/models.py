"""Admin-configurable values: city boundary (FR-V-04), fare rules (FR-F-*), site settings.

No fare value is hard-coded (FDS 5.4). The defaults created by `seed_demo` are
ILLUSTRATIVE ONLY (Rs 23/km inside city, Rs 13/km outside, Rs 100/hr waiting,
exactly the illustration in the FDS) until the Client closes OI-01.
"""
import json
from decimal import Decimal

from django.conf import settings
from django.db import models

from .geo import haversine_km, point_in_polygon


class Singleton(models.Model):
    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1, defaults=cls.default_values())
        return obj

    @classmethod
    def default_values(cls):
        return {}


class CityBoundary(Singleton):
    """Centre + radius, or an optional polygon, used for pricing and Inside/Outside status."""

    name = models.CharField(max_length=80, default="Dindigul")
    center_lat = models.FloatField(default=10.3673)
    center_lng = models.FloatField(default=77.9803)
    radius_km = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("8.00"))
    polygon_json = models.TextField(
        blank=True,
        help_text='Optional. JSON list of [lat, lng] points, e.g. [[10.38,77.97],[10.39,77.99],[10.35,77.99]]. '
        "When filled, the polygon is used instead of centre + radius.",
    )

    class Meta:
        verbose_name_plural = "City boundary"

    @classmethod
    def default_values(cls):
        c = settings.DEFAULT_CITY
        return {"name": c["name"], "center_lat": c["lat"], "center_lng": c["lng"], "radius_km": Decimal(str(c["radius_km"]))}

    @property
    def polygon(self):
        if not self.polygon_json.strip():
            return None
        try:
            pts = json.loads(self.polygon_json)
            return [(float(a), float(b)) for a, b in pts] if len(pts) >= 3 else None
        except (ValueError, TypeError):
            return None

    def contains(self, lat, lng):
        poly = self.polygon
        if poly:
            return point_in_polygon(lat, lng, poly)
        return haversine_km(lat, lng, self.center_lat, self.center_lng) <= float(self.radius_km)

    def as_dict(self):
        return {
            "name": self.name,
            "lat": self.center_lat,
            "lng": self.center_lng,
            "radius_km": float(self.radius_km),
            "polygon": self.polygon,
        }

    def __str__(self):
        return f"{self.name} city limits"


class SiteSettings(Singleton):
    company_name = models.CharField(max_length=80, default="Zip Taxi")
    support_phone = models.CharField(max_length=20, blank=True)
    search_radius_km = models.DecimalField(
        max_digits=5, decimal_places=1, default=Decimal("6.0"), help_text="Nearest-driver search radius in km for automatic assignment (default 6 km)."
    )
    auto_assign_enabled = models.BooleanField(default=True, help_text="ON: nearest available driver within the radius is assigned automatically. OFF: every booking waits for manual assignment by the Admin.")
    platform_fee_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("10.00"), help_text="Platform fee (commission) the driver pays the company on every completed trip, as a percentage of the fare.")
    platform_upi_id = models.CharField("Company UPI ID", max_length=60, blank=True, help_text="Shown to drivers when they pay their platform fee.")
    max_location_age_minutes = models.PositiveIntegerField(
        default=60, help_text="Ignore drivers whose last GPS fix is older than this (best-effort rule, FDS 7.6)."
    )
    accept_timeout_seconds = models.PositiveIntegerField(
        default=120, help_text="If an auto-assigned Driver does not respond in this time, the Booking goes to the Admin queue."
    )
    expiry_reminder_days = models.PositiveIntegerField(default=30, help_text="Licence expiry reminder period (FR-D-06).")
    blocking_days = models.PositiveIntegerField(default=10, help_text="Days before a wrong-vehicle Driver ID is auto-blocked (FR-V-07, OI-07).")
    road_factor = models.DecimalField(
        max_digits=4, decimal_places=2, default=Decimal("1.30"), help_text="Straight-line x factor, used only when no routing service is reachable."
    )
    average_speed_kmph = models.PositiveIntegerField(default=30, help_text="Used for the live ETA shown to Customers.")
    allow_customer_cancel = models.BooleanField(default=False, help_text="OI-05: may Customers cancel before the Trip starts?")
    track_available_drivers = models.BooleanField(
        default=True,
        help_text="Share Driver GPS while Available (needed for nearest-driver). If off, GPS is shared on active trips only (FR-D-08).",
    )
    send_whatsapp = models.BooleanField(default=True, help_text="Also send every notification to the user's WhatsApp (needs provider keys in the server environment).")
    send_email = models.BooleanField(default=True, help_text="Also e-mail every notification to users who have an e-mail address.")
    external_to_admins = models.BooleanField(default=True, help_text="Send WhatsApp / e-mail to Admin users too (new bookings, queue alerts).")
    fuel_price_url = models.URLField(default="https://www.ndtv.com/fuel-prices", help_text="FR-D-11 / FR-A-16 external fuel price page.")

    class Meta:
        verbose_name_plural = "Site settings"

    def __str__(self):
        return "Site settings"


class FareRule(models.Model):
    """One row per trip type (FR-F-04). All amounts in INR."""

    class TripType(models.TextChoices):
        LOCAL = "local", "Local"
        ONE_WAY = "one_way", "One-way"
        ROUND_TRIP = "round_trip", "Round trip"

    trip_type = models.CharField(max_length=12, choices=TripType.choices, unique=True)
    base_fare = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    per_km_inside = models.DecimalField("Per-km rate inside city", max_digits=7, decimal_places=2, default=0)
    per_km_outside = models.DecimalField("Per-km rate outside city", max_digits=7, decimal_places=2, default=0)
    min_fare = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    min_distance_km = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    charge_return_distance = models.BooleanField(default=False, help_text="Charge the distance twice (pickup -> drop -> pickup).")
    return_charge = models.DecimalField(max_digits=8, decimal_places=2, default=0, help_text="Fixed return charge (FR-F-05).")
    driver_allowance = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    night_charge = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    night_start_hour = models.PositiveSmallIntegerField(default=22)
    night_end_hour = models.PositiveSmallIntegerField(default=5)
    extra_stop_charge = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    waiting_rate_per_hour = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    free_waiting_minutes = models.PositiveIntegerField(default=0)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    gst_percent = models.DecimalField("GST %", max_digits=5, decimal_places=2, default=0)
    convenience_fee = models.DecimalField(max_digits=8, decimal_places=2, default=0)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"Fare rule - {self.get_trip_type_display()}"

    @classmethod
    def for_type(cls, trip_type):
        obj, _ = cls.objects.get_or_create(trip_type=trip_type)
        return obj

    @classmethod
    def ensure_all(cls):
        return [cls.for_type(t) for t, _ in cls.TripType.choices]
