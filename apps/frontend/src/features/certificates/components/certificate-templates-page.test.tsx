import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { ADMIN, TEACHER, renderSignedIn } from "../test-utils";
import { CertificateTemplatesPage } from "./certificate-templates-page";

describe("CertificateTemplatesPage", () => {
  it("lists templates and validates the template form", async () => {
    renderSignedIn(<CertificateTemplatesPage />, ADMIN);
    expect(await screen.findByText("Bonafide certificate")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Add template" }));
    const sheet = await screen.findByRole("dialog");
    await userEvent.type(within(sheet).getByLabelText(/serial prefix/i), "B-1");
    await userEvent.click(within(sheet).getByRole("button", { name: "Save" }));
    expect(await within(sheet).findByText("This field is required.")).toBeInTheDocument();
    expect(
      within(sheet).getByText("Use letters, numbers, hyphens or underscores only"),
    ).toBeInTheDocument();
    // Placeholders come from the registry and can be inserted.
    expect(await within(sheet).findByRole("button", { name: "student.full_name" })).toBeVisible();
  });

  it("creates a template", async () => {
    renderSignedIn(<CertificateTemplatesPage />, ADMIN);
    await userEvent.click(await screen.findByRole("button", { name: "Add template" }));
    const sheet = await screen.findByRole("dialog");
    await userEvent.type(within(sheet).getByLabelText(/^name/i), "Transfer certificate");
    await userEvent.type(within(sheet).getByLabelText(/serial prefix/i), "TC");
    await userEvent.click(within(sheet).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByText("Transfer certificate")).toBeInTheDocument();
    expect(screen.getByText("TC")).toBeInTheDocument();
  });

  it("shows the permission page without certificate access", async () => {
    renderSignedIn(<CertificateTemplatesPage />, TEACHER);
    expect(await screen.findByText(/permission/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add template" })).not.toBeInTheDocument();
  });
});
