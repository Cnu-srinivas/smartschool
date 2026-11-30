import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { renderSignedIn } from "../test-utils";
import { PagesPage, toPageInput } from "./pages-page";

/** Generous limits: these render whole pages and can be slow on a busy machine. */
const SLOW = { timeout: 20_000 };
const WAIT = { timeout: 10_000 };

describe("PagesPage", () => {
  it("lists system pages and creates a page", SLOW, async () => {
    renderSignedIn(<PagesPage />);
    const table = await screen.findByRole("table", { name: "Pages" }, WAIT);
    expect(await within(table).findByText("Home", {}, WAIT)).toBeInTheDocument();
    expect(within(table).getAllByText("System page")).toHaveLength(2);

    await userEvent.click(screen.getByRole("button", { name: "New page" }));
    const sheet = await screen.findByRole("dialog", {}, WAIT);
    await userEvent.click(within(sheet).getByRole("button", { name: "Save" }));
    expect(await within(sheet).findByText("This field is required.")).toBeInTheDocument();

    await userEvent.type(within(sheet).getByLabelText(/^title\*?$/i), "Our History");
    await userEvent.type(within(sheet).getByLabelText(/address \(slug\)/i), "Bad Slug");
    await userEvent.click(within(sheet).getByRole("button", { name: "Save" }));
    expect(
      await within(sheet).findByText(/lower-case letters, digits and single dashes/i),
    ).toBeInTheDocument();

    await userEvent.clear(within(sheet).getByLabelText(/address \(slug\)/i));
    await userEvent.click(within(sheet).getByRole("button", { name: "Save" }));
    expect(await within(table).findByText("Our History", {}, WAIT)).toBeInTheDocument();
    expect(within(table).getByText("/p/our-history")).toBeInTheDocument();
  });
});

describe("toPageInput", () => {
  it("sends nulls for blanks and never a slug for system pages", () => {
    const values = {
      title: " About ",
      slug: "",
      body_html: "<p>x</p>",
      seo_title: " ",
      seo_description: "",
      featured_media_id: null,
      status: "published" as const,
      publish_at: "",
    };
    expect(toPageInput(values, false)).toEqual({
      title: "About",
      slug: null,
      body_html: "<p>x</p>",
      seo_title: null,
      seo_description: null,
      featured_media_id: null,
      status: "published",
      publish_at: null,
    });
    expect(toPageInput({ ...values, slug: "home" }, true)).not.toHaveProperty("slug");
  });
});
