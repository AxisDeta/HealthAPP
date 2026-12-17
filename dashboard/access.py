from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import OperationalError, ProgrammingError
from django.shortcuts import redirect


def _normalized_email(user) -> str:
    if not user or not getattr(user, "is_authenticated", False):
        return ""
    return (getattr(user, "email", "") or "").strip().lower()


def _db_access_emails(role: str) -> set[str]:
    from .models import CaregiverAccess

    try:
        return {
            e.strip().lower()
            for e in CaregiverAccess.objects.filter(role=role, is_active=True).values_list(
                "email", flat=True
            )
            if e
        }
    except (OperationalError, ProgrammingError):
        return set()


def _all_admin_emails() -> set[str]:
    env_admins = {
        e.strip().lower() for e in getattr(settings, "ADMIN_EMAILS", []) if e.strip()
    }
    return env_admins | _db_access_emails("admin")


def _all_caregiver_emails() -> set[str]:
    env_caregivers = {
        e.strip().lower()
        for e in getattr(settings, "CAREGIVER_EMAILS", [])
        if e.strip()
    }
    return env_caregivers | _db_access_emails("caregiver")


def is_env_admin(user) -> bool:
    """Super Admin access controlled by ADMIN_EMAILS in .env or CaregiverAccess in Django Admin."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    email = _normalized_email(user)
    return bool(user.is_superuser or (email and email in _all_admin_emails()))


def is_env_caregiver(user) -> bool:
    """Caregiver / Nurse workspace access controlled by CAREGIVER_EMAILS in .env or Django Admin."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    email = _normalized_email(user)
    return bool(email and email in _all_caregiver_emails())


def is_workspace_user(user) -> bool:
    """True for Super Admins and Caregivers/Nurses configured in .env or Django Admin."""
    return is_env_admin(user) or is_env_caregiver(user)


def sync_env_access(user) -> None:
    """
    Synchronize is_superuser / is_staff flags from .env and Django Admin CaregiverAccess.
    """
    if not user or not getattr(user, "email", ""):
        return
    email = user.email.strip().lower()
    admin_emails = _all_admin_emails()
    caregiver_emails = _all_caregiver_emails()

    changed = False
    if email in admin_emails:
        if not user.is_superuser:
            user.is_superuser = True
            changed = True
        if not user.is_staff:
            user.is_staff = True
            changed = True
    elif email in caregiver_emails:
        if not user.is_staff:
            user.is_staff = True
            changed = True

    if changed:
        user.save(update_fields=["is_superuser", "is_staff"])


def workspace_required(view_func):
    """Restrict Caregiver/Admin workspace views to .env or Admin-authorized emails."""

    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        sync_env_access(request.user)
        if not is_workspace_user(request.user):
            messages.info(
                request,
                "That area is reserved for Chia Homecare caregivers and administrators.",
            )
            return redirect("dashboard:client_portal")
        return view_func(request, *args, **kwargs)

    return _wrapped
