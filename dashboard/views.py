import json
import secrets
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.db.models import Avg
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import (
    url_has_allowed_host_and_scheme,
    urlsafe_base64_decode,
    urlsafe_base64_encode,
)
from django.views.decorators.http import require_POST

from .access import is_env_admin, is_workspace_user, sync_env_access, workspace_required
from .forms import (
    AdminTestimonialForm,
    AppointmentStatusForm,
    ClientRegistrationForm,
    ClientTestimonialForm,
    ContactForm,
    EmailLoginForm,
    GoogleClientRegistrationForm,
    HomeCareRequestForm,
)
from .email_service import send_contact_email, send_verification_email
from .models import (
    Appointment,
    EmailVerification,
    LegalConsentLog,
    Patient,
    Testimonial,
)

CHIA_SERVICES = [
    {
        "title": "Physiotherapy",
        "subtitle": "Move Better. Live Fuller.",
        "description": "Pain relief, improved mobility, faster post-operative recovery, and better quality of life in the comfort of home.",
        "accent": "olive",
        "icon": "activity",
    },
    {
        "title": "Occupational Therapy",
        "subtitle": "Greater Independence.",
        "description": "Support with daily activities, home safety assessments, adaptive strategies, and confidence building.",
        "accent": "gold",
        "icon": "hand-heart",
    },
    {
        "title": "Counseling Services",
        "subtitle": "Talk. Heal. Grow.",
        "description": "Compassionate emotional support for life's challenges — tailored for individuals, families, and caregivers.",
        "accent": "clay",
        "icon": "message-circle-heart",
    },
    {
        "title": "Maternal & Child Health",
        "subtitle": "Healthier Beginnings.",
        "description": "Antenatal check-ups, postnatal mother-and-baby care, lactation guidance, and child development monitoring.",
        "accent": "sage",
        "icon": "baby",
    },
    {
        "title": "Nutritional Services",
        "subtitle": "Balanced Living.",
        "description": "Personalised meal planning, post-surgical recovery diets, and specialized chronic disease nutrition.",
        "accent": "gold",
        "icon": "utensils",
    },
    {
        "title": "Family Planning",
        "subtitle": "Informed Decisions.",
        "description": "Confidential reproductive health education, method counseling, and ongoing contraceptive support at home.",
        "accent": "forest",
        "icon": "users",
    },
]

TRUST_PILLARS = [
    {
        "title": "Skilled & Trusted Caregivers",
        "description": "Vetted Kenyan clinicians, nurses, and therapists delivering hospital-grade care at home.",
        "icon": "shield-check",
    },
    {
        "title": "Personalised Care Plans",
        "description": "Every visit is tailored to the patient's recovery goals, home environment, and family rhythm.",
        "icon": "clipboard-list",
    },
    {
        "title": "Ongoing Support & Communication",
        "description": "Clear updates for families and direct coordination via phone or WhatsApp on 0706 023 435.",
        "icon": "phone-call",
    },
    {
        "title": "Caring for Every Stage of Life",
        "description": "From newborns and expectant mothers to post-surgical recovery and dignified elder care.",
        "icon": "heart-handshake",
    },
]


def _client_ip(request):
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def _log_consent(request, email: str, consent_type: str, user=None):
    LegalConsentLog.objects.create(
        user=user if (user and user.is_authenticated) else None,
        email=email.strip().lower(),
        consent_type=consent_type,
        policy_version=settings.LEGAL_POLICY_VERSION,
        ip_address=_client_ip(request),
    )


def _create_homecare_request(request, form: HomeCareRequestForm):
    data = form.cleaned_data
    email = data["email"].strip().lower()
    patient, created = Patient.objects.get_or_create(
        email=email,
        defaults={
            "user": request.user if request.user.is_authenticated else None,
            "name": data["name"].strip(),
            "phone": data["phone"].strip(),
            "location": data["location"].strip(),
        },
    )
    if not created:
        changed = False
        if data["name"].strip() and patient.name != data["name"].strip():
            patient.name = data["name"].strip()
            changed = True
        if data["phone"].strip() and patient.phone != data["phone"].strip():
            patient.phone = data["phone"].strip()
            changed = True
        if data["location"].strip() and patient.location != data["location"].strip():
            patient.location = data["location"].strip()
            changed = True
        if request.user.is_authenticated and not patient.user:
            patient.user = request.user
            changed = True
        if changed:
            patient.save()

    appointment = Appointment.objects.create(
        patient=patient,
        starts_at=data["preferred_date"],
        visit_type=data["visit_type"],
        home_address=data["location"].strip(),
        notes=data.get("notes", "").strip(),
        status="Pending",
        consent_accepted=True,
    )
    _log_consent(request, email, "booking", user=request.user)
    return appointment


