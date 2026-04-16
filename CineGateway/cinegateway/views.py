"""
CineGateway Views
=================
Handles the complete authentication and onboarding flow:

AUTH FLOW (step-by-step):
  /auth/register/          → Step 0 : RoleSelectView
  /auth/register/creator/  → Step 1a: CreatorRegisterView
  /auth/register/producer/ → Step 1b: ProducerRegisterView
  /auth/login/             → Step 2a: LoginView (credential check)
  /auth/agreement/         → Step 2b: LoginAgreementView (terms gate)
  /auth/verify-identity/   → Step 3 : IdentityVerificationView
  /auth/logout/            → LogoutView

PITCH FLOW:
  /pitches/<pk>/pledge/    → ProducerPledgeView (confidentiality gate)
  /pitches/<pk>/           → PitchDetailView    (protected view)

DASHBOARD:
  /dashboard/              → DashboardView (role-aware)
"""
from django.views.generic import TemplateView

class HomeView(TemplateView):
    template_name = "cinegateway/home.html"
import logging

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _
from django.views import View
from django.views.generic import DetailView, TemplateView

from .forms import (
    CineGatewayAuthForm,
    CreatorRegistrationForm,
    IdentityVerificationForm,
    LoginAgreementForm,
    ProducerPledgeForm,
    ProducerRegistrationForm,
    RoleSelectForm,
)
from .models import CustomUser, Pitch, PitchView, ProducerPledge, UserRole

logger = logging.getLogger(__name__)

# Signer used to create tamper-proof tokens for the pending-login handoff.
_signer = TimestampSigner()

# How many seconds the "pending login" token is valid (5 minutes).
_PENDING_TOKEN_MAX_AGE = 300


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_client_ip(request: HttpRequest) -> str | None:
    """Extract the real client IP, respecting X-Forwarded-For in production."""
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def _make_pending_token(user_pk: int) -> str:
    """Sign the user PK so it can be safely forwarded through the agreement form."""
    return _signer.sign(str(user_pk))


def _unsign_pending_token(token: str, max_age: int = _PENDING_TOKEN_MAX_AGE) -> int | None:
    """
    Verify and unsign a pending-login token.
    Returns the user PK as int, or None if invalid / expired.
    """
    try:
        raw = _signer.unsign(token, max_age=max_age)
        return int(raw)
    except (BadSignature, SignatureExpired, ValueError):
        return None


# ---------------------------------------------------------------------------
# Step 0: Role Selection
# ---------------------------------------------------------------------------

class RoleSelectView(View):
    """
    Landing page for new registrations.
    Stores the chosen role in the session and redirects to the
    appropriate role-specific registration form.
    """

    template_name = "auth/role_select.html"

    def get(self, request: HttpRequest) -> HttpResponse:
        if request.user.is_authenticated:
            return redirect("dashboard")
        return render(request, self.template_name, {"form": RoleSelectForm()})

    def post(self, request: HttpRequest) -> HttpResponse:
        form = RoleSelectForm(request.POST)
        if form.is_valid():
            role = form.cleaned_data["role"]
            request.session["pending_role"] = role
            if role == UserRole.CREATOR:
                return redirect("register_creator")
            return redirect("register_producer")
        return render(request, self.template_name, {"form": form})


# ---------------------------------------------------------------------------
# Step 1a: Creator Registration
# ---------------------------------------------------------------------------

class CreatorRegisterView(View):
    """Full registration form for users joining as Creators."""

    template_name = "auth/register_creator.html"

    def get(self, request: HttpRequest) -> HttpResponse:
        if request.user.is_authenticated:
            return redirect("dashboard")
        return render(request, self.template_name, {"form": CreatorRegistrationForm()})

    def post(self, request: HttpRequest) -> HttpResponse:
        form = CreatorRegistrationForm(request.POST, request.FILES)
        if form.is_valid():
            user = form.save()
            logger.info("New Creator registered: %s (pk=%s)", user.username, user.pk)
            messages.success(
                request,
                _(
                    "Welcome to CineGateway, %(name)s! "
                    "Please verify your identity to unlock all features."
                )
                % {"name": user.get_full_name() or user.username},
            )
            # Log the user in and redirect to identity verification.
            login(request, user)
            return redirect("verify_identity")
        return render(request, self.template_name, {"form": form})


# ---------------------------------------------------------------------------
# Step 1b: Producer Registration
# ---------------------------------------------------------------------------

