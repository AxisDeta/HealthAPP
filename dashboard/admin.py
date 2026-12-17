from django.contrib import admin

from .models import (
    Appointment,
    LegalConsentLog,
    Patient,
    SiteMedia,
    SocialLink,
    Testimonial,
)


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "phone", "location", "created_at")
    search_fields = ("name", "email", "phone", "location")


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ("patient", "visit_type", "starts_at", "status", "consent_accepted")
    list_filter = ("status", "visit_type")
    search_fields = ("patient__name", "patient__email", "home_address")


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
    list_filter = ("is_featured", "is_published", "created_by_admin", "rating")
    search_fields = ("author_name", "quote")


@admin.register(LegalConsentLog)
class LegalConsentLogAdmin(admin.ModelAdmin):
    list_display = ("email", "consent_type", "policy_version", "accepted_at")
    list_filter = ("consent_type", "policy_version")
    search_fields = ("email",)


@admin.register(SiteMedia)
class SiteMediaAdmin(admin.ModelAdmin):
    list_display = ("slot", "title", "updated_at")
    search_fields = ("slot", "title")


@admin.register(SocialLink)
class SocialLinkAdmin(admin.ModelAdmin):
    list_display = ("platform", "url", "is_active", "display_order", "updated_at")
    list_editable = ("is_active", "display_order")
    list_filter = ("platform", "is_active")
    search_fields = ("platform", "url")
