from datetime import datetime, timezone
import logging
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
import stripe

from .models import PaymentTransaction, Subscription

logger = logging.getLogger(__name__)


def _ts_to_datetime(timestamp: int | None) -> datetime | None:
    if not timestamp:
        return None
    return datetime.fromtimestamp(timestamp, tz=timezone.utc)


def _get_or_create_default_subscription() -> Subscription:
    sub = Subscription.objects.order_by("-updated_at").first()
    if sub is None:
        sub = Subscription.objects.create(status=Subscription.Status.INCOMPLETE)
    return sub


class BillingStatusView(APIView):
    """現在のサブスク状態と直近の決済トランザクション一覧を返す"""

    def get(self, request):
        sub = _get_or_create_default_subscription()
        recent_txs = PaymentTransaction.objects.order_by("-occurred_at")[:10]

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
        sub = _get_or_create_default_subscription()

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
                "subscription_record_id": str(sub.id),
            },
        }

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


def _sync_subscription_from_stripe_sub(stripe_sub: dict, customer_id: str | None = None) -> Subscription:
    """Stripeから送られてきたサブスクリプション情報をDBのSubscriptionモデルに同期する"""

    sub_id = stripe_sub.get("id")
    sub = None
    if sub_id:
        sub = Subscription.objects.filter(stripe_subscription_id=sub_id).first()
    if sub is None and customer_id:
        sub = Subscription.objects.filter(stripe_customer_id=customer_id).order_by("-updated_at").first()
    if sub is None:
        sub = _get_or_create_default_subscription()
    
    """Stripeの顧客IDを反映する。もしcustomer_idが引数で渡されていればそれを使い、そうでなければstripe_subのcustomerフィールドを使う"""
    if customer_id:
        sub.stripe_customer_id = customer_id
    elif stripe_sub.get("customer"):
        sub.stripe_customer_id = stripe_sub["customer"]

    """サブスクリプションIDを反映する。もしstripe_subにidがあればそれを使う"""
    if sub_id:
        sub.stripe_subscription_id = sub_id

    """料金プラン(Price ID)を反映する。Stripeのサブスクリプション情報からitems.data[0].price.idを取得して反映する"""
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

"""Stripe の Webhook で受け取った請求書(invoice)イベントを PaymentTransaction モデルに記録するためのヘルパー関数"""
def _record_invoice_transaction(
    event_id: str,
    invoice: dict,
    tx_status: str,
    occurred_at: datetime,
    sub: Subscription | None,
) -> None:
    invoice_id = invoice.get("id") or ""
    payment_intent_id = invoice.get("payment_intent") or ""
    amount = invoice.get("amount_paid") if tx_status == PaymentTransaction.Status.SUCCEEDED else invoice.get("amount_due")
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
        # 同じ stripe_event_id が再送された場合は冪等にスキップ
        logger.info("Duplicate Stripe event skipped: %s", event_id)


@method_decorator(csrf_exempt, name="dispatch")
class StripeWebhookView(APIView):
    """Stripe Webhookを受信し、署名検証後にDBをアトミック更新する"""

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
                sub = _get_or_create_default_subscription()
                if customer_id:
                    sub.stripe_customer_id = customer_id
                if sub_id:
                    sub.stripe_subscription_id = sub_id
                    if settings.STRIPE_SECRET_KEY:
                        stripe_sub = stripe.Subscription.retrieve(sub_id)
                        sub = _sync_subscription_from_stripe_sub(stripe_sub, customer_id=customer_id)
                    else:
                        sub.status = Subscription.Status.ACTIVE
                        sub.save()
                else:
                    sub.save()

            elif event_type in {
                "customer.subscription.created",
                "customer.subscription.updated",
                "customer.subscription.deleted",
            }:
                _sync_subscription_from_stripe_sub(data_object)

            elif event_type == "invoice.paid":
                customer_id = data_object.get("customer")
                sub_id = data_object.get("subscription")
                sub = None
                if sub_id and settings.STRIPE_SECRET_KEY:
                    stripe_sub = stripe.Subscription.retrieve(sub_id)
                    sub = _sync_subscription_from_stripe_sub(stripe_sub, customer_id=customer_id)
                else:
                    sub = Subscription.objects.filter(stripe_customer_id=customer_id).first()

                _record_invoice_transaction(
                    event_id=event_id,
                    invoice=data_object,
                    tx_status=PaymentTransaction.Status.SUCCEEDED,
                    occurred_at=occurred_at,
                    sub=sub,
                )

            elif event_type == "invoice.payment_failed":
                customer_id = data_object.get("customer")
                sub_id = data_object.get("subscription")
                sub = None
                if sub_id and settings.STRIPE_SECRET_KEY:
                    stripe_sub = stripe.Subscription.retrieve(sub_id)
                    sub = _sync_subscription_from_stripe_sub(stripe_sub, customer_id=customer_id)
                else:
                    sub = Subscription.objects.filter(stripe_customer_id=customer_id).first()
                    if sub:
                        sub.status = Subscription.Status.PAST_DUE
                        sub.save(update_fields=["status", "updated_at"])

                _record_invoice_transaction(
                    event_id=event_id,
                    invoice=data_object,
                    tx_status=PaymentTransaction.Status.FAILED,
                    occurred_at=occurred_at,
                    sub=sub,
                )

        return Response({"received": True})
