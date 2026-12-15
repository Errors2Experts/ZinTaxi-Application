from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q


class PhoneOrUsernameBackend(ModelBackend):
    """Let people sign in with their username, e-mail or mobile number."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        User = get_user_model()
        if username is None:
            username = kwargs.get(User.USERNAME_FIELD)
        if not username or password is None:
            return None
        qs = User.objects.filter(
            Q(username__iexact=username) | Q(phone=username) | Q(email__iexact=username)
        ).order_by("id")
        for user in qs[:3]:
            if user.check_password(password) and self.user_can_authenticate(user):
                return user
        return None
