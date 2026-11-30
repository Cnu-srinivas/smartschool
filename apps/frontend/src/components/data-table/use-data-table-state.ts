"use client";

import { useCallback, useMemo, useState } from "react";

import type { ListParams } from "@/lib/api-types";
import { useDebouncedValue } from "@/lib/use-debounced-value";

export const PAGE_SIZES = [10, 20, 50, 100] as const;

export interface DataTableStateOptions {
  defaultSize?: number;
  /** Server sort field, "-field" for descending. */
  defaultSort?: string;
}

export interface DataTableState {
  page: number;
  size: number;
  sort: string | undefined;
  /** Raw search box value (debounced into `params.q`). */
  search: string;
  /** Ready to spread into a list hook: `useThings({ ...table.params, ...filters })`. */
  params: Required<Pick<ListParams, "page" | "size">> & Pick<ListParams, "sort" | "q">;
  setPage: (page: number) => void;
  setSize: (size: number) => void;
  setSort: (sort: string | undefined) => void;
  setSearch: (search: string) => void;
  /** Call when feature-level filters change. */
  resetPage: () => void;
}

/** Server-side pagination/sort/search state for <DataTable>. */
export function useDataTableState({
  defaultSize = 20,
  defaultSort,
}: DataTableStateOptions = {}): DataTableState {
  const [page, setPage] = useState(1);
  const [size, setSizeState] = useState(defaultSize);
  const [sort, setSortState] = useState<string | undefined>(defaultSort);
  const [search, setSearchState] = useState("");
  const q = useDebouncedValue(search.trim(), 300);

  const setSize = useCallback((next: number) => {
    setSizeState(next);
    setPage(1);
  }, []);
  const setSort = useCallback((next: string | undefined) => {
    setSortState(next);
    setPage(1);
  }, []);
  const setSearch = useCallback((next: string) => {
    setSearchState(next);
    setPage(1);
  }, []);
  const resetPage = useCallback(() => setPage(1), []);

  const params = useMemo(() => ({ page, size, sort, q: q || undefined }), [page, size, sort, q]);

  return { page, size, sort, search, params, setPage, setSize, setSort, setSearch, resetPage };
}
