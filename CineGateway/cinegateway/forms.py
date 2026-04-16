"""
CineGateway Forms
=================
All forms used across the authentication and onboarding flow:

  1. RoleSelectForm          – Step 0: choose Creator or Producer
  2. BaseRegistrationForm    – Shared username / email / password fields
  3. CreatorRegistrationForm – Role-specific profile fields for Creators
  4. ProducerRegistrationForm– Role-specific profile fields for Producers
  5. LoginAgreementForm      – Terms-of-service checkbox required at login
  6. IdentityVerificationForm– Aadhaar / PAN consent + document collection
  7. ProducerPledgeForm      – Confidentiality pledge before viewing a Pitch
  8. CineGatewayAuthForm     – Standard username + password login
"""

import re
from datetime import date

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from .models import CustomUser, UserRole, GenderChoice


# ---------------------------------------------------------------------------
# Shared widget helpers
# ---------------------------------------------------------------------------

TEXT_INPUT   = {"class": "cg-input"}
SELECT_INPUT = {"class": "cg-select"}
FILE_INPUT   = {"class": "cg-file"}
TEXTAREA     = {"class": "cg-textarea", "rows": 4}
DATE_INPUT   = {"class": "cg-input", "type": "date"}
NUMBER_INPUT = {"class": "cg-input", "type": "number", "min": "0"}
CHECK_INPUT  = {"class": "cg-checkbox"}


# ---------------------------------------------------------------------------
# 1. Role Selection
# ---------------------------------------------------------------------------

class RoleSelectForm(forms.Form):
    """
    Landing step: user selects whether they are a Creator or Producer.
    The chosen role is stored in the session and forwarded to the
    role-specific registration form.
    """

    role = forms.ChoiceField(
        choices=UserRole.choices,
        widget=forms.RadioSelect(attrs={"class": "cg-radio"}),
        label=_("I am joining as a…"),
    )


# ---------------------------------------------------------------------------
# 2. Shared base registration (common to both roles)
# ---------------------------------------------------------------------------

class BaseRegistrationForm(forms.ModelForm):
    """
    Fields every user must fill in regardless of role.
    Password is handled via two fields with confirmation check.
    """

    password1 = forms.CharField(
        label=_("Password"),
        strip=False,
        widget=forms.PasswordInput(attrs={**TEXT_INPUT, "autocomplete": "new-password"}),
        help_text=_(
            "At least 8 characters. Mix letters, numbers, and symbols."
        ),
    )
    password2 = forms.CharField(
        label=_("Confirm password"),
        strip=False,
        widget=forms.PasswordInput(attrs={**TEXT_INPUT, "autocomplete": "new-password"}),
    )

    class Meta:
        model  = CustomUser
        fields = ["first_name", "last_name", "username", "email"]
        widgets = {
            "first_name": forms.TextInput(attrs=TEXT_INPUT),
            "last_name":  forms.TextInput(attrs=TEXT_INPUT),
            "username":   forms.TextInput(attrs=TEXT_INPUT),
            "email":      forms.EmailInput(attrs=TEXT_INPUT),
        }
        labels = {
            "first_name": _("First name"),
            "last_name":  _("Last name"),
            "username":   _("Username"),
            "email":      _("Email address"),
        }

    # ── Validation ──────────────────────────────────────────────────────────

    def clean_email(self):
        email = self.cleaned_data.get("email", "").strip().lower()
        if CustomUser.objects.filter(email__iexact=email).exists():
            raise ValidationError(_("An account with this email already exists."))
        return email

    def clean_username(self):
        username = self.cleaned_data.get("username", "").strip()
        if not re.match(r"^[\w.@+-]+$", username):
            raise ValidationError(
                _("Username may only contain letters, digits, and @/./+/-/_ characters.")
            )
        return username

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("password1")
        p2 = cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", _("The two passwords do not match."))
        if p1 and len(p1) < 8:
            self.add_error("password1", _("Password must be at least 8 characters long."))
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
        return user


# ---------------------------------------------------------------------------
# 3. Creator Registration
# ---------------------------------------------------------------------------