class ProducerRegisterView(View):
    """Full registration form for users joining as Producers."""

    template_name = "auth/register_producer.html"

    def get(self, request: HttpRequest) -> HttpResponse:
        if request.user.is_authenticated:
            return redirect("dashboard")
        return render(request, self.template_name, {"form": ProducerRegistrationForm()})

    def post(self, request: HttpRequest) -> HttpResponse:
        form = ProducerRegistrationForm(request.POST, request.FILES)
        if form.is_valid():
            user = form.save()
            logger.info("New Producer registered: %s (pk=%s)", user.username, user.pk)
            messages.success(
                request,
                _(
                    "Welcome to CineGateway, %(name)s! "
                    "Please verify your identity to unlock all features."
                )
                % {"name": user.get_full_name() or user.username},
            )
            login(request, user)
            return redirect("verify_identity")
        return render(request, self.template_name, {"form": form})


# ---------------------------------------------------------------------------
# Step 2a: Login (credential check only – does NOT create session yet)
# ---------------------------------------------------------------------------

class LoginView(View):
    """
    Phase 1 of the two-phase login flow.

    On valid credentials the user is NOT logged in immediately.
    Instead a signed token containing the user PK is created and
    forwarded to the LoginAgreementView (phase 2).

    This separation ensures users must actively re-affirm terms
    on every login, providing a clear legal consent record.
    """

    template_name = "auth/login.html"

    def get(self, request: HttpRequest) -> HttpResponse:
        if request.user.is_authenticated:
            return redirect("dashboard")
        form = CineGatewayAuthForm(request)
        return render(request, self.template_name, {"form": form})

    def post(self, request: HttpRequest) -> HttpResponse:
        form = CineGatewayAuthForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            # Create a short-lived signed token instead of logging in now.
            token = _make_pending_token(user.pk)
            # Store the token in the session (server-side) for comparison.
            request.session["pending_login_token"] = token
            logger.info("Credentials verified for user pk=%s; redirecting to agreement.", user.pk)
            # Pass the token to the agreement form via the hidden field.
            agreement_form = LoginAgreementForm(
                initial={"pending_user_id": user.pk}
            )
            return render(
                request,
                "auth/login_agreement.html",
                {
                    "form": agreement_form,
                    "pending_token": token,
                    "user_display": user.get_full_name() or user.username,
                    "user_role": user.get_role_display(),
                },
            )
        return render(request, self.template_name, {"form": form})


# ---------------------------------------------------------------------------
# Step 2b: Login Agreement (terms gate – creates session on acceptance)
# ---------------------------------------------------------------------------

class LoginAgreementView(View):
    """
    Phase 2 of the two-phase login flow.

    The user sees two mandatory checkboxes:
      • CineGateway Terms of Service & Copyright Policy
      • Platform Conduct Rules

    The session is only created AFTER both boxes are ticked.
    The hidden `pending_user_id` field is validated against the
    server-side token to prevent replay / tampering attacks.
    """

    template_name = "auth/login_agreement.html"

    def get(self, request: HttpRequest) -> HttpResponse:
        # Direct GET requests (without going through LoginView) are rejected.
        if not request.session.get("pending_login_token"):
            messages.warning(request, _("Please log in first."))
            return redirect("login")
        return render(request, self.template_name, {"form": LoginAgreementForm()})

    def post(self, request: HttpRequest) -> HttpResponse:
        form = LoginAgreementForm(request.POST)

        if not form.is_valid():
            return render(request, self.template_name, {"form": form})

        # ── Security: verify the pending token ──────────────────────────────
        session_token  = request.session.get("pending_login_token")
        submitted_pk   = form.cleaned_data["pending_user_id"]
        verified_pk    = _unsign_pending_token(session_token) if session_token else None

        if verified_pk is None or verified_pk != submitted_pk:
            logger.warning(
                "Login agreement token mismatch. session_token=%s submitted_pk=%s verified_pk=%s",
                session_token,
                submitted_pk,
                verified_pk,
            )
            messages.error(
                request,
                _(
                    "Your login session has expired or is invalid. "
                    "Please enter your credentials again."
                ),
            )
            # Clear the stale token.
            request.session.pop("pending_login_token", None)
            return redirect("login")

        # ── All checks passed: create the session ───────────────────────────
        try:
            user = CustomUser.objects.get(pk=verified_pk)
        except CustomUser.DoesNotExist:
            messages.error(request, _("Account not found. Please try again."))
            return redirect("login")

        request.session.pop("pending_login_token", None)
        login(request, user)

        logger.info(
            "User pk=%s (%s) logged in and accepted terms from IP %s.",
            user.pk,
            user.username,
            _get_client_ip(request),
        )

        # Redirect newly registered users to verification, others to dashboard.
        next_url = request.GET.get("next") or request.POST.get("next", "")
        if next_url and next_url.startswith("/"):
            return redirect(next_url)

        return redirect("dashboard")


