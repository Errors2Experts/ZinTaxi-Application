import asyncio
from unittest import mock

from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.test import TestCase, TransactionTestCase, override_settings

from apps.bookings import messaging
from apps.bookings.models import MessageLog, Notification
from apps.bookings.notify import notify
from apps.pricing.models import SiteSettings

User = get_user_model()


class MessagingTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("c1", password="x", role="customer", phone="9876543210", email="c@example.com")

    def test_phone_normalised_to_international(self):
        self.assertEqual(messaging.normalize_phone("98765 43210"), "919876543210")
        self.assertEqual(messaging.normalize_phone("+91 98765-43210"), "919876543210")
        self.assertEqual(messaging.normalize_phone("09876543210"), "919876543210")

    def test_notification_goes_to_whatsapp_and_email(self):
        notify(self.u, "Driver assigned", "Ravi will pick you up")
        logs = {m.channel: m for m in MessageLog.objects.all()}
        self.assertEqual(set(logs), {"whatsapp", "email"})
        self.assertEqual(logs["whatsapp"].to, "+919876543210")
        self.assertIn("Driver assigned", logs["whatsapp"].body)
        self.assertEqual(logs["email"].to, "c@example.com")

    def test_channels_can_be_switched_off(self):
        s = SiteSettings.load(); s.send_whatsapp = False; s.send_email = False; s.save()
        notify(self.u, "x", "y")
        self.assertEqual(MessageLog.objects.count(), 0)

    @override_settings(WHATSAPP_PROVIDER="meta", META_WA_TOKEN="t", META_WA_PHONE_NUMBER_ID="123")
    def test_meta_payload_and_failure_is_logged_not_raised(self):
        with mock.patch("apps.bookings.messaging.requests.post") as post:
            post.return_value = mock.Mock(status_code=200, text="ok")
            notify(self.u, "Hi", "there")
            args, kw = post.call_args
            self.assertIn("/123/messages", args[0])
            self.assertEqual(kw["json"]["to"], "919876543210")
            self.assertEqual(MessageLog.objects.get(channel="whatsapp").state, "sent")
        with mock.patch("apps.bookings.messaging.requests.post") as post:
            post.return_value = mock.Mock(status_code=401, text="bad token")
            notify(self.u, "Hi2", "there")  # must not raise
            self.assertEqual(MessageLog.objects.filter(channel="whatsapp", state="failed").count(), 1)

    @override_settings(WHATSAPP_PROVIDER="twilio", TWILIO_ACCOUNT_SID="AC1", TWILIO_AUTH_TOKEN="a")
    def test_twilio_payload(self):
        with mock.patch("apps.bookings.messaging.requests.post") as post:
            post.return_value = mock.Mock(status_code=201, text="ok")
            notify(self.u, "Hi", "there")
            self.assertEqual(post.call_args[1]["data"]["To"], "whatsapp:+919876543210")


class LiveSocketTests(TransactionTestCase):
    def test_new_notification_is_pushed_without_refresh_and_old_ones_are_not_repeated(self):
        from config.asgi import application
        u = User.objects.create_user("c2", password="x", role="customer", phone="9000000009")
        notify(u, "Old", "before connect")

        async def run():
            comm = WebsocketCommunicator(application, "/ws/live/?since=999999")
            comm.scope["user"] = u
            ok, _ = await comm.connect()
            self.assertTrue(ok)
            hello = await comm.receive_json_from(timeout=3)
            self.assertEqual(hello["type"], "hello")
            self.assertEqual(hello["unread"], 1)
            self.assertTrue(await comm.receive_nothing(timeout=1.5))  # old notification is NOT replayed
            await sync_to_async(notify)(u, "Driver found", "Ravi is coming")
            msg = await comm.receive_json_from(timeout=4)
            self.assertEqual((msg["type"], msg["title"]), ("notification", "Driver found"))
            self.assertEqual(msg["unread"], 2)
            await comm.disconnect()
        asyncio.run(run())

    def test_anonymous_is_rejected(self):
        from config.asgi import application
        from django.contrib.auth.models import AnonymousUser

        async def run():
            comm = WebsocketCommunicator(application, "/ws/live/")
            comm.scope["user"] = AnonymousUser()
            ok, _ = await comm.connect()
            self.assertFalse(ok)
        asyncio.run(run())
