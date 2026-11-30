import { env, isApiMockingEnabled } from "@/lib/env";
import type { ApiErrorBody, QueryParams } from "@/lib/api-types";
import type { TokenResponse } from "@/features/auth/schemas";

/* ---------------------------------------------------------------------------------
 * ApiError: typed error built from the backend error shape
 * `{"error": {"code", "message", "details"}}`.
 * ------------------------------------------------------------------------------- */

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }

  get isUnauthorized(): boolean {
    return this.status === 401;
  }

  get isForbidden(): boolean {
    return this.status === 403;
  }

  get isNotFound(): boolean {
    return this.status === 404;
  }

  /**
   * Field-level validation messages keyed by field name. Accepts the two shapes
   * the backend may send in `details`: `{field: message}` or a Pydantic-style
   * list `[{loc: [..., "field"], msg}]`.
   */
  get fieldErrors(): Record<string, string> {
    return extractFieldErrors(this.details);
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function extractFieldErrors(details: unknown): Record<string, string> {
  const result: Record<string, string> = {};
  if (Array.isArray(details)) {
    for (const entry of details) {
      if (!isRecord(entry)) continue;
      const loc = entry.loc;
      const msg = entry.msg ?? entry.message;
      if (Array.isArray(loc) && typeof msg === "string") {
        const field = loc.filter((part) => part !== "body").join(".");
        if (field) result[field] = msg;
      } else if (typeof entry.field === "string" && typeof msg === "string") {
        result[entry.field] = msg;
      }
    }
  } else if (isRecord(details)) {
    const source = isRecord(details.fields) ? details.fields : details;
    for (const [key, value] of Object.entries(source)) {
      if (typeof value === "string") result[key] = value;
      else if (Array.isArray(value) && typeof value[0] === "string") result[key] = value[0];
    }
  }
  return result;
}

function isApiErrorBody(value: unknown): value is ApiErrorBody {
  return (
    isRecord(value) &&
    isRecord(value.error) &&
    typeof value.error.code === "string" &&
    typeof value.error.message === "string"
  );
}

async function toApiError(response: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    // Non-JSON error (proxy, HTML error page, empty body).
  }
  if (isApiErrorBody(body)) {
    return new ApiError(response.status, body.error.code, body.error.message, body.error.details);
  }
  return new ApiError(
    response.status,
    `http_${response.status}`,
    response.statusText || "Request failed",
  );
}

/* ---------------------------------------------------------------------------------
 * Client hooks: the AuthProvider / AcademicYearProvider plug in here so the client
 * stays framework-agnostic (and unit-testable).
 * ------------------------------------------------------------------------------- */

export interface ApiClientHooks {
  getAccessToken: () => string | null;
  /** Called after every successful /auth/refresh (bootstrap or silent 401 retry). */
  onTokenRefreshed: (response: TokenResponse) => void;
  /** Called when a silent refresh fails: the session is gone, log the user out. */
  onSessionExpired: () => void;
  /** Academic year sent as `X-Academic-Year`, or null to use the school's current year. */
  getAcademicYearId: () => number | null;
  /** Transport; swapped for the in-page MSW resolver in mock mode. */
  fetch: typeof fetch;
}

/**
 * Dev/e2e only (NEXT_PUBLIC_API_MOCKING=enabled): resolve API calls in-page against
 * the MSW handlers in src/mocks. The chunk is only loaded when mocking is on.
 */
const defaultFetch: typeof fetch =
  isApiMockingEnabled && typeof window !== "undefined"
    ? async (input, init) => (await import("@/mocks/browser")).mockFetch(input, init)
    : (input, init) => globalThis.fetch(input, init);

const defaultHooks: ApiClientHooks = {
  getAccessToken: () => null,
  onTokenRefreshed: () => undefined,
  onSessionExpired: () => undefined,
  getAcademicYearId: () => null,
  fetch: defaultFetch,
};

let hooks: ApiClientHooks = { ...defaultHooks };

export function configureApiClient(partial: Partial<ApiClientHooks>): void {
  hooks = { ...hooks, ...partial };
}

/** Test helper. */
export function resetApiClient(): void {
  hooks = { ...defaultHooks };
  refreshPromise = null;
}

/* ---------------------------------------------------------------------------------
 * Request plumbing
 * ------------------------------------------------------------------------------- */

export type HttpMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export interface RequestOptions {
  method?: HttpMethod;
  query?: QueryParams;
  /** JSON-serialisable body, or FormData for multipart. */
  body?: unknown;
  headers?: Record<string, string>;
  signal?: AbortSignal;
  /** Do not attempt a silent refresh on 401 (auth endpoints). */
  skipAuthRefresh?: boolean;
  /** Do not send the bearer token. */
  anonymous?: boolean;
}

export function buildUrl(path: string, query?: QueryParams): string {
  const base = env.NEXT_PUBLIC_API_URL;
  const url = new URL(`${base}${path.startsWith("/") ? path : `/${path}`}`);
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value === undefined || value === null || value === "") continue;
      if (Array.isArray(value)) {
        for (const item of value) url.searchParams.append(key, String(item));
      } else {
        url.searchParams.set(key, String(value));
      }
    }
  }
  return url.toString();
}

