import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AuthProvider } from "@/lib/auth/auth-provider";
import { renderWithProviders } from "@/test/render";

import { LoginForm } from "./login-form";

const replace = vi.fn();
let search = new URLSearchParams();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace, push: vi.fn(), refresh: vi.fn() }),
  useSearchParams: () => search,
  usePathname: () => "/login",
}));

function renderLogin() {
  return renderWithProviders(
    <AuthProvider>
      <LoginForm />
    </AuthProvider>,
  );
}

describe("LoginForm", () => {
  beforeEach(() => {
    replace.mockReset();
    search = new URLSearchParams();
  });

  it("validates required fields before calling the API", async () => {
    renderLogin();
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findAllByText("This field is required.")).toHaveLength(2);
    expect(screen.getByLabelText(/Username/)).toHaveAttribute("aria-invalid", "true");
    expect(replace).not.toHaveBeenCalled();
  });

  it("shows an error for invalid credentials", async () => {
    renderLogin();
    await userEvent.type(screen.getByLabelText(/Username/), "admin");
    await userEvent.type(screen.getByLabelText(/Password/), "wrong-password");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid username or password.");
    expect(replace).not.toHaveBeenCalled();
  });

  it("redirects staff to /admin and respects a safe ?next=", async () => {
    search = new URLSearchParams({ next: "/admin/settings/roles" });
    renderLogin();
    await userEvent.type(screen.getByLabelText(/Username/), "admin");
    await userEvent.type(screen.getByLabelText(/Password/), "admin123");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/admin/settings/roles"));
  });

  it("sends parents to the portal even when next points at /admin", async () => {
    search = new URLSearchParams({ next: "/admin/settings" });
    renderLogin();
    await userEvent.type(screen.getByLabelText(/Username/), "parent");
    await userEvent.type(screen.getByLabelText(/Password/), "parent123");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/portal"));
  });
});
