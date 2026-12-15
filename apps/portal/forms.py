from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from apps.accounts.forms import StyledForm, StyledModelForm
from apps.fleet.models import MAX_DRIVERS_PER_VEHICLE, DriverDocument, DriverProfile, Vehicle
from apps.pricing.models import CityBoundary, FareRule, SiteSettings

User = get_user_model()


class DriverForm(StyledForm):
    """Create / edit a Driver (user + profile) in one screen (FR-A-03)."""

    first_name = forms.CharField(label="Full name", max_length=60)
    phone = forms.RegexField(r"^[0-9+\- ]{8,15}$", label="Mobile number (login)")
    email = forms.EmailField(required=False)
    password = forms.CharField(widget=forms.PasswordInput(render_value=False), required=False, help_text="Leave empty to keep the current password.")
    photo = forms.ImageField(required=False, label="Profile photo", widget=forms.FileInput)
    vehicle = forms.ModelChoiceField(Vehicle.objects.all(), required=False, label="Associated vehicle", help_text="Maximum two drivers per vehicle.")
    license_number = forms.CharField(required=False, max_length=30)
    license_expiry = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    upi_id = forms.CharField(required=False, label="UPI ID", max_length=60)
    upi_qr = forms.ImageField(required=False, label="UPI QR image", widget=forms.FileInput)
    is_active = forms.BooleanField(required=False, initial=True, label="Account active")

    def __init__(self, *a, instance=None, **kw):
        self.instance = instance
        if instance is not None and not kw.get("initial") and not a:
            u = instance.user
            kw["initial"] = dict(
                first_name=u.first_name, phone=u.phone, email=u.email, vehicle=instance.vehicle, license_number=instance.license_number,
                license_expiry=instance.license_expiry, upi_id=instance.upi_id, is_active=u.is_active,
            )
        super().__init__(*a, **kw)
        self._style()

    def clean_phone(self):
        phone = self.cleaned_data["phone"].replace(" ", "")
        qs = User.objects.filter(username=phone)
        if self.instance:
            qs = qs.exclude(pk=self.instance.user_id)
        if qs.exists():
            raise ValidationError("This mobile number is already used.")
        return phone

    def clean(self):
        data = super().clean()
        if not self.instance and not data.get("password"):
            self.add_error("password", "Set a password for the new driver.")
        v = data.get("vehicle")
        if v:
            others = DriverProfile.objects.filter(vehicle=v)
            if self.instance:
                others = others.exclude(pk=self.instance.pk)
            if others.count() >= MAX_DRIVERS_PER_VEHICLE:
                self.add_error("vehicle", f"{v.registration_number} already has {MAX_DRIVERS_PER_VEHICLE} drivers (FR-V-01).")
        return data

    def save(self):
        d = self.cleaned_data
        if self.instance:
            prof, user = self.instance, self.instance.user
        else:
            user = User(role=User.Role.DRIVER)
            prof = DriverProfile(user=user)
        user.username, user.phone = d["phone"], d["phone"]
        user.first_name, user.email, user.is_active = d["first_name"], d["email"], d["is_active"]
        if d.get("photo"):
            user.photo = d["photo"]
        if d.get("password"):
            user.set_password(d["password"])
        user.save()
        prof.user = user
        prof.vehicle = d["vehicle"]
        prof.license_number = d["license_number"]
        prof.license_expiry = d["license_expiry"]
        prof.upi_id = d["upi_id"]
        if d.get("upi_qr"):
            prof.upi_qr = d["upi_qr"]
        prof.save()
        return prof


class VehicleForm(StyledModelForm):
    class Meta:
        model = Vehicle
        fields = ["registration_number", "vehicle_type", "model_name", "fuel_type", "manufacture_year", "colour", "seats", "status"]


class DocumentUploadForm(StyledModelForm):
    class Meta:
        model = DriverDocument
        fields = ["doc_type", "file"]


class DocumentReviewForm(StyledForm):
    doc_number = forms.CharField(required=False, label="Document number", max_length=40)
    expiry_date = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    remarks = forms.CharField(required=False, max_length=200, label="Remarks (shown to driver if rejected)")


class AssignForm(StyledForm):
    driver = forms.ModelChoiceField(DriverProfile.objects.none())
    vehicle = forms.ModelChoiceField(Vehicle.objects.all(), required=False, help_text="Default: the driver's vehicle in use.")

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["driver"].queryset = DriverProfile.objects.filter(is_blocked=False, user__is_active=True, approval_status="approved").select_related("user")
        self._style()


class BookingExtrasForm(StyledForm):
    waiting_minutes = forms.DecimalField(min_value=0, decimal_places=1, max_digits=6, required=False)
    extra_stops = forms.IntegerField(min_value=0, required=False)
    toll = forms.DecimalField(min_value=0, max_digits=8, decimal_places=2, required=False)
    parking = forms.DecimalField(min_value=0, max_digits=8, decimal_places=2, required=False)
    permit = forms.DecimalField(min_value=0, max_digits=8, decimal_places=2, required=False)
    admin_notes = forms.CharField(required=False, max_length=300)


class FareRuleForm(StyledModelForm):
    class Meta:
        model = FareRule
        exclude = ["trip_type"]


