import { describe, expect, it, vi, beforeEach } from "vitest";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../test/render";
import { RegisterPage } from "./RegisterPage";
import * as authApi from "../api/auth";
import { ApiError } from "../api/client";

vi.mock("../api/auth");

describe("RegisterPage", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("rejects a too-short password before calling the API (mirrors backend MIN_PASSWORD_LENGTH)", async () => {
    renderWithProviders(<RegisterPage />);

    await userEvent.type(screen.getByLabelText("Email"), "user@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "short");
    await userEvent.type(screen.getByLabelText("Confirm password"), "short");
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/at least 8 characters/);
    expect(authApi.register).not.toHaveBeenCalled();
  });

  it("rejects mismatched passwords before calling the API", async () => {
    renderWithProviders(<RegisterPage />);

    await userEvent.type(screen.getByLabelText("Email"), "user@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "a-fine-password");
    await userEvent.type(screen.getByLabelText("Confirm password"), "a-different-password");
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Passwords do not match.");
    expect(authApi.register).not.toHaveBeenCalled();
  });

  it("calls the register API with matching valid passwords", async () => {
    vi.mocked(authApi.register).mockResolvedValue({
      id: "u1",
      email: "user@example.com",
      is_active: true,
      created_at: "2026-01-01T00:00:00Z",
    });

    renderWithProviders(<RegisterPage />);

    await userEvent.type(screen.getByLabelText("Email"), "user@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "a-fine-password");
    await userEvent.type(screen.getByLabelText("Confirm password"), "a-fine-password");
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));

    expect(authApi.register).toHaveBeenCalledWith({ email: "user@example.com", password: "a-fine-password" });
  });

  it("surfaces a duplicate-email error from the backend", async () => {
    vi.mocked(authApi.register).mockRejectedValue(
      new ApiError("Email already registered", { code: "EMAIL_ALREADY_REGISTERED", status: 409, requestId: "req-2" }),
    );

    renderWithProviders(<RegisterPage />);

    await userEvent.type(screen.getByLabelText("Email"), "user@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "a-fine-password");
    await userEvent.type(screen.getByLabelText("Confirm password"), "a-fine-password");
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Email already registered");
  });
});
