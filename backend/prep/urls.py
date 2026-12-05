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
]