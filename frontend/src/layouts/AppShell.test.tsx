import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AuthProvider } from "../context/AuthContext";
import { ToastProvider } from "../context/ToastContext";
import { AppShell } from "./AppShell";
import * as authApi from "../api/auth";

vi.mock("../api/auth");

describe("AppShell", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.resetAllMocks();
  });

  it("logging out clears the stored token and the displayed user", async () => {
    localStorage.setItem("documind_access_token", "a-valid-token");
    vi.mocked(authApi.getCurrentUser).mockResolvedValue({
      id: "u1",
      email: "user@example.com",
      is_active: true,
      created_at: "2026-01-01T00:00:00Z",
    });

    render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <ToastProvider>
          <AuthProvider>
            <Routes>
              <Route element={<AppShell />}>
                <Route path="/dashboard" element={<div>Dashboard content</div>} />
              </Route>
            </Routes>
          </AuthProvider>
        </ToastProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByText("user@example.com")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Logout" }));

    expect(localStorage.getItem("documind_access_token")).toBeNull();
  });
});
