"""
CineGateway Models
==================
Defines the data layer for the CineGateway platform:
  - CustomUser  (Creator & Producer roles via AbstractUser)
  - Pitch       (screenplay / short-film submission)
  - ProducerPledge  (terms-agreement gate before viewing a pitch)
  - PitchView   (per-producer view-tracking log)
"""

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils.translation import gettext_lazy as _


# ---------------------------------------------------------------------------
# Helpers / Choices
# ---------------------------------------------------------------------------

class UserRole(models.TextChoices):
    CREATOR  = "creator",  _("Creator")
    PRODUCER = "producer", _("Producer")


class GenderChoice(models.TextChoices):
    MALE        = "M", _("Male")
    FEMALE      = "F", _("Female")
    NON_BINARY  = "NB", _("Non-Binary")
    PREFER_NOT  = "X", _("Prefer not to say")


class GenreChoice(models.TextChoices):
    ACTION      = "action",      _("Action")
    COMEDY      = "comedy",      _("Comedy")
    DRAMA       = "drama",       _("Drama")
    HORROR      = "horror",      _("Horror")
    ROMANCE     = "romance",     _("Romance")
    SCI_FI      = "sci_fi",      _("Sci-Fi")
    THRILLER    = "thriller",    _("Thriller")
    DOCUMENTARY = "documentary", _("Documentary")
    ANIMATION   = "animation",   _("Animation")
    OTHER       = "other",       _("Other")


# ---------------------------------------------------------------------------
# Custom User Model
# ---------------------------------------------------------------------------

class CustomUser(AbstractUser):
    """
    Single user table for both Creators and Producers.
    Role-specific fields are nullable so they apply only to the
    relevant role without requiring separate proxy models at this stage.
    """

    role = models.CharField(
        max_length=10,
        choices=UserRole.choices,
        default=UserRole.CREATOR,
        db_index=True,
    )

    # ------------------------------------------------------------------
    # Creator-specific fields
    # ------------------------------------------------------------------
    gender = models.CharField(
        max_length=2,
        choices=GenderChoice.choices,
        blank=True,
        null=True,
    )
    date_of_birth = models.DateField(blank=True, null=True)
    nationality   = models.CharField(max_length=100, blank=True)
    bio           = models.TextField(blank=True)
    qualification = models.CharField(max_length=200, blank=True)
    experience_years = models.PositiveSmallIntegerField(
        blank=True,
        null=True,
        help_text=_("Years of industry experience"),
    )
    # Shared between both roles
    profile_photo = models.ImageField(
        upload_to="profiles/",
        blank=True,
        null=True,
    )

    # ------------------------------------------------------------------
    # Producer-specific fields
    # ------------------------------------------------------------------
    production_company  = models.CharField(max_length=200, blank=True)
    year_established    = models.PositiveSmallIntegerField(blank=True, null=True)
    company_location    = models.CharField(max_length=200, blank=True)

    # ------------------------------------------------------------------
    # Meta
    # ------------------------------------------------------------------
    class Meta:
        verbose_name        = _("User")
        verbose_name_plural = _("Users")
        ordering            = ["-date_joined"]

    def __str__(self):
        return f"{self.get_full_name() or self.username} ({self.get_role_display()})"

    # Convenience properties
    @property
    def is_creator(self) -> bool:
        return self.role == UserRole.CREATOR

    @property
    def is_producer(self) -> bool:
        return self.role == UserRole.PRODUCER


# ---------------------------------------------------------------------------
# Pitch Model
# ---------------------------------------------------------------------------

class Pitch(models.Model):
    """
    A screenplay / short-film submission created by a Creator.
    Producers can discover and view pitches (subject to pledging terms).
    """

    creator = models.ForeignKey(
        CustomUser,
        on_delete=models.CASCADE,
        related_name="pitches",
        limit_choices_to={"role": UserRole.CREATOR},
    )

    title         = models.CharField(max_length=255)
    genre         = models.CharField(max_length=20, choices=GenreChoice.choices)
    story_summary = models.FileField(
        upload_to="pitches/summaries/",
        help_text=_("Upload story summary as a PDF"),
    )
    short_film_url  = models.URLField(
        blank=True,
        help_text=_("External URL for the short film (e.g. YouTube / Vimeo)"),
    )
    short_film_file = models.FileField(
        upload_to="pitches/films/",
        blank=True,
        null=True,
        help_text=_("Or upload the short film directly (MP4 preferred)"),
    )
    view_count  = models.PositiveIntegerField(default=0, editable=False)
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = _("Pitch")
        verbose_name_plural = _("Pitches")
        ordering            = ["-created_at"]

    def __str__(self):
        return f'"{self.title}" by {self.creator.username}'

    def increment_view_count(self) -> None:
        """Atomically increment view_count to avoid race conditions."""
        Pitch.objects.filter(pk=self.pk).update(view_count=models.F("view_count") + 1)
        self.refresh_from_db(fields=["view_count"])


# ---------------------------------------------------------------------------
# ProducerPledge Model
# ---------------------------------------------------------------------------

class ProducerPledge(models.Model):
    """
    Security gate: a Producer must agree to the platform's terms of
    confidentiality before they are allowed to view a specific Pitch.

    A unique constraint on (producer, pitch) ensures a producer can only
    pledge once per pitch.
    """

    producer = models.ForeignKey(
        CustomUser,
        on_delete=models.CASCADE,
        related_name="pledges",
        limit_choices_to={"role": UserRole.PRODUCER},
    )
    pitch = models.ForeignKey(
        Pitch,
        on_delete=models.CASCADE,
        related_name="pledges",
    )
    agreed_at = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(
        blank=True,
        null=True,
        help_text=_("IP address of the producer at the time of pledge"),
    )

    class Meta:
        verbose_name        = _("Producer Pledge")
        verbose_name_plural = _("Producer Pledges")
        unique_together     = [("producer", "pitch")]
        ordering            = ["-agreed_at"]

    def __str__(self):
        return (
            f"{self.producer.username} pledged for "
            f'"{self.pitch.title}" on {self.agreed_at:%Y-%m-%d %H:%M}'
        )


# ---------------------------------------------------------------------------
# PitchView Model
# ---------------------------------------------------------------------------

class PitchView(models.Model):
    """
    Audit log: records every time a Producer views a Pitch.
    Multiple views by the same producer are tracked individually
    (unlike ProducerPledge which is one-per-pair).
    """

    producer  = models.ForeignKey(
        CustomUser,
        on_delete=models.CASCADE,
        related_name="pitch_views",
        limit_choices_to={"role": UserRole.PRODUCER},
    )
    pitch     = models.ForeignKey(
        Pitch,
        on_delete=models.CASCADE,
        related_name="views",
    )
    viewed_at = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(blank=True, null=True)

    class Meta:
        verbose_name        = _("Pitch View")
        verbose_name_plural = _("Pitch Views")
        ordering            = ["-viewed_at"]
        indexes             = [
            models.Index(fields=["pitch", "producer"]),
            models.Index(fields=["viewed_at"]),
        ]

    def __str__(self):
        return (
            f"{self.producer.username} viewed "
            f'"{self.pitch.title}" on {self.viewed_at:%Y-%m-%d %H:%M}'
        )