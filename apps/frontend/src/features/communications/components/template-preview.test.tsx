import { screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import { env } from "@/lib/env";
import { server } from "@/mocks/server";
import { renderWithProviders } from "@/test/render";

import { TemplatePreview } from "./template-preview";

const URL = `${env.NEXT_PUBLIC_API_URL}/communications/templates/preview`;

describe("TemplatePreview", () => {
  it("renders the server preview for an SMS with the character counter", async () => {
    const bodies: unknown[] = [];
    server.use(
      http.post(URL, async ({ request }) => {
        bodies.push(await request.json());
        return HttpResponse.json({
          subject: null,
          html: null,
          text: "Happy birthday Ann!",
          characters: 19,
          sms_segments: 1,
        });
      }),
    );
    renderWithProviders(
      <TemplatePreview
        channel="sms"
        eventKey="birthday"
        body="Happy birthday {{ first_name }}!"
        delayMs={0}
      />,
    );
    expect(await screen.findByTestId("preview-text")).toHaveTextContent("Happy birthday Ann!");
    expect(screen.getByText("19 characters · 1 SMS")).toBeInTheDocument();
    expect(bodies[0]).toEqual({
      channel: "sms",
      event_key: "birthday",
      subject: null,
      body: "Happy birthday {{ first_name }}!",
    });
  });

  it("renders email HTML inside a sandboxed iframe", async () => {
    server.use(
      http.post(URL, () =>
        HttpResponse.json({
          subject: "Fee reminder: Term 1",
          html: "<p>&lt;b&gt;Bob&lt;/b&gt; owes 1250.00</p>",
          text: "<b>Bob</b> owes 1250.00",
          characters: 23,
          sms_segments: null,
        }),
      ),
    );
    renderWithProviders(
      <TemplatePreview
        channel="email"
        eventKey="fee_due_reminder"
        subject="Fee reminder: {{ fee_name }}"
        body="<p>{{ student_name }} owes {{ amount_due }}</p>"
        delayMs={0}
      />,
    );
    expect(await screen.findByTestId("preview-subject")).toHaveTextContent("Fee reminder: Term 1");
    const frame = screen.getByTitle("Preview");
    expect(frame).toHaveAttribute("sandbox", "");
    expect(frame.getAttribute("srcdoc")).toContain("&lt;b&gt;Bob&lt;/b&gt; owes 1250.00");
  });

  it("lists unknown variables returned by the API", async () => {
    server.use(
      http.post(URL, () =>
        HttpResponse.json(
          {
            error: {
              code: "unknown_template_variables",
              message: "The template uses unknown variables",
              details: { field: "body", unknown: ["password"], allowed: ["school_name"] },
            },
          },
          { status: 422 },
        ),
      ),
    );
    renderWithProviders(<TemplatePreview channel="sms" body="{{ password }}" delayMs={0} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Unknown variables: password");
  });

  it("does not call the API for an empty body", async () => {
    let called = false;
    server.use(
      http.post(URL, () => {
        called = true;
        return HttpResponse.json({});
      }),
    );
    renderWithProviders(<TemplatePreview channel="sms" body="   " delayMs={0} />);
    expect(screen.getByText("Start typing to see a preview.")).toBeInTheDocument();
    await waitFor(() => expect(called).toBe(false));
  });
});
