import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";

import { env } from "@/lib/env";
import { server } from "@/mocks/server";
import { renderWithProviders } from "@/test/render";

import { ContactForm } from "./contact-form";

const API = env.NEXT_PUBLIC_API_URL;

async function fill() {
  await userEvent.type(screen.getByLabelText(/your name/i), "Jamie Doe");
  await userEvent.type(screen.getByLabelText(/your email/i), "jamie@example.com");
  await userEvent.type(screen.getByLabelText(/^subject/i), "Visit");
  await userEvent.type(screen.getByLabelText(/^message/i), "Can we visit next week?");
}

/** Generous limits: these render whole pages and can be slow on a busy machine. */
const SLOW = { timeout: 20_000 };
const WAIT = { timeout: 10_000 };

describe("ContactForm", () => {
  it("validates, sends and confirms", SLOW, async () => {
    const received = vi.fn();
    server.use(
      http.post(`${API}/public/cms/contact`, async ({ request }) => {
        received(await request.json(), request.headers.get("authorization"));
        return HttpResponse.json({ message: "ok" }, { status: 202 });
      }),
    );
    renderWithProviders(<ContactForm />);
    await userEvent.click(screen.getByRole("button", { name: "Send message" }));
    expect(await screen.findAllByText("This field is required.", {}, WAIT)).toHaveLength(4);
    expect(received).not.toHaveBeenCalled();

    await fill();
    await userEvent.click(screen.getByRole("button", { name: "Send message" }));
    expect(await screen.findByText("Message sent", {}, WAIT)).toBeInTheDocument();
    expect(received).toHaveBeenCalledWith(
      {
        name: "Jamie Doe",
        email: "jamie@example.com",
        phone: null,
        subject: "Visit",
        message: "Can we visit next week?",
        website: null,
      },
      null,
    );
  });

  it("keeps the honeypot out of reach and explains rate limits", SLOW, async () => {
    server.use(
      http.post(`${API}/public/cms/contact`, () =>
        HttpResponse.json(
          { error: { code: "rate_limited", message: "Too many requests", details: null } },
          { status: 429 },
        ),
      ),
    );
    renderWithProviders(<ContactForm />);
    const honeypot = document.getElementById("contact-website");
    expect(honeypot).toHaveAttribute("tabindex", "-1");
    expect(honeypot?.closest("[aria-hidden='true']")).not.toBeNull();

    await fill();
    await userEvent.click(screen.getByRole("button", { name: "Send message" }));
    expect(await screen.findByRole("alert", {}, WAIT)).toHaveTextContent(/several messages/i);
  });
});
