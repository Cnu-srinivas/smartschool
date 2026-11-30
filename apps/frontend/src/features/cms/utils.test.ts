import { describe, expect, it } from "vitest";

import type { CmsMenuItem } from "./schemas";
import {
  contrastText,
  flattenMenu,
  formatBytes,
  fromLocalInput,
  moveId,
  moveMenuItem,
  toLocalInput,
} from "./utils";

function item(id: number, children: CmsMenuItem[] = [], parent: number | null = null): CmsMenuItem {
  return {
    id,
    location: "header",
    parent_id: parent,
    label: `Item ${id}`,
    link_type: "news",
    page_id: null,
    page_title: null,
    url: null,
    open_in_new_tab: false,
    is_active: true,
    sort_order: 0,
    href: "/news",
    children,
  };
}

const tree = () => [item(1, [item(11, [], 1), item(12, [], 1)]), item(2), item(3)];
const ids = (items: CmsMenuItem[] | null) =>
  items?.map((i) => (i.children.length ? [i.id, i.children.map((c) => c.id)] : i.id));

describe("moveMenuItem", () => {
  it("moves top-level items and children within their level", () => {
    expect(ids(moveMenuItem(tree(), 2, "up"))).toEqual([2, [1, [11, 12]], 3]);
    expect(ids(moveMenuItem(tree(), 11, "down"))).toEqual([[1, [12, 11]], 2, 3]);
    expect(moveMenuItem(tree(), 1, "up")).toBeNull();
    expect(moveMenuItem(tree(), 3, "down")).toBeNull();
    expect(moveMenuItem(tree(), 12, "down")).toBeNull();
  });

  it("indents under the previous item and outdents after the parent", () => {
    expect(ids(moveMenuItem(tree(), 3, "indent"))).toEqual([
      [1, [11, 12]],
      [2, [3]],
    ]);
    expect(ids(moveMenuItem(tree(), 11, "outdent"))).toEqual([[1, [12]], 11, 2, 3]);
    // Only two levels: the first item, items with children and children cannot be indented.
    expect(moveMenuItem(tree(), 1, "indent")).toBeNull();
    expect(moveMenuItem([item(5), item(1, [item(11, [], 1)])], 1, "indent")).toBeNull();
    expect(moveMenuItem(tree(), 11, "indent")).toBeNull();
    expect(moveMenuItem(tree(), 2, "outdent")).toBeNull();
  });

  it("does not mutate the input and flattens for the API", () => {
    const original = tree();
    moveMenuItem(original, 3, "indent");
    expect(ids(original)).toEqual([[1, [11, 12]], 2, 3]);
    expect(flattenMenu(original)).toEqual([
      { id: 1, parent_id: null },
      { id: 11, parent_id: 1 },
      { id: 12, parent_id: 1 },
      { id: 2, parent_id: null },
      { id: 3, parent_id: null },
    ]);
  });
});

describe("helpers", () => {
  it("swaps neighbours in id lists", () => {
    expect(moveId([1, 2, 3], 2, -1)).toEqual([2, 1, 3]);
    expect(moveId([1, 2, 3], 3, 1)).toBeNull();
    expect(moveId([1, 2, 3], 9, 1)).toBeNull();
  });

  it("round-trips datetime-local values", () => {
    expect(toLocalInput(null)).toBe("");
    expect(fromLocalInput("")).toBeNull();
    const iso = fromLocalInput("2026-03-04T09:30");
    expect(iso).not.toBeNull();
    expect(toLocalInput(iso)).toBe("2026-03-04T09:30");
    expect(fromLocalInput("not a date")).toBeNull();
  });

  it("picks a readable text colour", () => {
    expect(contrastText("#ffffff")).toBe("#000000");
    expect(contrastText("#1d4ed8")).toBe("#ffffff");
    expect(contrastText("#f59e0b")).toBe("#000000");
    expect(contrastText("nope")).toBe("#ffffff");
  });

  it("formats sizes", () => {
    expect(formatBytes(500)).toBe("500 B");
    expect(formatBytes(2048)).toBe("2.0 KB");
    expect(formatBytes(3 * 1024 * 1024)).toBe("3.0 MB");
  });
});