class CreatorRegistrationForm(BaseRegistrationForm):
    """
    Extended registration form for the Creator role.
    Inherits all base fields and adds Creator-specific profile data.
    """

    class Meta(BaseRegistrationForm.Meta):
        fields = BaseRegistrationForm.Meta.fields + [
            "gender",
            "date_of_birth",
            "nationality",
            "bio",
            "qualification",
            "experience_years",
            "profile_photo",
        ]
        widgets = {
            **BaseRegistrationForm.Meta.widgets,
            "gender":          forms.Select(attrs=SELECT_INPUT),
            "date_of_birth":   forms.DateInput(attrs=DATE_INPUT),
            "nationality":     forms.TextInput(attrs=TEXT_INPUT),
            "bio":             forms.Textarea(attrs=TEXTAREA),
            "qualification":   forms.TextInput(attrs=TEXT_INPUT),
            "experience_years": forms.NumberInput(attrs=NUMBER_INPUT),
            "profile_photo":   forms.ClearableFileInput(attrs=FILE_INPUT),
        }
        labels = {
            **BaseRegistrationForm.Meta.widgets,
            "date_of_birth":   _("Date of birth"),
            "experience_years": _("Years of experience"),
            "profile_photo":   _("Profile photo"),
        }

    # ── Validation ──────────────────────────────────────────────────────────

    def clean_date_of_birth(self):
        dob = self.cleaned_data.get("date_of_birth")
        if dob:
            today = date.today()
            age   = (today - dob).days // 365
            if age < 18:
                raise ValidationError(_("You must be at least 18 years old to register."))
            if age > 100:
                raise ValidationError(_("Please enter a valid date of birth."))
        return dob

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = UserRole.CREATOR
        if commit:
            user.save()
        return user


# ---------------------------------------------------------------------------
# 4. Producer Registration
# ---------------------------------------------------------------------------

CURRENT_YEAR = date.today().year


class ProducerRegistrationForm(BaseRegistrationForm):
    """
    Extended registration form for the Producer role.
    Inherits all base fields and adds production-company details.
    """

    class Meta(BaseRegistrationForm.Meta):
        fields = BaseRegistrationForm.Meta.fields + [
            "production_company",
            "year_established",
            "company_location",
            "profile_photo",
        ]
        widgets = {
            **BaseRegistrationForm.Meta.widgets,
            "production_company": forms.TextInput(attrs=TEXT_INPUT),
            "year_established":   forms.NumberInput(
                attrs={**NUMBER_INPUT, "min": "1900", "max": str(CURRENT_YEAR)}
            ),
            "company_location": forms.TextInput(attrs=TEXT_INPUT),
            "profile_photo":    forms.ClearableFileInput(attrs=FILE_INPUT),
        }
        labels = {
            "production_company": _("Production company name"),
            "year_established":   _("Year established"),
            "company_location":   _("Company location (City, State/Country)"),
            "profile_photo":      _("Company logo / profile photo"),
        }

    # ── Validation ──────────────────────────────────────────────────────────

    def clean_year_established(self):
        year = self.cleaned_data.get("year_established")
        if year:
            if year < 1900:
                raise ValidationError(_("Year established cannot be before 1900."))
            if year > CURRENT_YEAR:
                raise ValidationError(_("Year established cannot be in the future."))
        return year

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = UserRole.PRODUCER
        if commit:
            user.save()
        return user


# ---------------------------------------------------------------------------
# 5. Login Agreement Form
# ---------------------------------------------------------------------------

LOGIN_TERMS_TEXT = _(
    "I have read and agree to the CineGateway Terms of Service and Privacy Policy. "
    "I understand that all creative content shared on this platform is protected by "
    "Indian copyright law (Copyright Act, 1957) and that any unauthorised reproduction, "
    "distribution, or adaptation of pitches or scripts is strictly prohibited and may "
    "result in civil and criminal liability."
)

PLATFORM_RULES_TEXT = _(
    "I agree to act in good faith, maintain confidentiality of all pitches I access, "
    "and not to solicit or contact creators outside of the CineGateway platform for "
    "purposes related to content discovered herein, without the creator's explicit consent."
)


class LoginAgreementForm(forms.Form):
    """
    Displayed once after a successful credential check, before the session
    is fully established.  Both checkboxes must be ticked to proceed.

    Flow:  POST credentials → credentials valid → show this form
           → user ticks both boxes → session.create() → redirect to dashboard.
    """

    agree_terms = forms.BooleanField(
        required=True,
        label=LOGIN_TERMS_TEXT,
        widget=forms.CheckboxInput(attrs=CHECK_INPUT),
        error_messages={
            "required": _(
                "You must accept the Terms of Service to use CineGateway."
            )
        },
    )

    agree_platform_rules = forms.BooleanField(
        required=True,
        label=PLATFORM_RULES_TEXT,
        widget=forms.CheckboxInput(attrs=CHECK_INPUT),
        error_messages={
            "required": _(
                "You must agree to the Platform Conduct Rules to continue."
            )
        },
    )

    # Hidden field: encrypted user PK forwarded from the credential-check step.
    # Views must validate this against a signed session value to prevent
    # tampering.  Never trust this raw – always re-verify server-side.
    pending_user_id = forms.IntegerField(widget=forms.HiddenInput())


