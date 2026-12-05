from rest_framework import permissions
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import UserSession


class SessionJWTAuthentication(JWTAuthentication):
    """JWT whose `sid` claim must still be an active session (logout and session limits revoke it)."""

    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if not UserSession.objects.filter(user=user, sid=validated_token.get("sid")).exists():
            raise AuthenticationFailed("Session ended", code="session_ended")
        return user


class PasswordChanged(permissions.BasePermission):
    message = "Change your temporary password first."

    def has_permission(self, request, view):
        return getattr(view, "allow_before_password_change", False) or not request.user.force_password_change


def roles(*allowed):
    class HasRole(permissions.BasePermission):
        message = "Your role cannot access this."

        def has_permission(self, request, view):
            return bool(request.user) and request.user.role in allowed

    return HasRole


def perms(*allowed):
    """Full permission list for a view/action: signed in, password changed, and one of `allowed` roles."""
    return [permissions.IsAuthenticated, PasswordChanged, roles(*allowed)]
