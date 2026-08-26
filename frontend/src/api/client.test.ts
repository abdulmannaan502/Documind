import { describe, expect, it } from "vitest";
import type { AxiosError } from "axios";
import { toApiError } from "./client";

function makeAxiosError(status: number, body: unknown): AxiosError {
  return {
    isAxiosError: true,
    name: "AxiosError",
    message: "Request failed",
    toJSON: () => ({}),
    response: { status, data: body, statusText: "", headers: {}, config: {} as never },
  } as AxiosError;
}

describe("toApiError", () => {
  it("parses the backend's structured error envelope", () => {
    const err = makeAxiosError(404, {
      error: { code: "DOCUMENT_NOT_FOUND", message: "Document not found" },
      request_id: "abc123",
    });

    const apiError = toApiError(err);

    expect(apiError.code).toBe("DOCUMENT_NOT_FOUND");
    expect(apiError.status).toBe(404);
    expect(apiError.message).toBe("Document not found");
    expect(apiError.requestId).toBe("abc123");
  });

  it("treats a missing/expired/invalid token 401 as a session error", () => {
    const err = makeAxiosError(401, { error: { code: "TOKEN_EXPIRED", message: "Access token has expired" } });
    expect(toApiError(err).isSessionError).toBe(true);
  });

  it("does NOT treat a wrong-password login 401 as a session error", () => {
    const err = makeAxiosError(401, { error: { code: "INVALID_CREDENTIALS", message: "Invalid email or password" } });
    expect(toApiError(err).isSessionError).toBe(false);
  });

  it("falls back to a safe message for a network-level failure (no response at all)", () => {
    const err = { isAxiosError: true, message: "Network Error", toJSON: () => ({}) } as AxiosError;
    const apiError = toApiError(err);
    expect(apiError.status).toBe(0);
    expect(apiError.code).toBe("NETWORK_ERROR");
    expect(apiError.message).toContain("temporarily unavailable");
  });

  it("falls back to a generic code/message when the body isn't the expected shape", () => {
    const err = makeAxiosError(500, "plain text error, not JSON");
    const apiError = toApiError(err);
    expect(apiError.code).toBe("HTTP_ERROR");
    expect(apiError.message).toBe("An unexpected error occurred.");
  });
});