def _send_email_verification(request, user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    verification_url = request.build_absolute_uri(
        reverse("dashboard:verify_email", args=[uid, token])
    )
    return send_verification_email(user, verification_url)


class GoogleOAuthError(Exception):
    pass


def _google_request_json(url, *, data=None, access_token=None):
    headers = {}
    body = urlencode(data).encode("utf-8") if data is not None else None
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    request = Request(url, data=body, headers=headers)
    try:
        with urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (
        HTTPError,
        URLError,
        TimeoutError,
        UnicodeDecodeError,
        json.JSONDecodeError,
    ) as exc:
        raise GoogleOAuthError("Google authentication could not be completed. Please try again.") from exc
    if not isinstance(payload, dict):
        raise GoogleOAuthError("Google returned an invalid authentication response.")
    return payload


def google_login(request):
    if request.user.is_authenticated:
        sync_env_access(request.user)
        return redirect(
            "dashboard:workspace"
            if is_workspace_user(request.user)
            else "dashboard:client_portal"
        )

    action = request.GET.get("action", "login")
    if action not in {"login", "register"}:
        action = "login"
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        messages.error(request, "Google sign-in is not configured yet.")
        return redirect("dashboard:login")

    state = secrets.token_urlsafe(32)
    request.session["google_oauth_state"] = state
    request.session["google_oauth_action"] = action
    request.session.pop("google_oauth_next", None)
    next_url = request.GET.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        request.session["google_oauth_next"] = next_url

    redirect_uri = settings.GOOGLE_REDIRECT_URI or request.build_absolute_uri(
        reverse("dashboard:google_callback")
    )
    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
    }
    return redirect(f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}")


