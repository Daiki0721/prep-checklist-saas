from datetime import datetime, timezone
import logging
from django.contrib.auth import get_user_model
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
import stripe
from rest_framework.permissions import IsAuthenticated

from .models import PaymentTransaction, Subscription, PrepSheet

logger = logging.getLogger(__name__)


def _ts_to_datetime(timestamp: int | None) -> datetime | None:
    if not timestamp:
        return None
    return datetime.fromtimestamp(timestamp, tz=timezone.utc)


#def _get_or_create_default_subscription() -> Subscription:
   # sub = Subscription.objects.order_by("-updated_at").first()
    #if sub is None:
       # sub = Subscription.objects.create(status=Subscription.Status.INCOMPLETE)
   # return sub


User = get_user_model()
FREE_PLAN_SHEET_LIMIT = 3
#user を受け取り、Subscription オブジェクトを返す関数を定義
def get_or_create_user_subscription(user) -> Subscription:
    """指定ユーザーのSubscriptionを取得または作成する"""
    #.get_or_create は「条件に合うデータがあれば取得、なければ新規作成」するDjangoのメソッド
    #(オブジェクト, 作成されたか) のタプルを返すので、sub にオブジェクトを入れ、_ に「新規作成されたかどうか(True/False)」を入れて捨てています
    sub, _ = Subscription.objects.get_or_create(
        user=user,
        defaults={"status": Subscription.Status.INCOMPLETE},
    )
    return sub


def _extract_user_from_metadata(metadata: dict | None):
    """Stripe オブジェクトの metadata['user_id'] から User を取得する"""
    if not metadata:
        return None
    raw_user_id = metadata.get("user_id")
    if not raw_user_id:
        return None
    try:
        user_id = int(raw_user_id)
    except (TypeError, ValueError):
        return None
    return User.objects.filter(pk=user_id).first()


def _resolve_subscription(
    *,
    metadata: dict | None = None,
    subscription_id: str | None = None,
    customer_id: str | None = None,
) -> Subscription | None:
    """
    Webhook イベントから対象の Subscription を特定する優先順位:
    1. stripe_subscription_id で一致するもの
    2. stripe_customer_id で一致するもの
    3. metadata['user_id'] から User を特定し、そのユーザーの Subscription を取得/作成
    """
    if subscription_id:
        sub = Subscription.objects.filter(stripe_subscription_id=subscription_id).first()
        if sub is not None:
            return sub

    if customer_id:
        sub = Subscription.objects.filter(stripe_customer_id=customer_id).first()
        if sub is not None:
            return sub

    user = _extract_user_from_metadata(metadata)
    if user is not None:
        return get_or_create_user_subscription(user)

    return None


class BillingStatusView(APIView):
    """現在のサブスク状態と直近の決済トランザクション一覧を返す"""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        sub = get_or_create_user_subscription(user)
        recent_txs = PaymentTransaction.objects.filter(subscription=sub).order_by("-occurred_at")[:10]

        return Response(
            {
                "is_pro_active": sub.is_pro_active,
                "subscription": {
                    "status": sub.status,
                    "stripe_customer_id": sub.stripe_customer_id,
                    "stripe_subscription_id": sub.stripe_subscription_id,
                    "stripe_price_id": sub.stripe_price_id,
                    "current_period_end": sub.current_period_end,
                    "cancel_at_period_end": sub.cancel_at_period_end,
                },
                "usage": {
                    "prep_sheets_count": sheet_count,
                    "free_limit": None if sub.is_pro_active else FREE_PLAN_SHEET_LIMIT,
                    "can_generate": True
                    if sub.is_pro_active
                    else sheet_count < FREE_PLAN_SHEET_LIMIT,
                },
                "transactions": [
                    {
                        "id": tx.id,
                        "stripe_event_id": tx.stripe_event_id,
                        "stripe_invoice_id": tx.stripe_invoice_id,
                        "amount_cents": tx.amount_cents,
                        "currency": tx.currency,
                        "status": tx.status,
                        "occurred_at": tx.occurred_at,
                    }
                    for tx in recent_txs
                ],
            }
        )


