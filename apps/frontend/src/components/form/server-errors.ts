import type { FieldValues, Path, UseFormSetError } from "react-hook-form";

import { isApiError } from "@/lib/api-client";

/**
 * Maps a 422 ApiError's field errors onto react-hook-form fields.
 * Returns true when at least one field error was applied (skip the toast then).
 */
export function applyServerErrors<T extends FieldValues>(
  error: unknown,
  setError: UseFormSetError<T>,
  knownFields: readonly Path<T>[],
): boolean {
  if (!isApiError(error)) return false;
  let applied = false;
  for (const [field, message] of Object.entries(error.fieldErrors)) {
    const match = knownFields.find((known) => known === field);
    if (match) {
      setError(match, { type: "server", message });
      applied = true;
    }
  }
  return applied;
}
