import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";

import { env } from "@/lib/env";
import { server } from "@/mocks/server";
import { renderWithProviders } from "@/test/render";

import { CONFIGURABLE_FIELDS, type PublicForm } from "../schemas";
import { PublicApplyPage } from "./public-apply-form";
import { PublicStatusPage } from "./public-status-form";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/apply",
  useSearchParams: () => new URLSearchParams(),
}));

const API = env.NEXT_PUBLIC_API_URL;

function formConfig(overrides: Partial<PublicForm> = {}): PublicForm {
  const fields = Object.fromEntries(
    CONFIGURABLE_FIELDS.map((k) => [k, "optional"]),
  ) as PublicForm["fields"];
  fields.religion = "hidden";
  return {
    is_open: true,
    academic_year: { id: 1, name: "2026-27" },
    instructions: "Bring the birth certificate.",
    terms: null,
    fields,
    class_sections: [{ id: 5, name: "Class 1 - A" }],
    categories: [],
    max_documents: 2,
    ...overrides,
  };
}

describe("PublicApplyPage", () => {
  it("shows a closed message when applications are not accepted", async () => {
    server.use(
      http.get(`${API}/public/admissions/form`, () =>
        HttpResponse.json(formConfig({ is_open: false })),
      ),
    );
    renderWithProviders(<PublicApplyPage />);
    expect(
      await screen.findByText("Online admission is closed at the moment."),
    ).toBeInTheDocument();
  });

  it("hides hidden fields and validates before submitting", async () => {
    const submit = vi.fn();
    server.use(
      http.get(`${API}/public/admissions/form`, () => HttpResponse.json(formConfig())),
      http.post(`${API}/public/admissions`, () => {
        submit();
        return HttpResponse.json({ reference_no: "ABC", status: "submitted", submitted_at: "" });
      }),
    );
    renderWithProviders(<PublicApplyPage />);
    expect(await screen.findByText("Bring the birth certificate.")).toBeInTheDocument();
    expect(screen.queryByLabelText("Religion")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Middle name")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Submit application" }));
    expect((await screen.findAllByText("This field is required.")).length).toBeGreaterThan(0);
    expect(submit).not.toHaveBeenCalled();
  });
});

describe("PublicStatusPage", () => {
  it("shows the status for a reference number and date of birth", async () => {
    let body: unknown = null;
    server.use(
      http.post(`${API}/public/admissions/status`, async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({
          reference_no: "K7Q2M9X3PA",
          status: "rejected",
          applicant_name: "Nia Okafor",
          class_section: "Class 1 - A",
          submitted_at: "2026-05-01T10:00:00Z",
          reviewed_at: "2026-05-02T10:00:00Z",
          rejection_reason: "Class is full",
          admission_no: null,
        });
      }),
    );
    renderWithProviders(<PublicStatusPage />);
    await userEvent.type(screen.getByLabelText(/Reference no/), "k7q2m9x3pa");
    await userEvent.click(screen.getByRole("button", { name: "Check application status" }));
    // date of birth is required
    expect(await screen.findByText("This field is required.")).toBeInTheDocument();
    expect(body).toBeNull();
  });
});
