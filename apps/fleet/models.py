from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

MAX_DRIVERS_PER_VEHICLE = 2  # FR-V-01 / FR-V-02


class Vehicle(models.Model):
    class Type(models.TextChoices):
        HATCHBACK = "hatchback", "Hatchback"
        SEDAN = "sedan", "Sedan"
        SUV = "suv", "SUV"
        VAN = "van", "Van"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        MAINTENANCE = "maintenance", "In maintenance"
        INACTIVE = "inactive", "Inactive"

    registration_number = models.CharField(max_length=20, unique=True)
    vehicle_type = models.CharField(max_length=12, choices=Type.choices, default=Type.SEDAN)
    model_name = models.CharField(max_length=60, blank=True)
    class Fuel(models.TextChoices):
        PETROL = "petrol", "Petrol"
        DIESEL = "diesel", "Diesel"
        CNG = "cng", "CNG"
        ELECTRIC = "electric", "Electric"
        HYBRID = "hybrid", "Hybrid"

    fuel_type = models.CharField(max_length=10, choices=Fuel.choices, default=Fuel.PETROL)
    manufacture_year = models.PositiveSmallIntegerField(null=True, blank=True)
    colour = models.CharField(max_length=30, blank=True)
    seats = models.PositiveSmallIntegerField(default=4)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["registration_number"]

    def __str__(self):
        return f"{self.registration_number} ({self.get_vehicle_type_display()})"

    def save(self, *args, **kwargs):
        self.registration_number = self.registration_number.upper().replace(" ", "")
        super().save(*args, **kwargs)


class DriverProfile(models.Model):
    class Status(models.TextChoices):
        AVAILABLE = "available", "Available"
        BUSY = "busy", "Busy"
        OFFLINE = "offline", "Offline"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="driver_profile")
    vehicle = models.ForeignKey(Vehicle, null=True, blank=True, on_delete=models.SET_NULL, related_name="drivers", help_text="Associated vehicle (max 2 drivers per vehicle).")
    current_vehicle = models.ForeignKey(Vehicle, null=True, blank=True, on_delete=models.SET_NULL, related_name="in_use_by", help_text="Vehicle the Driver says they are using today.")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OFFLINE, db_index=True)

    class Approval(models.TextChoices):
        PENDING = "pending", "Pending approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    approval_status = models.CharField(max_length=10, choices=Approval.choices, default=Approval.APPROVED, db_index=True,
                                       help_text="New applicants start as Pending; only Approved drivers receive rides.")
    applied_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    rejection_reason = models.CharField(max_length=200, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    address = models.CharField(max_length=255, blank=True)
    experience_years = models.PositiveSmallIntegerField(null=True, blank=True)
    emergency_phone = models.CharField(max_length=15, blank=True)

    license_number = models.CharField(max_length=30, blank=True)
    license_expiry = models.DateField(null=True, blank=True)
    upi_id = models.CharField("UPI ID", max_length=60, blank=True)
    upi_qr = models.ImageField("UPI QR image", upload_to="upi_qr/", blank=True)

    last_lat = models.FloatField(null=True, blank=True)
    last_lng = models.FloatField(null=True, blank=True)
    last_heading = models.FloatField(default=0)
    last_speed_kmph = models.FloatField(default=0)
    last_location_at = models.DateTimeField(null=True, blank=True)
    is_inside_city = models.BooleanField(null=True, blank=True)  # FR-V-08, None = unknown

    is_blocked = models.BooleanField(default=False, db_index=True)
    blocked_at = models.DateTimeField(null=True, blank=True)
    blocked_reason = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["user__first_name"]

    def __str__(self):
        return self.user.display_name

    def clean(self):
        if self.vehicle_id:
            others = DriverProfile.objects.filter(vehicle_id=self.vehicle_id).exclude(pk=self.pk).count()
            if others >= MAX_DRIVERS_PER_VEHICLE:
                raise ValidationError(f"Vehicle {self.vehicle} already has {MAX_DRIVERS_PER_VEHICLE} drivers associated.")

    @property
    def is_approved(self):
        return self.approval_status == self.Approval.APPROVED

    @property
    def vehicle_in_use(self):
        return self.current_vehicle or self.vehicle

    @property
    def has_location(self):
        return self.last_lat is not None and self.last_lng is not None

    @property
    def city_label(self):
        return {True: "Inside the City", False: "Outside the City"}.get(self.is_inside_city, "Unknown")

    @property
    def license_days_left(self):
        if not self.license_expiry:
            return None
        return (self.license_expiry - timezone.localdate()).days

    def to_public_dict(self, request=None):
        """Attender details shown to the Customer / Admin (FR-C-09, FR-V-03)."""
        v = self.vehicle_in_use
        photo = self.user.photo_url
        return {
            "id": self.id,
            "name": self.user.display_name,
            "phone": self.user.phone,
            "photo": photo,
            "vehicle": v.registration_number if v else "",
            "vehicle_model": (v.model_name or v.get_vehicle_type_display()) if v else "",
            "fuel": v.get_fuel_type_display() if v else "",
        }


class DriverDocument(models.Model):
    class Type(models.TextChoices):
        LICENCE = "licence", "Driving licence"
        RC = "rc", "Vehicle RC"
        INSURANCE = "insurance", "Insurance"
        PERMIT = "permit", "Taxi permit"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending verification"
        VERIFIED = "verified", "Verified"
        REJECTED = "rejected", "Rejected"

    driver = models.ForeignKey(DriverProfile, on_delete=models.CASCADE, related_name="documents")
    doc_type = models.CharField(max_length=12, choices=Type.choices, default=Type.LICENCE)
    file = models.FileField(upload_to="driver_docs/")
    ocr_text = models.TextField(blank=True)
    doc_number = models.CharField(max_length=40, blank=True, help_text="OCR suggestion - Admin must confirm")
    expiry_date = models.DateField(null=True, blank=True, help_text="OCR suggestion - Admin must confirm")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    remarks = models.CharField(max_length=200, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self):
        return f"{self.get_doc_type_display()} - {self.driver}"


class WrongVehicleEvent(models.Model):
    """FR-V-06: Driver completed a Trip using a Vehicle not associated with them."""

    driver = models.ForeignKey(DriverProfile, on_delete=models.CASCADE, related_name="wrong_vehicle_events")
    booking = models.ForeignKey("bookings.Booking", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    vehicle_used = models.ForeignKey(Vehicle, null=True, on_delete=models.SET_NULL, related_name="+")
    occurred_at = models.DateTimeField(default=timezone.now)
    block_at = models.DateTimeField()
    applied = models.BooleanField(default=False, help_text="ID has been blocked because of this event")
    resolved = models.BooleanField(default=False, help_text="Admin unblocked / cleared this event")

    class Meta:
        ordering = ["-occurred_at"]

    @property
    def days_left(self):
        return max(0, (self.block_at - timezone.now()).days)