class CreateCheckoutSessionView(APIView):
    """Stripe Checkout Session（サブスクリプション）を作成してURLを返す"""
    """Checkout Sessionを作成することで、フロントエンド側でStripeの決済画面にリダイレクトできるURLを取得する"""
    """ """

    def post(self, request):
        if not settings.STRIPE_SECRET_KEY or not settings.STRIPE_PRO_PRICE_ID:
            return Response(
                {"detail": "Stripe configuration is incomplete on server."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        stripe.api_key = settings.STRIPE_SECRET_KEY
        user = request.user
        sub = get_or_create_user_subscription(user)

        session_kwargs: dict = {
            "mode": "subscription",
            "line_items": [
                {
                    "price": settings.STRIPE_PRO_PRICE_ID,
                    "quantity": 1,
                }
            ],
            "success_url": f"{settings.FRONTEND_URL}/?checkout=success",
            "cancel_url": f"{settings.FRONTEND_URL}/?checkout=cancel",
            "metadata": {
                "user_id": str(user.id),
                "subscription_record_id": str(sub.id),
            },
            # サブスクリプション側にも user_id を引き継いでおくと更新・解約イベントでも特定しやすい
            "subscription_data": {
                "metadata": {"user_id": str(user.id)},
            },
        }

        if user.email and not sub.stripe_customer_id:
            session_kwargs["customer_email"] = user.email

        if sub.stripe_customer_id:
            session_kwargs["customer"] = sub.stripe_customer_id

        try:
            session = stripe.checkout.Session.create(**session_kwargs)
        except stripe.error.StripeError as exc:
            logger.exception("Failed to create Stripe Checkout Session")
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response({"checkout_url": session.url, "session_id": session.id})


def _sync_subscription_from_stripe_sub(
    stripe_sub: dict,
    *,
    customer_id: str | None = None,
    fallback_metadata: dict | None = None,
) -> Subscription | None:
    sub_id = stripe_sub.get("id")
    resolved_customer_id = customer_id or stripe_sub.get("customer")
    sub_metadata = stripe_sub.get("metadata") or {}
    merged_metadata = {**(fallback_metadata or {}), **sub_metadata}

    sub = _resolve_subscription(
        metadata=merged_metadata,
        subscription_id=sub_id,
        customer_id=resolved_customer_id,
    )
    if sub is None:
        logger.warning(
            "Could not resolve Subscription for stripe_sub=%s customer=%s",
            sub_id,
            resolved_customer_id,
        )
        return None

    # もし metadata['user_id'] 経由で見つかったユーザーと既存 sub.user が異なる場合は安全に合わせる
    meta_user = _extract_user_from_metadata(merged_metadata)
    if meta_user is not None and sub.user_id != meta_user.id:
        sub = get_or_create_user_subscription(meta_user)

    if resolved_customer_id:
        sub.stripe_customer_id = resolved_customer_id
    if sub_id:
        sub.stripe_subscription_id = sub_id

    items_data = (stripe_sub.get("items") or {}).get("data") or []
    if items_data:
        price_info = items_data[0].get("price") or {}
        if price_info.get("id"):
            sub.stripe_price_id = price_info["id"]

    if stripe_sub.get("status"):
        sub.status = stripe_sub["status"]

    period_end = _ts_to_datetime(stripe_sub.get("current_period_end"))
    if period_end:
        sub.current_period_end = period_end

    if "cancel_at_period_end" in stripe_sub:
        sub.cancel_at_period_end = bool(stripe_sub["cancel_at_period_end"])

    sub.save()
    return sub


def _record_invoice_transaction(
    *,
    event_id: str,
    invoice: dict,
    tx_status: str,
    occurred_at: datetime,
    sub: Subscription | None,
) -> None:
    invoice_id = invoice.get("id") or ""
    payment_intent_id = invoice.get("payment_intent") or ""
    if tx_status == PaymentTransaction.Status.SUCCEEDED:
        amount = invoice.get("amount_paid")
    else:
        amount = invoice.get("amount_due")
    if amount is None:
        amount = invoice.get("total", 0)
    currency = (invoice.get("currency") or "usd").lower()

    try:
        PaymentTransaction.objects.create(
            subscription=sub,
            stripe_event_id=event_id,
            stripe_invoice_id=invoice_id,
            stripe_payment_intent_id=payment_intent_id,
            amount_cents=int(amount),
            currency=currency,
            status=tx_status,
            occurred_at=occurred_at,
        )
    except IntegrityError:
        logger.info("Duplicate Stripe event skipped: %s", event_id)


@method_decorator(csrf_exempt, name="dispatch")
class StripeWebhookView(APIView):
    """Stripe Webhookを受信し、ユーザーごとの Subscription と PaymentTransaction を更新する"""

    authentication_classes = []
    permission_classes = []

    def post(self, request):
        if not settings.STRIPE_WEBHOOK_SECRET:
            return Response(
                {"detail": "Webhook secret is not configured."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        payload = request.body
        sig_header = request.META.get("HTTP_STRIPE_SIGNATURE", "")

        try:
            event = stripe.Webhook.construct_event(
                payload=payload,
                sig_header=sig_header,
                secret=settings.STRIPE_WEBHOOK_SECRET,
            )
        except ValueError:
            return Response({"detail": "Invalid payload"}, status=status.HTTP_400_BAD_REQUEST)
        except stripe.error.SignatureVerificationError:
            return Response({"detail": "Invalid signature"}, status=status.HTTP_400_BAD_REQUEST)

        event_id = event["id"]
        event_type = event["type"]
        data_object = event["data"]["object"]
        occurred_at = _ts_to_datetime(event.get("created")) or datetime.now(timezone.utc)

        stripe.api_key = settings.STRIPE_SECRET_KEY

        with transaction.atomic():
            if event_type == "checkout.session.completed":
                customer_id = data_object.get("customer")
                sub_id = data_object.get("subscription")
                session_metadata = data_object.get("metadata") or {}

                if sub_id and settings.STRIPE_SECRET_KEY:
                    stripe_sub = stripe.Subscription.retrieve(sub_id)
                    _sync_subscription_from_stripe_sub(
                        stripe_sub,
                        customer_id=customer_id,
                        fallback_metadata=session_metadata,
                    )
                else:
                    sub = _resolve_subscription(
                        metadata=session_metadata,
                        subscription_id=sub_id,
                        customer_id=customer_id,
                    )
                    if sub is not None:
                        if customer_id:
                            sub.stripe_customer_id = customer_id
                        if sub_id:
                            sub.stripe_subscription_id = sub_id
                        sub.status = Subscription.Status.ACTIVE
                        sub.save()

            elif event_type in {
                "customer.subscription.created",
                "customer.subscription.updated",
                "customer.subscription.deleted",
            }:
                _sync_subscription_from_stripe_sub(data_object)

            elif event_type in {"invoice.paid", "invoice.payment_failed"}:
                tx_status = (
                    PaymentTransaction.Status.SUCCEEDED
                    if event_type == "invoice.paid"
                    else PaymentTransaction.Status.FAILED
                )
                customer_id = data_object.get("customer")
                sub_id = data_object.get("subscription")
                invoice_metadata = data_object.get("metadata") or {}

                sub = None
                if sub_id and settings.STRIPE_SECRET_KEY:
                    stripe_sub = stripe.Subscription.retrieve(sub_id)
                    sub = _sync_subscription_from_stripe_sub(
                        stripe_sub,
                        customer_id=customer_id,
                        fallback_metadata=invoice_metadata,
                    )
                else:
                    sub = _resolve_subscription(
                        metadata=invoice_metadata,
                        subscription_id=sub_id,
                        customer_id=customer_id,
                    )
                    if sub is not None and event_type == "invoice.payment_failed":
                        sub.status = Subscription.Status.PAST_DUE
                        sub.save(update_fields=["status", "updated_at"])

                _record_invoice_transaction(
                    event_id=event_id,
                    invoice=data_object,
                    tx_status=tx_status,
                    occurred_at=occurred_at,
                    sub=sub,
                )

        return Response({"received": True})
