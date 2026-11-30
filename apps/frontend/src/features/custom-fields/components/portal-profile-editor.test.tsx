import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";

import { env } from "@/lib/env";
import { server } from "@/mocks/server";
import { renderWithProviders } from "@/test/render";

import type { PortalEditableField } from "../schemas";
import { EditDialog } from "./portal-profile-editor";

const API = env.NEXT_PUBLIC_API_URL;

const FIELDS: PortalEditableField[] = [
  {
    key: "mobile_no",
    target: "student",
    group: "contact",
    label: null,
    field_type: null,
    options: [],
    is_required: false,
    value: "+100",
  },
  {
    key: "father_phone",
    target: "guardian",
    group: "family",
    label: null,
    field_type: null,
    options: [],
    is_required: false,
    value: "+200",
  },
  {
    key: "custom:allergies",
    target: "custom",
    group: "custom",
    label: "Allergies",
    field_type: "text",
    options: [],
    is_required: false,
    value: null,
  },
];

describe("portal profile EditDialog", () => {
  it("sends only the changed fields and shows the server's field errors", async () => {
    const sent = vi.fn();
    server.use(
      http.patch(`${API}/portal/students/7/profile`, async ({ request }) => {
        const body = (await request.json()) as { fields: Record<string, unknown> };
        sent(body.fields);
        return HttpResponse.json(
          {
            error: {
              code: "validation_error",
              message: "Some fields are invalid",
              details: [
                { loc: ["body", "fields", "mobile_no"], msg: "Enter a valid phone", type: "x" },
              ],
            },
          },
          { status: 422 },
        );
      }),
    );
    renderWithProviders(
      <EditDialog
        studentId={7}
        open
        onOpenChange={() => undefined}
        fields={FIELDS}
        requiresApproval
      />,
    );
    const mobile = screen.getByLabelText("Mobile number");
    expect(mobile).toHaveValue("+100");
    await userEvent.clear(mobile);
    await userEvent.type(mobile, "call me");
    await userEvent.type(screen.getByLabelText("Allergies"), "Nuts");
    await userEvent.click(screen.getByRole("button", { name: "Send for approval" }));

    expect(await screen.findByText("Enter a valid phone")).toBeInTheDocument();
    expect(sent).toHaveBeenCalledWith({ mobile_no: "call me", "custom:allergies": "Nuts" });
    expect(screen.getByLabelText("Mobile number")).toHaveAttribute("aria-invalid", "true");
  });

  it("does not submit when nothing changed", async () => {
    const sent = vi.fn();
    server.use(
      http.patch(`${API}/portal/students/7/profile`, () => {
        sent();
        return HttpResponse.json({ status: "applied", request: null });
      }),
    );
    renderWithProviders(
      <EditDialog
        studentId={7}
        open
        onOpenChange={() => undefined}
        fields={FIELDS}
        requiresApproval={false}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(sent).not.toHaveBeenCalled();
  });
});
