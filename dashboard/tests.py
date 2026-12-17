import json
from io import BytesIO
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.contrib.auth.password_validation import validate_password
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from .models import (
    Appointment,
    EmailVerification,
    LegalConsentLog,
    Patient,
    Testimonial,
)
from .password_validators import LetterAndNumberPasswordValidator
from .email_service import send_verification_email

User = get_user_model()


@override_settings(
    ADMIN_EMAILS=["chiahomecare@gmail.com"],
    CAREGIVER_EMAILS=["nurse@chiahomecare.co.ke"],
)
class ChiaHomecareFlowTests(TestCase):
    def verify_email_for_user(self, user):
        uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        return self.client.get(
            reverse("dashboard:verify_email", args=[uidb64, token])
        )

    def test_public_pages_render(self):
        for url_name in [
            "dashboard:home",
            "dashboard:reviews",
            "dashboard:privacy_policy",
            "dashboard:terms_of_service",
            "dashboard:register",
            "dashboard:login",
            "dashboard:verify_email_pending",
        ]:
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 200, f"Failed on {url_name}")
        self.assertContains(resp, "Check your inbox")

    def test_client_signup_requires_terms_and_routes_to_portal(self):
        with patch("dashboard.views.send_verification_email", return_value=True):
            resp = self.client.post(
                reverse("dashboard:register"),
                {
                    "first_name": "Grace",
                    "last_name": "Wanjiku",
                    "email": "grace@example.com",
                    "phone": "0712345678",
                    "location": "Eldoret",
                    "password1": "StrongPass123!",
                    "password2": "StrongPass123!",
                    "agree_to_terms": True,
                },
            )
        self.assertRedirects(resp, reverse("dashboard:verify_email_pending"))
        user = User.objects.get(email="grace@example.com")
        self.assertFalse(user.is_superuser)
        self.assertFalse(user.is_staff)
        self.assertFalse(EmailVerification.objects.get(user=user).is_verified)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertTrue(Patient.objects.filter(email="grace@example.com").exists())
        self.assertTrue(
            LegalConsentLog.objects.filter(
                email="grace@example.com", consent_type="registration"
            ).exists()
        )
        verified = self.verify_email_for_user(user)
        self.assertRedirects(verified, reverse("dashboard:client_portal"))
        self.assertTrue(EmailVerification.objects.get(user=user).is_verified)
        # Regular client cannot access caregiver/admin workspace
        ws_resp = self.client.get(reverse("dashboard:workspace"))
        self.assertRedirects(ws_resp, reverse("dashboard:client_portal"))

    def test_env_admin_email_gets_workspace_access(self):
        with patch("dashboard.views.send_verification_email", return_value=True):
            resp = self.client.post(
                reverse("dashboard:register"),
                {
                    "first_name": "Chia",
                    "last_name": "Admin",
                    "email": "chiahomecare@gmail.com",
                    "phone": "0706023435",
                    "location": "Eldoret",
                    "password1": "StrongPass123!",
                    "password2": "StrongPass123!",
                    "agree_to_terms": True,
                },
            )
        self.assertRedirects(resp, reverse("dashboard:verify_email_pending"))
        user = User.objects.get(email="chiahomecare@gmail.com")
        self.assertFalse(user.is_superuser)
        self.assertRedirects(
            self.verify_email_for_user(user), reverse("dashboard:workspace")
        )
        user.refresh_from_db()
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_staff)

        # Super Admin can add a testimonial in workspace
        rev_resp = self.client.post(
            reverse("dashboard:manage_reviews"),
            {
                "author_name": "Samuel Kiprop",
                "author_role": "Family Caregiver · Eldoret",
                "service_used": "Physiotherapy",
                "rating": 5,
                "quote": "Calm, punctual physiotherapy right at home.",
                "is_published": True,
                "is_featured": True,
            },
        )
        self.assertRedirects(rev_resp, reverse("dashboard:manage_reviews"))
        self.assertTrue(
            Testimonial.objects.filter(
                author_name="Samuel Kiprop", created_by_admin=True
            ).exists()
        )

    def test_home_care_booking_and_client_review(self):
        resp = self.client.post(
            reverse("dashboard:home"),
            {
                "name": "Mercy Chebet",
                "email": "mercy@example.com",
                "phone": "0700111222",
                "location": "Annex, Eldoret",
                "visit_type": "Maternal & Child Health",
                "preferred_date": "2026-12-20T10:00",
                "notes": "Postnatal home check-up",
                "agree_to_terms": True,
            },
        )
        self.assertRedirects(resp, reverse("dashboard:home"))
        self.assertEqual(Appointment.objects.count(), 1)
        self.assertTrue(
            LegalConsentLog.objects.filter(
                email="mercy@example.com", consent_type="booking"
            ).exists()
        )

    def test_password_rules_require_letters_and_numbers(self):
        validator = LetterAndNumberPasswordValidator()
        with self.assertRaises(ValidationError):
            validator.validate("lettersOnly")
        with self.assertRaises(ValidationError):
            validator.validate("12345678")
        validator.validate("ChiaHealth2026!")
        with self.assertRaises(ValidationError):
            validate_password("password123")
        with self.assertRaises(ValidationError):
            validate_password("12345678")

    def test_unverified_password_login_is_redirected_to_verification(self):
        user = User.objects.create_user(
            username="pending@example.com",
            email="pending@example.com",
            password="StrongPass123!",
        )
        EmailVerification.objects.create(user=user)

        response = self.client.post(
            reverse("dashboard:login"),
            {"email": user.email, "password": "StrongPass123!"},
        )

        self.assertRedirects(response, reverse("dashboard:verify_email_pending"))
        self.assertNotIn("_auth_user_id", self.client.session)

    @override_settings(RESEND_API_KEY="test-resend-key", FROM_EMAIL="care@example.com")
    def test_signup_delivery_failure_can_resend_verification(self):
        with patch("dashboard.views.send_verification_email", return_value=False):
            signup = self.client.post(
                reverse("dashboard:register"),
                {
                    "first_name": "Grace",
                    "last_name": "Wanjiku",
                    "email": "retry@example.com",
                    "phone": "0712345678",
                    "location": "Eldoret",
                    "password1": "StrongPass123!",
                    "password2": "StrongPass123!",
                    "agree_to_terms": True,
                },
            )
        self.assertRedirects(signup, reverse("dashboard:verify_email_pending"))

        with patch("dashboard.views.send_verification_email", return_value=True) as send:
            response = self.client.post(
                reverse("dashboard:resend_email_verification"),
                {"email": "retry@example.com"},
            )

        self.assertRedirects(response, reverse("dashboard:verify_email_pending"))
        send.assert_called_once()

    @override_settings(
        RESEND_API_KEY="test-resend-key",
        FROM_EMAIL="care@example.com",
    )
    def test_verification_email_uses_resend_api(self):
        user = User.objects.create_user(
            username="mail@example.com",
            email="mail@example.com",
            password="StrongPass123!",
            first_name="Grace",
        )
        response = MagicMock()
        response.status = 200
        urlopen_context = MagicMock()
        urlopen_context.__enter__.return_value = response
        with patch(
            "dashboard.email_service.urlopen", return_value=urlopen_context
        ) as send:
            sent = send_verification_email(user, "https://example.com/verify/token/")

        self.assertTrue(sent)
        request = send.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer test-resend-key")
        payload = json.loads(request.data)
        self.assertEqual(payload["from"], "care@example.com")
        self.assertEqual(payload["to"], ["mail@example.com"])
        self.assertIn("https://example.com/verify/token/", payload["text"])

    @override_settings(
        RESEND_API_KEY="test-resend-key",
        FROM_EMAIL="care@example.com",
    )
    def test_resend_failure_logs_provider_reason_without_email_addresses(self):
        error_body = json.dumps(
            {
                "name": "validation_error",
                "message": "Sending to blocked@example.com is not permitted.",
            }
        ).encode("utf-8")
        http_error = HTTPError(
            "https://api.resend.com/emails",
            403,
            "Forbidden",
            {},
            BytesIO(error_body),
        )
        user = User.objects.create_user(
            username="mail-error@example.com",
            email="mail-error@example.com",
            password="StrongPass123!",
        )

        with patch("dashboard.email_service.urlopen", side_effect=http_error):
            with self.assertLogs("dashboard.email_service", level="ERROR") as logs:
                sent = send_verification_email(
                    user, "https://example.com/verify/token/"
                )

        self.assertFalse(sent)
        logged_error = " ".join(logs.output)
        self.assertIn("validation_error", logged_error)
        self.assertIn("[redacted email]", logged_error)
        self.assertNotIn("blocked@example.com", logged_error)

    @override_settings(
        RESEND_API_KEY="test-resend-key",
        FROM_EMAIL="care@example.com",
    )
    def test_resend_failure_logs_sanitized_plain_text_details(self):
        http_error = HTTPError(
            "https://api.resend.com/emails",
            403,
            "Forbidden",
            {"Content-Type": "text/plain"},
            BytesIO(b"Recipient blocked@example.com is not permitted."),
        )
        user = User.objects.create_user(
            username="mail-plain@example.com",
            email="mail-plain@example.com",
            password="StrongPass123!",
        )

        with patch("dashboard.email_service.urlopen", side_effect=http_error):
            with self.assertLogs("dashboard.email_service", level="ERROR") as logs:
                sent = send_verification_email(
                    user, "https://example.com/verify/token/"
                )

        self.assertFalse(sent)
        logged_error = " ".join(logs.output)
        self.assertIn("Recipient [redacted email] is not permitted.", logged_error)
        self.assertNotIn("blocked@example.com", logged_error)

    @override_settings(GOOGLE_CLIENT_ID="test-client-id", GOOGLE_CLIENT_SECRET="test-secret")
    def test_google_signup_requires_consent_and_creates_client_profile(self):
        start = self.client.get(
            reverse("dashboard:google_login"), {"action": "register"}
        )
        self.assertEqual(start.status_code, 302)
        state = self.client.session["google_oauth_state"]

        with patch(
            "dashboard.views._google_request_json",
            side_effect=[
                {"access_token": "test-access-token"},
                {
                    "email": "google-client@example.com",
                    "email_verified": True,
                    "given_name": "Amina",
                    "family_name": "Kiptoo",
                },
            ],
        ):
            callback = self.client.get(
                reverse("dashboard:google_callback"),
                {"code": "test-code", "state": state},
            )
        self.assertRedirects(callback, reverse("dashboard:google_register_complete"))

        incomplete = self.client.post(
            reverse("dashboard:google_register_complete"),
            {
                "first_name": "Amina",
                "last_name": "Kiptoo",
                "phone": "0700123456",
                "location": "Eldoret",
            },
        )
        self.assertEqual(incomplete.status_code, 200)
        self.assertFalse(User.objects.filter(email="google-client@example.com").exists())

        completed = self.client.post(
            reverse("dashboard:google_register_complete"),
            {
                "first_name": "Amina",
                "last_name": "Kiptoo",
                "phone": "0700123456",
                "location": "Eldoret",
                "agree_to_terms": True,
            },
        )
        self.assertRedirects(completed, reverse("dashboard:client_portal"))
        user = User.objects.get(email="google-client@example.com")
        self.assertFalse(user.has_usable_password())
        self.assertTrue(EmailVerification.objects.get(user=user).is_verified)
        self.assertTrue(Patient.objects.filter(user=user, phone="0700123456").exists())
        self.assertTrue(
            LegalConsentLog.objects.filter(
                user=user, consent_type="registration"
            ).exists()
        )

    @override_settings(GOOGLE_CLIENT_ID="test-client-id", GOOGLE_CLIENT_SECRET="test-secret")
    def test_google_login_rejects_unverified_email(self):
        self.client.get(reverse("dashboard:google_login"))
        state = self.client.session["google_oauth_state"]
        with patch(
            "dashboard.views._google_request_json",
            side_effect=[
                {"access_token": "test-access-token"},
                {
                    "email": "unverified@example.com",
                    "email_verified": False,
                },
            ],
        ):
            response = self.client.get(
                reverse("dashboard:google_callback"),
                {"code": "test-code", "state": state},
            )

        self.assertRedirects(response, reverse("dashboard:login"))
        self.assertFalse(User.objects.filter(email="unverified@example.com").exists())

    @override_settings(GOOGLE_CLIENT_ID="test-client-id", GOOGLE_CLIENT_SECRET="test-secret")
    def test_google_login_authenticates_existing_user_by_verified_email(self):
        user = User.objects.create_user(
            username="existing-client",
            email="existing@example.com",
            password="StrongPass123!",
            first_name="Existing",
        )
        self.client.get(reverse("dashboard:google_login"))
        state = self.client.session["google_oauth_state"]
        with patch(
            "dashboard.views._google_request_json",
            side_effect=[
                {"access_token": "test-access-token"},
                {
                    "email": "EXISTING@example.com",
                    "email_verified": True,
                },
            ],
        ):
            response = self.client.get(
                reverse("dashboard:google_callback"),
                {"code": "test-code", "state": state},
            )

        self.assertRedirects(response, reverse("dashboard:client_portal"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
        self.assertEqual(User.objects.count(), 1)

    @override_settings(GOOGLE_CLIENT_ID="test-client-id", GOOGLE_CLIENT_SECRET="test-secret")
    def test_google_callback_rejects_invalid_state(self):
        for path in [
            "/accounts/google/callback/",
            "/auth/google/callback/",
        ]:
            response = self.client.get(
                path,
                {"code": "test-code", "state": "forged-state"},
            )
            self.assertRedirects(response, reverse("dashboard:login"))

    def test_footer_renders_social_links_whatsapp_call_and_contact_form(self):
        from .models import SocialLink

        SocialLink.objects.all().delete()
        SocialLink.objects.create(
            platform="facebook",
            url="https://facebook.com/chiahomecare",
            is_active=True,
            display_order=1,
        )
        SocialLink.objects.create(
            platform="tiktok",
            url="https://tiktok.com/@chiahomecare",
            is_active=True,
            display_order=2,
        )
        SocialLink.objects.create(
            platform="instagram",
            url="https://instagram.com/hidden",
            is_active=False,
            display_order=3,
        )

        response = self.client.get(reverse("dashboard:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "https://facebook.com/chiahomecare")
        self.assertContains(response, "#1877F2")
        self.assertContains(response, "https://tiktok.com/@chiahomecare")
        self.assertContains(response, "#25F4EE")
        self.assertNotContains(response, "https://instagram.com/hidden")
        self.assertContains(response, "tel:+254706023435")
        self.assertContains(response, "https://wa.me/254706023435")
        self.assertContains(response, reverse("dashboard:contact"))

    def test_contact_form_ajax_sends_email_via_resend(self):
        with patch("dashboard.views.send_contact_email", return_value=True) as mock_send:
            response = self.client.post(
                reverse("dashboard:contact"),
                {
                    "name": "Jane Doe",
                    "email": "jane@example.com",
                    "message": "Interested in physiotherapy home visits.",
                    "consent": True,
                },
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )
        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(
            response.content,
            {
                "success": True,
                "message": "Your message has been sent. Our care team will follow up by email.",
            },
        )
        mock_send.assert_called_once_with(
            "Jane Doe",
            "jane@example.com",
            "Interested in physiotherapy home visits.",
        )

    def test_admin_caregiver_access_grants_workspace_without_env(self):
        from .models import CaregiverAccess

        CaregiverAccess.objects.create(
            email="nurse.db@example.com",
            full_name="Nurse Faith",
            specialty="Registered Nurse",
            role="caregiver",
            is_active=True,
        )
        nurse = User.objects.create_user(
            username="nurse-db",
            email="nurse.db@example.com",
            password="StrongPass123!",
            first_name="Faith",
        )
        self.client.force_login(nurse)
        ws_resp = self.client.get(reverse("dashboard:workspace"))
        self.assertEqual(ws_resp.status_code, 200)
        nurse.refresh_from_db()
        self.assertTrue(nurse.is_staff)
        self.assertFalse(nurse.is_superuser)

    def test_super_admin_sitemedia_changelist_shows_all_slots_and_previews(self):
        from .models import SiteMedia

        admin_user = User.objects.create_superuser(
            username="superadmin",
            email="superadmin@example.com",
            password="StrongPass123!",
        )
        self.client.force_login(admin_user)
        resp = self.client.get("/admin/dashboard/sitemedia/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(SiteMedia.objects.count(), 5)
        self.assertContains(resp, "hero-homecare.jpg")
        self.assertContains(resp, "Maternal Care Division")
        self.assertContains(resp, "admin_oura.css")

    def test_django_admin_link_visible_only_to_super_admin(self):
        from .models import CaregiverAccess

        CaregiverAccess.objects.create(
            email="caregiver.only@example.com",
            full_name="Caregiver Only",
            role="caregiver",
            is_active=True,
        )
        caregiver = User.objects.create_user(
            username="caregiver-only",
            email="caregiver.only@example.com",
            password="StrongPass123!",
        )
        self.client.force_login(caregiver)
        cg_resp = self.client.get(reverse("dashboard:workspace"))
        self.assertEqual(cg_resp.status_code, 200)
        self.assertNotContains(cg_resp, "/admin/")

        admin_user = User.objects.create_superuser(
            username="super-ws",
            email="super.ws@example.com",
            password="StrongPass123!",
        )
        self.client.force_login(admin_user)
        ad_resp = self.client.get(reverse("dashboard:workspace"))
        self.assertEqual(ad_resp.status_code, 200)
        self.assertContains(ad_resp, "/admin/")
