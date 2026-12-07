import type { AuthUser, GoogleLoginResponse } from "../types/auth";

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000/api"
).replace(/\/$/, "");

const ACCESS_TOKEN_KEY = "mise_prep_access_token";
const REFRESH_TOKEN_KEY = "mise_prep_refresh_token";
const USER_KEY = "mise_prep_user";

export function getAccessToken(): string | null {
  return localStorage.getItem(ACCESS_TOKEN_KEY);
}

export function getRefreshToken(): string | null {
  return localStorage.getItem(REFRESH_TOKEN_KEY);
}

export function getStoredUser(): AuthUser | null {
  const raw = localStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as AuthUser;
  } catch {
    return null;
  }
}

export function saveAuthSession(data: GoogleLoginResponse): void {
  localStorage.setItem(ACCESS_TOKEN_KEY, data.access);
  localStorage.setItem(REFRESH_TOKEN_KEY, data.refresh);
  localStorage.setItem(USER_KEY, JSON.stringify(data.user));
}

export function clearAuthSession(): void {
  localStorage.removeItem(ACCESS_TOKEN_KEY);
  localStorage.removeItem(REFRESH_TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

export async function loginWithGoogleCredential(
  credential: string
): Promise<GoogleLoginResponse> {
  const res = await fetch(`${API_BASE_URL}/auth/google/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ credential }),
  });

  if (!res.ok) {
    const errBody = await res.json().catch(() => ({}));
    throw new Error(errBody.detail || `Google login failed (${res.status})`);
  }

  const data: GoogleLoginResponse = await res.json();
  saveAuthSession(data);
  return data;
}

export async function fetchCurrentUser(): Promise<AuthUser> {
  const res = await authFetch(`${API_BASE_URL}/auth/me/`);
  if (!res.ok) {
    throw new Error(`Failed to fetch current user (${res.status})`);
  }
  const user: AuthUser = await res.json();
  localStorage.setItem(USER_KEY, JSON.stringify(user));
  return user;
}

async function refreshAccessToken(): Promise<string | null> {
  const refresh = getRefreshToken();
  if (!refresh) return null;

  const res = await fetch(`${API_BASE_URL}/auth/refresh/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh }),
  });

  if (!res.ok) {
    clearAuthSession();
    return null;
  }

  const data = await res.json();
  if (data.access) {
    localStorage.setItem(ACCESS_TOKEN_KEY, data.access);
    return data.access as string;
  }
  return null;
}

/**
 * Authorization: Bearer <token> を自動付与する fetch ラッパー。
 * 401 になった場合は refresh トークンで1度だけ再試行する。
 */
export async function authFetch(
  input: string,
  init: RequestInit = {}
): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = getAccessToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let response = await fetch(input, { ...init, headers });

  if (response.status === 401 && getRefreshToken()) {
    const nextToken = await refreshAccessToken();
    if (nextToken) {
      headers.set("Authorization", `Bearer ${nextToken}`);
      response = await fetch(input, { ...init, headers });
    }
  }

  return response;
}