# ---------------------------------------------------------------------------
# 6. Identity Verification Form (Aadhaar / PAN)
# ---------------------------------------------------------------------------

AADHAAR_CONSENT_TEXT = _(
    "I hereby voluntarily provide my Aadhaar number and consent to CineGateway "
    "(operated under Indian IT Act, 2000 and Aadhaar (Targeted Delivery) Act, 2016) "
    "to use it solely for the purpose of verifying my identity on this platform. "
    "I understand that my Aadhaar data will be stored in an encrypted form, will "
    "never be shared with third parties without my explicit consent, and may be "
    "deleted upon account closure."
)

PAN_CONSENT_TEXT = _(
    "I hereby provide my PAN card details and consent to their use for identity "
    "verification and, where applicable, financial transaction compliance (TDS/GST) "
    "as required under the Income Tax Act, 1961. I confirm that the PAN provided "
    "belongs to me or my duly authorised entity."
)


def validate_aadhaar(value: str) -> None:
    """Aadhaar is a 12-digit numeric string (no spaces)."""
    cleaned = value.replace(" ", "").replace("-", "")
    if not re.fullmatch(r"\d{12}", cleaned):
        raise ValidationError(
            _("Enter a valid 12-digit Aadhaar number (digits only).")
        )
    # Verhoeff check would go here in production.
    return cleaned


def validate_pan(value: str) -> None:
    """
    PAN format: 5 uppercase letters + 4 digits + 1 uppercase letter.
    Example: ABCDE1234F
    """
    if not re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", value.upper()):
        raise ValidationError(
            _("Enter a valid PAN in the format ABCDE1234F.")
        )


class IdentityVerificationForm(forms.Form):
    """
    Collects Aadhaar and / or PAN for identity verification with
    explicit informed-consent checkboxes as required under Indian law.

    Both document fields are optional individually, but at least ONE
    must be provided (enforced in clean()).

    The actual document numbers are NOT stored in plaintext in the DB;
    views must encrypt them (e.g. via Django Fernet fields or similar)
    before persistence.
    """

    # ── Aadhaar ─────────────────────────────────────────────────────────────

    aadhaar_number = forms.CharField(
        required=False,
        max_length=14,          # 12 digits + optional spaces
        label=_("Aadhaar number"),
        widget=forms.TextInput(
            attrs={
                **TEXT_INPUT,
                "placeholder": "XXXX XXXX XXXX",
                "maxlength": "14",
                "autocomplete": "off",
            }
        ),
        help_text=_("12-digit number on your Aadhaar card."),
    )
    aadhaar_document = forms.FileField(
        required=False,
        label=_("Aadhaar card scan / e-Aadhaar PDF"),
        widget=forms.ClearableFileInput(attrs=FILE_INPUT),
        help_text=_("Upload a clear scan or the official e-Aadhaar PDF (max 5 MB)."),
    )
    consent_aadhaar = forms.BooleanField(
        required=False,
        label=AADHAAR_CONSENT_TEXT,
        widget=forms.CheckboxInput(attrs=CHECK_INPUT),
    )

    # ── PAN ─────────────────────────────────────────────────────────────────

    pan_number = forms.CharField(
        required=False,
        max_length=10,
        label=_("PAN number"),
        widget=forms.TextInput(
            attrs={
                **TEXT_INPUT,
                "placeholder": "ABCDE1234F",
                "maxlength": "10",
                "autocomplete": "off",
                "style": "text-transform:uppercase;",
            }
        ),
        help_text=_("10-character alphanumeric PAN card number."),
    )
    pan_document = forms.FileField(
        required=False,
        label=_("PAN card scan"),
        widget=forms.ClearableFileInput(attrs=FILE_INPUT),
        help_text=_("Upload a clear scan of your PAN card (max 5 MB)."),
    )
    consent_pan = forms.BooleanField(
        required=False,
        label=PAN_CONSENT_TEXT,
        widget=forms.CheckboxInput(attrs=CHECK_INPUT),
    )

    # ── General data-processing consent ─────────────────────────────────────

    consent_data_processing = forms.BooleanField(
        required=True,
        label=_(
            "I consent to the processing of my personal and identity data by "
            "CineGateway strictly for the purposes described above, in accordance "
            "with the Digital Personal Data Protection Act, 2023 (India)."
        ),
        widget=forms.CheckboxInput(attrs=CHECK_INPUT),
        error_messages={
            "required": _("You must provide consent to data processing to proceed.")
        },
    )

    # ── Field-level validation ───────────────────────────────────────────────

    def clean_aadhaar_number(self):
        value = self.cleaned_data.get("aadhaar_number", "").strip()
        if value:
            validate_aadhaar(value)
            return value.replace(" ", "").replace("-", "")
        return value

    def clean_pan_number(self):
        value = self.cleaned_data.get("pan_number", "").strip().upper()
        if value:
            validate_pan(value)
        return value

    def clean_aadhaar_document(self):
        doc = self.cleaned_data.get("aadhaar_document")
        if doc:
            max_bytes = 5 * 1024 * 1024  # 5 MB
            if doc.size > max_bytes:
                raise ValidationError(_("Aadhaar document must be smaller than 5 MB."))
            allowed = ["application/pdf", "image/jpeg", "image/png"]
            if hasattr(doc, "content_type") and doc.content_type not in allowed:
                raise ValidationError(
                    _("Only PDF, JPEG, or PNG files are accepted for Aadhaar.")
                )
        return doc

    def clean_pan_document(self):
        doc = self.cleaned_data.get("pan_document")
        if doc:
            max_bytes = 5 * 1024 * 1024
            if doc.size > max_bytes:
                raise ValidationError(_("PAN document must be smaller than 5 MB."))
            allowed = ["application/pdf", "image/jpeg", "image/png"]
            if hasattr(doc, "content_type") and doc.content_type not in allowed:
                raise ValidationError(
                    _("Only PDF, JPEG, or PNG files are accepted for PAN.")
                )
        return doc

    def clean(self):
        cleaned = super().clean()

        has_aadhaar = bool(cleaned.get("aadhaar_number") or cleaned.get("aadhaar_document"))
        has_pan     = bool(cleaned.get("pan_number") or cleaned.get("pan_document"))

        # At least one document must be provided.
        if not has_aadhaar and not has_pan:
            raise ValidationError(
                _("Please provide at least one identity document (Aadhaar or PAN).")
            )

        # If Aadhaar data provided, consent must be given.
        if has_aadhaar and not cleaned.get("consent_aadhaar"):
            self.add_error(
                "consent_aadhaar",
                _("You must provide Aadhaar consent to submit Aadhaar details."),
            )

        # If PAN data provided, consent must be given.
        if has_pan and not cleaned.get("consent_pan"):
            self.add_error(
                "consent_pan",
                _("You must provide PAN consent to submit PAN details."),
            )

        return cleaned


