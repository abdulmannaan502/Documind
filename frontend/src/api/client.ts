/**
 * Centralized, typed API client. Every request the frontend makes to
 * the backend goes through this one axios instance — no fetch() calls
 * scattered through components.
 *
 * Responsibilities:
 *  - base URL from VITE_API_URL (the only backend-related env var the
 *    frontend needs — never a secret, just where the API lives)
 *  - attaching the JWT (via lib/token.ts) to every request
 *  - parsing the backend's structured error envelope
 *    ({error: {code, message, details}, request_id}) into ApiError
 *  - on 401, clearing the stored token and broadcasting a
 *    "documind:auth-expired" window event — AuthContext listens for
 *    this and redirects to /login. This is a UX convenience only; the
 *    backend remains the actual authorization boundary regardless of
 *    what the frontend does with a 401.
 */
import axios, { type AxiosError } from "axios";
import { clearToken, getToken } from "../lib/token";

export const API_BASE_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export const AUTH_EXPIRED_EVENT = "documind:auth-expired";

// A session problem (missing/expired/invalid token, deactivated account)
// should force a redirect to /login — NOT a wrong-password response from
// POST /auth/login itself, which is also a 401 but is a normal, in-form
// validation error the login page needs to render, not a logout trigger.
const SESSION_ERROR_CODES = new Set(["MISSING_TOKEN", "TOKEN_EXPIRED", "TOKEN_INVALID", "INACTIVE_USER"]);

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly requestId: string | null;
  readonly details: Record<string, unknown>;

  constructor(
    message: string,
    { code, status, requestId, details }: { code: string; status: number; requestId: string | null; details?: Record<string, unknown> },
  ) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
    this.requestId = requestId;
    this.details = details ?? {};
  }

  get isSessionError(): boolean {
    return this.status === 401 && SESSION_ERROR_CODES.has(this.code);
  }
}

/** Pure transformation: an AxiosError -> our own ApiError. Exported and
 * kept dependency-free (no window/localStorage access) specifically so
 * it's directly unit-testable without needing a live axios instance. */
export function toApiError(error: AxiosError): ApiError {
  if (!error.response) {
    // Network-level failure — the backend itself didn't respond at all.
    return new ApiError("DocuMind is temporarily unavailable. Please try again.", {
      code: "NETWORK_ERROR",
      status: 0,
      requestId: null,
    });
  }

  const { status, data } = error.response;
  const body = data as Partial<{ error: { code: string; message: string; details: Record<string, unknown> }; request_id: string }>;

  return new ApiError(body?.error?.message ?? "An unexpected error occurred.", {
    code: body?.error?.code ?? "HTTP_ERROR",
    status,
    requestId: body?.request_id ?? null,
    details: body?.error?.details,
  });
}

export const apiClient = axios.create({
  baseURL: `${API_BASE_URL}/api/v1`,
  timeout: 60_000, // generation calls can legitimately take a while
});

apiClient.interceptors.request.use((config) => {
  const token = getToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    const apiError = toApiError(error);

    if (apiError.isSessionError) {
      clearToken();
      window.dispatchEvent(new CustomEvent(AUTH_EXPIRED_EVENT));
    }

    return Promise.reject(apiError);
  },
);
