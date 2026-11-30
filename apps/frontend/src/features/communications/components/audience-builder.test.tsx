import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { env } from "@/lib/env";
import { server } from "@/mocks/server";
import { renderWithProviders } from "@/test/render";

import { EMPTY_AUDIENCE, audienceToApi, isAudienceEmpty, type Audience } from "../schemas";
import { AudienceBuilder } from "./audience-builder";

const API = `${env.NEXT_PUBLIC_API_URL}/communications/audience`;

function mockAudienceApi(previews: unknown[]) {
  server.use(
    http.get(`${API}/roles`, () =>
      HttpResponse.json([
        { id: 1, name: "Teacher" },
        { id: 2, name: "Accountant" },
      ]),
    ),
    http.get(`${API}/class-sections`, () =>
      HttpResponse.json([
        { id: 11, label: "Class 5 - A", class_id: 5, class_name: "Class 5", section_name: "A" },
        { id: 12, label: "Class 5 - B", class_id: 5, class_name: "Class 5", section_name: "B" },
      ]),
    ),
    http.get(`${API}/search`, ({ request }) => {
      const q = new URL(request.url).searchParams.get("q");
      return HttpResponse.json(
        q === "ann"
          ? [
              {
                type: "student",
                id: 7,
                name: "Ann Lee",
                description: "ADM007",
                email: "ann@example.com",
                phone: null,
              },
            ]
          : [],
      );
    }),
    http.post(`${API}/preview`, async ({ request }) => {
      previews.push(await request.json());
      return HttpResponse.json({ total: 3, with_email: 2, with_phone: 1, sample: [] });
    }),
  );
}

let latest: Audience = EMPTY_AUDIENCE;

function Harness() {
  const [value, setValue] = useState<Audience>(EMPTY_AUDIENCE);
  latest = value;
  return <AudienceBuilder value={value} onChange={setValue} />;
}

describe("AudienceBuilder", () => {
  it("builds roles, classes and individuals and previews the recipient count", async () => {
    const previews: unknown[] = [];
    mockAudienceApi(previews);
    const user = userEvent.setup();
    renderWithProviders(<Harness />);

    await user.click(await screen.findByLabelText("Teacher"));
    // the class checkbox selects every section of the class
    await user.click(await screen.findByLabelText("Class 5"));
    expect(screen.getByLabelText("A")).toBeChecked();
    expect(screen.getByLabelText("B")).toBeChecked();
    await user.click(screen.getByLabelText("Their guardians"));

    await user.type(screen.getByRole("searchbox"), "ann");
    await user.click(await screen.findByRole("button", { name: "Add Ann Lee" }));
    expect(screen.getByRole("list", { name: "Selected people" })).toHaveTextContent("Ann Lee");

    await waitFor(() =>
      expect(latest).toMatchObject({
        role_ids: [1],
        class_section_ids: [11, 12],
        class_targets: ["students"],
        individuals: [{ type: "student", id: 7, label: "Ann Lee" }],
      }),
    );

    await user.click(screen.getByRole("button", { name: "Count recipients" }));
    expect(await screen.findByTestId("audience-count")).toHaveTextContent(
      "3 recipients · 2 with email · 1 with phone",
    );
    // UI-only labels are stripped before calling the API
    expect(previews[0]).toEqual({
      audience: {
        ...EMPTY_AUDIENCE,
        role_ids: [1],
        class_section_ids: [11, 12],
        class_targets: ["students"],
        individuals: [{ type: "student", id: 7 }],
      },
    });

    await user.click(screen.getByRole("button", { name: "Remove Ann Lee" }));
    await waitFor(() => expect(latest.individuals).toEqual([]));
  });

  it("disables the count button for an empty audience", async () => {
    mockAudienceApi([]);
    renderWithProviders(<Harness />);
    expect(screen.getByRole("button", { name: "Count recipients" })).toBeDisabled();
  });
});

describe("audience helpers", () => {
  it("treats class sections without targets as empty", () => {
    expect(isAudienceEmpty(EMPTY_AUDIENCE)).toBe(true);
    expect(isAudienceEmpty({ ...EMPTY_AUDIENCE, class_section_ids: [1], class_targets: [] })).toBe(
      true,
    );
    expect(isAudienceEmpty({ ...EMPTY_AUDIENCE, all_guardians: true })).toBe(false);
    expect(
      audienceToApi({ ...EMPTY_AUDIENCE, individuals: [{ type: "staff", id: 3, label: "X" }] })
        .individuals,
    ).toEqual([{ type: "staff", id: 3 }]);
  });
});
