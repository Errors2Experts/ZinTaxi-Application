"""Live-tracking simulator for demos.

  python manage.py simulate_drivers              # available taxis cruise around the city
  python manage.py simulate_drivers --autopilot  # ...and drivers also accept & drive booked trips by themselves

Open the Customer booking page and the Admin live map in two windows to watch it work.
"""
import math
import random
import time

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.bookings import services
from apps.bookings.models import Booking
from apps.fleet.models import DriverProfile
from apps.pricing.geo import bearing_deg, haversine_km, move_towards
from apps.pricing.models import CityBoundary
from apps.pricing.routing import get_route


class Command(BaseCommand):
    help = "Move demo drivers around so live tracking can be demonstrated without real phones."

    def add_arguments(self, p):
        p.add_argument("--autopilot", action="store_true", help="Drivers accept, drive and complete trips automatically")
        p.add_argument("--speed", type=float, default=8.0, help="Time compression (default 8x = a 3 km trip takes ~1 minute)")
        p.add_argument("--tick", type=float, default=2.0, help="Seconds between GPS updates")
        p.add_argument("--kmph", type=float, default=35.0, help="Taxi speed before compression")

    def handle(self, *a, **o):
        self.city = CityBoundary.load()
        self.paths = {}  # (booking_id, leg) -> remaining polyline points
        self.dwell = {}
        self.stdout.write(self.style.SUCCESS("Simulator running. Press Ctrl+C to stop."))
        try:
            while True:
                self.tick(o)
                time.sleep(o["tick"])
        except KeyboardInterrupt:
            self.stdout.write("Stopped.")

    # ----------------------------------------------------------------------
    def step_km(self, o):
        return o["kmph"] * o["tick"] / 3600 * o["speed"]

    def tick(self, o):
        services.expire_stale_assignments()
        step = self.step_km(o)
        for d in DriverProfile.objects.filter(is_blocked=False).exclude(status="offline").select_related("user", "vehicle"):
            trip = Booking.objects.filter(driver=d, status__in=Booking.OPEN).order_by("assigned_at").first()
            if trip and o["autopilot"]:
                self.drive_trip(d, trip, step)
            elif not trip and d.status == "available":
                self.cruise(d, step)

    def cruise(self, d, step):
        if not d.has_location:
            d.last_lat, d.last_lng = self.city.center_lat, self.city.center_lng
        heading = d.last_heading + random.uniform(-25, 25)
        rad = math.radians(heading)
        lat = d.last_lat + math.cos(rad) * step / 111.0 * 0.4
        lng = d.last_lng + math.sin(rad) * step / (111.0 * math.cos(math.radians(d.last_lat))) * 0.4
        if not self.city.contains(lat, lng):  # turn back toward the centre
            heading = bearing_deg(d.last_lat, d.last_lng, self.city.center_lat, self.city.center_lng)
            lat, lng = move_towards(d.last_lat, d.last_lng, self.city.center_lat, self.city.center_lng, step * 0.4)
        services.record_location(d, lat, lng, heading % 360, 20)

    def leg_path(self, trip, leg, start, end):
        key = (trip.id, leg)
        if key not in self.paths:
            route = get_route(start[0], start[1], end[0], end[1])
            self.paths[key] = [tuple(p) for p in route["geometry"]]
        return self.paths[key]

    def follow(self, d, path, step):
        """Advance `step` km along path (list is consumed). Returns True when the end is reached."""
        lat, lng = d.last_lat, d.last_lng
        remaining = step
        while path and remaining > 0:
            tlat, tlng = path[0]
            seg = haversine_km(lat, lng, tlat, tlng)
            if seg <= remaining:
                lat, lng, remaining = tlat, tlng, remaining - seg
                path.pop(0)
            else:
                lat, lng = move_towards(lat, lng, tlat, tlng, remaining)
                remaining = 0
        hd = bearing_deg(d.last_lat, d.last_lng, lat, lng) if (lat, lng) != (d.last_lat, d.last_lng) else d.last_heading
        services.record_location(d, lat, lng, hd, 35)
        return not path

    def drive_trip(self, d, trip, step):
        S = Booking.Status
        now = time.time()
        if trip.status == S.AUTO_ASSIGNED:
            if self.wait(trip, "accept", 3, now):
                services.driver_accept(trip, d)
        elif trip.status == S.ASSIGNED:
            if self.wait(trip, "go", 2, now):
                services.advance_status(trip, d.user)  # -> on the way
        elif trip.status == S.ON_THE_WAY:
            if not d.has_location:
                d.last_lat, d.last_lng = self.city.center_lat, self.city.center_lng
            path = self.leg_path(trip, "pickup", (d.last_lat, d.last_lng), (trip.pickup_lat, trip.pickup_lng))
            if self.follow(d, path, step):
                services.advance_status(trip, d.user)  # -> arrived
        elif trip.status == S.ARRIVED:
            if self.wait(trip, "board", 4, now):
                services.advance_status(trip, d.user)  # -> started
        elif trip.status == S.STARTED:
            path = self.paths.get((trip.id, "drop"))
            if path is None:
                path = [tuple(p) for p in (trip.route_geometry or [[trip.drop_lat, trip.drop_lng]])]
                self.paths[(trip.id, "drop")] = path
            if self.follow(d, path, step):
                services.advance_status(trip, d.user)  # -> completed
                self.stdout.write(f"{trip.code} completed by {d}")

    def wait(self, trip, key, seconds, now):
        k = (trip.id, key)
        self.dwell.setdefault(k, now)
        return now - self.dwell[k] >= seconds
