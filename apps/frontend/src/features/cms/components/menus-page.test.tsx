import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { ADMIN, TEACHER, renderSignedIn } from "../test-utils";
import { MenusPage } from "./menus-page";

function topLevelLabels() {
  const list = screen.getByRole("list", { name: "Header menu" });
  return within(list)
    .getAllByRole("listitem")
    .map((li) => li.querySelector("span.font-medium")?.textContent);
}

/** Generous limits: these render whole pages and can be slow on a busy machine. */
const SLOW = { timeout: 20_000 };
const WAIT = { timeout: 10_000 };

describe("MenusPage", () => {
  it("reorders and nests items with the buttons", SLOW, async () => {
    renderSignedIn(<MenusPage />, ADMIN);
    expect(await screen.findByText("About", {}, WAIT)).toBeInTheDocument();
    expect(topLevelLabels()).toEqual(["About", "News"]);

    await userEvent.click(screen.getByRole("button", { name: "Move News up" }));
    await waitFor(() => expect(topLevelLabels()).toEqual(["News", "About"]), WAIT);

    await userEvent.click(screen.getByRole("button", { name: "Move About into the item above" }));
    expect(
      await screen.findByRole("list", { name: "Sub-items of News" }, WAIT),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Move About to the top level" })).toBeInTheDocument();
  });

  it("validates new external links", SLOW, async () => {
    renderSignedIn(<MenusPage />, ADMIN);
    await userEvent.click(await screen.findByRole("button", { name: "Add menu item" }, WAIT));
    const dialog = await screen.findByRole("dialog", {}, WAIT);
    await userEvent.type(within(dialog).getByLabelText(/^label/i), "Blog");
    await userEvent.click(within(dialog).getByRole("combobox", { name: /links to/i }));
    await userEvent.click(await screen.findByRole("option", { name: "External link" }, WAIT));
    await userEvent.type(within(dialog).getByLabelText(/link address/i), "javascript:alert(1)");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    expect(
      await within(dialog).findByText("Enter a full link starting with http:// or https://."),
    ).toBeInTheDocument();
  });

  it("is read-only without menu permissions", SLOW, async () => {
    renderSignedIn(<MenusPage />, TEACHER);
    expect(await screen.findByText(/permission/i, {}, WAIT)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add menu item" })).not.toBeInTheDocument();
  });
});
