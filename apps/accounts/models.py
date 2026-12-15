from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """One user table for the three roles in FDS section 3 (Customer, Driver, Admin)."""

    class Role(models.TextChoices):
        CUSTOMER = "customer", "Customer"
        DRIVER = "driver", "Driver"
        ADMIN = "admin", "Admin"

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.CUSTOMER, db_index=True)
    phone = models.CharField(max_length=15, blank=True, db_index=True)
    photo = models.ImageField(upload_to="profiles/", blank=True)

    @property
    def is_customer(self):
        return self.role == self.Role.CUSTOMER

    @property
    def is_driver(self):
        return self.role == self.Role.DRIVER

    @property
    def is_admin_role(self):
        return self.role == self.Role.ADMIN

    @property
    def display_name(self):
        return self.get_full_name() or self.username

    @property
    def initials(self):
        parts = (self.display_name or "?").split()
        return "".join(w[0] for w in parts[:2]).upper()

    @property
    def photo_url(self):
        return self.photo.url if self.photo else ""

    def save(self, *args, **kwargs):
        # Admin role users can always use the management screens.
        if self.role == self.Role.ADMIN and not self.is_staff:
            self.is_staff = True
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.display_name} ({self.get_role_display()})"


class OtpCode(models.Model):
    """One-time password for driver login (sent to the driver's WhatsApp). Only a hash is stored."""

    phone = models.CharField(max_length=15, db_index=True)
    code_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    @staticmethod
    def _hash(phone, code):
        import hashlib

        from django.conf import settings
        return hashlib.sha256(f"{settings.SECRET_KEY}:{phone}:{code}".encode()).hexdigest()

    @classmethod
    def issue(cls, phone):
        """Create a new code (invalidating older ones). Returns (code, None) or (None, reason) when rate-limited."""
        import secrets
        from datetime import timedelta

        from django.utils import timezone
        now = timezone.now()
        if cls.objects.filter(phone=phone, created_at__gte=now - timedelta(hours=1)).count() >= 5:
            return None, "Too many OTP requests. Please try again in an hour."
        recent = cls.objects.filter(phone=phone, created_at__gte=now - timedelta(seconds=25)).exists()
        if recent:
            return None, "Please wait a few seconds before requesting another OTP."
        cls.objects.filter(phone=phone, used=False).update(used=True)
        code = f"{secrets.randbelow(10**6):06d}"
        cls.objects.create(phone=phone, code_hash=cls._hash(phone, code), expires_at=now + timedelta(minutes=5))
        return code, None

    @classmethod
    def verify(cls, phone, code):
        """Returns (ok, message)."""
        import hmac

        from django.utils import timezone
        otp = cls.objects.filter(phone=phone, used=False).first()
        if not otp or otp.expires_at < timezone.now():
            return False, "This OTP has expired. Please request a new one."
        if otp.attempts >= 5:
            otp.used = True
            otp.save(update_fields=["used"])
            return False, "Too many wrong attempts. Please request a new OTP."
        otp.attempts += 1
        if hmac.compare_digest(otp.code_hash, cls._hash(phone, code)):
            otp.used = True
            otp.save(update_fields=["attempts", "used"])
            return True, ""
        otp.save(update_fields=["attempts"])
        return False, "Incorrect OTP. Please check and try again."


class AdminSession(models.Model):
    """Tracks the one live Admin session. A second Admin login needs an OTP and replaces this session."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="admin_sessions")
    session_key = models.CharField(max_length=40, unique=True)
    last_seen = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    device = models.CharField(max_length=160, blank=True)
