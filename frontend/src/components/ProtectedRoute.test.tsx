import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AuthProvider } from "../context/AuthContext";
import { ToastProvider } from "../context/ToastContext";
import { ProtectedRoute } from "./ProtectedRoute";
import * as authApi from "../api/auth";

vi.mock("../api/auth");

function renderApp(initialRoute: string) {
  return render(
    <MemoryRouter initialEntries={[initialRoute]}>
      <ToastProvider>
        <AuthProvider>
          <Routes>
            <Route path="/login" element={<div>Login page</div>} />
            <Route element={<ProtectedRoute />}>
              <Route path="/dashboard" element={<div>Dashboard page</div>} />
            </Route>
          </Routes>
        </AuthProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

describe("ProtectedRoute", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.resetAllMocks();
  });

  it("redirects to /login when there is no stored token", async () => {
    renderApp("/dashboard");
    expect(await screen.findByText("Login page")).toBeInTheDocument();
  });

  it("redirects to /login when the stored token is invalid (getCurrentUser fails)", async () => {
    localStorage.setItem("documind_access_token", "a-stale-token");
    vi.mocked(authApi.getCurrentUser).mockRejectedValue(new Error("401"));

    renderApp("/dashboard");
    expect(await screen.findByText("Login page")).toBeInTheDocument();
  });

  it("renders the protected page when a valid session exists", async () => {
    localStorage.setItem("documind_access_token", "a-valid-token");
    vi.mocked(authApi.getCurrentUser).mockResolvedValue({
      id: "u1",
      email: "user@example.com",
      is_active: true,
      created_at: "2026-01-01T00:00:00Z",
    });

    renderApp("/dashboard");
    expect(await screen.findByText("Dashboard page")).toBeInTheDocument();
  });
});