class CityForm(StyledModelForm):
    class Meta:
        model = CityBoundary
        fields = ["name", "center_lat", "center_lng", "radius_km", "polygon_json"]
        widgets = {"polygon_json": forms.Textarea(attrs={"rows": 3}), "center_lat": forms.NumberInput(attrs={"step": "any"}), "center_lng": forms.NumberInput(attrs={"step": "any"})}

    def clean_polygon_json(self):
        import json

        v = self.cleaned_data["polygon_json"].strip()
        if v:
            try:
                pts = json.loads(v)
                assert len(pts) >= 3 and all(len(p) == 2 for p in pts)
            except Exception:
                raise ValidationError("Use a JSON list of at least 3 [lat, lng] points.")
        return v


class SiteSettingsForm(StyledModelForm):
    class Meta:
        model = SiteSettings
        fields = "__all__"


class DriverApplyForm(StyledForm):
    """Public 'Drive with Zip Taxi' application. Admin must approve before the driver receives rides."""

    first_name = forms.CharField(label="Full name", max_length=60)
    phone = forms.RegexField(r"^[0-9]{10}$", label="Mobile number (10 digits)", error_messages={"invalid": "Enter a 10-digit mobile number."})
    email = forms.EmailField(required=False)
    date_of_birth = forms.DateField(label="Date of birth", widget=forms.DateInput(attrs={"type": "date"}))
    address = forms.CharField(label="Home address", max_length=255)
    experience_years = forms.IntegerField(label="Driving experience (years)", min_value=0, max_value=60)
    emergency_phone = forms.RegexField(r"^[0-9]{10}$", label="Emergency contact number", required=False)
    photo = forms.ImageField(required=False, label="Your photo", widget=forms.FileInput)
    license_number = forms.CharField(label="Driving licence number", max_length=30)
    license_expiry = forms.DateField(label="Licence expiry date", widget=forms.DateInput(attrs={"type": "date"}))
    upi_id = forms.CharField(required=False, label="UPI ID (to receive payments)", max_length=60)
    # vehicle
    registration_number = forms.CharField(label="Vehicle registration number", max_length=20)
    vehicle_type = forms.ChoiceField(choices=Vehicle.Type.choices, label="Vehicle type")
    model_name = forms.CharField(label="Vehicle make & model", max_length=60, help_text="e.g. Maruti Dzire")
    fuel_type = forms.ChoiceField(choices=Vehicle.Fuel.choices, label="Fuel type")
    manufacture_year = forms.IntegerField(label="Manufacturing year", min_value=1990, max_value=2100)
    colour = forms.CharField(max_length=30, required=False)
    seats = forms.IntegerField(min_value=2, max_value=12, initial=4, label="Passenger seats")
    # documents
    doc_licence = forms.FileField(label="Driving licence (photo / PDF)")
    doc_rc = forms.FileField(label="Vehicle RC (photo / PDF)")
    doc_insurance = forms.FileField(label="Insurance (photo / PDF)", required=False)
    doc_permit = forms.FileField(label="Taxi permit (photo / PDF)", required=False)
    agree = forms.BooleanField(label="I confirm the details are correct and accept the Zip Taxi driver terms (platform fee applies on every trip).")

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._style()

    def clean_phone(self):
        ph = self.cleaned_data["phone"]
        if User.objects.filter(phone__endswith=ph).exists() or User.objects.filter(username=ph).exists():
            raise ValidationError("This mobile number is already registered. Log in as driver instead.")
        return ph

    def clean_registration_number(self):
        r = self.cleaned_data["registration_number"].upper().replace(" ", "")
        if Vehicle.objects.filter(registration_number=r).exists():
            raise ValidationError("This vehicle is already registered with us.")
        return r

    def clean_license_expiry(self):
        from django.utils import timezone

        d = self.cleaned_data["license_expiry"]
        if d < timezone.localdate():
            raise ValidationError("Your licence has expired - please renew it before applying.")
        return d

    def save(self):
        from django.utils import timezone

        d = self.cleaned_data
        user = User(role=User.Role.DRIVER, username=d["phone"], phone=d["phone"], first_name=d["first_name"], email=d["email"])
        user.set_unusable_password()  # drivers sign in with a WhatsApp OTP
        if d.get("photo"):
            user.photo = d["photo"]
        user.save()
        v = Vehicle.objects.create(registration_number=d["registration_number"], vehicle_type=d["vehicle_type"], model_name=d["model_name"],
                                   fuel_type=d["fuel_type"], manufacture_year=d["manufacture_year"], colour=d["colour"], seats=d["seats"])
        prof = DriverProfile.objects.create(
            user=user, vehicle=v, approval_status=DriverProfile.Approval.PENDING, applied_at=timezone.now(),
            license_number=d["license_number"], license_expiry=d["license_expiry"], upi_id=d["upi_id"], date_of_birth=d["date_of_birth"],
            address=d["address"], experience_years=d["experience_years"], emergency_phone=d["emergency_phone"],
        )
        for key, kind in (("doc_licence", "licence"), ("doc_rc", "rc"), ("doc_insurance", "insurance"), ("doc_permit", "permit")):
            f = d.get(key)
            if f:
                doc = DriverDocument.objects.create(driver=prof, doc_type=kind, file=f)
                try:
                    from apps.fleet.ocr import process_document

                    process_document(doc)
                except Exception:
                    pass
        return prof