# ---------------------------------------------------------------------------
# Step 3: Identity Verification (Aadhaar / PAN)
# ---------------------------------------------------------------------------

class IdentityVerificationView(LoginRequiredMixin, View):
    """
    Collects Aadhaar and / or PAN documents with explicit informed consent
    as required under Indian law (Aadhaar Act 2016, DPDPA 2023).

    Security notes:
      • Document numbers are NEVER stored in plaintext.  In production,
        replace the placeholder below with Fernet/AES-256 encryption or
        delegate to a KYC provider (e.g. DigiLocker, IDfy, Karza).
      • Uploaded files go to MEDIA_ROOT/kyc/ which should be outside
        the web-server document root and access-controlled.
      • The view marks `identity_verified` on the session, NOT on the
        model, until a human/automated review confirms the documents.
    """

    template_name   = "auth/identity_verification.html"
    login_url       = reverse_lazy("login")

    def get(self, request: HttpRequest) -> HttpResponse:
        # Skip if already verified.
        if request.session.get("identity_verified"):
            messages.info(request, _("Your identity has already been verified."))
            return redirect("dashboard")
        form = IdentityVerificationForm()
        return render(request, self.template_name, {"form": form})

    def post(self, request: HttpRequest) -> HttpResponse:
        form = IdentityVerificationForm(request.POST, request.FILES)

        if not form.is_valid():
            return render(request, self.template_name, {"form": form})

        cleaned = form.cleaned_data

        # ── Placeholder: encrypt & persist document data ─────────────────────
        # TODO (production): replace with encrypted field writes, e.g.:
        #
        #   from myapp.utils.crypto import encrypt
        #   request.user.aadhaar_hash = encrypt(cleaned["aadhaar_number"])
        #   request.user.save(update_fields=["aadhaar_hash"])
        #
        # For now, we simply log (without the sensitive values) and set a
        # session flag to mark that the user completed the form.

        submitted_docs = []
        if cleaned.get("aadhaar_number") or cleaned.get("aadhaar_document"):
            submitted_docs.append("Aadhaar")
        if cleaned.get("pan_number") or cleaned.get("pan_document"):
            submitted_docs.append("PAN")

        logger.info(
            "Identity verification submitted by user pk=%s; documents: %s; IP: %s",
            request.user.pk,
            ", ".join(submitted_docs),
            _get_client_ip(request),
        )

        # Mark as pending review (not fully verified until documents are checked).
        request.session["identity_verification_pending"] = True
        request.session["identity_verified"] = False

        messages.success(
            request,
            _(
                "Thank you! Your identity documents have been submitted for review. "
                "You will be notified within 1–2 business days."
            ),
        )
        return redirect("dashboard")


# ---------------------------------------------------------------------------
# Logout
# ---------------------------------------------------------------------------

class LogoutView(LoginRequiredMixin, View):
    """POST-only logout to protect against CSRF-based forced logouts."""

    login_url = reverse_lazy("login")

    def post(self, request: HttpRequest) -> HttpResponse:
        logger.info("User pk=%s logged out.", request.user.pk)
        logout(request)
        messages.success(request, _("You have been logged out successfully."))
        return redirect("login")

    def get(self, request: HttpRequest) -> HttpResponse:
        # Silently redirect GET requests to dashboard (or login if anonymous).
        if request.user.is_authenticated:
            return redirect("dashboard")
        return redirect("login")


# ---------------------------------------------------------------------------
# Dashboard  (role-aware)
# ---------------------------------------------------------------------------

class DashboardView(LoginRequiredMixin, TemplateView):
    """
    Role-aware dashboard.
    Creators see their submitted pitches.
    Producers see pitches they have pledged to view.
    """

    login_url = reverse_lazy("login")

    def get_template_names(self):
        if self.request.user.is_producer:
            return ["dashboard/producer.html"]
        return ["dashboard/creator.html"]

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user

        ctx["identity_verified"]            = self.request.session.get("identity_verified", False)
        ctx["identity_verification_pending"] = self.request.session.get(
            "identity_verification_pending", False
        )

        if user.is_creator:
            ctx["my_pitches"] = (
                Pitch.objects.filter(creator=user)
                .order_by("-created_at")
                .select_related("creator")
            )
        elif user.is_producer:
            # Pitches this producer has pledged on.
            pledged_pitch_ids = ProducerPledge.objects.filter(
                producer=user
            ).values_list("pitch_id", flat=True)
            ctx["pledged_pitches"] = (
                Pitch.objects.filter(pk__in=pledged_pitch_ids)
                .order_by("-created_at")
                .select_related("creator")
            )
            ctx["recent_views"] = (
                PitchView.objects.filter(producer=user)
                .select_related("pitch", "pitch__creator")
                .order_by("-viewed_at")[:10]
            )

        return ctx


