/**
 * Grade band validation, mirroring apps/backend/app/modules/exams/computation.py
 * (validate_bands). Works in hundredths to avoid floating point errors.
 */
import type { Band } from "./schemas";

/** i18n keys (namespace `exams`) with interpolation values. */
export interface BandProblem {
  key:
    | "bands_empty"
    | "band_invalid_number"
    | "band_out_of_range"
    | "band_min_gt_max"
    | "band_grade_required"
    | "band_duplicate_grade"
    | "band_point_required"
    | "bands_start_zero"
    | "bands_end_hundred"
    | "bands_overlap"
    | "bands_gap";
  values?: Record<string, string>;
}

function hundredths(value: string): number | null {
  const raw = value.trim();
  if (!/^\d{1,3}(\.\d{1,2})?$/.test(raw)) return null;
  return Math.round(Number(raw) * 100);
}

export function validateBands(bands: readonly Band[], requirePoints = false): BandProblem[] {
  if (bands.length === 0) return [{ key: "bands_empty" }];
  const problems: BandProblem[] = [];
  const parsed: { grade: string; min: number; max: number }[] = [];
  const grades = new Set<string>();
  for (const band of bands) {
    const grade = band.grade.trim();
    if (!grade) problems.push({ key: "band_grade_required" });
    else if (grades.has(grade.toLowerCase()))
      problems.push({ key: "band_duplicate_grade", values: { grade } });
    grades.add(grade.toLowerCase());
    if (requirePoints && (band.grade_point === null || band.grade_point.trim() === "")) {
      problems.push({ key: "band_point_required", values: { grade } });
    }
    const min = hundredths(band.min_percent);
    const max = hundredths(band.max_percent);
    if (min === null || max === null) {
      problems.push({ key: "band_invalid_number", values: { grade } });
      continue;
    }
    if (min > 10000 || max > 10000) problems.push({ key: "band_out_of_range", values: { grade } });
    if (min > max) problems.push({ key: "band_min_gt_max", values: { grade } });
    parsed.push({ grade, min, max });
  }
  if (parsed.length !== bands.length) return problems;
  const ordered = [...parsed].sort((a, b) => a.min - b.min);
  const first = ordered[0];
  const last = ordered[ordered.length - 1];
  if (first && first.min !== 0) problems.push({ key: "bands_start_zero" });
  if (last && last.max !== 10000) problems.push({ key: "bands_end_hundred" });
  for (let i = 1; i < ordered.length; i += 1) {
    const prev = ordered[i - 1];
    const cur = ordered[i];
    if (!prev || !cur) continue;
    const expected = prev.max + 1;
    if (cur.min < expected)
      problems.push({ key: "bands_overlap", values: { a: prev.grade, b: cur.grade } });
    else if (cur.min > expected)
      problems.push({ key: "bands_gap", values: { a: prev.grade, b: cur.grade } });
  }
  return problems;
}

/** Suggested next band start: previous max + 0.01. */
export function nextMin(bands: readonly Band[]): string {
  const maxes = bands.map((b) => hundredths(b.max_percent)).filter((v): v is number => v !== null);
  if (maxes.length === 0) return "0";
  const next = Math.min(Math.max(...maxes) + 1, 10000);
  return (next / 100).toFixed(2);
}
