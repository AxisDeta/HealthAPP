import json
import logging
import re
from html import escape
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings

logger = logging.getLogger(__name__)

RESEND_API_URL = "https://api.resend.com/emails"


def _sanitize_resend_detail(value):
    value = re.sub(
        r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b",
        "[redacted email]",
        value,
    )
    value = re.sub(r"\bre_[A-Za-z0-9_-]+\b", "[redacted key]", value)
    return " ".join(value.split())[:300]


def _resend_error_details(error):
    try:
        body = error.read(4096).decode("utf-8", errors="replace").strip()
    except OSError:
        body = ""

    if not body:
        headers = getattr(error, "headers", None) or {}
        content_type = headers.get("Content-Type", "unknown")
        return f"empty response body (content-type: {content_type})"
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return _sanitize_resend_detail(body) or "provider supplied no readable error details"
    if not isinstance(payload, dict):
        return _sanitize_resend_detail(body) or "provider supplied no readable error details"
    details = payload.get("error", payload)
    if isinstance(details, str):
        return _sanitize_resend_detail(details) or "provider supplied no readable error details"
    if not isinstance(details, dict):
        return _sanitize_resend_detail(body) or "provider supplied no readable error details"

    code = details.get("name") or details.get("code") or details.get("type")
    message = details.get("message")
    parts = [str(code)] if isinstance(code, str) else []
    if isinstance(message, str):
        parts.append(_sanitize_resend_detail(message))
    return ": ".join(parts) or _sanitize_resend_detail(body) or "provider supplied no readable error details"


def send_verification_email(user, verification_url):
    api_key = getattr(settings, "RESEND_API_KEY", "").strip()
    from_email = getattr(settings, "FROM_EMAIL", "").strip()
    if not api_key or not from_email:
        logger.error(
            "Email verification was not sent: Resend API key or sender is not configured."
        )
        return False

    name = user.first_name or "there"
    subject = f"Verify your {settings.BRAND_NAME} email address"
    text_body = (
        f"Hello {name},\n\n"
        f"Verify your email address to activate your {settings.BRAND_NAME} account:\n\n"
        f"{verification_url}\n\n"
        "If you did not create this account, you can ignore this email."
    )
    html_body = (
        f"<p>Hello {escape(name)},</p>"
        f"<p>Verify your email address to activate your {escape(settings.BRAND_NAME)} account.</p>"
        f'<p><a href="{escape(verification_url, quote=True)}">Verify email address</a></p>'
        "<p>If you did not create this account, you can ignore this email.</p>"
    )
    payload = json.dumps(
        {
            "from": from_email,
            "to": [user.email],
            "subject": subject,
            "text": text_body,
            "html": html_body,
        }
    ).encode("utf-8")
    request = Request(
        RESEND_API_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "ChiaHomecare/1.0",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=15) as response:
            if response.status not in {200, 201}:
                logger.error(
                    "Resend returned HTTP %s while sending an email verification link.",
                    response.status,
                )
                return False
    except HTTPError as exc:
        headers = getattr(exc, "headers", None) or {}
        request_id = (
            headers.get("x-resend-id")
            or headers.get("x-request-id")
            or "unavailable"
        )
        logger.error(
            "Resend rejected an email verification request with HTTP %s (%s; request id: %s).",
            exc.code,
            _resend_error_details(exc),
            request_id,
        )
        return False
    except (URLError, TimeoutError) as exc:
        logger.error(
            "Could not reach Resend to send an email verification link: %s.",
            type(exc).__name__,
        )
        return False

    return True