def google_callback(request):
    if request.user.is_authenticated:
        sync_env_access(request.user)
        return redirect(
            "dashboard:workspace"
            if is_workspace_user(request.user)
            else "dashboard:client_portal"
        )

    state = request.GET.get("state", "")
    expected_state = request.session.pop("google_oauth_state", "")
    action = request.session.pop("google_oauth_action", "login")
    if not state or not expected_state or not secrets.compare_digest(state, expected_state):
        messages.error(request, "Google sign-in security check failed. Please try again.")
        return redirect("dashboard:login")

    if request.GET.get("error"):
        messages.info(request, "Google sign-in was cancelled.")
        return redirect("dashboard:register" if action == "register" else "dashboard:login")

    code = request.GET.get("code")
    if not code:
        messages.error(request, "Google did not return an authorization code. Please try again.")
        return redirect("dashboard:login")

    redirect_uri = settings.GOOGLE_REDIRECT_URI or request.build_absolute_uri(
        reverse("dashboard:google_callback")
    )
    try:
        token_data = _google_request_json(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        access_token = token_data.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise GoogleOAuthError("Google did not return a valid access token.")
        profile = _google_request_json(
            "https://www.googleapis.com/oauth2/v3/userinfo",
            access_token=access_token,
        )
    except GoogleOAuthError as exc:
        messages.error(request, str(exc))
        return redirect("dashboard:login")

    profile_email = profile.get("email")
    if (
        not isinstance(profile_email, str)
        or not profile_email.strip()
        or profile.get("email_verified") is not True
    ):
        messages.error(request, "Google must provide a verified email address to continue.")
        return redirect("dashboard:login")
    email = profile_email.strip().lower()

    User = get_user_model()
    user = User.objects.filter(email__iexact=email).first()
    if user is None:
        if action != "register":
            messages.info(
                request,
                "No account exists for this Google email. Create an account to continue.",
            )
            return redirect("dashboard:register")
        request.session["pending_google_signup"] = {
            "email": email,
            "first_name": profile.get("given_name", "").strip()
            if isinstance(profile.get("given_name"), str)
            else "",
            "last_name": profile.get("family_name", "").strip()
            if isinstance(profile.get("family_name"), str)
            else "",
        }
        return redirect("dashboard:google_register_complete")

    EmailVerification.objects.filter(user=user, is_verified=False).update(
        is_verified=True,
        verified_at=timezone.now(),
    )
    sync_env_access(user)
    login(request, user)
    messages.success(request, f"Welcome back, {user.first_name or user.email}!")
    next_url = request.session.pop("google_oauth_next", "")
    if next_url and url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(next_url)
    return redirect(
        "dashboard:workspace"
        if is_workspace_user(user)
        else "dashboard:client_portal"
    )


def google_register_complete(request):
    pending = request.session.get("pending_google_signup")
    if not pending or request.user.is_authenticated:
        return redirect("dashboard:register")

    initial = {
        "first_name": pending.get("first_name", ""),
        "last_name": pending.get("last_name", ""),
        "location": "Eldoret",
    }
    form = GoogleClientRegistrationForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        User = get_user_model()
        email = pending["email"]
        existing_user = User.objects.filter(email__iexact=email).first()
        if existing_user:
            request.session.pop("pending_google_signup", None)
            EmailVerification.objects.filter(
                user=existing_user, is_verified=False
            ).update(is_verified=True, verified_at=timezone.now())
            sync_env_access(existing_user)
            login(request, existing_user)
            messages.success(
                request,
                f"Welcome back, {existing_user.first_name or existing_user.email}!",
            )
            next_url = request.session.pop("google_oauth_next", "")
            if next_url and url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect(
                "dashboard:workspace"
                if is_workspace_user(existing_user)
                else "dashboard:client_portal"
            )
        username = email
        if User.objects.filter(username__iexact=username).exists():
            base_username = email.split("@", 1)[0][:120] or "client"
            username = base_username
            suffix = 2
            while User.objects.filter(username__iexact=username).exists():
                username = f"{base_username}{suffix}"
                suffix += 1
        user = User(
            username=username,
            email=email,
            first_name=form.cleaned_data["first_name"].strip(),
            last_name=form.cleaned_data["last_name"].strip(),
        )
        user.set_unusable_password()
        user.save()
        EmailVerification.objects.create(
            user=user,
            is_verified=True,
            verified_at=timezone.now(),
        )
        sync_env_access(user)
        patient, _ = Patient.objects.get_or_create(
            email=email,
            defaults={
                "user": user,
                "name": user.get_full_name() or email,
                "phone": form.cleaned_data["phone"].strip(),
                "location": (form.cleaned_data.get("location") or "Eldoret").strip(),
            },
        )
        if patient.user is None:
            patient.user = user
            patient.save(update_fields=["user"])
        _log_consent(request, email, "registration", user=user)
        request.session.pop("pending_google_signup", None)
        login(request, user)
        messages.success(
            request, f"Welcome to {settings.BRAND_NAME}, {user.first_name or email}."
        )
        next_url = request.session.pop("google_oauth_next", "")
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(next_url)
        return redirect(
            "dashboard:workspace"
            if is_workspace_user(user)
            else "dashboard:client_portal"
        )

    return render(
        request,
        "auth/google_register.html",
        {"form": form, "email": pending.get("email", "")},
    )


# ─── Public Marketing & Acquisition Pages ─────────────────────────────────────

def home(request):
    if request.method == "POST":
        booking_form = HomeCareRequestForm(request.POST)
        if booking_form.is_valid():
            _create_homecare_request(request, booking_form)
            messages.success(
                request,
                "Thank you. Your home healthcare request has been received — our care coordinator will reach out shortly via phone or WhatsApp.",
            )
            return redirect("dashboard:home")
    else:
        initial = {}
        if request.user.is_authenticated:
            profile = getattr(request.user, "patient_profile", None)
            initial = {
                "name": request.user.get_full_name() or request.user.email,
                "email": request.user.email,
                "phone": profile.phone if profile else "",
                "location": profile.location if profile else "Eldoret",
            }
        booking_form = HomeCareRequestForm(initial=initial)

    featured_reviews = Testimonial.objects.filter(is_published=True)[:6]
    stats_agg = Testimonial.objects.filter(is_published=True).aggregate(
        avg=Avg("rating")
    )
    avg_rating = round(stats_agg["avg"] or 5.0, 1)
    review_count = Testimonial.objects.filter(is_published=True).count()

    return render(
        request,
        "public/home.html",
        {
            "services": CHIA_SERVICES,
            "pillars": TRUST_PILLARS,
            "testimonials": featured_reviews,
            "avg_rating": avg_rating,
            "review_count": review_count,
            "booking_form": booking_form,
        },
    )


def reviews(request):
    if request.method == "POST":
        form = ClientTestimonialForm(request.POST)
        if form.is_valid():
            testimonial = form.save(commit=False)
            if request.user.is_authenticated:
                testimonial.user = request.user
            testimonial.is_published = True
            testimonial.created_by_admin = is_env_admin(request.user)
            testimonial.save()
            email = (
                request.user.email
                if request.user.is_authenticated
                else settings.BRAND_EMAIL
            )
            _log_consent(request, email, "review", user=request.user)
            messages.success(
                request,
                "Thank you for sharing your experience with Chia Homecare.",
            )
            return redirect("dashboard:reviews")
    else:
        initial = {}
        if request.user.is_authenticated:
            initial["author_name"] = request.user.get_full_name() or ""
        form = ClientTestimonialForm(initial=initial)

    published_reviews = Testimonial.objects.filter(is_published=True)
    stats_agg = published_reviews.aggregate(avg=Avg("rating"))
    avg_rating = round(stats_agg["avg"] or 5.0, 1)

    return render(
        request,
        "public/reviews.html",
        {
            "testimonials": published_reviews,
            "form": form,
            "avg_rating": avg_rating,
            "review_count": published_reviews.count(),
        },
    )


def privacy_policy(request):
    return render(request, "legal/privacy_policy.html")


def terms_of_service(request):
    return render(request, "legal/terms_of_service.html")


def contact_view(request):
    """Public contact form (mirrors EduAI's contact_page with AJAX + email delivery)."""
    from django.http import JsonResponse

    is_ajax = (
        request.headers.get("x-requested-with") == "XMLHttpRequest"
        or "application/json" in request.headers.get("Accept", "")
    )
    if request.method == "POST":
        form = ContactForm(request.POST)
        if form.is_valid():
            name = form.cleaned_data["name"].strip()
            email = form.cleaned_data["email"].strip()
            message = form.cleaned_data["message"].strip()
            sent = send_contact_email(name, email, message)
            if sent:
                _log_consent(request, email, "booking", user=request.user)
                msg = "Your message has been sent. Our care team will follow up by email."
                if is_ajax:
                    return JsonResponse({"success": True, "message": msg})
                messages.success(request, msg)
                next_url = request.POST.get("next", "")
                if next_url and next_url.startswith("/"):
                    return redirect(next_url)
                return redirect("dashboard:contact")
            err = "We could not send your message right now. Please call or chat on WhatsApp instead."
            if is_ajax:
                return JsonResponse({"success": False, "error": err}, status=500)
            messages.error(request, err)
        elif is_ajax:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Please fill in all fields and accept the contact consent.",
                },
                status=400,
            )
    else:
        initial = {}
        if request.user.is_authenticated:
            initial = {
                "name": request.user.get_full_name() or "",
                "email": request.user.email,
            }
        form = ContactForm(initial=initial)

    return render(request, "public/contact.html", {"form": form})


