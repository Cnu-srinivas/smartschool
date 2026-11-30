import type { ColumnDef } from "@tanstack/react-table";
import { renderHook, screen, act } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { renderWithProviders, TestProviders } from "@/test/render";

import { DataTable } from "./data-table";
import { toCsv } from "./csv";
import { useDataTableState } from "./use-data-table-state";

interface Row {
  id: number;
  name: string;
  city: string;
}

const columns: ColumnDef<Row>[] = [
  { accessorKey: "name", header: "Name", enableSorting: true },
  { accessorKey: "city", header: "City" },
];

function setup(
  data: { items: Row[]; total: number } | undefined,
  extra: { isLoading?: boolean; error?: unknown } = {},
) {
  const { result } = renderHook(() => useDataTableState({ defaultSize: 10 }), {
    wrapper: TestProviders,
  });
  const page = data ? { ...data, page: 1, size: 10 } : undefined;
  const view = renderWithProviders(
    <DataTable
      label="People"
      columns={columns}
      data={page}
      state={result.current}
      exportFileName="people"
      {...extra}
    />,
  );
  return { state: result, view };
}

describe("DataTable", () => {
  it("renders rows and the pagination summary", () => {
    setup({
      items: [
        { id: 1, name: "Ada", city: "London" },
        { id: 2, name: "Linus", city: "Helsinki" },
      ],
      total: 12,
    });
    expect(screen.getByRole("table", { name: "People" })).toBeInTheDocument();
    expect(screen.getByText("Ada")).toBeInTheDocument();
    expect(screen.getByText("Helsinki")).toBeInTheDocument();
    expect(screen.getByText("Showing 1–10 of 12")).toBeInTheDocument();
    expect(screen.getByText("Page 1 of 2")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous page" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Next page" })).toBeEnabled();
  });

  it("shows the empty state", () => {
    setup({ items: [], total: 0 });
    expect(screen.getByText("No records yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Export CSV/ })).toBeDisabled();
  });

  it("shows skeletons while loading and an error state on failure", () => {
    const { view } = setup(undefined, { isLoading: true });
    expect(screen.getByRole("table")).toHaveAttribute("aria-busy", "true");
    view.unmount();
    setup(undefined, { error: new Error("boom") });
    expect(screen.getByText("Could not load data")).toBeInTheDocument();
  });

  it("maps header clicks to the server sort param", async () => {
    const { state } = setup({ items: [{ id: 1, name: "Ada", city: "London" }], total: 1 });
    await userEvent.click(screen.getByRole("button", { name: /Name/ }));
    expect(state.current.sort).toBe("name");
  });

  it("resets to page 1 when searching", () => {
    const { result } = renderHook(() => useDataTableState(), { wrapper: TestProviders });
    act(() => result.current.setPage(3));
    act(() => result.current.setSearch("ada"));
    expect(result.current.page).toBe(1);
    expect(result.current.search).toBe("ada");
  });
});

describe("toCsv", () => {
  it("escapes quotes, commas and formula prefixes", () => {
    expect(
      toCsv(
        ["a", "b"],
        [
          ["x,y", 'say "hi"'],
          ["=SUM(A1)", null],
        ],
      ),
    ).toBe('a,b\r\n"x,y","say ""hi"""\r\n\'=SUM(A1),');
  });
});
