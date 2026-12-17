from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.templatetags.static import static
from django.utils import timezone
from django.utils.html import format_html

from .access import is_env_admin, is_env_caregiver, sync_env_access
from .models import (
    Appointment,
    CaregiverAccess,
    EmailVerification,
    LegalConsentLog,
    Patient,
    SiteMedia,
    SocialLink,
    Testimonial,
)

User = get_user_model()

admin.site.site_header = "Chia Homecare — Super Admin"
admin.site.site_title = "Chia Homecare Admin"
admin.site.index_title = "Super Admin Control Center"


# ─── Users ────────────────────────────────────────────────────────────────────

try:
    admin.site.unregister(User)
except admin.sites.NotRegistered:
    pass


@admin.register(User)
class ChiaUserAdmin(BaseUserAdmin):
    list_display = (
        "email",
        "first_name",
        "last_name",
        "access_role",
        "email_verified_badge",
        "is_active",
        "date_joined",
    )
    list_filter = ("is_superuser", "is_staff", "is_active", "date_joined")
    search_fields = ("email", "username", "first_name", "last_name")
    ordering = ("-date_joined",)
    actions = ("activate_users", "deactivate_users", "verify_user_emails")

    @admin.display(description="Access Level")
    def access_role(self, obj):
        if is_env_admin(obj):
            return "Super Admin"
        if is_env_caregiver(obj):
            return "Caregiver / Provider"
        return "Client"

    @admin.display(boolean=True, description="Email Verified")
    def email_verified_badge(self, obj):
        ev = getattr(obj, "email_verification", None)
        return bool(ev and ev.is_verified)

    @admin.action(description="Activate selected users")
    def activate_users(self, request, queryset):
        updated = queryset.update(is_active=True)
        self.message_user(request, f"Activated {updated} user(s).")

    @admin.action(description="Deactivate selected users")
    def deactivate_users(self, request, queryset):
        updated = queryset.update(is_active=False)
        self.message_user(request, f"Deactivated {updated} user(s).")

    @admin.action(description="Mark selected users' emails as verified")
    def verify_user_emails(self, request, queryset):
        now = timezone.now()
        count = 0
        for user in queryset:
            ev, _ = EmailVerification.objects.get_or_create(user=user)
            if not ev.is_verified:
                ev.is_verified = True
                ev.verified_at = now
                ev.save(update_fields=["is_verified", "verified_at"])
                count += 1
        self.message_user(request, f"Verified email for {count} user(s).")


# ─── Healthcare Providers & Admins (replaces .env-only management) ────────────

@admin.register(CaregiverAccess)
class CaregiverAccessAdmin(admin.ModelAdmin):
    list_display = (
        "email",
        "full_name",
        "specialty",
        "role",
        "is_active",
        "account_status",
        "updated_at",
    )
    list_editable = ("role", "is_active")
    list_filter = ("role", "is_active")
    search_fields = ("email", "full_name", "specialty")

    @admin.display(description="User Account")
    def account_status(self, obj):
        user = User.objects.filter(email__iexact=obj.email).first()
        if not user:
            return "Not signed up yet (will auto-grant on sign-up)"
        return "Active" if user.is_active else "Inactive"

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        user = User.objects.filter(email__iexact=obj.email).first()
        if user:
            sync_env_access(user)


# ─── Patients & Appointments ──────────────────────────────────────────────────

class AppointmentInline(admin.TabularInline):
    model = Appointment
    extra = 0
    fields = ("visit_type", "starts_at", "home_address", "status")


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "phone", "location", "appointment_count", "created_at")
    search_fields = ("name", "email", "phone", "location")
    inlines = (AppointmentInline,)

    @admin.display(description="Visits")
    def appointment_count(self, obj):
        return obj.appointments.count()


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ("patient", "visit_type", "starts_at", "home_address", "status", "consent_accepted")
    list_editable = ("status",)
    list_filter = ("status", "visit_type")
    search_fields = ("patient__name", "patient__email", "home_address", "notes")
    actions = ("mark_confirmed", "mark_completed", "mark_pending", "mark_cancelled")

    @admin.action(description="Mark selected appointments as Confirmed")
    def mark_confirmed(self, request, queryset):
        queryset.update(status="Confirmed")

    @admin.action(description="Mark selected appointments as Completed")
    def mark_completed(self, request, queryset):
        queryset.update(status="Completed")

    @admin.action(description="Mark selected appointments as Pending")
    def mark_pending(self, request, queryset):
        queryset.update(status="Pending")

    @admin.action(description="Mark selected appointments as Cancelled")
    def mark_cancelled(self, request, queryset):
        queryset.update(status="Cancelled")


# ─── Reviews & Testimonials ───────────────────────────────────────────────────

@admin.register(Testimonial)
class TestimonialAdmin(admin.ModelAdmin):
    list_display = (
        "author_name",
        "service_used",
        "rating",
        "is_featured",
        "is_published",
        "created_by_admin",
        "created_at",
    )
    list_editable = ("is_featured", "is_published")
    list_filter = ("is_featured", "is_published", "created_by_admin", "rating")
    search_fields = ("author_name", "author_role", "quote")
    actions = ("publish_reviews", "hide_reviews", "feature_reviews")

    @admin.action(description="Publish selected testimonials")
    def publish_reviews(self, request, queryset):
        queryset.update(is_published=True)

    @admin.action(description="Hide selected testimonials")
    def hide_reviews(self, request, queryset):
        queryset.update(is_published=False)

    @admin.action(description="Feature selected testimonials on landing page")
    def feature_reviews(self, request, queryset):
        queryset.update(is_featured=True, is_published=True)


