"""Role based access (FDS 3.2). Used by the web portal views."""
from functools import wraps

from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def role_required(role):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            user = request.user
            if not user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if user.role != role:
                raise PermissionDenied("This page is not available for your account type.")
            if role == "driver":
                from apps.fleet.services import apply_due_blocks, driver_block_reason

                apply_due_blocks()
                reason = driver_block_reason(user)
                if reason:
                    logout(request)
                    messages.error(request, reason)
                    return redirect("accounts:login")
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


customer_required = role_required("customer")
driver_required = role_required("driver")
admin_required = role_required("admin")