# ─── Single-Party Auth + .env Email Access Control ────────────────────────────

def register_view(request):
    if request.user.is_authenticated:
        sync_env_access(request.user)
        return redirect(
            "dashboard:workspace"
            if is_workspace_user(request.user)
            else "dashboard:client_portal"
        )

    if request.method == "POST":
        form = ClientRegistrationForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                user = form.save()
                EmailVerification.objects.create(user=user)
                Patient.objects.get_or_create(
                    email=user.email,
                    defaults={
                        "user": user,
                        "name": user.get_full_name() or user.email,
                        "phone": form.cleaned_data["phone"].strip(),
                        "location": (
                            form.cleaned_data.get("location") or "Eldoret"
                        ).strip(),
                    },
                )
                _log_consent(request, user.email, "registration", user=user)
            request.session["pending_verification_email"] = user.email
            if _send_email_verification(request, user):
                messages.success(
                    request,
                    "Account created. Check your email for the verification link before signing in.",
                )
            else:
                messages.error(
                    request,
                    "Your account was created, but we couldn't send the verification email. You can request another link below.",
                )
            return redirect("dashboard:verify_email_pending")
    else:
        form = ClientRegistrationForm()

    return render(request, "auth/register.html", {"form": form})


def login_view(request):
    if request.user.is_authenticated:
        sync_env_access(request.user)
        return redirect(
            "dashboard:workspace"
            if is_workspace_user(request.user)
            else "dashboard:client_portal"
        )

    if request.method == "POST":
        form = EmailLoginForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            verification = EmailVerification.objects.filter(user=user).first()
            if verification and not verification.is_verified:
                request.session["pending_verification_email"] = user.email
                messages.warning(
                    request,
                    "Please verify your email before signing in. You can resend the verification link below.",
                )
                return redirect("dashboard:verify_email_pending")
            sync_env_access(user)
            login(request, user)
            next_url = request.GET.get("next") or request.POST.get("next")
            if next_url and next_url.startswith("/"):
                return redirect(next_url)
            if is_workspace_user(user):
                return redirect("dashboard:workspace")
            return redirect("dashboard:client_portal")
    else:
        form = EmailLoginForm(request)

    return render(
        request,
        "auth/login.html",
        {"form": form, "next": request.GET.get("next", "")},
    )