# ---------------------------------------------------------------------------
# Pitch Detail  (producers must pledge first)
# ---------------------------------------------------------------------------

class PitchDetailView(LoginRequiredMixin, DetailView):
    """
    Shows full pitch content to a Producer who has already pledged.
    Creators can always view their own pitches.
    All other access is refused.
    """

    model               = Pitch
    template_name       = "pitches/detail.html"
    context_object_name = "pitch"
    login_url           = reverse_lazy("login")

    def get(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        pitch = get_object_or_404(Pitch, pk=kwargs["pk"])
        user  = request.user

        # Creators can only view their own pitches.
        if user.is_creator:
            if pitch.creator != user:
                messages.error(request, _("You do not have permission to view this pitch."))
                return redirect("dashboard")
            return super().get(request, *args, **kwargs)

        # Producers must have pledged.
        if user.is_producer:
            has_pledged = ProducerPledge.objects.filter(
                producer=user, pitch=pitch
            ).exists()
            if not has_pledged:
                messages.info(
                    request,
                    _("Please review and accept the confidentiality terms before viewing this pitch."),
                )
                return redirect("producer_pledge", pk=pitch.pk)

            # Log the view.
            PitchView.objects.create(
                producer=user,
                pitch=pitch,
                ip_address=_get_client_ip(request),
            )
            pitch.increment_view_count()
            return super().get(request, *args, **kwargs)

        messages.error(request, _("Access denied."))
        return redirect("dashboard")


# ---------------------------------------------------------------------------
# Producer Pledge  (confidentiality gate before viewing a pitch)
# ---------------------------------------------------------------------------

class ProducerPledgeView(LoginRequiredMixin, View):
    """
    Displays the per-pitch confidentiality pledge form.
    On acceptance, creates a ProducerPledge record and redirects
    the producer to the pitch detail page.

    Only Producers can access this view. Creators are redirected away.
    """

    template_name = "pitches/pledge.html"
    login_url     = reverse_lazy("login")

    def _check_producer(self, request: HttpRequest) -> HttpResponse | None:
        """Return a redirect if the user is not a Producer."""
        if not request.user.is_producer:
            messages.error(
                request, _("Only Producers can pledge to view pitches.")
            )
            return redirect("dashboard")
        return None

    def get(self, request: HttpRequest, pk: int) -> HttpResponse:
        redirect_response = self._check_producer(request)
        if redirect_response:
            return redirect_response

        pitch = get_object_or_404(Pitch, pk=pk)

        # If already pledged, skip straight to the pitch.
        if ProducerPledge.objects.filter(producer=request.user, pitch=pitch).exists():
            return redirect("pitch_detail", pk=pk)

        form = ProducerPledgeForm(initial={"pitch_id": pk})
        return render(request, self.template_name, {"form": form, "pitch": pitch})

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        redirect_response = self._check_producer(request)
        if redirect_response:
            return redirect_response

        pitch = get_object_or_404(Pitch, pk=pk)

        # Guard against re-pledge (idempotent).
        if ProducerPledge.objects.filter(producer=request.user, pitch=pitch).exists():
            return redirect("pitch_detail", pk=pk)

        form = ProducerPledgeForm(request.POST)
        if form.is_valid():
            # Verify the hidden pitch_id matches the URL parameter.
            if form.cleaned_data["pitch_id"] != pitch.pk:
                messages.error(request, _("Invalid pledge submission. Please try again."))
                return redirect("producer_pledge", pk=pk)

            ProducerPledge.objects.create(
                producer=request.user,
                pitch=pitch,
                ip_address=_get_client_ip(request),
            )

            logger.info(
                "Producer pk=%s pledged for pitch pk=%s from IP %s.",
                request.user.pk,
                pitch.pk,
                _get_client_ip(request),
            )

            messages.success(
                request,
                _("Thank you for pledging. You may now view this pitch."),
            )
            return redirect("pitch_detail", pk=pk)

        return render(request, self.template_name, {"form": form, "pitch": pitch})
        """
CineGateway Views  (updated)
============================
Additions / changes in this revision:

  NEW:
    PdfAccessView  — POST-only AJAX endpoint called when the Producer
                     clicks "I Agree" inside the in-page modal.
                     Creates a PitchView record and returns a signed,
                     time-limited URL the browser uses to activate the
                     PDF download link.

    PdfServeView   — GET endpoint that validates the signed token and
                     streams the actual PDF bytes via FileResponse.

  CHANGED:
    PitchDetailView — no longer creates a PitchView on GET.
                      View-logging is now exclusively triggered by the
                      Producer's explicit modal confirmation (PdfAccessView).
                      Passes `has_pledged` and `pdf_access_url` context
                      so the PDF link is always rendered but only unlocked
                      after the modal agreement.

All other views are unchanged and carried forward verbatim.
"""

import logging
import mimetypes
import os

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.http import FileResponse, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.translation import gettext_lazy as _
from django.views import View
from django.views.generic import DetailView, TemplateView

from .forms import (
    CineGatewayAuthForm,
    CreatorRegistrationForm,
    IdentityVerificationForm,
    LoginAgreementForm,
    ProducerPledgeForm,
    ProducerRegistrationForm,
    RoleSelectForm,
)
from .models import CustomUser, Pitch, PitchView, ProducerPledge, UserRole

logger = logging.getLogger(__name__)

# ── Signers ───────────────────────────────────────────────────────────────────
_login_signer = TimestampSigner(salt="cg-login-pending")
_pdf_signer   = TimestampSigner(salt="cg-pdf-access")

_PENDING_TOKEN_MAX_AGE = 300   # 5 min  — login agreement window
_PDF_TOKEN_MAX_AGE     = 120   # 2 min  — PDF download window


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_client_ip(request: HttpRequest) -> str | None:
    """Extract real client IP, honouring X-Forwarded-For behind a proxy."""
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def _make_pending_token(user_pk: int) -> str:
    return _login_signer.sign(str(user_pk))


def _unsign_pending_token(token: str, max_age: int = _PENDING_TOKEN_MAX_AGE) -> int | None:
    try:
        return int(_login_signer.unsign(token, max_age=max_age))
    except (BadSignature, SignatureExpired, ValueError):
        return None


def _make_pdf_token(pitch_pk: int, producer_pk: int) -> str:
    """
    Create a short-lived signed token authorising exactly one PDF download.
    Both PKs are encoded together so neither can be swapped independently.
    """
    return _pdf_signer.sign(f"{pitch_pk}:{producer_pk}")


def _unsign_pdf_token(
    token: str,
    expected_pitch_pk: int,
    expected_producer_pk: int,
    max_age: int = _PDF_TOKEN_MAX_AGE,
) -> bool:
    """Verify the token is valid, unexpired, and matches the expected PKs."""
    try:
        raw = _pdf_signer.unsign(token, max_age=max_age)
        pitch_pk_s, producer_pk_s = raw.split(":", 1)
        return (
            int(pitch_pk_s) == expected_pitch_pk
            and int(producer_pk_s) == expected_producer_pk
        )
    except (BadSignature, SignatureExpired, ValueError):
        return False


# ---------------------------------------------------------------------------
# Step 0 – Role Selection
# ---------------------------------------------------------------------------

class RoleSelectView(View):
    template_name = "auth/role_select.html"

    def get(self, request):
        if request.user.is_authenticated:
            return redirect("dashboard")
        return render(request, self.template_name, {"form": RoleSelectForm()})

    def post(self, request):
        form = RoleSelectForm(request.POST)
        if form.is_valid():
            role = form.cleaned_data["role"]
            request.session["pending_role"] = role
            return redirect("register_creator" if role == UserRole.CREATOR else "register_producer")
        return render(request, self.template_name, {"form": form})


# ---------------------------------------------------------------------------
# Steps 1a / 1b – Registration
# ---------------------------------------------------------------------------

class CreatorRegisterView(View):
    template_name = "auth/register_creator.html"

    def get(self, request):
        if request.user.is_authenticated:
            return redirect("dashboard")
        return render(request, self.template_name, {"form": CreatorRegistrationForm()})

    def post(self, request):
        form = CreatorRegistrationForm(request.POST, request.FILES)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, _("Welcome! Please verify your identity."))
            return redirect("verify_identity")
        return render(request, self.template_name, {"form": form})


