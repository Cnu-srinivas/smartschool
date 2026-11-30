/**
 * Client-side mirror of the backend marks rules (the server re-validates; see
 * apps/backend/app/modules/exams/marks_service.py). Unit-tested in marks-validation.test.ts.
 */
import type { MarkInput, MarkRow, MarkStatus } from "./schemas";

export interface MarkCell {
  status: MarkStatus;
  /** Raw text as typed ("" = empty). */
  marks: string;
  note: string;
}

export type MarkCells = Record<number, MarkCell>;

/** i18n keys in the `exams` namespace. */
export type MarkError =
  "marks_required" | "marks_not_number" | "marks_decimals" | "marks_range" | "marks_not_allowed";

const NUMBER_RE = /^\d+(\.\d+)?$/;

export function validateCell(cell: MarkCell, maxMarks: number): MarkError | null {
  const raw = cell.marks.trim();
  if (cell.status !== "present") return raw === "" ? null : "marks_not_allowed";
  if (raw === "") return "marks_required";
  if (!NUMBER_RE.test(raw)) return "marks_not_number";
  if ((raw.split(".")[1] ?? "").length > 2) return "marks_decimals";
  const value = Number(raw);
  if (value < 0 || value > maxMarks) return "marks_range";
  return null;
}

/** Rows never entered start empty; entered rows mirror the server. */
export function initialCells(rows: readonly MarkRow[]): MarkCells {
  const cells: MarkCells = {};
  for (const row of rows) {
    cells[row.exam_student_id] = {
      status: row.status ?? "present",
      marks: row.marks === null ? "" : trimZeros(row.marks),
      note: row.note ?? "",
    };
  }
  return cells;
}

/** "45.50" -> "45.5", "45.00" -> "45" (display only). */
export function trimZeros(value: string): string {
  return value.includes(".") ? value.replace(/\.?0+$/, "") : value;
}

function sameNumber(a: string, b: string): boolean {
  if (a.trim() === "" || b.trim() === "") return a.trim() === b.trim();
  return Number(a) === Number(b);
}

export function isCellDirty(initial: MarkCell | undefined, current: MarkCell | undefined): boolean {
  if (!initial || !current) return false;
  return (
    initial.status !== current.status ||
    !sameNumber(initial.marks, current.marks) ||
    initial.note.trim() !== current.note.trim()
  );
}

/** A row that was never saved and is still blank is not sent (nothing to save). */
function isBlankNew(row: MarkRow | undefined, cell: MarkCell): boolean {
  return Boolean(
    row &&
    row.status === null &&
    cell.status === "present" &&
    cell.marks.trim() === "" &&
    cell.note.trim() === "",
  );
}

export interface MarksPlan {
  entries: MarkInput[];
  errors: Record<number, MarkError>;
  dirty: number[];
}

/** Dirty rows -> payload; invalid dirty rows are reported and block the save. */
export function planSave(
  rows: readonly MarkRow[],
  initial: MarkCells,
  current: MarkCells,
  maxMarks: number,
): MarksPlan {
  const byId = new Map(rows.map((row) => [row.exam_student_id, row]));
  const entries: MarkInput[] = [];
  const errors: Record<number, MarkError> = {};
  const dirty: number[] = [];
  for (const [key, cell] of Object.entries(current)) {
    const id = Number(key);
    if (!isCellDirty(initial[id], cell) || isBlankNew(byId.get(id), cell)) continue;
    dirty.push(id);
    const error = validateCell(cell, maxMarks);
    if (error) {
      errors[id] = error;
      continue;
    }
    entries.push({
      exam_student_id: id,
      status: cell.status,
      marks: cell.status === "present" ? cell.marks.trim() : null,
      note: cell.note.trim() || null,
    });
  }
  return { entries, errors, dirty };
}

/** Parses a backend 422 `invalid_marks` error into per-row messages. */
export function serverRowErrors(details: unknown): Record<number, string> {
  const out: Record<number, string> = {};
  if (typeof details === "object" && details !== null && "rows" in details) {
    const rows = (details as { rows: unknown }).rows;
    if (Array.isArray(rows)) {
      for (const item of rows) {
        if (typeof item === "object" && item !== null) {
          const { exam_student_id: id, message } = item as {
            exam_student_id?: unknown;
            message?: unknown;
          };
          if (typeof id === "number" && typeof message === "string") out[id] = message;
        }
      }
    }
  }
  return out;
}
