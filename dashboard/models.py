from django.conf import settings
from django.db import models


SERVICE_CHOICES = [
    ("Physiotherapy", "Physiotherapy — Move Better. Live Fuller."),
    ("Occupational Therapy", "Occupational Therapy — Greater Independence."),
    ("Counseling Services", "Counseling Services — Talk. Heal. Grow."),
    ("Maternal & Child Health", "Maternal & Child Health — Healthier Beginnings."),
    ("Nutritional Services", "Nutritional Services — Balanced Living."),
    ("Family Planning", "Family Planning — Informed Decisions."),
]

APPOINTMENT_STATUS_CHOICES = [
    ("Pending", "Pending"),
    ("Confirmed", "Confirmed"),
    ("Completed", "Completed"),
    ("Cancelled", "Cancelled"),
]


class Patient(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="patient_profile",
    )
    name = models.CharField(max_length=120)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=30, blank=True)
    location = models.CharField(max_length=160, blank=True, default="Eldoret")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.name


class Appointment(models.Model):
    patient = models.ForeignKey(
        Patient, on_delete=models.CASCADE, related_name="appointments"
    )
    starts_at = models.DateTimeField()
    visit_type = models.CharField(max_length=120, choices=SERVICE_CHOICES)
    home_address = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)
    status = models.CharField(
        max_length=30, choices=APPOINTMENT_STATUS_CHOICES, default="Pending"
    )
    consent_accepted = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-starts_at"]

    def __str__(self):
        return f"{self.patient} - {self.visit_type} ({self.starts_at:%Y-%m-%d %H:%M})"


class Testimonial(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="testimonials",
    )
    author_name = models.CharField(max_length=120)
    author_role = models.CharField(
        max_length=120,
        blank=True,
        help_text="e.g. Family Caregiver · Eldoret or Physiotherapy Client",
    )
    service_used = models.CharField(
        max_length=120, choices=SERVICE_CHOICES, blank=True
    )
    rating = models.PositiveSmallIntegerField(default=5)
    quote = models.TextField()
    is_featured = models.BooleanField(default=False)
    is_published = models.BooleanField(default=True)
    created_by_admin = models.BooleanField(default=False)
    consent_to_publish = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_featured", "-created_at"]

    def __str__(self):
        return f"{self.author_name} ({self.rating}/5)"


class LegalConsentLog(models.Model):
    CONSENT_TYPES = [
        ("registration", "Account Registration"),
        ("booking", "Home Care Consultation Request"),
        ("review", "Testimonial Submission"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="legal_consents",
    )
    email = models.EmailField()
    consent_type = models.CharField(max_length=30, choices=CONSENT_TYPES)
    policy_version = models.CharField(max_length=40, default="2026.1-KE")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    accepted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-accepted_at"]

    def __str__(self):
        return f"{self.email} - {self.consent_type} ({self.policy_version})"


class EmailVerification(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="email_verification",
    )
    is_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    verified_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.user.email} ({'verified' if self.is_verified else 'pending'})"


class SiteMedia(models.Model):
    """Admin-editable photos for the landing page, with static fallbacks."""

    SLOT_CHOICES = [
        ("logo", "Brand Logo"),
        ("hero", "Hero Editorial Photo"),
        ("maternal", "Maternal Care Division Photo"),
        ("elderly", "Elderly & Chronic Care Photo"),
        ("recovery", "Post-Hospital Recovery Photo"),
    ]

    slot = models.CharField(max_length=30, choices=SLOT_CHOICES, unique=True)
    title = models.CharField(max_length=120, blank=True)
    image = models.ImageField(upload_to="site_media/", blank=True, null=True)
    alt_text = models.CharField(max_length=200, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Site Photo / Logo"
        verbose_name_plural = "Site Photos & Logo"

    def __str__(self):
        return self.get_slot_display()


class SocialLink(models.Model):
    """Admin-editable social media links rendered in the footer with original colored SVG icons."""

    PLATFORM_CHOICES = [
        ("facebook", "Facebook"),
        ("instagram", "Instagram"),
        ("x", "X (Twitter)"),
        ("tiktok", "TikTok"),
        ("youtube", "YouTube"),
        ("linkedin", "LinkedIn"),
        ("threads", "Threads"),
    ]

    platform = models.CharField(max_length=24, choices=PLATFORM_CHOICES)
    url = models.URLField(max_length=300, help_text="Full profile URL, e.g. https://instagram.com/chiahomecare")
    is_active = models.BooleanField(default=True)
    display_order = models.PositiveSmallIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "id"]
        verbose_name = "Social Media Link"
        verbose_name_plural = "Social Media Links"

    def __str__(self):
        return f"{self.get_platform_display()} ({self.url})"


class CaregiverAccess(models.Model):
    """Admin-managed list of Healthcare Providers & Super Admins by email (extends .env)."""

    ROLE_CHOICES = [
        ("caregiver", "Caregiver / Healthcare Provider"),
        ("admin", "Super Admin"),
    ]

    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=120, blank=True)
    specialty = models.CharField(
        max_length=120,
        blank=True,
        help_text="e.g. Registered Nurse, Physiotherapist, Nutritionist",
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="caregiver")
    is_active = models.BooleanField(default=True)
    notes = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["role", "email"]
        verbose_name = "Healthcare Provider / Admin"
        verbose_name_plural = "Healthcare Providers & Admins"

    def save(self, *args, **kwargs):
        self.email = (self.email or "").strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        label = self.full_name or self.email
        return f"{label} ({self.get_role_display()})"
