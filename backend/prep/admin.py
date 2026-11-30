from django.contrib import admin
from .models import ChecklistItem, PrepSheet, PaymentTransaction, Subscription


class ChecklistItemInline(admin.TabularInline):
    ## PrepSheetの詳細画面の中でChecklistItemを一覧・編集できるようにする

    model = ChecklistItem
    extra = 0
    fields = ("order", "category", "task", "quantity", "priority", "is_completed", "notes")


@admin.register(PrepSheet)
class PrepSheetAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "user", "created_at", "updated_at")
    search_fields = ("title", "raw_input", "organized_notes")
    list_filter = ("created_at",)
    inlines = [ChecklistItemInline]


@admin.register(ChecklistItem)
class ChecklistItemAdmin(admin.ModelAdmin):
    list_display = ("id", "prep_sheet", "category", "task", "quantity", "priority", "is_completed")
    list_filter = ("priority", "is_completed", "category")
    search_fields = ("task", "notes")

@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "status",
        "stripe_customer_id",
        "stripe_subscription_id",
        "stripe_price_id",
        "current_period_end",
        "cancel_at_period_end",
        "updated_at",
    )
    list_filter = ("status", "cancel_at_period_end")
    search_fields = ("stripe_customer_id", "stripe_subscription_id", "stripe_price_id")
    readonly_fields = ("created_at", "updated_at")
    ordering = ("-updated_at",)


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "stripe_event_id",
        "subscription",
        "status",
        "amount_cents",
        "currency",
        "stripe_invoice_id",
        "occurred_at",
    )
    list_filter = ("status", "currency")
    search_fields = ("stripe_event_id", "stripe_invoice_id", "stripe_payment_intent_id")
    readonly_fields = ("created_at",)
    ordering = ("-occurred_at",)