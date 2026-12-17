from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.forms import UserCreationForm

from .models import APPOINTMENT_STATUS_CHOICES, SERVICE_CHOICES, Appointment, Testimonial

User = get_user_model()


def apply_password_requirements(field: forms.Field) -> None:
    field.widget.attrs.update(
        {
            "autocomplete": "new-password",
            "minlength": 8,
            "pattern": "(?=.*[A-Za-z])(?=.*[0-9]).{8,}",
            "title": "Use at least 8 characters with at least one letter and one number.",
            "aria-describedby": "password-rules",
        }
    )


class ClientRegistrationForm(UserCreationForm):
    first_name = forms.CharField(max_length=80, required=True)
    last_name = forms.CharField(max_length=80, required=True)
    email = forms.EmailField(required=True)
    phone = forms.CharField(
        max_length=30,
        required=True,
        help_text="Kenyan mobile / WhatsApp number, e.g. 0706 023 435",
    )
    location = forms.CharField(
        max_length=160,
        required=False,
        initial="Eldoret",
        help_text="Town or estate for home care visits",
    )
    agree_to_terms = forms.BooleanField(
        required=True,
        label="I have read and agree to the Chia Homecare Medical Privacy Policy and Terms & Conditions (including Kenyan Data Protection Act consent for health-related inquiries).",
        error_messages={
            "required": "You must accept the Medical Privacy Policy and Terms & Conditions to create an account."
        },
    )

    class Meta:
        model = User
        fields = [
            "first_name",
            "last_name",
            "email",
            "phone",
            "location",
            "password1",
            "password2",
            "agree_to_terms",
        ]

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                "An account with this email already exists. Please sign in instead."
            )
        return email

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"
        apply_password_requirements(self.fields["password1"])
        apply_password_requirements(self.fields["password2"])

    def save(self, commit=True):
        user = super().save(commit=False)
        email = self.cleaned_data["email"].strip().lower()
        user.email = email
        user.username = email
        user.first_name = self.cleaned_data["first_name"].strip()
        user.last_name = self.cleaned_data["last_name"].strip()
        if commit:
            user.save()
        return user


class GoogleClientRegistrationForm(forms.Form):
    first_name = forms.CharField(max_length=80, required=True)
    last_name = forms.CharField(max_length=80, required=True)
    phone = forms.CharField(max_length=30, required=True)
    location = forms.CharField(max_length=160, required=False, initial="Eldoret")
    agree_to_terms = forms.BooleanField(
        required=True,
        label="I have read and agree to the Chia Homecare Medical Privacy Policy and Terms & Conditions.",
        error_messages={
            "required": "You must accept the Medical Privacy Policy and Terms & Conditions to create an account."
        },
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"
        self.fields["agree_to_terms"].widget.attrs["class"] = "form-check-input"


class EmailLoginForm(forms.Form):
    email = forms.EmailField(label="Email address")
    password = forms.CharField(widget=forms.PasswordInput, label="Password")

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user_cache = None
        super().__init__(*args, **kwargs)
        self.fields["email"].widget.attrs.update(
            {"class": "form-control", "autocomplete": "email"}
        )
        self.fields["password"].widget.attrs.update(
            {"class": "form-control", "autocomplete": "current-password"}
        )

    def clean(self):
        cleaned = super().clean()
        email = (cleaned.get("email") or "").strip().lower()
        password = cleaned.get("password") or ""
        if email and password:
            matched_user = User.objects.filter(email__iexact=email).first()
            username = matched_user.username if matched_user else email
            self.user_cache = authenticate(
                self.request, username=username, password=password
            )
            if self.user_cache is None:
                raise forms.ValidationError(
                    "Invalid email or password. Please check your credentials and try again."
                )
        return cleaned

    def get_user(self):
        return self.user_cache


class HomeCareRequestForm(forms.Form):
    name = forms.CharField(max_length=120, label="Full Name")
    email = forms.EmailField(label="Email Address")
    phone = forms.CharField(max_length=30, label="Phone / WhatsApp Number")
    location = forms.CharField(
        max_length=255,
        label="Home Location / Estate",
        initial="Eldoret",
    )
    visit_type = forms.ChoiceField(choices=SERVICE_CHOICES, label="Home Care Service")
    preferred_date = forms.DateTimeField(
        label="Preferred Date & Time",
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"],
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
        label="Care Notes (optional — do not share emergency symptoms here)",
    )
    agree_to_terms = forms.BooleanField(
        required=True,
        label="I consent to Chia Homecare processing my contact and care-inquiry details under the Kenyan Medical Privacy Policy & Terms & Conditions.",
        error_messages={
            "required": "Please accept the Medical Privacy Policy & Terms before submitting a care request."
        },
    )


class ClientTestimonialForm(forms.ModelForm):
    consent_to_publish = forms.BooleanField(
        required=True,
        label="I agree to publish this review on Chia Homecare in accordance with our Privacy Policy (without disclosing sensitive medical records).",
        error_messages={
            "required": "Please confirm your consent to publish this testimonial."
        },
    )

    class Meta:
        model = Testimonial
        fields = [
            "author_name",
            "author_role",
            "service_used",
            "rating",
            "quote",
            "consent_to_publish",
        ]
        widgets = {
            "rating": forms.Select(
                choices=[(5, "5 Stars — Exceptional"), (4, "4 Stars — Very Good"), (3, "3 Stars — Good"), (2, "2 Stars — Fair"), (1, "1 Star — Needs Improvement")]
            ),
            "quote": forms.Textarea(attrs={"rows": 4, "placeholder": "Share how Chia Homecare supported you or your loved one at home..."}),
        }


class AdminTestimonialForm(forms.ModelForm):
    class Meta:
        model = Testimonial
        fields = [
            "author_name",
            "author_role",
            "service_used",
            "rating",
            "quote",
            "is_featured",
            "is_published",
        ]
        widgets = {
            "rating": forms.Select(
                choices=[(5, "5 Stars"), (4, "4 Stars"), (3, "3 Stars"), (2, "2 Stars"), (1, "1 Star")]
            ),
            "quote": forms.Textarea(attrs={"rows": 4}),
        }


class AppointmentStatusForm(forms.ModelForm):
    class Meta:
        model = Appointment
        fields = ["status"]
        widgets = {
            "status": forms.Select(choices=APPOINTMENT_STATUS_CHOICES),
        }


class ContactForm(forms.Form):
    name = forms.CharField(
        max_length=100,
        widget=forms.TextInput(attrs={"placeholder": "Your full name"}),
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={"placeholder": "you@example.com"}),
    )
    message = forms.CharField(
        widget=forms.Textarea(
            attrs={"rows": 3, "placeholder": "How can our care team help?"}
        ),
    )
    consent = forms.BooleanField(
        required=True,
        label="I consent to being contacted about my inquiry.",
        error_messages={
            "required": "Please consent to being contacted about your inquiry."
        },
    )
