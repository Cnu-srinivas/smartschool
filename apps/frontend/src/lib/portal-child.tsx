"use client";

import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";

import { useAuth } from "@/lib/auth/auth-provider";
import { readStorage, writeStorage } from "@/lib/storage";
import type { MeChild } from "@/features/auth/schemas";

const STORAGE_KEY = "ss.portal.child_id";

export interface PortalChildContextValue {
  /** The student whose data the portal shows (the student themself, or the parent's selected child). */
  studentId: number | null;
  child: MeChild | null;
  children: MeChild[];
  selectChild: (studentId: number) => void;
}

const PortalChildContext = createContext<PortalChildContextValue | null>(null);

export function PortalChildProvider({ children: node }: { children: ReactNode }) {
  const { me } = useAuth();
  const [storedId, setStoredId] = useState<number | null>(() => {
    const value = Number(readStorage(STORAGE_KEY));
    return Number.isInteger(value) && value > 0 ? value : null;
  });

  const kids = useMemo(() => me?.children ?? [], [me]);

  const selectChild = useCallback((studentId: number) => {
    setStoredId(studentId);
    writeStorage(STORAGE_KEY, String(studentId));
  }, []);

  const value = useMemo<PortalChildContextValue>(() => {
    if (me?.user_type === "student") {
      return { studentId: me.student_id, child: null, children: [], selectChild };
    }
    // Only ever select one of the parent's own children (ownership is enforced server-side too).
    const child = kids.find((c) => c.student_id === storedId) ?? kids[0] ?? null;
    return { studentId: child?.student_id ?? null, child, children: kids, selectChild };
  }, [me, kids, storedId, selectChild]);

  return <PortalChildContext.Provider value={value}>{node}</PortalChildContext.Provider>;
}

export function usePortalChild(): PortalChildContextValue {
  const context = useContext(PortalChildContext);
  if (!context) throw new Error("usePortalChild must be used inside <PortalChildProvider>.");
  return context;
}
