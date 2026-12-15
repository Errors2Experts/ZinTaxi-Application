"""Real-time channel (WebSocket) for every signed-in screen.

One socket per page. The server pushes
  * new notifications the instant they are created (no refresh, no polling by the browser), and
  * a live "track" frame for the booking the page is watching (?booking=<id>), every second.

The consumer watches the database (cheap indexed queries once a second) instead of relying on an in-process
event bus, so it also works when the simulator / cron / another worker creates the data, and needs no Redis.
"""
import asyncio

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.conf import settings
from django.utils import timezone

from .models import Booking, Notification


def _notif_dict(n):
    return {"id": n.id, "title": n.title, "message": n.message, "kind": n.kind, "booking_id": n.booking_id,
            "at": n.created_at.isoformat()}


class LiveConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            await self.close(code=4401)
            return
        self.user = user
        qs = dict(p.split("=", 1) for p in self.scope.get("query_string", b"").decode().split("&") if "=" in p)
        self.since = int(qs["since"]) if qs.get("since", "").isdigit() else None
        self.booking_id = int(qs["booking"]) if qs.get("booking", "").isdigit() else None
        await self.accept()
        self.task = asyncio.create_task(self.loop())

    async def disconnect(self, code):
        t = getattr(self, "task", None)
        if t:
            t.cancel()

    async def receive_json(self, content, **kw):
        if content.get("type") == "read":
            await self.mark_read(content.get("ids"))
        elif content.get("type") == "watch":
            self.booking_id = content.get("booking")
            self.last_track = None

    # -- data access ---------------------------------------------------
    @database_sync_to_async
    def hello(self):
        qs = Notification.objects.filter(user=self.user)
        last = qs.order_by("-id").values_list("id", flat=True).first() or 0
        return {"type": "hello", "unread": qs.filter(is_read=False).count(), "last_id": last}

    @database_sync_to_async
    def fresh(self, after):
        qs = Notification.objects.filter(user=self.user, id__gt=after).order_by("id")[:20]
        out = [_notif_dict(n) for n in qs]
        unread = Notification.objects.filter(user=self.user, is_read=False).count()
        return out, unread

    @database_sync_to_async
    def mark_read(self, ids):
        qs = Notification.objects.filter(user=self.user, is_read=False)
        if ids:
            qs = qs.filter(id__in=ids)
        qs.update(is_read=True)

    @database_sync_to_async
    def track(self):
        from apps.api.serializers import track_dict
        from . import services
        services.expire_stale_assignments()
        b = Booking.objects.select_related("customer", "driver__user", "vehicle").filter(pk=self.booking_id).first()
        if not b:
            return None
        u = self.user
        if u.role == "customer" and b.customer_id != u.id:
            return None
        if u.role == "driver" and not (b.driver_id and b.driver.user_id == u.id):
            return None
        return track_dict(b)

    # -- the loop --------------------------------------------------------
    async def loop(self):
        interval = max(0.5, float(getattr(settings, "REALTIME_POLL_SECONDS", 1)))
        hello = await self.hello()
        await self.send_json(hello)
        last = hello["last_id"]
        if self.since is not None and self.since < last:
            # catch up only on things that happened very recently; older ones just update the counter
            items, _ = await self.fresh(self.since)
            cutoff = timezone.now().timestamp() - 300
            for n in items:
                if timezone.datetime.fromisoformat(n["at"]).timestamp() >= cutoff:
                    await self.send_json({"type": "notification", **n})
        self.last_track = None
        try:
            while True:
                await asyncio.sleep(interval)
                items, unread = await self.fresh(last)
                for n in items:
                    last = max(last, n["id"])
                    await self.send_json({"type": "notification", "unread": unread, **n})
                if self.booking_id:
                    t = await self.track()
                    if t is not None and t != self.last_track:
                        self.last_track = t
                        await self.send_json({"type": "track", "data": t})
        except asyncio.CancelledError:
            pass
