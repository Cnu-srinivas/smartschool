import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PARENT, STUDENT, renderSignedIn } from "@/features/certificates/test-utils";
import { env } from "@/lib/env";
import { db } from "@/mocks/db";
import { server } from "@/mocks/server";

import { PortalCvPage } from "./portal-cv-page";

describe("PortalCvPage", () => {
  beforeEach(() => {
    // The Student CV module is off by default (as in legacy); the school switched it on.
    db.settings.modules = { ...db.settings.modules, student_cv: true };
  });

  it("lets a student fill in their CV", async () => {
    const saved = vi.fn();
    server.use(
      http.put(`${env.NEXT_PUBLIC_API_URL}/portal/students/:sid/cv`, async ({ request }) => {
        saved(await request.clone().json());
        return undefined; // fall through to the module mock
      }),
    );
    renderSignedIn(<PortalCvPage />, STUDENT);
    expect(await screen.findByText(/keep your cv up to date/i)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/career objective/i), "Become an engineer");
    await userEvent.click(screen.getByRole("button", { name: "Save CV" }));
    await waitFor(() => expect(saved).toHaveBeenCalledTimes(1));
    expect(saved.mock.calls[0]?.[0]).toMatchObject({ objective: "Become an engineer" });
    expect(await screen.findByDisplayValue("Become an engineer")).toBeInTheDocument();
  });

  it("is read-only for parents", async () => {
    renderSignedIn(<PortalCvPage />, PARENT);
    expect(await screen.findByText("Your school maintains this CV.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save CV" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download PDF" })).toBeInTheDocument();
  });

  it("shows the disabled page when the module is off", async () => {
    db.settings.modules = { ...db.settings.modules, student_cv: false };
    renderSignedIn(<PortalCvPage />, STUDENT);
    expect(await screen.findByText("This section is not enabled")).toBeInTheDocument();
  });
});
