"""Create demo data: admin, customer, drivers, vehicles, ILLUSTRATIVE fare rules, a few past trips."""
import random
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.bookings.models import Booking, TripStatusLog
from apps.fleet.models import DriverProfile, Vehicle
from apps.pricing.engine import calculate_fare
from apps.pricing.models import CityBoundary, FareRule, SiteSettings

User = get_user_model()

# Demo places around the default city centre (Dindigul). Replace with the Client's real data (OI-06).
PLACES = [
    ("Town Centre (demo)", 10.3673, 77.9803),
    ("North Market (demo)", 10.3890, 77.9760),
    ("Railway Junction (demo)", 10.3560, 77.9700),
    ("East Bus Stand (demo)", 10.3700, 78.0040),
    ("South Hospital (demo)", 10.3400, 77.9850),
    ("West College (demo)", 10.3650, 77.9450),
    ("Outer Highway Point (demo)", 10.4350, 77.9900),
]


class Command(BaseCommand):
    help = "Create demo users, vehicles, fare rules and sample trips."

    def add_arguments(self, p):
        p.add_argument("--no-history", action="store_true", help="Skip creating past completed trips")

    def handle(self, *args, **o):
        city = CityBoundary.load()
        site = SiteSettings.load()
        site.support_phone = site.support_phone or "9363342646"
        site.save()

        # ILLUSTRATIVE fares exactly as in FDS FR-F-02 / FR-F-07 - the Client must confirm (OI-01)
        rules = {
            "local": dict(base_fare=0, per_km_inside=23, per_km_outside=13, min_fare=100, min_distance_km=4, waiting_rate_per_hour=100, free_waiting_minutes=5, gst_percent=5, convenience_fee=10),
            "one_way": dict(base_fare=0, per_km_inside=23, per_km_outside=13, min_fare=300, min_distance_km=10, driver_allowance=100, waiting_rate_per_hour=100, free_waiting_minutes=5, night_charge=100, gst_percent=5, convenience_fee=10),
            "round_trip": dict(base_fare=0, per_km_inside=23, per_km_outside=13, min_fare=500, min_distance_km=20, charge_return_distance=True, driver_allowance=200, waiting_rate_per_hour=100, free_waiting_minutes=5, night_charge=100, gst_percent=5, convenience_fee=10),
        }
        for t, vals in rules.items():
            FareRule.objects.update_or_create(trip_type=t, defaults=vals)

        admin, made = User.objects.get_or_create(username="admin", defaults=dict(role="admin", first_name="Zip Admin", phone="9000000000", is_superuser=True, is_staff=True))
        if made:
            admin.set_password("admin123")
            admin.save()
        cust, made = User.objects.get_or_create(username="9000000001", defaults=dict(role="customer", first_name="Demo Customer", phone="9000000001"))
        if made:
            cust.set_password("demo123")
            cust.save()

        vehicles = []
        for i, (reg, typ, model) in enumerate([
            ("TN57AB1001", "sedan", "Dzire"), ("TN57AB1002", "hatchback", "Swift"),
            ("TN57AB1003", "suv", "Innova"), ("TN57AB1004", "sedan", "Etios"),
        ]):
            v, _ = Vehicle.objects.get_or_create(registration_number=reg, defaults=dict(vehicle_type=typ, model_name=model))
            vehicles.append(v)

        names = ["Murugan", "Selvam", "Karthik", "Ravi", "Anand", "Prakash"]
        random.seed(7)
        for i, name in enumerate(names):
            u, made = User.objects.get_or_create(username=f"90000001{i+1:02d}", defaults=dict(role="driver", first_name=name, phone=f"90000001{i+1:02d}"))
            if made:
                u.set_password("demo123")
                u.save()
            prof, _ = DriverProfile.objects.get_or_create(user=u)
            prof.vehicle = vehicles[[0, 0, 1, 1, 2, 3][i]]  # two drivers share vehicles 1 and 2 (FR-V-02)
            prof.status = "available"
            prof.upi_id = f"{name.lower()}@upi"
            prof.license_number = f"TN57{2015 + i}00{12345 + i}"
            prof.license_expiry = timezone.localdate() + timedelta(days=(20 if i == 0 else 400 + i * 30))
            ang = random.uniform(0, 6.28)
            r = random.uniform(0.01, 0.035)
            import math

            prof.last_lat = city.center_lat + r * math.sin(ang)
            prof.last_lng = city.center_lng + r * math.cos(ang)
            prof.last_heading = random.uniform(0, 360)
            prof.last_location_at = timezone.now()
            prof.is_inside_city = True
            prof.save()

        if not o["no_history"] and not Booking.objects.exists():
            drivers = list(DriverProfile.objects.all())
            for n in range(18):
                a, b = random.sample(PLACES, 2)
                from apps.pricing.geo import haversine_km

                km = round(haversine_km(a[1], a[2], b[1], b[2]) * 1.3, 2)
                tt = random.choice(["local", "local", "one_way", "round_trip"])
                fare = calculate_fare(tt, km, 0.85)
                when = timezone.now() - timedelta(days=random.randint(0, 9), hours=random.randint(0, 10))
                d = random.choice(drivers)
                bk = Booking.objects.create(
                    customer=cust, pickup_address=a[0], pickup_lat=a[1], pickup_lng=a[2], drop_address=b[0], drop_lat=b[1], drop_lng=b[2],
                    trip_type=tt, distance_km=km, duration_min=round(km * 2.4, 1), estimated_fare=fare["total"], fare_breakdown=fare,
                    final_fare=fare["total"], final_breakdown=fare, status="completed", driver=d, vehicle=d.vehicle, assignment_mode="auto",
                    assigned_at=when, completed_at=when + timedelta(minutes=30),
                )
                Booking.objects.filter(pk=bk.pk).update(created_at=when)
                TripStatusLog.objects.create(booking=bk, status="completed", at=when + timedelta(minutes=30))

        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        self.stdout.write("  Admin    : admin / admin123")
        self.stdout.write("  Customer : 9000000001 / demo123")
        self.stdout.write("  Drivers  : 9000000101 ... 9000000106 / demo123")
