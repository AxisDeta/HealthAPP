from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    # Public Marketing & Acquisition
    path("", views.home, name="home"),
    path("reviews/", views.reviews, name="reviews"),
    path("contact/", views.contact_view, name="contact"),
    path("privacy-policy/", views.privacy_policy, name="privacy_policy"),
    path("terms-of-service/", views.terms_of_service, name="terms_of_service"),
    # Single-party Auth + .env Email Access Control
    path("register/", views.register_view, name="register"),
    path("login/", views.login_view, name="login"),
    path("auth/google/", views.google_login, name="google_login"),
    path("accounts/google/callback/", views.google_callback, name="google_callback"),
    path(
        "auth/google/callback/",
        views.google_callback,
        name="google_callback_legacy",
    ),
    path(
        "auth/google/register/",
        views.google_register_complete,
        name="google_register_complete",
    ),
    path(
        "verify-email/pending/",
        views.verify_email_pending,
        name="verify_email_pending",
    ),
    path(
        "verify-email/resend/",
        views.resend_email_verification,
        name="resend_email_verification",
    ),
    path(
        "verify-email/<uidb64>/<token>/",
        views.verify_email,
        name="verify_email",
    ),
    path("logout/", views.logout_view, name="logout"),
    # Client Portal
    path("portal/", views.client_portal, name="client_portal"),
    # Caregiver & Super Admin Workspace (separate from Django /admin/)
    path("workspace/", views.workspace, name="workspace"),
    path("workspace/appointments/", views.appointments_list, name="appointments"),
    path(
        "workspace/appointments/<int:pk>/status/",
        views.update_appointment_status,
        name="update_appointment_status",
    ),
    path("workspace/patients/", views.patients_list, name="patients"),
    path("workspace/reviews/", views.manage_reviews, name="manage_reviews"),
    path(
        "workspace/reviews/<int:pk>/publish/",
        views.toggle_review_publish,
        name="toggle_review_publish",
    ),
    path(
        "workspace/reviews/<int:pk>/feature/",
        views.toggle_review_featured,
        name="toggle_review_featured",
    ),
    path(
        "workspace/reviews/<int:pk>/delete/",
        views.delete_review,
        name="delete_review",
    ),
]
