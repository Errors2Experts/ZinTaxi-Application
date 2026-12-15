from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone


class Booking(models.Model):
    class Status(models.TextChoices):  # FDS 4.2
        REQUESTED = "requested", "Requested"
        AUTO_ASSIGNED = "auto_assigned", "Auto-assigned"
        ASSIGNED = "assigned", "Assigned"
        ON_THE_WAY = "on_the_way", "On the way"
        ARRIVED = "arrived", "Arrived at pickup"
        STARTED = "started", "Trip started"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"
        DECLINED = "declined", "Declined"

    ACTIVE = ["on_the_way", "arrived", "started"]  # "active trip" starts at On the way
    OPEN = ["auto_assigned", "assigned", "on_the_way", "arrived", "started"]  # a Driver is tied up
    QUEUE = ["requested", "declined"]  # waiting for the Admin
    FLOW = ["assigned", "on_the_way", "arrived", "started", "completed"]

    class TripType(models.TextChoices):
        LOCAL = "local", "Local"
        ONE_WAY = "one_way", "One-way"
        ROUND_TRIP = "round_trip", "Round trip"

    code = models.CharField(max_length=14, unique=True, blank=True)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="bookings")

    pickup_address = models.CharField(max_length=255)
    pickup_lat = models.FloatField()
    pickup_lng = models.FloatField()
    drop_address = models.CharField(max_length=255)
    drop_lat = models.FloatField()
    drop_lng = models.FloatField()
    trip_type = models.CharField(max_length=12, choices=TripType.choices, default=TripType.LOCAL)
    passengers = models.PositiveSmallIntegerField(default=1)
    notes = models.CharField(max_length=300, blank=True)
    pickup_time = models.DateTimeField(null=True, blank=True, help_text="Empty = as soon as possible")

    distance_km = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    duration_min = models.DecimalField(max_digits=7, decimal_places=1, default=0)
    route_geometry = models.JSONField(default=list, blank=True)
    inside_fraction = models.FloatField(default=1)
    estimated_fare = models.DecimalField(max_digits=9, decimal_places=2, default=0)
    fare_breakdown = models.JSONField(default=dict, blank=True)
    final_fare = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True)
    final_breakdown = models.JSONField(default=dict, blank=True)

    status = models.CharField(max_length=14, choices=Status.choices, default=Status.REQUESTED, db_index=True)
    driver = models.ForeignKey("fleet.DriverProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="bookings")
    vehicle = models.ForeignKey("fleet.Vehicle", null=True, blank=True, on_delete=models.SET_NULL, related_name="bookings")
    assignment_mode = models.CharField(max_length=6, blank=True)  # auto | manual
    declined_driver_ids = models.JSONField(default=list, blank=True)
    assignment_deadline = models.DateTimeField(null=True, blank=True)

    waiting_minutes = models.DecimalField(max_digits=6, decimal_places=1, default=Decimal("0"))
    waiting_started_at = models.DateTimeField(null=True, blank=True)
    class Wait(models.TextChoices):
        NONE = "", "None"
        REQUESTED = "requested", "Waiting charge requested"
        ACCEPTED = "accepted", "Accepted by customer"
        DECLINED = "declined", "Declined by customer"

    wait_status = models.CharField(max_length=10, choices=Wait.choices, default=Wait.NONE, blank=True)
    wait_requested_at = models.DateTimeField(null=True, blank=True)

    class Pay(models.TextChoices):
        COD = "cod", "Cash (COD)"
        UPI = "upi", "UPI"

    payment_method = models.CharField(max_length=4, choices=Pay.choices, blank=True)
    payment_status = models.CharField(max_length=8, default="pending")  # pending | paid
    paid_at = models.DateTimeField(null=True, blank=True)
    platform_fee_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    platform_fee = models.DecimalField(max_digits=9, decimal_places=2, default=0)
    driver_earning = models.DecimalField(max_digits=9, decimal_places=2, default=0)
    fee_status = models.CharField(max_length=8, blank=True)  # "" | due | paid
    fee_paid_at = models.DateTimeField(null=True, blank=True)

    toll = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    parking = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    permit = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    extra_stops = models.PositiveSmallIntegerField(default=0)
    admin_notes = models.CharField(max_length=300, blank=True)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    assigned_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.code or f"Booking {self.pk}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.code:
            self.code = f"ZT{self.pk:05d}"
            super().save(update_fields=["code"])

    @property
    def is_active_trip(self):
        return self.status in self.ACTIVE

    @property
    def is_open(self):
        return self.status in self.OPEN

    @property
    def in_admin_queue(self):
        return self.status in self.QUEUE

    @property
    def shown_fare(self):
        return self.final_fare if self.final_fare is not None else self.estimated_fare

    @property
    def shown_breakdown(self):
        return self.final_breakdown or self.fare_breakdown


class TripStatusLog(models.Model):
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="status_log")
    status = models.CharField(max_length=14)
    by_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    note = models.CharField(max_length=200, blank=True)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["at", "id"]


class AssignmentLog(models.Model):
    """Shown on the Admin 'automatic assignment log' screen (FDS section 6)."""

    class Outcome(models.TextChoices):
        AUTO = "auto", "Auto-assigned"
        NO_DRIVER = "no_driver", "No driver available"
        DECLINED = "declined", "Driver declined"
        TIMEOUT = "timeout", "Driver did not respond"
        MANUAL = "manual", "Manually assigned"

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="assignment_log")
    driver = models.ForeignKey("fleet.DriverProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    outcome = models.CharField(max_length=10, choices=Outcome.choices)
    distance_km = models.FloatField(null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-at", "-id"]


class LocationPing(models.Model):
    """History of Driver GPS samples during active trips (FR-R-05)."""

    driver = models.ForeignKey("fleet.DriverProfile", on_delete=models.CASCADE, related_name="pings")
    booking = models.ForeignKey(Booking, null=True, blank=True, on_delete=models.CASCADE, related_name="pings")
    lat = models.FloatField()
    lng = models.FloatField()
    heading = models.FloatField(default=0)
    speed_kmph = models.FloatField(default=0)
    inside_city = models.BooleanField(null=True)
    at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["at", "id"]


class Notification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=120)
    message = models.CharField(max_length=300)
    kind = models.CharField(max_length=20, default="info")
    booking = models.ForeignKey(Booking, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    is_read = models.BooleanField(default=False, db_index=True)
    dedupe_key = models.CharField(max_length=80, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class MessageLog(models.Model):
    """One row per WhatsApp / e-mail attempt, so the Admin can see what was sent and why something failed."""

    class Channel(models.TextChoices):
        WHATSAPP = "whatsapp", "WhatsApp"
        EMAIL = "email", "E-mail"

    class State(models.TextChoices):
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        LOGGED = "logged", "Logged only (no provider configured)"
        SKIPPED = "skipped", "Skipped"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    notification = models.ForeignKey(Notification, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    channel = models.CharField(max_length=10, choices=Channel.choices)
    to = models.CharField(max_length=120, blank=True)
    body = models.TextField(blank=True)
    state = models.CharField(max_length=10, choices=State.choices, default=State.SENT)
    provider = models.CharField(max_length=20, blank=True)
    detail = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
