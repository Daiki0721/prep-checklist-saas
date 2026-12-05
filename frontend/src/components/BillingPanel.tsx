import type { BillingStatusResponse } from "../types/billing";
import { formatAmount, formatDateTime } from "../utils/billingFormat";

interface BillingPanelProps {
  billing: BillingStatusResponse | null;
  isCheckoutLoading: boolean;
  message: string | null;
  onUpgrade: () => void;
  onRefresh: () => void;
}

export function BillingPanel({
  billing,
  isCheckoutLoading,
  message,
  onUpgrade,
  onRefresh,
}: BillingPanelProps) {
  const isPro = Boolean(billing?.is_pro_active);
  const subStatus = billing?.subscription?.status ?? "free";
  const transactions = billing?.transactions ?? [];

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <span
            className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ${
              isPro
                ? "bg-emerald-100 text-emerald-800"
                : "bg-slate-100 text-slate-700"
            }`}
          >
            {isPro ? "PRO PLAN" : "FREE PLAN"}
          </span>
          <span className="text-xs text-slate-500">
            Status: <strong className="font-medium text-slate-700">{subStatus}</strong>
          </span>
          {billing?.subscription?.current_period_end && (
            <span className="text-xs text-slate-500">
              • Renews: {formatDateTime(billing.subscription.current_period_end)}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onRefresh}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            Refresh
          </button>

          {!isPro && (
            <button
              type="button"
              onClick={onUpgrade}
              disabled={isCheckoutLoading}
              className="rounded-lg bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
            >
              {isCheckoutLoading ? "Redirecting..." : "Upgrade to Pro"}
            </button>
          )}
        </div>
      </div>

      {message && (
        <div className="rounded-lg bg-amber-50 border border-amber-200 px-3 py-2 text-xs text-amber-900">
          {message}
        </div>
      )}

      <div className="border-t border-slate-100 pt-3">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
          Recent Transactions
        </h3>

        {transactions.length === 0 ? (
          <p className="text-xs text-slate-400">No payment transactions yet.</p>
        ) : (
          <div className="divide-y divide-slate-100 text-xs">
            {transactions.map((tx) => (
              <div
                key={tx.id}
                className="flex flex-wrap items-center justify-between gap-2 py-2"
              >
                <div className="space-y-0.5">
                  <div className="font-medium text-slate-800">
                    {formatAmount(tx.amount_cents, tx.currency)}
                  </div>
                  <div className="text-[11px] text-slate-400">
                    {formatDateTime(tx.occurred_at)}
                  </div>
                </div>

                <span
                  className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                    tx.status === "succeeded"
                      ? "bg-emerald-50 text-emerald-700"
                      : tx.status === "failed"
                      ? "bg-rose-50 text-rose-700"
                      : "bg-slate-100 text-slate-600"
                  }`}
                >
                  {tx.status}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