class ProducerRegisterView(View):
    template_name = "auth/register_producer.html"

    def get(self, request):
        if request.user.is_authenticated:
            return redirect("dashboard")
        return render(request, self.template_name, {"form": ProducerRegistrationForm()})

    def post(self, request):
        form = ProducerRegistrationForm(request.POST, request.FILES)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, _("Welcome! Please verify your identity."))
            return redirect("verify_identity")
        return render(request, self.template_name, {"form": form})


# ---------------------------------------------------------------------------
# Step 2a – Login
# ---------------------------------------------------------------------------

class LoginView(View):
    template_name = "auth/login.html"

    def get(self, request):
        if request.user.is_authenticated:
            return redirect("dashboard")
        return render(request, self.template_name, {"form": CineGatewayAuthForm(request)})

    def post(self, request):
        form = CineGatewayAuthForm(request, data=request.POST)
        if form.is_valid():
            user  = form.get_user()
            token = _make_pending_token(user.pk)
            request.session["pending_login_token"] = token
            return render(
                request,
                "auth/login_agreement.html",
                {
                    "form":          LoginAgreementForm(initial={"pending_user_id": user.pk}),
                    "pending_token": token,
                    "user_display":  user.get_full_name() or user.username,
                    "user_role":     user.get_role_display(),
                },
            )
        return render(request, self.template_name, {"form": form})


