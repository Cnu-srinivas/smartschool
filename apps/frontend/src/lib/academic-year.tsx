"use client";

import { useQueryClient } from "@tanstack/react-query";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { configureApiClient } from "@/lib/api-client";
import { useAuth } from "@/lib/auth/auth-provider";
import { readStorage, writeStorage } from "@/lib/storage";

const STORAGE_KEY = "ss.academic_year_id";

export interface AcademicYearContextValue {
  /** Year sent as `X-Academic-Year`; defaults to `me.academic_year` (the school's current year). */
  academicYearId: number | null;
  /** True when the user picked a year other than the school's current one. */
  isOverridden: boolean;
  setAcademicYearId: (id: number) => void;
  resetToCurrent: () => void;
}

const AcademicYearContext = createContext<AcademicYearContextValue | null>(null);

export function AcademicYearProvider({ children }: { children: ReactNode }) {
  const { me } = useAuth();
  const queryClient = useQueryClient();
  const currentId = me?.academic_year?.id ?? null;
  const [selectedId, setSelectedId] = useState<number | null>(() => {
    const stored = Number(readStorage(STORAGE_KEY));
    return Number.isInteger(stored) && stored > 0 ? stored : null;
  });
  const academicYearId = selectedId ?? currentId;
  const idRef = useRef(academicYearId);
  idRef.current = academicYearId;

  useEffect(() => {
    configureApiClient({ getAcademicYearId: () => idRef.current });
  }, []);

  const change = useCallback(
    (id: number | null) => {
      setSelectedId(id);
      idRef.current = id ?? currentId;
      writeStorage(STORAGE_KEY, id === null ? null : String(id));
      // Every year-scoped query must refetch with the new header.
      void queryClient.invalidateQueries();
    },
    [queryClient, currentId],
  );

  const value = useMemo<AcademicYearContextValue>(
    () => ({
      academicYearId,
      isOverridden: selectedId !== null && selectedId !== currentId,
      setAcademicYearId: (id) => change(id === currentId ? null : id),
      resetToCurrent: () => change(null),
    }),
    [academicYearId, selectedId, currentId, change],
  );

  return <AcademicYearContext.Provider value={value}>{children}</AcademicYearContext.Provider>;
}

export function useAcademicYear(): AcademicYearContextValue {
  const context = useContext(AcademicYearContext);
  if (!context) throw new Error("useAcademicYear must be used inside <AcademicYearProvider>.");
  return context;
}
