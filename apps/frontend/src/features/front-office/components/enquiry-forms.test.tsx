import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { renderWithProviders } from "@/test/render";

import type { Enquiry } from "../schemas";
import { ConvertEnquiryDialog, EnquiryFormSheet, emptyEnquiry } from "./enquiry-forms";

const ENQUIRY: Enquiry = {
  id: 7,
  name: "Maya Rao",
  phone: "+91 98450 00001",
  email: "maya@example.com",
  address: "12 Lake Road",
  description: null,
  note: null,
  enquiry_date: "2026-10-01",
  next_follow_up_date: null,
  school_class: { id: 1, name: "Class 1" },
  source: null,
  reference: null,
  assigned_staff: null,
  no_of_children: 1,
  status: "active",
  is_overdue: false,
  follow_up_count: 0,
  last_follow_up_date: null,
  created_by: "admin",
  created_at: "2026-10-01T09:00:00Z",
  updated_at: "2026-10-01T09:00:00Z",
  admission: null,
  converted_at: null,
};

describe("EnquiryFormSheet", () => {
  it("requires the enquirer and a valid phone", async () => {
    const onSubmit = vi.fn();
    renderWithProviders(
      <EnquiryFormSheet
        open
        enquiry={null}
        pending={false}
        onOpenChange={() => undefined}
        onSubmit={onSubmit}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("This field is required.")).toBeInTheDocument();
    expect(screen.getByText("Enter a valid phone number")).toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("rejects a next follow-up before the enquiry date", async () => {
    const onSubmit = vi.fn();
    renderWithProviders(
      <EnquiryFormSheet
        open
        enquiry={null}
        pending={false}
        onOpenChange={() => undefined}
        onSubmit={onSubmit}
        initialValues={{
          ...emptyEnquiry(),
          name: "Parent",
          phone: "555-0100",
          enquiry_date: "2026-10-10",
          next_follow_up_date: "2026-10-01",
        }}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(
      await screen.findByText("The end date must be after the start date."),
    ).toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("submits a valid enquiry", async () => {
    const onSubmit = vi.fn();
    renderWithProviders(
      <EnquiryFormSheet
        open
        enquiry={ENQUIRY}
        pending={false}
        onOpenChange={() => undefined}
        onSubmit={onSubmit}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit.mock.calls[0]?.[0]).toMatchObject({
      name: "Maya Rao",
      phone: "+91 98450 00001",
      class_id: 1,
    });
  });
});

describe("ConvertEnquiryDialog", () => {
  it("pre-fills the guardian from the enquiry and needs the child's details", async () => {
    const onSubmit = vi.fn();
    renderWithProviders(
      <ConvertEnquiryDialog
        open
        enquiry={ENQUIRY}
        pending={false}
        onOpenChange={() => undefined}
        onSubmit={onSubmit}
      />,
    );
    expect(screen.getByLabelText(/Guardian name/)).toHaveValue("Maya Rao");
    expect(screen.getByDisplayValue("maya@example.com")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Create application" }));
    // Class-section, first name, gender and date of birth are required.
    expect((await screen.findAllByText("This field is required.")).length).toBeGreaterThanOrEqual(
      3,
    );
    expect(onSubmit).not.toHaveBeenCalled();
  });
});