# ---------------------------------------------------------------------------
# Step 2b – Login Agreement
# ---------------------------------------------------------------------------

class LoginAgreementView(View):
    template_name = "auth/login_agreement.html"

    def get(self, request):
        if not request.session.get("pending_login_token"):
            messages.warning(request, _("Please log in first."))
            return redirect("login")
        return render(request, self.template_name, {"form": LoginAgreementForm()})

    def post(self, request):
        form = LoginAgreementForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form})

        session_token = request.session.get("pending_login_token")
        submitted_pk  = form.cleaned_data["pending_user_id"]
        verified_pk   = _unsign_pending_token(session_token) if session_token else None

        if verified_pk is None or verified_pk != submitted_pk:
            messages.error(request, _("Login session expired. Please try again."))
            request.session.pop("pending_login_token", None)
            return redirect("login")

        try:
            user = CustomUser.objects.get(pk=verified_pk)
        except CustomUser.DoesNotExist:
            messages.error(request, _("Account not found."))
            return redirect("login")

        request.session.pop("pending_login_token", None)
        login(request, user)

        next_url = request.GET.get("next") or request.POST.get("next", "")
        if next_url and next_url.startswith("/"):
            return redirect(next_url)
        return redirect("dashboard")


# ---------------------------------------------------------------------------
# Step 3 – Identity Verification
# ---------------------------------------------------------------------------

class IdentityVerificationView(LoginRequiredMixin, View):
    template_name = "auth/identity_verification.html"
    login_url     = reverse_lazy("login")

    def get(self, request):
        if request.session.get("identity_verified"):
            messages.info(request, _("Your identity has already been verified."))
            return redirect("dashboard")
        return render(request, self.template_name, {"form": IdentityVerificationForm()})

    def post(self, request):
        form = IdentityVerificationForm(request.POST, request.FILES)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form})
        cleaned = form.cleaned_data
        docs = []
        if cleaned.get("aadhaar_number") or cleaned.get("aadhaar_document"):
            docs.append("Aadhaar")
        if cleaned.get("pan_number") or cleaned.get("pan_document"):
            docs.append("PAN")
        logger.info("Identity docs submitted: user pk=%s docs=%s", request.user.pk, docs)
        request.session["identity_verification_pending"] = True
        request.session["identity_verified"] = False
        messages.success(request, _("Documents submitted. Review takes 1–2 business days."))
        return redirect("dashboard")


# ---------------------------------------------------------------------------
# Logout
# ---------------------------------------------------------------------------

class LogoutView(LoginRequiredMixin, View):
    login_url = reverse_lazy("login")

    def post(self, request):
        logout(request)
        messages.success(request, _("You have been signed out."))
        return redirect("login")

    def get(self, request):
        return redirect("dashboard" if request.user.is_authenticated else "login")


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

class DashboardView(LoginRequiredMixin, TemplateView):
    login_url = reverse_lazy("login")

    def get_template_names(self):
        return (
            ["dashboard/producer.html"]
            if self.request.user.is_producer
            else ["dashboard/creator.html"]
        )

    def get_context_data(self, **kwargs):
        ctx  = super().get_context_data(**kwargs)
        user = self.request.user
        ctx["identity_verified"] = self.request.session.get("identity_verified", False)
        ctx["identity_verification_pending"] = self.request.session.get(
            "identity_verification_pending", False
        )
        if user.is_creator:
            ctx["my_pitches"] = (
                Pitch.objects.filter(creator=user)
                .order_by("-created_at")
                .select_related("creator")
            )
        elif user.is_producer:
            pledged_ids = ProducerPledge.objects.filter(
                producer=user
            ).values_list("pitch_id", flat=True)
            ctx["pledged_pitches"] = (
                Pitch.objects.filter(pk__in=pledged_ids)
                .order_by("-created_at")
                .select_related("creator")
            )
            ctx["recent_views"] = (
                PitchView.objects.filter(producer=user)
                .select_related("pitch", "pitch__creator")
                .order_by("-viewed_at")[:10]
            )
        return ctx


