from django.urls import path
from .views import (
    ChecklistItemDetailView,
    GeneratePrepSheetView,
    PrepSheetDetailView,
    PrepSheetListCreateView,
)
from .billing_views import (
    BillingStatusView,
    CreateCheckoutSessionView,
    StripeWebhookView,
)

from rest_framework_simplejwt.views import TokenRefreshView
from .auth_views import CurrentUserView, GoogleLoginView



urlpatterns = [
    path("prep-sheets/", PrepSheetListCreateView.as_view(), name="prep-sheet-list-create"),
    path("prep-sheets/generate/", GeneratePrepSheetView.as_view(), name="prep-sheet-generate"),
    path("prep-sheets/<int:pk>/", PrepSheetDetailView.as_view(), name="prep-sheet-detail"),
    path("checklist-items/<int:pk>/", ChecklistItemDetailView.as_view(), name="checklist-item-detail"),
    path("billing/status/", BillingStatusView.as_view(), name="billing-status"),
    path(
        "billing/create-checkout-session/",
        CreateCheckoutSessionView.as_view(),
        name="billing-create-checkout-session",
    ),
    path("billing/webhook/", StripeWebhookView.as_view(), name="billing-webhook"),
    # JWT 認証用のエンドポイント
    path("auth/google/", GoogleLoginView.as_view(), name="auth-google"),
    path("auth/refresh/", TokenRefreshView.as_view(), name="auth-token-refresh"),
    path("auth/me/", CurrentUserView.as_view(), name="auth-me"),
]