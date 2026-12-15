from rest_framework.permissions import BasePermission


class _Role(BasePermission):
    role = ""

    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.role == self.role)


class IsCustomer(_Role):
    role = "customer"


class IsAdminRole(_Role):
    role = "admin"


class IsDriver(_Role):
    """Blocked / deactivated Drivers are refused (FR-D-01, FR-V-07)."""

    role = "driver"

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        from apps.fleet.services import apply_due_blocks, driver_block_reason

        apply_due_blocks()
        return driver_block_reason(request.user) is None
