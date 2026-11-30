/**
 * Pure state helpers for the attendance marking grid (unit-tested in grid-state.test.ts).
 * The grid keeps one entry per enrollment; only rows that differ from what the server
 * returned are sent on save (the server upsert is idempotent anyway).
 */
import type { AttendanceType, Sheet, SheetRow, SheetSaveInput } from "./schemas";

export interface GridEntry {
  typeId: number | null;
  remark: string;
}

export type GridState = Record<number, GridEntry>;

export function initialGrid(rows: readonly SheetRow[]): GridState {
  const state: GridState = {};
  for (const row of rows) {
    state[row.enrollment_id] = { typeId: row.attendance_type_id, remark: row.remark ?? "" };
  }
  return state;
}

export function isRowDirty(initial: GridState, current: GridState, id: number): boolean {
  const a = initial[id];
  const b = current[id];
  if (!a || !b) return false;
  return a.typeId !== b.typeId || a.remark.trim() !== b.remark.trim();
}

export function dirtyIds(initial: GridState, current: GridState): number[] {
  return Object.keys(current)
    .map(Number)
    .filter((id) => isRowDirty(initial, current, id));
}

export function setType(state: GridState, id: number, typeId: number | null): GridState {
  const entry = state[id];
  if (!entry) return state;
  return { ...state, [id]: { ...entry, typeId } };
}

export function setRemark(state: GridState, id: number, remark: string): GridState {
  const entry = state[id];
  if (!entry) return state;
  return { ...state, [id]: { ...entry, remark } };
}

/** "Mark all": sets every row (or only the unmarked ones) to ``typeId``. */
export function markAll(state: GridState, typeId: number, onlyUnmarked = false): GridState {
  const next: GridState = {};
  for (const [key, entry] of Object.entries(state)) {
    next[Number(key)] = onlyUnmarked && entry.typeId !== null ? entry : { ...entry, typeId };
  }
  return next;
}

/** Rows that still have no type (the UI asks the user to complete them before saving). */
export function unmarkedIds(state: GridState): number[] {
  return Object.entries(state)
    .filter(([, entry]) => entry.typeId === null)
    .map(([key]) => Number(key));
}

export interface PeriodContext {
  period_id: number | null;
  subject_id?: number | null;
  period_label?: string | null;
}

/** Save payload with the dirty, marked rows only; ``null`` when there is nothing to send. */
export function buildPayload(
  sheet: Pick<Sheet, "class_section_id" | "date">,
  initial: GridState,
  current: GridState,
  period: PeriodContext = { period_id: null },
): SheetSaveInput | null {
  const records = dirtyIds(initial, current)
    .map((id) => ({ id, entry: current[id] }))
    .filter((item): item is { id: number; entry: GridEntry & { typeId: number } } =>
      Boolean(item.entry && item.entry.typeId !== null),
    )
    .map(({ id, entry }) => ({
      enrollment_id: id,
      attendance_type_id: entry.typeId,
      remark: entry.remark.trim() || null,
    }));
  if (records.length === 0) return null;
  return {
    class_section_id: sheet.class_section_id,
    date: sheet.date,
    period_id: period.period_id,
    subject_id: period.subject_id ?? null,
    period_label: period.period_label ?? null,
    records,
  };
}

/** Types that can be picked per student (active, not holiday types). */
export function markableTypes(types: readonly AttendanceType[]): AttendanceType[] {
  return types.filter((t) => t.is_active && !t.is_holiday);
}

/**
 * Keyboard shortcut: digits 1-9 pick the n-th markable type; a letter picks the first type
 * whose short code starts with it (P = present, A = absent, L = late ...).
 */
export function typeForKey(types: readonly AttendanceType[], key: string): AttendanceType | null {
  const list = markableTypes(types);
  if (/^[1-9]$/.test(key)) return list[Number(key) - 1] ?? null;
  if (key.length !== 1) return null;
  const lower = key.toLowerCase();
  return list.find((t) => t.short_code.toLowerCase().startsWith(lower)) ?? null;
}
