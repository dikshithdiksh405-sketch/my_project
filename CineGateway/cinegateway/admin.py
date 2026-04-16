"""
CineGateway Admin Configuration
================================
Registers all models with the Django admin site, providing
rich list views, filters, and search for each model.
"""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.utils.translation import gettext_lazy as _

from .models import CustomUser, Pitch, PitchView, ProducerPledge


# ---------------------------------------------------------------------------
# CustomUser Admin
# ---------------------------------------------------------------------------

@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    """
    Extends the built-in UserAdmin to surface role-specific fields
    in dedicated fieldsets.
    """

    list_display  = (
        "username", "email", "role", "get_full_name",
        "is_active", "date_joined",
    )
    list_filter   = ("role", "is_active", "is_staff", "gender")
    search_fields = ("username", "email", "first_name", "last_name", "production_company")
    ordering      = ("-date_joined",)

    # Merge custom fieldsets into the default UserAdmin fieldsets
    fieldsets = UserAdmin.fieldsets + (
        (_("Role"), {
            "fields": ("role",),
        }),
        (_("Creator Profile"), {
            "classes": ("collapse",),
            "fields": (
                "gender",
                "date_of_birth",
                "nationality",
                "bio",
                "qualification",
                "experience_years",
                "profile_photo",
            ),
        }),
        (_("Producer Profile"), {
            "classes": ("collapse",),
            "fields": (
                "production_company",
                "year_established",
                "company_location",
            ),
        }),
    )

    add_fieldsets = UserAdmin.add_fieldsets + (
        (_("Role"), {
            "fields": ("role",),
        }),
    )


# ---------------------------------------------------------------------------
# Pitch Admin
# ---------------------------------------------------------------------------

class ProducerPledgeInline(admin.TabularInline):
    """Show pledges directly on the Pitch detail page."""
    model       = ProducerPledge
    extra       = 0
    readonly_fields = ("producer", "agreed_at", "ip_address")
    can_delete  = False


class PitchViewInline(admin.TabularInline):
    """Show view log directly on the Pitch detail page."""
    model          = PitchView
    extra          = 0
    readonly_fields = ("producer", "viewed_at", "ip_address")
    can_delete     = False


@admin.register(Pitch)
class PitchAdmin(admin.ModelAdmin):
    list_display  = ("title", "creator", "genre", "view_count", "created_at")
    list_filter   = ("genre", "created_at")
    search_fields = ("title", "creator__username", "creator__email")
    readonly_fields = ("view_count", "created_at", "updated_at")
    ordering      = ("-created_at",)
    inlines       = [ProducerPledgeInline, PitchViewInline]

    fieldsets = (
        (None, {
            "fields": ("creator", "title", "genre"),
        }),
        (_("Content"), {
            "fields": ("story_summary", "short_film_url", "short_film_file"),
        }),
        (_("Stats"), {
            "fields": ("view_count", "created_at", "updated_at"),
        }),
    )


# ---------------------------------------------------------------------------
# ProducerPledge Admin
# ---------------------------------------------------------------------------

@admin.register(ProducerPledge)
class ProducerPledgeAdmin(admin.ModelAdmin):
    list_display  = ("producer", "pitch", "agreed_at", "ip_address")
    list_filter   = ("agreed_at",)
    search_fields = (
        "producer__username", "producer__email",
        "pitch__title",
    )
    readonly_fields = ("agreed_at",)
    ordering      = ("-agreed_at",)


# ---------------------------------------------------------------------------
# PitchView Admin
# ---------------------------------------------------------------------------

@admin.register(PitchView)
class PitchViewAdmin(admin.ModelAdmin):
    list_display  = ("producer", "pitch", "viewed_at", "ip_address")
    list_filter   = ("viewed_at",)
    search_fields = (
        "producer__username", "producer__email",
        "pitch__title",
    )
    readonly_fields = ("viewed_at",)
    ordering      = ("-viewed_at",)
    date_hierarchy = "viewed_at"