from django.conf import settings
from django.db import OperationalError, ProgrammingError
from django.templatetags.static import static

from .access import is_env_admin, is_env_caregiver, is_workspace_user
from .models import SiteMedia, SocialLink

_MEDIA_FALLBACKS = {
    "logo": "images/chia-logo.png",
    "hero": "images/hero-homecare.jpg",
    "maternal": "images/service-maternal.jpg",
    "elderly": "images/service-elderly.jpg",
    "recovery": "images/service-recovery.jpg",
}


def _resolve_site_media():
    urls = {key: static(path) for key, path in _MEDIA_FALLBACKS.items()}
    try:
        for item in SiteMedia.objects.all():
            if item.image and item.slot in urls:
                urls[item.slot] = item.image.url
    except (OperationalError, ProgrammingError):
        pass
    return urls


def _resolve_social_links():
    try:
        return list(SocialLink.objects.filter(is_active=True))
    except (OperationalError, ProgrammingError):
        return []


def chia_context(request):
    user = getattr(request, "user", None)
    return {
        "BRAND_NAME": settings.BRAND_NAME,
        "BRAND_TAGLINE": settings.BRAND_TAGLINE,
        "BRAND_PHONE": settings.BRAND_PHONE,
        "BRAND_PHONE_TEL": settings.BRAND_PHONE_TEL,
        "BRAND_WHATSAPP_NUMBER": settings.BRAND_WHATSAPP_NUMBER,
        "BRAND_EMAIL": settings.BRAND_EMAIL,
        "BRAND_LOCATION": settings.BRAND_LOCATION,
        "LEGAL_POLICY_VERSION": settings.LEGAL_POLICY_VERSION,
        "is_super_admin": is_env_admin(user),
        "is_caregiver": is_env_caregiver(user),
        "can_access_workspace": is_workspace_user(user),
        "site_media": _resolve_site_media(),
        "social_links": _resolve_social_links(),
    }