# ---------------------------------------------------------------------------
# 7. Producer Pledge Form
# ---------------------------------------------------------------------------

PLEDGE_TEXT = _(
    "I, the undersigned Producer, solemnly agree that: "
    "(1) The pitch and all associated creative material I am about to view is the "
    "exclusive intellectual property of its creator; "
    "(2) I will not reproduce, distribute, adapt, or exploit any part of this material "
    "without a written agreement with the creator; "
    "(3) I will maintain strict confidentiality and will not disclose the contents of "
    "this pitch to any third party without prior written consent; "
    "(4) Any breach of this agreement may constitute infringement under the Copyright "
    "Act, 1957 and may expose me to civil and criminal liability."
)


class ProducerPledgeForm(forms.Form):
    """
    One-time per-pitch confidentiality pledge for Producers.
    The view creates a ProducerPledge record on successful submission.
    """

    accept_pledge = forms.BooleanField(
        required=True,
        label=PLEDGE_TEXT,
        widget=forms.CheckboxInput(attrs=CHECK_INPUT),
        error_messages={
            "required": _(
                "You must accept the confidentiality pledge to view this pitch."
            )
        },
    )

    # Hidden field: the pitch PK being pledged on.
    pitch_id = forms.IntegerField(widget=forms.HiddenInput())


# ---------------------------------------------------------------------------
# 8. Login Form (credential step, before the agreement)
# ---------------------------------------------------------------------------

class CineGatewayAuthForm(AuthenticationForm):
    """
    Thin wrapper around Django's built-in AuthenticationForm.
    Applies CineGateway CSS classes and custom error messages.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {**TEXT_INPUT, "placeholder": _("Username or email"), "autofocus": True}
        )
        self.fields["password"].widget.attrs.update(
            {**TEXT_INPUT, "placeholder": _("Password")}
        )
        self.error_messages["invalid_login"] = _(
            "The username or password you entered is incorrect. "
            "Please double-check and try again."
        )
        self.error_messages["inactive"] = _(
            "This account has been deactivated. Please contact support."
        )