import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { env } from "@/lib/env";
import { server } from "@/mocks/server";
import { renderWithProviders } from "@/test/render";

import type { CustomFieldDefinition, CustomValues } from "../schemas";
import { CustomFieldsSection } from "./custom-field-inputs";

const API = env.NEXT_PUBLIC_API_URL;

function definition(overrides: Partial<CustomFieldDefinition>): CustomFieldDefinition {
  return {
    id: 1,
    entity: "student",
    key: "field",
    label: "Field",
    field_type: "text",
    options: [],
    is_required: false,
    validation: {},
    help_text: null,
    visible_on_table: false,
    visible_on_portal: false,
    sort_order: 0,
    is_active: true,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function Harness({ onValues }: { onValues: (v: CustomValues) => void }) {
  const [values, setValues] = useState<CustomValues>({ legacy: "kept" });
  return (
    <CustomFieldsSection
      entity="student"
      values={values}
      errors={{ allergies: "Must be at most 5 characters" }}
      onChange={(next) => {
        setValues(next);
        onValues(next);
      }}
    />
  );
}

describe("CustomFieldsSection", () => {
  it("renders the active definitions and edits values without dropping other keys", async () => {
    server.use(
      http.get(`${API}/custom-fields/active`, () =>
        HttpResponse.json([
          definition({ id: 1, key: "allergies", label: "Allergies", is_required: true }),
          definition({
            id: 2,
            key: "clubs",
            label: "Clubs",
            field_type: "multiselect",
            options: ["Chess", "Music"],
          }),
          definition({ id: 3, key: "bus", label: "Uses the bus", field_type: "checkbox" }),
        ]),
      ),
    );
    const onValues = vi.fn();
    renderWithProviders(<Harness onValues={onValues} />);

    const allergies = await screen.findByLabelText(/Allergies/);
    expect(allergies).toHaveAttribute("aria-required", "true");
    expect(allergies).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText("Must be at most 5 characters")).toBeInTheDocument();

    await userEvent.type(allergies, "Nuts");
    expect(onValues).toHaveBeenLastCalledWith({ legacy: "kept", allergies: "Nuts" });

    await userEvent.click(screen.getByLabelText("Music"));
    await userEvent.click(screen.getByLabelText("Chess"));
    // options keep the definition order
    expect(onValues).toHaveBeenLastCalledWith({
      legacy: "kept",
      allergies: "Nuts",
      clubs: ["Chess", "Music"],
    });

    await userEvent.click(screen.getByLabelText("Uses the bus"));
    expect(onValues.mock.lastCall?.[0]).toMatchObject({ bus: true });
  });

  it("renders nothing when the entity has no custom fields", async () => {
    server.use(http.get(`${API}/custom-fields/active`, () => HttpResponse.json([])));
    const { container } = renderWithProviders(<Harness onValues={() => undefined} />);
    await vi.waitFor(() => expect(container.querySelector(".animate-pulse")).toBeNull());
    expect(screen.queryByText("Additional details")).not.toBeInTheDocument();
  });
});