def verify_email_pending(request):
    return render(
        request,
        "auth/verify_email_pending.html",
        {"email": request.session.get("pending_verification_email", "")},
    )


@require_POST
def resend_email_verification(request):
    email = (
        request.POST.get("email")
        or request.session.get("pending_verification_email")
        or ""
    ).strip().lower()
    verification = (
        EmailVerification.objects.select_related("user")
        .filter(user__email__iexact=email, is_verified=False)
        .first()
    )
    if verification:
        request.session["pending_verification_email"] = verification.user.email
        if _send_email_verification(request, verification.user):
            messages.success(request, "A new verification link has been sent.")
        else:
            messages.error(
                request,
                "We couldn't send the verification email right now. Please try again later.",
            )
    else:
        messages.info(
            request,
            "If that account still needs verification, a new link has been sent.",
        )
    return redirect("dashboard:verify_email_pending")


def verify_email(request, uidb64, token):
    User = get_user_model()
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)))
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    verification = (
        EmailVerification.objects.filter(user=user).first() if user else None
    )
    if (
        not user
        or not verification
        or not default_token_generator.check_token(user, token)
    ):
        messages.error(
            request,
            "That verification link is invalid or has expired. Request a new link.",
        )
        return redirect("dashboard:verify_email_pending")

    if not verification.is_verified:
        verification.is_verified = True
        verification.verified_at = timezone.now()
        verification.save(update_fields=["is_verified", "verified_at"])
        sync_env_access(user)

    request.session.pop("pending_verification_email", None)
    login(request, user)
    messages.success(request, "Your email is verified. Welcome!")
    return redirect(
        "dashboard:workspace"
        if is_workspace_user(user)
        else "dashboard:client_portal"
    )


def logout_view(request):
    logout(request)
    messages.info(request, "You have been signed out safely.")
    return redirect("dashboard:home")


# ─── Client Portal ────────────────────────────────────────────────────────────

@login_required
def client_portal(request):
    sync_env_access(request.user)
    patient = Patient.objects.filter(email__iexact=request.user.email).first()
    if not patient:
        patient = Patient.objects.create(
            user=request.user,
            email=request.user.email,
            name=request.user.get_full_name() or request.user.email,
        )

    if request.method == "POST":
        booking_form = HomeCareRequestForm(request.POST)
        if booking_form.is_valid():
            _create_homecare_request(request, booking_form)
            messages.success(
                request,
                "Your home care visit request has been scheduled for coordinator review.",
            )
            return redirect("dashboard:client_portal")
    else:
        booking_form = HomeCareRequestForm(
            initial={
                "name": patient.name,
                "email": patient.email,
                "phone": patient.phone,
                "location": patient.location or "Eldoret",
            }
        )

    my_appointments = Appointment.objects.filter(patient=patient)
    my_reviews = Testimonial.objects.filter(user=request.user)

    return render(
        request,
        "portal/client_portal.html",
        {
            "patient": patient,
            "appointments": my_appointments,
            "my_reviews": my_reviews,
            "booking_form": booking_form,
        },
    )


