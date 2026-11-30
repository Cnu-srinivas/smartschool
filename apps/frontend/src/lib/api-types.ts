/** Shared API shapes (mirror backend `app/core/pagination.py` and `app/core/errors.py`). */

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  size: number;
}

/** Shared list params: `?page=&size=&sort=&q=`. `sort` is a field name, prefixed with "-" for descending. */
export interface ListParams {
  page?: number;
  size?: number;
  sort?: string;
  q?: string;
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    details?: unknown;
  };
}

export type QueryValue =
  string | number | boolean | null | undefined | ReadonlyArray<string | number>;
export type QueryParams = Record<string, QueryValue>;

/** Generic `{"message": "..."}` response (e.g. forgot/reset password). */
export interface MessageResponse {
  message: string;
}
