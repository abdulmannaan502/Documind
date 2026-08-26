import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, act } from "@testing-library/react";
import { AuthProvider } from "./AuthContext";
import { AUTH_EXPIRED_EVENT } from "../api/client";
import { useAuth } from "../hooks/useAuth";
import * as authApi from "../api/auth";

vi.mock("../api/auth");

function Probe() {
  const { isAuthenticated, user } = useAuth();
  return <div>{isAuthenticated ? `authed:${user?.email}` : "not-authed"}</div>;
}

describe("AuthContext / global 401 handling", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.resetAllMocks();
  });

  it("restores a session from a valid stored token on load", async () => {
    localStorage.setItem("documind_access_token", "a-valid-token");
    vi.mocked(authApi.getCurrentUser).mockResolvedValue({
      id: "u1",
      email: "user@example.com",
      is_active: true,
      created_at: "2026-01-01T00:00:00Z",
    });

    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );

    expect(await screen.findByText("authed:user@example.com")).toBeInTheDocument();
  });

  it("clears the authenticated user when the API client broadcasts a session-expired event (e.g. from a 401 on any call)", async () => {
    localStorage.setItem("documind_access_token", "a-valid-token");
    vi.mocked(authApi.getCurrentUser).mockResolvedValue({
      id: "u1",
      email: "user@example.com",
      is_active: true,
      created_at: "2026-01-01T00:00:00Z",
    });

    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    await screen.findByText("authed:user@example.com");

    act(() => {
      window.dispatchEvent(new CustomEvent(AUTH_EXPIRED_EVENT));
    });

    expect(await screen.findByText("not-authed")).toBeInTheDocument();
  });
});