# ─── Caregiver & Super Admin Workspace (.env email-controlled) ────────────────

@workspace_required
def workspace(request):
    appointments_qs = Appointment.objects.select_related("patient").all()
    patients_qs = Patient.objects.all()
    reviews_qs = Testimonial.objects.all()

    stats = [
        {"label": "Registered Clients", "value": patients_qs.count(), "note": "Home care profiles"},
        {"label": "Pending Requests", "value": appointments_qs.filter(status="Pending").count(), "note": "Awaiting confirmation"},
        {"label": "Confirmed Visits", "value": appointments_qs.filter(status="Confirmed").count(), "note": "Scheduled home care"},
        {"label": "Published Reviews", "value": reviews_qs.filter(is_published=True).count(), "note": "Client & admin stories"},
    ]

    return render(
        request,
        "dashboard/dashboard.html",
        {
            "active_page": "dashboard",
            "stats": stats,
            "appointments": appointments_qs[:8],
            "patients": patients_qs[:6],
            "recent_reviews": reviews_qs[:4],
        },
    )


@workspace_required
def appointments_list(request):
    status_filter = request.GET.get("status", "").strip()
    qs = Appointment.objects.select_related("patient").all()
    if status_filter:
        qs = qs.filter(status=status_filter)

    return render(
        request,
        "dashboard/list.html",
        {
            "active_page": "appointments",
            "page_title": "Home Care Appointments",
            "page_subtitle": "Review, confirm, and track in-home client visits across Eldoret and beyond.",
            "items": qs,
            "item_type": "appointment",
            "status_filter": status_filter,
        },
    )


@workspace_required
@require_POST
def update_appointment_status(request, pk):
    appointment = get_object_or_404(Appointment, pk=pk)
    form = AppointmentStatusForm(request.POST, instance=appointment)
    if form.is_valid():
        form.save()
        messages.success(
            request,
            f"Updated {appointment.patient.name}'s visit status to {appointment.status}.",
        )
    return redirect(request.META.get("HTTP_REFERER") or "dashboard:appointments")


@workspace_required
def patients_list(request):
    qs = Patient.objects.all()
    return render(
        request,
        "dashboard/list.html",
        {
            "active_page": "patients",
            "page_title": "Clients & Patients",
            "page_subtitle": "Manage client records, home locations, and contact details.",
            "items": qs,
            "item_type": "patient",
        },
    )


@workspace_required
def manage_reviews(request):
    if request.method == "POST":
        form = AdminTestimonialForm(request.POST)
        if form.is_valid():
            t = form.save(commit=False)
            t.user = request.user
            t.created_by_admin = True
            t.consent_to_publish = True
            t.save()
            messages.success(request, f"Testimonial by {t.author_name} added.")
            return redirect("dashboard:manage_reviews")
    else:
        form = AdminTestimonialForm(initial={"is_published": True, "is_featured": True})

    all_reviews = Testimonial.objects.all()
    return render(
        request,
        "dashboard/reviews_manage.html",
        {
            "active_page": "reviews",
            "form": form,
            "reviews": all_reviews,
        },
    )


@workspace_required
@require_POST
def toggle_review_publish(request, pk):
    t = get_object_or_404(Testimonial, pk=pk)
    t.is_published = not t.is_published
    t.save(update_fields=["is_published"])
    messages.success(
        request,
        f"Testimonial by {t.author_name} is now {'published' if t.is_published else 'hidden'}.",
    )
    return redirect("dashboard:manage_reviews")


@workspace_required
@require_POST
def toggle_review_featured(request, pk):
    t = get_object_or_404(Testimonial, pk=pk)
    t.is_featured = not t.is_featured
    t.save(update_fields=["is_featured"])
    messages.success(
        request,
        f"Testimonial by {t.author_name} {'featured' if t.is_featured else 'unfeatured'}.",
    )
    return redirect("dashboard:manage_reviews")


@workspace_required
@require_POST
def delete_review(request, pk):
    t = get_object_or_404(Testimonial, pk=pk)
    name = t.author_name
    t.delete()
    messages.success(request, f"Deleted testimonial by {name}.")
    return redirect("dashboard:manage_reviews")