# ─── Site Photos & Logo (with live previews & section guide) ──────────────────

_SITE_MEDIA_META = {
    "logo": {
        "fallback": "images/chia-logo.png",
        "where": "Top navigation bar & dark footer across all public pages and the Care Workspace sidebar.",
    },
    "hero": {
        "fallback": "images/hero-homecare.jpg",
        "where": "Landing page top Hero section (full-width framed photo behind the Contact/Rating overlay).",
    },
    "maternal": {
        "fallback": "images/service-maternal.jpg",
        "where": "Landing page Care Divisions section -> 'Maternal Care Division' tab.",
    },
    "elderly": {
        "fallback": "images/service-elderly.jpg",
        "where": "Landing page Care Divisions section -> 'Elderly & Chronic Care' tab.",
    },
    "recovery": {
        "fallback": "images/service-recovery.jpg",
        "where": "Landing page Care Divisions section -> 'Post-Hospital Recovery' tab.",
    },
}


@admin.register(SiteMedia)
class SiteMediaAdmin(admin.ModelAdmin):
    list_display = (
        "slot",
        "image_preview_thumb",
        "where_it_appears",
        "image_source",
        "updated_at",
    )
    readonly_fields = ("image_preview_large", "where_it_appears", "image_source", "updated_at")
    fields = (
        "slot",
        "where_it_appears",
        "image_source",
        "image_preview_large",
        "image",
        "title",
        "alt_text",
        "updated_at",
    )
    search_fields = ("slot", "title", "alt_text")

    def changelist_view(self, request, extra_context=None):
        # Ensure all 5 slots are visible in admin so the Super Admin sees every image slot & preview.
        for slot_key, slot_label in SiteMedia.SLOT_CHOICES:
            SiteMedia.objects.get_or_create(slot=slot_key, defaults={"title": slot_label})
        return super().changelist_view(request, extra_context=extra_context)

    def _current_url(self, obj):
        if obj and obj.image:
            return obj.image.url
        meta = _SITE_MEDIA_META.get(getattr(obj, "slot", ""), {})
        fallback = meta.get("fallback")
        return static(fallback) if fallback else ""

    @admin.display(description="Current Image")
    def image_preview_thumb(self, obj):
        url = self._current_url(obj)
        if not url:
            return "—"
        return format_html(
            '<img src="{}" alt="{}" style="height:54px; width:88px; object-fit:cover; border-radius:6px; border:1px solid #d6d0c4; background:#f7f1e8;" />',
            url,
            obj.get_slot_display(),
        )

    @admin.display(description="Live Preview (Currently Shown on Site)")
    def image_preview_large(self, obj):
        url = self._current_url(obj)
        if not url:
            return "No image selected yet."
        return format_html(
            '<img src="{}" alt="{}" style="max-height:240px; max-width:420px; object-fit:contain; border-radius:10px; border:1px solid #d6d0c4; background:#f7f1e8; padding:6px;" />',
            url,
            obj.get_slot_display() if obj.pk else "Preview",
        )

    @admin.display(description="Where This Appears")
    def where_it_appears(self, obj):
        meta = _SITE_MEDIA_META.get(getattr(obj, "slot", ""), {})
        return meta.get("where", "Landing page media slot.")

    @admin.display(description="Source")
    def image_source(self, obj):
        return "Custom Upload" if (obj and obj.image) else "Default Built-in Image"


# ─── Social Links, Email Verification & Legal Consent Logs ────────────────────

@admin.register(SocialLink)
class SocialLinkAdmin(admin.ModelAdmin):
    list_display = ("platform", "url", "is_active", "display_order", "updated_at")
    list_editable = ("is_active", "display_order")
    list_filter = ("platform", "is_active")
    search_fields = ("platform", "url")


@admin.register(EmailVerification)
class EmailVerificationAdmin(admin.ModelAdmin):
    list_display = ("user", "is_verified", "verified_at", "created_at")
    list_filter = ("is_verified",)
    search_fields = ("user__email", "user__first_name", "user__last_name")
    actions = ("mark_verified", "mark_unverified")

    @admin.action(description="Mark selected emails as verified")
    def mark_verified(self, request, queryset):
        queryset.update(is_verified=True, verified_at=timezone.now())

    @admin.action(description="Mark selected emails as unverified")
    def mark_unverified(self, request, queryset):
        queryset.update(is_verified=False, verified_at=None)


@admin.register(LegalConsentLog)
class LegalConsentLogAdmin(admin.ModelAdmin):
    list_display = ("email", "consent_type", "policy_version", "ip_address", "accepted_at")
    list_filter = ("consent_type", "policy_version")
    search_fields = ("email",)
    readonly_fields = ("user", "email", "consent_type", "policy_version", "ip_address", "accepted_at")
