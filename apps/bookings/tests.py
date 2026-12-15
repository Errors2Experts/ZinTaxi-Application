from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.bookings import services
from apps.bookings.models import AssignmentLog, Booking
from apps.fleet.models import DriverProfile, Vehicle, WrongVehicleEvent
from apps.fleet.services import apply_due_blocks, unblock_driver
from apps.pricing.engine import calculate_fare
from apps.pricing.models import CityBoundary, FareRule, SiteSettings

User = get_user_model()
C = (10.3673, 77.9803)


def mk_driver(n, lat, lng, vehicle=None, status="available"):
    u = User.objects.create_user(f"d{n}", password="x", role="driver", first_name=f"Drv{n}", phone=f"9{n:09d}")
    return DriverProfile.objects.create(user=u, vehicle=vehicle, status=status, last_lat=lat, last_lng=lng,
                                        last_location_at=timezone.now(), upi_id=f"d{n}@upi")


@override_settings(ROUTING_PROVIDER="haversine")
class Base(TestCase):
    def setUp(self):
        CityBoundary.load()
        SiteSettings.load()
        for t, v in {"local": dict(per_km_inside=23, per_km_outside=13, min_fare=100, waiting_rate_per_hour=100, free_waiting_minutes=0),
                     "one_way": dict(per_km_inside=23, per_km_outside=13), "round_trip": dict(per_km_inside=23, per_km_outside=13, charge_return_distance=True)}.items():
            FareRule.objects.update_or_create(trip_type=t, defaults=v)
        self.admin = User.objects.create_user("adm", password="x", role="admin")
        self.cust = User.objects.create_user("c1", password="x", role="customer", first_name="Cust", phone="9111111111")
        self.v1 = Vehicle.objects.create(registration_number="TN57AA0001")
        self.v2 = Vehicle.objects.create(registration_number="TN57AA0002")

    def book(self):
        pickup = dict(address="A", lat=C[0], lng=C[1])
        drop = dict(address="B", lat=C[0] + 0.02, lng=C[1] + 0.02)
        return services.create_booking(self.cust, pickup, drop, "local")


class FareTests(Base):
    def test_city_aware_per_km_and_waiting(self):
        f = calculate_fare("local", 10, 0.6, waiting_minutes=60)
        codes = {i["code"]: i["amount"] for i in f["items"]}
        self.assertEqual(codes["dist_in"], 138.0)   # 6 km x 23
        self.assertEqual(codes["dist_out"], 52.0)   # 4 km x 13
        self.assertEqual(codes["waiting"], 100.0)   # FDS illustration: 1 hour -> Rs 100
        self.assertEqual(f["total"], 290.0)

    def test_minimum_fare_applies_and_round_trip_doubles(self):
        self.assertEqual(calculate_fare("local", 1, 1)["total"], 100.0)
        self.assertEqual(calculate_fare("round_trip", 10, 1)["chargeable_km"], 20.0)

    def test_gst_discount_convenience_itemised(self):
        r = FareRule.for_type("local")
        r.discount_percent, r.gst_percent, r.convenience_fee = 10, 5, 10
        r.save()
        f = calculate_fare("local", 10, 1)
        self.assertEqual(f["subtotal"], 230.0)
        self.assertEqual(f["discount"], 23.0)
        self.assertEqual(f["total"], round((230 - 23 + 10) * 1.05, 2))


