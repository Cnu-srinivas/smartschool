import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";

import { env } from "@/lib/env";
import { server } from "@/mocks/server";
import { renderWithProviders } from "@/test/render";

import type { EmailSettings } from "../schemas";
import { EmailSettingsForm } from "./email-settings-page";

vi.mock("@/lib/auth/auth-provider", () => ({
  useAuth: () => ({
    status: "authenticated",
    me: {
      id: 1,
      user_type: "staff",
      role: { id: 1, name: "Super Admin", is_superadmin: true },
      permissions: [],
    },
  }),
}));

const API = env.NEXT_PUBLIC_API_URL;

const SETTINGS: EmailSettings = {
  enabled: false,
  host: "smtp.example.com",
  port: 587,
  security: "starttls",
  username: "mailer",
  from_name: "School",
  from_address: "office@example.com",
  reply_to: null,
  timeout_seconds: 30,
  password_set: true,
  password_source: "database",
  secret_storage: "database",
  effective_source: "database",
  env: {
    backend: "smtp",
    host: "localhost",
    port: 1025,
    from_address: "a@b.co",
    password_set: false,
  },
  updated_at: null,
};

function captureSave() {
  const bodies: Record<string, unknown>[] = [];
  server.use(
    http.put(`${API}/email-settings`, async ({ request }) => {
      bodies.push((await request.json()) as Record<string, unknown>);
      return HttpResponse.json(SETTINGS);
    }),
  );
  return bodies;
}

describe("EmailSettingsForm", { timeout: 30_000 }, () => {
  it("never sends the password unless one is typed", async () => {
    const bodies = captureSave();
    renderWithProviders(<EmailSettingsForm settings={SETTINGS} />);
    expect(screen.getByText("Set (saved)")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).not.toHaveProperty("password");
    expect(bodies[0]).toMatchObject({ host: "smtp.example.com", reply_to: null });

    await userEvent.type(screen.getByLabelText("Password"), "n3w-secret");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[1]?.password).toBe("n3w-secret");
  });

  it("removes the stored password on request", async () => {
    const bodies = captureSave();
    renderWithProviders(<EmailSettingsForm settings={SETTINGS} />);
    await userEvent.click(screen.getByLabelText("Remove the stored value"));
    expect(screen.getByLabelText("Password")).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]?.password).toBe("");
  });

  it("validates the host and sender", async () => {
    const bodies = captureSave();
    renderWithProviders(<EmailSettingsForm settings={SETTINGS} />);
    const host = screen.getByLabelText(/SMTP host/);
    await userEvent.clear(host);
    await userEvent.type(host, "bad host!");
    const from = screen.getByLabelText(/Sender address/);
    await userEvent.clear(from);
    await userEvent.type(from, "nope");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(
      await screen.findByText("Enter a host name such as smtp.example.com."),
    ).toBeInTheDocument();
    expect(screen.getByText("Enter a valid email address.")).toBeInTheDocument();
    expect(bodies).toHaveLength(0);
  });

  it("disables the password when secrets are environment-only", () => {
    renderWithProviders(
      <EmailSettingsForm
        settings={{
          ...SETTINGS,
          secret_storage: "environment",
          password_set: false,
          password_source: null,
        }}
      />,
    );
    expect(screen.getByLabelText("Password")).toBeDisabled();
    expect(screen.getByText(/Set SMTP_PASSWORD in the server environment/)).toBeInTheDocument();
    expect(screen.getByText("Not set")).toBeInTheDocument();
  });
});
