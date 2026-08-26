import { describe, expect, it, vi, beforeEach } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../test/render";
import { LoginPage } from "./LoginPage";
import * as authApi from "../api/auth";
import { ApiError } from "../api/client";

vi.mock("../api/auth");

describe("LoginPage", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.resetAllMocks();
  });

  it("submits credentials and stores the returned token on success", async () => {
    vi.mocked(authApi.login).mockResolvedValue({ access_token: "fake.jwt.token", token_type: "bearer", expires_in: 1800 });
    vi.mocked(authApi.getCurrentUser).mockResolvedValue({
      id: "u1",
      email: "user@example.com",
      is_active: true,
      created_at: "2026-01-01T00:00:00Z",
    });

    renderWithProviders(<LoginPage />);

    await userEvent.type(screen.getByLabelText("Email"), "user@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "a-fine-password");
    await userEvent.click(screen.getByRole("button", { name: "Log in" }));

    await waitFor(() => expect(authApi.login).toHaveBeenCalledWith({ email: "user@example.com", password: "a-fine-password" }));
    expect(localStorage.getItem("documind_access_token")).toBe("fake.jwt.token");
  });

  it("shows the backend's error message on invalid credentials, without redirecting", async () => {
    vi.mocked(authApi.login).mockRejectedValue(
      new ApiError("Invalid email or password", { code: "INVALID_CREDENTIALS", status: 401, requestId: "req-1" }),
    );

    renderWithProviders(<LoginPage />);

    await userEvent.type(screen.getByLabelText("Email"), "user@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "wrong-password");
    await userEvent.click(screen.getByRole("button", { name: "Log in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password");
    expect(localStorage.getItem("documind_access_token")).toBeNull();
  });

  it("requires both fields before calling the API", async () => {
    renderWithProviders(<LoginPage />);
    await userEvent.click(screen.getByRole("button", { name: "Log in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Enter your email and password.");
    expect(authApi.login).not.toHaveBeenCalled();
  });
});