class AssignmentTests(Base):
    def test_nearest_driver_is_auto_assigned(self):
        far = mk_driver(1, C[0] + 0.03, C[1], self.v1)
        near = mk_driver(2, C[0] + 0.002, C[1], self.v2)
        b = self.book()
        b.refresh_from_db()
        self.assertEqual(b.status, "auto_assigned")
        self.assertEqual(b.driver, near)
        self.assertTrue(b.customer.notifications.filter(kind="assignment").exists())

    def test_no_driver_goes_to_admin_queue_then_manual(self):
        b = self.book()
        b.refresh_from_db()
        self.assertEqual(b.status, "requested")
        self.assertTrue(AssignmentLog.objects.filter(booking=b, outcome="no_driver").exists())
        d = mk_driver(3, C[0], C[1], self.v1)
        services.manual_assign(b, d, self.admin)
        b.refresh_from_db()
        self.assertEqual((b.status, b.driver), ("assigned", d))

    def test_decline_returns_to_admin_not_auto_retry(self):
        d = mk_driver(4, C[0], C[1], self.v1)
        b = self.book()
        services.driver_decline(b, d)
        b.refresh_from_db()
        self.assertEqual(b.status, "declined")
        self.assertIsNone(b.driver)
        self.assertIn(d.id, b.declined_driver_ids)

    def test_timeout_returns_to_queue(self):
        d = mk_driver(5, C[0], C[1], self.v1)
        b = self.book()
        Booking.objects.filter(pk=b.pk).update(assignment_deadline=timezone.now() - timedelta(seconds=1))
        self.assertEqual(services.expire_stale_assignments(), 1)
        b.refresh_from_db()
        self.assertEqual(b.status, "declined")

    def test_blocked_or_offline_or_busy_not_assigned(self):
        d1 = mk_driver(6, C[0], C[1], self.v1, status="offline")
        d2 = mk_driver(7, C[0], C[1], self.v2); d2.is_blocked = True; d2.save()
        b = self.book(); b.refresh_from_db()
        self.assertEqual(b.status, "requested")

    def test_driver_follows_workflow_order_and_only_own_trips(self):
        d = mk_driver(8, C[0], C[1], self.v1)
        other = mk_driver(9, C[0], C[1], self.v2)
        b = self.book()
        with self.assertRaises(PermissionDenied):
            services.driver_accept(b, other)            # FR-D-03
        services.driver_accept(b, d)
        with self.assertRaises(ValidationError):
            services.advance_status(b, d.user, "started")  # cannot skip steps
        for expected in ["on_the_way", "arrived", "started", "completed"]:
            services.advance_status(b, d.user)
            b.refresh_from_db()
            self.assertEqual(b.status, expected)
        self.assertIsNotNone(b.final_fare)
        d.refresh_from_db()
        self.assertEqual(d.status, "available")


class BlockingTests(Base):
    def test_wrong_vehicle_starts_timer_then_blocks_after_10_days_and_admin_unblocks(self):
        d = mk_driver(10, C[0], C[1], self.v1)
        b = self.book(); b.refresh_from_db()
        services.driver_accept(b, d)
        b.vehicle = self.v2; b.save()                    # drove a vehicle not associated with him
        for _ in range(4):
            services.advance_status(b, d.user)
        ev = WrongVehicleEvent.objects.get(driver=d)
        self.assertEqual(apply_due_blocks(), 0)
        ev.block_at = timezone.now() - timedelta(minutes=1); ev.save()
        self.assertEqual(apply_due_blocks(), 1)
        d.refresh_from_db()
        self.assertTrue(d.is_blocked)
        unblock_driver(d)
        d.refresh_from_db()
        self.assertFalse(d.is_blocked)
        self.assertEqual(apply_due_blocks(), 0)           # old event does not re-block

    def test_blocked_driver_cannot_login_via_web_or_api(self):
        d = mk_driver(11, C[0], C[1], self.v1); d.is_blocked = True; d.save()
        self.assertFalse(self.client.post("/accounts/login/", {"username": d.user.username, "password": "x"}).status_code == 302)
        api = APIClient(); api.force_authenticate(d.user)
        self.assertEqual(api.get("/api/v1/driver/me/").status_code, 403)

    def test_max_two_drivers_per_vehicle(self):
        mk_driver(12, C[0], C[1], self.v1); mk_driver(13, C[0], C[1], self.v1)
        u = User.objects.create_user("d14", password="x", role="driver")
        p = DriverProfile(user=u, vehicle=self.v1)
        with self.assertRaises(ValidationError):
            p.clean()


class LocationAndAccessTests(Base):
    def test_inside_outside_city_status(self):
        d = mk_driver(15, C[0], C[1], self.v1)
        services.record_location(d, C[0], C[1])
        d.refresh_from_db(); self.assertTrue(d.is_inside_city)
        services.record_location(d, C[0] + 0.5, C[1])
        d.refresh_from_db(); self.assertFalse(d.is_inside_city)

    def test_roles_are_enforced_in_api(self):
        api = APIClient(); api.force_authenticate(self.cust)
        self.assertEqual(api.get("/api/v1/admin/live/").status_code, 403)
        self.assertEqual(api.get("/api/v1/driver/me/").status_code, 403)
        mk_driver(16, C[0], C[1], self.v1)
        r = api.post("/api/v1/bookings/", {"trip_type": "local", "pickup": {"address": "A", "lat": C[0], "lng": C[1]},
                                           "drop": {"address": "B", "lat": C[0] + .02, "lng": C[1] + .02}}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["status"], "auto_assigned")
        t = api.get(f"/api/v1/bookings/{r.json()['id']}/track/").json()
        self.assertIsNotNone(t["driver_position"])

    def test_customer_cannot_cancel_unless_enabled(self):
        b = self.book()
        with self.assertRaises(PermissionDenied):
            services.cancel_booking(b, self.cust)
        s = SiteSettings.load(); s.allow_customer_cancel = True; s.save()
        services.cancel_booking(b, self.cust)
        b.refresh_from_db(); self.assertEqual(b.status, "cancelled")
