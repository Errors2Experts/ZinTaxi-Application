from django.core.exceptions import ValidationError
from django.test import Client

from apps.accounts.models import AdminSession
from apps.bookings import services
from apps.bookings.models import Booking
from apps.fleet.models import DriverProfile
from apps.pricing.models import SiteSettings

from .tests import Base, C, User, mk_driver


class DispatchV5(Base):
    def test_default_radius_is_6km(self):
        self.assertEqual(SiteSettings.load().search_radius_km, 6)

    def test_auto_assign_only_within_6km_and_approved(self):
        far = mk_driver(1, C[0] + 0.1, C[1], vehicle=self.v1)          # ~11 km
        near = mk_driver(2, C[0] + 0.02, C[1], vehicle=self.v2)         # ~2 km
        near.approval_status = DriverProfile.Approval.PENDING
        near.save()
        b = self.book()
        self.assertIsNone(b.driver)                                      # far + unapproved => nobody
        near.approval_status = DriverProfile.Approval.APPROVED
        near.save()
        b2 = self.book()
        self.assertEqual(b2.driver_id, near.pk)
        self.assertNotEqual(b2.driver_id, far.pk)

    def test_manual_mode_does_not_auto_assign(self):
        s = SiteSettings.load(); s.auto_assign_enabled = False; s.save()
        mk_driver(3, C[0] + 0.01, C[1], vehicle=self.v1)
        b = self.book()
        self.assertIsNone(b.driver)
        d = DriverProfile.objects.get()
        d.approval_status = DriverProfile.Approval.PENDING; d.save()
        with self.assertRaises(ValidationError):
            services.manual_assign(b, d, self.admin)


class WaitingPaymentV5(Base):
    def _arrived(self):
        d = mk_driver(4, C[0] + 0.005, C[1], vehicle=self.v1)
        b = self.book()
        services.driver_accept(b, d)
        for _ in range(2):
            services.advance_status(b, d.user)
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.ARRIVED)
        return b, d

    def test_waiting_consent_gates_start(self):
        b, d = self._arrived()
        services.request_waiting(b, d)
        with self.assertRaises(ValidationError):
            services.advance_status(b, d.user)
        services.respond_waiting(b, self.cust, True)
        b.refresh_from_db()
        self.assertEqual(b.wait_status, "accepted")
        services.advance_status(b, d.user)
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.STARTED)

    def test_fee_payment_and_settle(self):
        s = SiteSettings.load(); s.platform_fee_percent = 10; s.save()
        b, d = self._arrived()
        services.advance_status(b, d.user)
        services.complete_trip(b, d.user)
        b.refresh_from_db()
        self.assertEqual(b.fee_status, "due")
        self.assertAlmostEqual(float(b.platform_fee), float(b.final_fare) * 0.10, places=1)
        services.record_payment(b, d, "cod")
        b.refresh_from_db()
        self.assertEqual((b.payment_method, b.payment_status), ("cod", "paid"))
        services.settle_fees(self.admin, driver=d)
        b.refresh_from_db()
        self.assertEqual(b.fee_status, "paid")


class AdminSecurityV5(Base):
    def test_second_admin_login_needs_otp(self):
        User.objects.create_user("adm2", password="x", role="admin", phone="9222222222")
        c1, c2 = Client(), Client()
        r = c1.post("/accounts/login/", {"username": "adm", "password": "x"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(AdminSession.objects.count(), 1)
        c1.get("/manage/")  # registers the live session
        r = c2.post("/accounts/login/", {"username": "adm2", "password": "x"})
        self.assertIn("admin-verify", r["Location"])
        self.assertEqual(c2.get("/manage/").status_code, 302)           # still not signed in