async function send(path: string, options: RequestOptions): Promise<Response> {
  const headers = new Headers({ Accept: "application/json", ...options.headers });
  const token = options.anonymous ? null : hooks.getAccessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const academicYearId = hooks.getAcademicYearId();
  if (academicYearId !== null && !headers.has("X-Academic-Year")) {
    headers.set("X-Academic-Year", String(academicYearId));
  }

  let body: BodyInit | undefined;
  if (options.body instanceof FormData) {
    body = options.body; // browser sets the multipart boundary
  } else if (options.body !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(options.body);
  }

  try {
    return await hooks.fetch(buildUrl(path, options.query), {
      method: options.method ?? "GET",
      headers,
      body,
      credentials: "include",
      signal: options.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, "network_error", "Network error: the server could not be reached.");
  }
}

async function parseBody<T>(response: Response): Promise<T> {
  if (response.status === 204 || response.status === 205) return undefined as T;
  const text = await response.text();
  if (!text) return undefined as T;
  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("json")) return JSON.parse(text) as T;
  return text as T;
}

/* ---------------------------------------------------------------------------------
 * Single-flight refresh: concurrent 401s (and React StrictMode double effects)
 * share one /auth/refresh call, which matters because refresh tokens rotate.
 * ------------------------------------------------------------------------------- */

let refreshPromise: Promise<TokenResponse> | null = null;

async function doRefresh(): Promise<TokenResponse> {
  const response = await send("/auth/refresh", {
    method: "POST",
    anonymous: true,
    skipAuthRefresh: true,
  });
  if (!response.ok) throw await toApiError(response);
  const data = await parseBody<TokenResponse>(response);
  hooks.onTokenRefreshed(data);
  return data;
}

export function refreshSession(): Promise<TokenResponse> {
  refreshPromise ??= doRefresh().finally(() => {
    refreshPromise = null;
  });
  return refreshPromise;
}

/** Sends a request with the silent-refresh-and-retry-once behaviour; throws ApiError on failure. */
async function sendWithRefresh(path: string, options: RequestOptions): Promise<Response> {
  const response = await send(path, options);

  if (response.status === 401 && !options.skipAuthRefresh) {
    try {
      await refreshSession();
    } catch {
      hooks.onSessionExpired();
      throw await toApiError(response);
    }
    const retried = await send(path, options);
    if (!retried.ok) throw await toApiError(retried);
    return retried;
  }

  if (!response.ok) throw await toApiError(response);
  return response;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  return parseBody<T>(await sendWithRefresh(path, options));
}

/** Filename from a `Content-Disposition` header (RFC 5987 `filename*` first). */
function filenameFromDisposition(header: string | null): string | null {
  if (!header) return null;
  const extended = /filename\*=(?:UTF-8'')?([^;]+)/i.exec(header);
  if (extended?.[1]) return decodeURIComponent(extended[1].trim().replace(/^"|"$/g, ""));
  const plain = /filename="?([^";]+)"?/i.exec(header);
  return plain?.[1]?.trim() ?? null;
}

export interface BlobResult {
  blob: Blob;
  filename: string | null;
}

/** Fetches a binary response (PDF, CSV, file) with auth + refresh handling. */
export async function apiBlob(path: string, options: RequestOptions = {}): Promise<BlobResult> {
  const headers = { Accept: "*/*", ...options.headers };
  const response = await sendWithRefresh(path, { ...options, headers });
  return {
    blob: await response.blob(),
    filename: filenameFromDisposition(response.headers.get("content-disposition")),
  };
}

/**
 * Downloads a binary endpoint and saves it via a temporary object URL.
 * `fallbackName` is used when the server sends no `Content-Disposition` filename.
 */
export async function downloadFile(
  path: string,
  fallbackName: string,
  options: RequestOptions = {},
): Promise<void> {
  const { blob, filename } = await apiBlob(path, options);
  const url = URL.createObjectURL(blob);
  try {
    const link = document.createElement("a");
    link.href = url;
    link.download = filename ?? fallbackName;
    document.body.appendChild(link);
    link.click();
    link.remove();
  } finally {
    setTimeout(() => URL.revokeObjectURL(url), 0);
  }
}

/** Opens a binary endpoint (e.g. a PDF) in a new tab using an object URL. */
export async function openFile(path: string, options: RequestOptions = {}): Promise<void> {
  const tab = window.open("", "_blank");
  const { blob } = await apiBlob(path, options);
  const url = URL.createObjectURL(blob);
  if (tab) tab.location.href = url;
  else window.location.href = url;
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

type BodylessOptions = Omit<RequestOptions, "method" | "body">;
type BodyOptions = Omit<RequestOptions, "method">;

export const api = {
  get: <T>(path: string, options?: BodylessOptions) =>
    apiRequest<T>(path, { ...options, method: "GET" }),
  post: <T>(path: string, body?: unknown, options?: BodyOptions) =>
    apiRequest<T>(path, { ...options, method: "POST", body }),
  put: <T>(path: string, body?: unknown, options?: BodyOptions) =>
    apiRequest<T>(path, { ...options, method: "PUT", body }),
  patch: <T>(path: string, body?: unknown, options?: BodyOptions) =>
    apiRequest<T>(path, { ...options, method: "PATCH", body }),
  delete: <T = void>(path: string, options?: BodylessOptions) =>
    apiRequest<T>(path, { ...options, method: "DELETE" }),
  /** Multipart upload. `fields` are appended next to the file. */
  upload: <T>(
    path: string,
    file: File | Blob,
    {
      fieldName = "file",
      fields,
      ...options
    }: BodylessOptions & { fieldName?: string; fields?: Record<string, string> } = {},
  ) => {
    const form = new FormData();
    form.append(fieldName, file);
    if (fields) for (const [key, value] of Object.entries(fields)) form.append(key, value);
    return apiRequest<T>(path, { ...options, method: "POST", body: form });
  },
  blob: (path: string, options?: BodylessOptions) => apiBlob(path, { ...options, method: "GET" }),
  download: (path: string, fallbackName: string, options?: BodylessOptions) =>
    downloadFile(path, fallbackName, { ...options, method: "GET" }),
};
