import type { ReactElement } from "react";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider } from "../context/AuthContext";
import { ToastProvider } from "../context/ToastContext";
import { Toaster } from "../components/Toaster";

/** Renders a component wrapped in the same providers App.tsx uses, on a
 * MemoryRouter so route-dependent components (useNavigate, Link, etc.)
 * work in tests without a real browser URL. Includes <Toaster /> (as
 * App.tsx does, mounted once alongside the routed page) so tests that
 * trigger a toast can actually observe it, not just the context state. */
export function renderWithProviders(ui: ReactElement, { route = "/" }: { route?: string } = {}) {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <ToastProvider>
        <AuthProvider>{ui}</AuthProvider>
        <Toaster />
      </ToastProvider>
    </MemoryRouter>,
  );
}
