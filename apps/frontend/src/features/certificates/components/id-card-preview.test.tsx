import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { renderWithProviders } from "@/test/render";

import { emptyIdCardTemplate, type IdCardField } from "../schemas";
import { IdCardPreview } from "./id-card-preview";

const REGISTRY: IdCardField[] = [
  { key: "admission_no", label: "Admission No", sample: "ADM00042" },
  { key: "class_section", label: "Class", sample: "Class 5 - A" },
  { key: "blood_group", label: "Blood Group", sample: "O+" },
];

describe("IdCardPreview", () => {
  it("shows only the chosen fields, in registry order, with the school override", () => {
    renderWithProviders(
      <IdCardPreview
        kind="student"
        values={{
          ...emptyIdCardTemplate("student"),
          fields: ["blood_group", "admission_no"],
          school_name: "Hill School",
          valid_until: "2027-03-31",
        }}
        registry={REGISTRY}
        schoolName="Settings School"
      />,
    );
    const card = screen.getByRole("figure", { name: "ID card preview" });
    expect(within(card).getByText("Hill School")).toBeInTheDocument();
    expect(within(card).queryByText("Settings School")).not.toBeInTheDocument();
    const terms = within(card)
      .getAllByRole("term")
      .map((el) => el.textContent);
    expect(terms).toEqual(["Blood Group", "Admission No"]);
    expect(within(card).queryByText("Class")).not.toBeInTheDocument();
    expect(within(card).getByText("Valid until 2027-03-31")).toBeInTheDocument();
    expect(screen.queryByTestId("barcode-placeholder")).not.toBeInTheDocument();
  });

  it("switches to the vertical layout and shows the barcode", () => {
    renderWithProviders(
      <IdCardPreview
        kind="staff"
        values={{ ...emptyIdCardTemplate("staff"), layout: "vertical", show_barcode: true }}
        registry={[]}
        schoolName="Settings School"
      />,
    );
    expect(screen.getByTestId("id-card-preview")).toHaveAttribute("data-layout", "vertical");
    expect(screen.getByTestId("barcode-placeholder")).toBeInTheDocument();
    expect(screen.getByText("Settings School")).toBeInTheDocument();
  });
});
