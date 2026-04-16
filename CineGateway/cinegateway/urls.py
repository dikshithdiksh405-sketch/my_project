"""
cinegateway/urls.py  ← APP folder
===================================
This file goes in:  CineGateway/cinegateway/urls.py
"""

from django.urls import path
from . import views

urlpatterns = [
path("", views.HomeView.as_view(), name="home"),
    # ── Auth ──────────────────────────────────────────────────────────────
    path("auth/register/",           views.RoleSelectView.as_view(),           name="register"),
    path("auth/register/creator/",   views.CreatorRegisterView.as_view(),      name="register_creator"),
    path("auth/register/producer/",  views.ProducerRegisterView.as_view(),     name="register_producer"),
    path("auth/login/",              views.LoginView.as_view(),                name="login"),
    path("auth/agreement/",          views.LoginAgreementView.as_view(),       name="login_agreement"),
    path("auth/verify-identity/",    views.IdentityVerificationView.as_view(), name="verify_identity"),
    path("auth/logout/",             views.LogoutView.as_view(),               name="logout"),

    # ── Dashboard ─────────────────────────────────────────────────────────
    path("dashboard/",               views.DashboardView.as_view(),            name="dashboard"),

    # ── Pitches ───────────────────────────────────────────────────────────
    path("pitches/<int:pk>/pledge/",              views.ProducerPledgeView.as_view(), name="producer_pledge"),
    path("pitches/<int:pk>/",                     views.PitchDetailView.as_view(),    name="pitch_detail"),
    path("pitches/<int:pk>/pdf-access/",          views.PdfAccessView.as_view(),      name="pitch_pdf_access"),
    path("pitches/<int:pk>/pdf-serve/<str:token>/", views.PdfServeView.as_view(),     name="pitch_pdf_serve"),
]