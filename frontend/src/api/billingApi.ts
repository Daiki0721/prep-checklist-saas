import type { BillingStatusResponse } from "../types/billing";
import { authFetch } from "./authClient";

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000/api"
).replace(/\/$/, "");

export async function fetchBillingStatus(): Promise<BillingStatusResponse> {
  const response = await fetch(`${API_BASE_URL}/billing/status/`);
  if (!response.ok) {
    throw new Error(`Failed to fetch billing status (${response.status})`);
  }
  return response.json();
}

export async function createCheckoutSession(): Promise<{
  checkout_url: string;
  session_id: string;
}> {
  const response = await authFetch(`${API_BASE_URL}/billing/create-checkout-session/`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
  });
  if (!response.ok) {
    const errorBody = await response.json().catch(() => ({}));
    throw new Error(errorBody.detail || `Failed to create checkout session (${response.status})`);
  }
  return response.json();
}
