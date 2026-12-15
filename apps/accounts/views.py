import re

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .forms import CustomerRegisterForm, LoginForm
from .middleware import other_active_session, register_admin_session
from .models import AdminSession, OtpCode


def _blocked_reason(user):
    if user.role == "driver":
        from apps.fleet.services import apply_due_blocks, driver_block_reason

        apply_due_blocks()
        return driver_block_reason(user)
    return None


def login_view(request):
    if request.user.is_authenticated:
        return redirect("portal:home")
    form = LoginForm(request, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.user
        reason = _blocked_reason(user)
        if reason:  # FR-D-01: a blocked Driver cannot log in
            messages.error(request, reason)
        elif user.role == "admin" and other_active_session(request.session.session_key or ""):
            # Another Admin session is live: send an OTP to the Admin account's WhatsApp/e-mail before letting this device in.
            err = _send_admin_otp(request, user)
            if err:
                messages.error(request, err)
            else:
                request.session["admin_otp_uid"] = user.pk
                request.session["admin_otp_remember"] = bool(request.POST.get("remember"))
                return redirect("accounts:admin_verify")
        else:
            login(request, user)
            if user.role == "admin":
                register_admin_session(request, user)
            if not request.POST.get("remember"):
                request.session.set_expiry(0)  # "Remember me" off: signed out when the browser closes
            return redirect(request.GET.get("next") or "portal:home")
    return render(request, "registration/login.html", {"form": form, "kind": request.GET.get("as", "admin")})


def _send_admin_otp(request, user):
    key = f"A{user.pk}"
    if not (user.phone or user.email):
        return "The Admin account has no WhatsApp number or e-mail for the OTP. Ask the owner to add one."
    code, err = OtpCode.issue(key)
    if err:
        return err
    from apps.bookings.messaging import send_direct
    from apps.pricing.models import SiteSettings

    name = SiteSettings.load().company_name
    send_direct(user, user.phone, f"*{name}* ADMIN SECURITY: someone is signing in to the Admin panel from another device. OTP: *{code}* (valid 5 minutes). If this is not you, do not share it.",
                subject=f"{name} admin sign-in OTP", email=user.email)
    if settings.DEBUG and settings.WHATSAPP_PROVIDER == "console":
        request.session["demo_otp"] = code
    return None


def admin_verify(request):
    uid = request.session.get("admin_otp_uid")
    if not uid:
        return redirect("accounts:login")
    User = get_user_model()
    user = User.objects.filter(pk=uid, role="admin", is_active=True).first()
    if not user:
        return redirect("accounts:login")
    error = ""
    if request.method == "POST":
        code = re.sub(r"\D", "", request.POST.get("code", ""))
        ok, error = OtpCode.verify(f"A{user.pk}", code) if len(code) == 6 else (False, "Enter the 6-digit OTP.")
        if ok:
            remember = request.session.get("admin_otp_remember")
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            register_admin_session(request, user)  # signs the other device out
            if not remember:
                request.session.set_expiry(0)
            messages.success(request, "Verified. The previous Admin session was signed out.")
            return redirect("portal:home")
    masked = (user.phone[:2] + "••••••" + user.phone[-2:]) if user.phone else user.email
    return render(request, "registration/admin_verify.html", {"masked": masked, "error": error, "demo_otp": request.session.get("demo_otp")})


@require_POST
def admin_resend(request):
    uid = request.session.get("admin_otp_uid")
    user = get_user_model().objects.filter(pk=uid, role="admin").first() if uid else None
    if not user:
        return redirect("accounts:login")
    err = _send_admin_otp(request, user)
    messages.error(request, err) if err else messages.success(request, "A new OTP has been sent.")
    return redirect("accounts:admin_verify")


def forgot_view(request):
    return render(request, "registration/forgot.html")


# ----------------------------------------------------------- driver OTP login ---
def _driver_for(phone10):
    User = get_user_model()
    return User.objects.filter(role="driver", is_active=True, phone__endswith=phone10).first()


def _send_otp(request, phone10, user):
    code, err = OtpCode.issue(phone10)
    if err:
        return err
    from apps.bookings.messaging import send_direct
    from apps.pricing.models import SiteSettings
    name = SiteSettings.load().company_name
    send_direct(user, phone10, f"*{name}* - your login OTP is *{code}*. It is valid for 5 minutes. Do not share it with anyone.",
                subject=f"{name} login OTP", email=user.email)
    if settings.DEBUG and settings.WHATSAPP_PROVIDER == "console":
        request.session["demo_otp"] = code  # demo convenience only (never in production)
    return None


def driver_login(request):
    if request.user.is_authenticated:
        return redirect("portal:home")
    error = ""
    if request.method == "POST":
        phone = re.sub(r"\D", "", request.POST.get("phone", ""))[-10:]
        if len(phone) != 10:
            error = "Enter a valid 10-digit mobile number."
        else:
            user = _driver_for(phone)
            if not user:
                error = "This mobile number is not registered as a driver. Please contact the Admin."
            else:
                reason = _blocked_reason(user)
                if reason:
                    error = reason
                else:
                    error = _send_otp(request, phone, user) or ""
                    if not error:
                        request.session["otp_phone"] = phone
                        return redirect("accounts:driver_verify")
    return render(request, "registration/driver_login.html", {"error": error})


def driver_verify(request):
    phone = request.session.get("otp_phone")
    if not phone:
        return redirect("accounts:driver_login")
    error = ""
    if request.method == "POST":
        code = re.sub(r"\D", "", request.POST.get("code", ""))
        ok, error = OtpCode.verify(phone, code) if len(code) == 6 else (False, "Enter the 6-digit OTP.")
        if ok:
            user = _driver_for(phone)
            reason = _blocked_reason(user) if user else "Account not found."
            if reason:
                error = reason
            else:
                login(request, user, backend="apps.accounts.backends.PhoneOrUsernameBackend")
                request.session.pop("otp_phone", None)
                request.session.pop("demo_otp", None)
                return redirect("portal:home")
    return render(request, "registration/driver_verify.html", {"phone": phone, "error": error, "demo_otp": request.session.get("demo_otp")})


@require_POST
def driver_resend(request):
    phone = request.session.get("otp_phone")
    if not phone:
        return redirect("accounts:driver_login")
    user = _driver_for(phone)
    err = _send_otp(request, phone, user) if user else "Account not found."
    if err:
        messages.error(request, err)
    else:
        messages.success(request, "A new OTP has been sent to your WhatsApp.")
    return redirect("accounts:driver_verify")


def driver_edit_number(request):
    request.session.pop("otp_phone", None)
    return redirect("accounts:driver_login")


def register_view(request):
    if request.user.is_authenticated:
        return redirect("portal:home")
    form = CustomerRegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Welcome to Zip Taxi! Your account is ready.")
        return redirect("portal:home")
    return render(request, "registration/register.html", {"form": form})


def logout_view(request):
    if request.user.is_authenticated and request.user.role == "admin" and request.session.session_key:
        AdminSession.objects.filter(session_key=request.session.session_key).delete()
    logout(request)
    return redirect("portal:landing")