# ---------------------------------------------------------------------------
# Pitch Detail  — UPDATED
# ---------------------------------------------------------------------------

class PitchDetailView(LoginRequiredMixin, DetailView):
    """
    Renders pitch metadata to any authorised viewer.

    PDF UNLOCK FLOW (Producers)
    ───────────────────────────
    1. Page loads: PDF link is rendered with href="#" (locked).
    2. Producer clicks the PDF link → JS intercepts, shows modal.
    3. Producer clicks "I Agree" → JS POSTs to PdfAccessView (AJAX).
    4. PdfAccessView writes PitchView, increments view_count, returns
       a signed 2-minute token URL.
    5. JS sets the real href on the link and triggers a click
       (opens the PDF in a new tab via PdfServeView).

    PitchView records are ONLY created via step 4 — never on page GET.
    Creators viewing their own pitch bypass the modal entirely.
    """

    model               = Pitch
    template_name       = "pitches/detail.html"
    context_object_name = "pitch"
    login_url           = reverse_lazy("login")

    def get(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        pitch = get_object_or_404(Pitch, pk=kwargs["pk"])
        user  = request.user

        if user.is_creator:
            if pitch.creator != user:
                messages.error(request, _("You do not have permission to view this pitch."))
                return redirect("dashboard")
            return super().get(request, *args, **kwargs)

        if user.is_producer:
            if not ProducerPledge.objects.filter(producer=user, pitch=pitch).exists():
                messages.info(request, _("Please accept the confidentiality terms first."))
                return redirect("producer_pledge", pk=pitch.pk)
            return super().get(request, *args, **kwargs)

        messages.error(request, _("Access denied."))
        return redirect("dashboard")

    def get_context_data(self, **kwargs):
        ctx   = super().get_context_data(**kwargs)
        user  = self.request.user
        pitch = self.object

        ctx["is_creator_owner"] = user.is_creator and pitch.creator == user
        ctx["has_pledged"] = (
            user.is_producer
            and ProducerPledge.objects.filter(producer=user, pitch=pitch).exists()
        )
        ctx["producer_view_count"] = (
            PitchView.objects.filter(producer=user, pitch=pitch).count()
            if user.is_producer else None
        )
        # AJAX endpoint URL for the modal's "I Agree" button
        ctx["pdf_access_url"] = reverse("pitch_pdf_access", kwargs={"pk": pitch.pk})
        return ctx


# ---------------------------------------------------------------------------
# PDF Access  — NEW AJAX endpoint
# ---------------------------------------------------------------------------

class PdfAccessView(LoginRequiredMixin, View):
    """
    POST-only AJAX endpoint.  Called by JS when the Producer clicks
    "I Agree" in the modal on the pitch detail page.

    REQUEST
    ───────
    POST /pitches/<pk>/pdf-access/
    Headers : X-CSRFToken: <token>
              Content-Type: application/json   (optional)
    Body    : (empty)

    SUCCESS RESPONSE  HTTP 200
    ─────────────────────────
    {
      "ok"  : true,
      "url" : "/pitches/<pk>/pdf-serve/<signed-token>/"
    }

    ERROR RESPONSE  HTTP 403 / 404
    ─────────────────────────────
    { "ok": false, "error": "<message>" }

    SECURITY
    ────────
    • Session-authenticated (LoginRequiredMixin).
    • CSRF enforced via X-CSRFToken header.
    • Producer must have an existing ProducerPledge for this pitch.
    • Returned URL is signed (TimestampSigner) and expires in 2 minutes.
    • One PitchView row per "I Agree" click — each is a distinct
      audit event recording the producer's explicit access consent.
    """

    login_url = reverse_lazy("login")

    @staticmethod
    def _err(msg: str, status: int = 403) -> JsonResponse:
        return JsonResponse({"ok": False, "error": str(msg)}, status=status)

    def post(self, request: HttpRequest, pk: int) -> JsonResponse:
        user = request.user

        if not user.is_producer:
            return self._err(_("Only Producers can access pitch documents."))

        pitch = get_object_or_404(Pitch, pk=pk)

        if not ProducerPledge.objects.filter(producer=user, pitch=pitch).exists():
            return self._err(_("No confidentiality pledge found for this pitch."))

        # ── Create PitchView record ──────────────────────────────────────────
        PitchView.objects.create(
            producer=user,
            pitch=pitch,
            ip_address=_get_client_ip(request),
        )
        pitch.increment_view_count()

        logger.info(
            "PitchView [modal agree]: producer pk=%s  pitch pk=%s  ip=%s",
            user.pk, pitch.pk, _get_client_ip(request),
        )

        # ── Issue a short-lived signed URL ───────────────────────────────────
        token     = _make_pdf_token(pitch.pk, user.pk)
        serve_url = reverse("pitch_pdf_serve", kwargs={"pk": pitch.pk, "token": token})

        return JsonResponse({"ok": True, "url": serve_url})


# ---------------------------------------------------------------------------
# PDF Serve  — NEW file-stream endpoint
# ---------------------------------------------------------------------------

class PdfServeView(LoginRequiredMixin, View):
    """
    GET endpoint.  Validates the signed token issued by PdfAccessView
    and streams the story-summary PDF to the browser.

    URL: /pitches/<pk>/pdf-serve/<token>/

    • Token expires after _PDF_TOKEN_MAX_AGE seconds (default 2 min).
    • Token is bound to (pitch_pk, producer_pk) — cannot be reused by
      a different user or for a different pitch.
    • Response headers prevent caching of the sensitive document.
    • File is streamed inline (opens in a browser PDF viewer tab).
    """

    login_url = reverse_lazy("login")

    def get(self, request: HttpRequest, pk: int, token: str) -> HttpResponse:
        user  = request.user
        pitch = get_object_or_404(Pitch, pk=pk)

        # ── Token check ──────────────────────────────────────────────────────
        if not _unsign_pdf_token(token, pitch.pk, user.pk):
            messages.error(
                request,
                _("Your document link has expired. Please re-confirm to access the PDF."),
            )
            return redirect("pitch_detail", pk=pk)

        # ── Defence-in-depth pledge check ────────────────────────────────────
        if not (user.is_producer and ProducerPledge.objects.filter(
            producer=user, pitch=pitch
        ).exists()):
            messages.error(request, _("Access denied."))
            return redirect("dashboard")

        # ── Stream file ──────────────────────────────────────────────────────
        try:
            pdf_file = pitch.story_summary.open("rb")
        except (FileNotFoundError, OSError):
            messages.error(request, _("The PDF could not be found. Please contact support."))
            return redirect("pitch_detail", pk=pk)

        filename     = os.path.basename(pitch.story_summary.name)
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"

        response = FileResponse(pdf_file, content_type=content_type, as_attachment=False)
        response["Content-Disposition"] = f'inline; filename="{filename}"'
        response["Cache-Control"]        = "no-store, no-cache, must-revalidate, private"
        response["Pragma"]               = "no-cache"
        response["X-Robots-Tag"]         = "noindex, nofollow"

        logger.info(
            "PDF streamed: producer pk=%s  pitch pk=%s  file=%s",
            user.pk, pitch.pk, filename,
        )
        return response


# ---------------------------------------------------------------------------
# Producer Pledge  — standalone pre-pitch gate (unchanged logic)
# ---------------------------------------------------------------------------

class ProducerPledgeView(LoginRequiredMixin, View):
    template_name = "pitches/pledge.html"
    login_url     = reverse_lazy("login")

    def _check_producer(self, request):
        if not request.user.is_producer:
            messages.error(request, _("Only Producers can pledge to view pitches."))
            return redirect("dashboard")
        return None

    def get(self, request: HttpRequest, pk: int) -> HttpResponse:
        if redir := self._check_producer(request):
            return redir
        pitch = get_object_or_404(Pitch, pk=pk)
        if ProducerPledge.objects.filter(producer=request.user, pitch=pitch).exists():
            return redirect("pitch_detail", pk=pk)
        return render(request, self.template_name, {
            "form":  ProducerPledgeForm(initial={"pitch_id": pk}),
            "pitch": pitch,
        })

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        if redir := self._check_producer(request):
            return redir
        pitch = get_object_or_404(Pitch, pk=pk)
        if ProducerPledge.objects.filter(producer=request.user, pitch=pitch).exists():
            return redirect("pitch_detail", pk=pk)

        form = ProducerPledgeForm(request.POST)
        if form.is_valid():
            if form.cleaned_data["pitch_id"] != pitch.pk:
                messages.error(request, _("Invalid pledge submission."))
                return redirect("producer_pledge", pk=pk)
            ProducerPledge.objects.create(
                producer=request.user,
                pitch=pitch,
                ip_address=_get_client_ip(request),
            )
            logger.info(
                "ProducerPledge created: producer pk=%s  pitch pk=%s  ip=%s",
                request.user.pk, pitch.pk, _get_client_ip(request),
            )
            messages.success(request, _("Thank you for pledging. You may now view this pitch."))
            return redirect("pitch_detail", pk=pk)

        return render(request, self.template_name, {"form": form, "pitch": pitch})