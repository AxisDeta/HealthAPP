from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect


def _normalized_email(user) -> str:
    if not user or not getattr(user, "is_authenticated", False):
        return ""
    return (getattr(user, "email", "") or "").strip().lower()


def is_env_admin(user) -> bool:
    """Super Admin access controlled by ADMIN_EMAILS in .env (or Django superuser)."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    email = _normalized_email(user)
    admin_emails = [e.strip().lower() for e in getattr(settings, "ADMIN_EMAILS", [])]
    return bool(user.is_superuser or (email and email in admin_emails))


def is_env_caregiver(user) -> bool:
    """Caregiver / Nurse workspace access controlled by CAREGIVER_EMAILS in .env."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    email = _normalized_email(user)
    caregiver_emails = [
        e.strip().lower() for e in getattr(settings, "CAREGIVER_EMAILS", [])
    ]
    return bool(email and email in caregiver_emails)


def is_workspace_user(user) -> bool:
    """True for Super Admins and Caregivers/Nurses configured in .env."""
    return is_env_admin(user) or is_env_caregiver(user)


def sync_env_access(user) -> None:
    """
    Mirror EduAI's promote_if_admin_email pattern:
    Everyone registers through the same single-party sign-up, and .env emails
    determine Super Admin (ADMIN_EMAILS) and Caregiver (CAREGIVER_EMAILS) access.
    """
    if not user or not getattr(user, "email", ""):
        return
    email = user.email.strip().lower()
    admin_emails = [e.strip().lower() for e in getattr(settings, "ADMIN_EMAILS", [])]
    caregiver_emails = [
        e.strip().lower() for e in getattr(settings, "CAREGIVER_EMAILS", [])
    ]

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
    """Restrict Caregiver/Admin workspace views to .env-authorized emails."""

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
