export interface BillingSubscription {
  status: string;
  stripe_customer_id: string;
  stripe_subscription_id: string | null;
  stripe_price_id: string;
  current_period_end: string | null;
  cancel_at_period_end: boolean;
}

export interface BillingTransaction {
  id: number;
  stripe_event_id: string;
  stripe_invoice_id: string;
  amount_cents: number;
  currency: string;
  status: "succeeded" | "failed" | "refunded" | string;
  occurred_at: string;
}

export interface BillingStatusResponse {
  is_pro_active: boolean;
  subscription: BillingSubscription;
  transactions: BillingTransaction[];
}
