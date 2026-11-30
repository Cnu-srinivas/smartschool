import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { renderWithProviders } from "@/test/render";

import type { CvData } from "../schemas";
import { CvEditor } from "./cv-editor";

const EMPTY: CvData = {
  objective: null,
  education: [],
  experience: [],
  skills: [],
  achievements: [],
  languages: [],
  hobbies: [],
  references: [],
};

describe("CvEditor", () => {
  it("requires the main field of a new item and sends nulls for blanks", async () => {
    const onSubmit = vi.fn();
    renderWithProviders(
      <CvEditor initial={EMPTY} printedSections={["education"]} onSubmit={onSubmit} />,
    );
    // Sections outside the CV settings are marked as not printed.
    expect(screen.getAllByText("Not printed").length).toBeGreaterThan(0);
    await userEvent.click(screen.getAllByRole("button", { name: "Add" })[0] as HTMLElement);
    await userEvent.click(screen.getByRole("button", { name: "Save CV" }));
    expect(await screen.findByText("This field is required.")).toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();

    await userEvent.type(screen.getByLabelText(/course/i), "Grade 12");
    await userEvent.click(screen.getByRole("button", { name: "Save CV" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    const body = onSubmit.mock.calls[0]?.[0] as CvData;
    expect(body.education).toEqual([
      { course: "Grade 12", institution: null, year: null, detail: null },
    ]);
    expect(body.objective).toBeNull();
  });

  it("is read-only when editing is not allowed", () => {
    renderWithProviders(
      <CvEditor
        initial={{ ...EMPTY, hobbies: ["Chess"] }}
        printedSections={["hobbies"]}
        readOnly
        onSubmit={() => undefined}
      />,
    );
    expect(screen.queryByRole("button", { name: "Save CV" })).not.toBeInTheDocument();
    expect(screen.getByDisplayValue("Chess")).toBeDisabled();
  });
});
