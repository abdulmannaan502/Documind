import { ApiError } from "../api/client";

/** Turns any caught error into a short, safe, user-facing message —
 * never a stack trace, never raw backend internals. When the backend
 * supplied a request_id, it's appended so a user can quote it in a
 * support request without the UI dumping any other internal detail. */
export function friendlyErrorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 0) {
      return "DocuMind is temporarily unavailable. Please try again.";
    }
    const suffix = err.requestId ? ` (Reference: ${err.requestId.slice(0, 8)})` : "";
    return `${err.message}${suffix}`;
  }
  return "Something went wrong. Please try again.";
}

export function errorCode(err: unknown): string | null {
  return err instanceof ApiError ? err.code : null;
}
