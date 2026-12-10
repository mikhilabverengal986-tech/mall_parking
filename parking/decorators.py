from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from .models import UserProfile


def get_user_role(user) -> str | None:
    """Return the UserProfile role for an authenticated user, or None if missing."""
    if not user.is_authenticated:
        return None
    return (
        UserProfile.objects.filter(user=user)
        .values_list('role', flat=True)
        .first()
    )


def admin_required(view_func):
    """Restrict view access to authenticated Mall Management (ADMIN) users."""

    @login_required
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        role = get_user_role(request.user)
        if role != UserProfile.Role.ADMIN and not request.user.is_superuser:
            raise PermissionDenied('Mall Management (ADMIN) access is required.')
        return view_func(request, *args, **kwargs)

    return _wrapped_view


def security_required(view_func):
    """Restrict view access to authenticated Security Staff or Admin users."""

    @login_required
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        role = get_user_role(request.user)
        allowed_roles = {UserProfile.Role.SECURITY, UserProfile.Role.ADMIN}
        if role not in allowed_roles and not request.user.is_superuser:
            return render(request, 'parking/access_denied.html', status=403)
        return view_func(request, *args, **kwargs)

    return _wrapped_view
