import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

vi.setConfig({ testTimeout: 20_000 });

import { STUDENT, renderPortal } from "@/features/portal/test-utils";
import { renderWithProviders } from "@/test/render";

import { loanDisplayStatus, parseAccessionList, type Loan, type Member } from "../schemas";
import { IssueDialog, ReturnDialog } from "./loan-dialogs";
import { PortalLibraryPage } from "./portal-library-page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn(), refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/portal/library",
}));

const MEMBER: Member = {
  id: 7,
  member_type: "student",
  student_id: 101,
  staff_id: null,
  card_no: "LS00007",
  is_active: true,
  joined_on: "2026-01-01",
  note: null,
  full_name: "Aisha Khan",
  member_code: "ADM0101",
  class_section: "Class 5 - A",
  person_active: true,
  open_loans: 0,
  overdue_loans: 0,
  unpaid_fines: "0.00",
};

const LOAN: Loan = {
  id: 11,
  copy_id: 3,
  accession_no: "A000003",
  book_id: 2,
  book_title: "World Atlas",
  author: null,
  member_id: 7,
  member_type: "student",
  member_name: "Aisha Khan",
  card_no: "LS00007",
  issued_on: "2026-05-01",
  due_on: "2026-05-15",
  returned_on: null,
  status: "issued",
  renew_count: 0,
  days_overdue: 4,
  fine_estimate: "4.00",
  fines: [],
  note: null,
  return_note: null,
  issued_by: "admin",
};

describe("library helpers", () => {
  it("parses accession lists and shows overdue loans as overdue", () => {
    expect(parseAccessionList(" A-1, A-2\nA-3;; ")).toEqual(["A-1", "A-2", "A-3"]);
    expect(loanDisplayStatus({ status: "issued", days_overdue: 2 })).toBe("overdue");
    expect(loanDisplayStatus({ status: "issued", days_overdue: 0 })).toBe("issued");
    expect(loanDisplayStatus({ status: "returned", days_overdue: 5 })).toBe("returned");
  });
});

describe("IssueDialog", () => {
  it("requires the copy code and sends the member and code", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    renderWithProviders(
      <IssueDialog
        open
        onOpenChange={() => undefined}
        member={MEMBER}
        pending={false}
        onSubmit={onSubmit}
      />,
    );
    expect(screen.getByText("Issue to Aisha Khan (LS00007)")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Issue" }));
    expect(await screen.findByText("This field is required.")).toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();

    await user.type(screen.getByLabelText(/Accession no. or barcode/), " A000003 ");
    await user.click(screen.getByRole("button", { name: "Issue" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit.mock.calls[0]?.[0]).toEqual({
      member_id: 7,
      code: "A000003",
      due_on: null,
      note: null,
    });
  });
});

describe("ReturnDialog", () => {
  it("warns about the overdue fine and only asks for a damage charge when damaged", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    renderWithProviders(
      <ReturnDialog loan={LOAN} pending={false} onClose={() => undefined} onSubmit={onSubmit} />,
    );
    expect(screen.getByText(/4 days late/)).toBeInTheDocument();
    expect(screen.queryByLabelText(/Damage charge/)).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Return" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit.mock.calls[0]?.[0]).toEqual({
      returned_on: null,
      condition: "good",
      damage_charge: null,
      note: null,
    });
  });
});

describe("PortalLibraryPage", () => {
  it("shows the student's card, books out with due dates and the catalogue tab", async () => {
    renderPortal(<PortalLibraryPage />, STUDENT);
    expect(await screen.findByText("LS04501", undefined, { timeout: 8000 })).toBeInTheDocument();
    expect(
      await screen.findByText("Introduction to Physics", undefined, { timeout: 8000 }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Overdue by 3 days/)).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Catalogue" })).toBeInTheDocument();
  });
});
