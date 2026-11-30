# Create your models here.
from django.conf import settings
from django.db import models


class PrepSheet(models.Model):
    ## 1回分の仕込みシート（雑多なメモ・整理済みメモ・チェックリストの親）

    # settings.AUTH_USER_MODEL を使うと、将来カスタムユーザーモデルに変えても安全
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="prep_sheets",
        null=True,
        blank=True,  # Phase 2のAPI動作確認段階では未ログインでもテストしやすくするため一旦許可
    )
    title = models.CharField(max_length=200)
    raw_input = models.TextField(help_text="ユーザーが入力した元の仕込みメモ")
    organized_notes = models.TextField(
        blank=True,
        help_text="AIが整理した全体メモ・申し送り（ユーザーが編集可能）",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        # 新しい仕込みシートが上に来るように並べる
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.title} ({self.created_at:%Y-%m-%d})"


class ChecklistItem(models.Model):
    ##仕込みシートに紐づく個別のチェックリスト項目

    class Priority(models.TextChoices):
        HIGH = "high", "High"
        NORMAL = "normal", "Normal"

    prep_sheet = models.ForeignKey(
        PrepSheet,
        on_delete=models.CASCADE,
        related_name="items",  # sheet.items.all() のように逆参照できる
    )
    category = models.CharField(max_length=100, default="General")
    task = models.CharField(max_length=255)
    quantity = models.CharField(max_length=50, blank=True)
    priority = models.CharField(
        max_length=20,
        choices=Priority.choices,
        default=Priority.NORMAL,
    )
    notes = models.CharField(max_length=255, blank=True)
    is_completed = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        # 登録・生成された順番（order → id）で安定して並ぶようにする
        ordering = ["order", "id"]

    def __str__(self) -> str:
        status = "✓" if self.is_completed else " "
        return f"[{status}] {self.task}"


class Subscription(models.Model):
    """Stripeサブスクリプションの状態管理"""

    class Status(models.TextChoices):
        INCOMPLETE = "incomplete", "Incomplete"
        TRIALING = "trialing", "Trialing"
        ACTIVE = "active", "Active"
        PAST_DUE = "past_due", "Past Due"
        CANCELED = "canceled", "Canceled"
        UNPAID = "unpaid", "Unpaid"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="subscription",
        null=True,
        blank=True,
    )
    stripe_customer_id = models.CharField(max_length=255, blank=True, db_index=True)
    stripe_subscription_id = models.CharField(
        max_length=255, blank=True, unique=True, null=True
    )
    stripe_price_id = models.CharField(max_length=255, blank=True)
    status = models.CharField(
        max_length=32,
        choices=Status.choices,
        default=Status.INCOMPLETE,
    )
    current_period_end = models.DateTimeField(null=True, blank=True)
    cancel_at_period_end = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def is_pro_active(self) -> bool:
        return self.status in {self.Status.ACTIVE, self.Status.TRIALING}

    def __str__(self) -> str:
        return f"Subscription({self.stripe_subscription_id or 'no-sub'}: {self.status})"


class PaymentTransaction(models.Model):
    """Stripeの請求・決済トランザクション履歴"""

    class Status(models.TextChoices):
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"
        REFUNDED = "refunded", "Refunded"

    subscription = models.ForeignKey(
        Subscription,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transactions",
    )
    stripe_event_id = models.CharField(max_length=255, unique=True)
    stripe_invoice_id = models.CharField(max_length=255, blank=True, db_index=True)
    stripe_payment_intent_id = models.CharField(max_length=255, blank=True)
    amount_cents = models.IntegerField(help_text="Amount in smallest currency unit (e.g. cents)")
    currency = models.CharField(max_length=10, default="usd")
    status = models.CharField(max_length=20, choices=Status.choices)
    occurred_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-occurred_at"]

    def __str__(self) -> str:
        return f"{self.stripe_event_id} ({self.status}: {self.amount_cents} {self.currency.upper()})"