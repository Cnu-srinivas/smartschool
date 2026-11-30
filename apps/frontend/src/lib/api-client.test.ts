import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";

import { server } from "@/mocks/server";
import {
  ApiError,
  api,
  configureApiClient,
  extractFieldErrors,
  refreshSession,
} from "@/lib/api-client";
import type { TokenResponse } from "@/features/auth/schemas";

const API = "http://localhost:8000/api/v1";

function tokenResponse(token: string): TokenResponse {
  return {
    access_token: token,
    token_type: "bearer",
    expires_in: 900,
    user: {
      id: 1,
      username: "admin",
      email: null,
      full_name: "Admin",
      user_type: "staff",
      role: { id: 1, name: "Super Admin", is_superadmin: true },
      permissions: [],
      children: [],
      student_id: null,
      staff_id: 500,
      academic_year: { id: 2, name: "2025-26" },
      must_change_password: false,
    },
  };
}

/** Wires the client like AuthProvider does, with an in-memory token. */
function setupClient(initialToken: string | null) {
  let token = initialToken;
  const onSessionExpired = vi.fn();
  const onTokenRefreshed = vi.fn((res: TokenResponse) => {
    token = res.access_token;
  });
  configureApiClient({ getAccessToken: () => token, onTokenRefreshed, onSessionExpired });
  return { onSessionExpired, onTokenRefreshed, getToken: () => token };
}

describe("api client", () => {
  it("sends credentials, bearer token and academic year header", async () => {
    let seen: Headers | null = null;
    let credentials: RequestCredentials | null = null;
    server.use(
      http.get(`${API}/things`, ({ request }) => {
        seen = request.headers;
        credentials = request.credentials;
        return HttpResponse.json({ ok: true });
      }),
    );
    setupClient("abc");
    configureApiClient({ getAcademicYearId: () => 7 });

    await expect(
      api.get("/things", { query: { page: 2, q: "", sort: undefined } }),
    ).resolves.toEqual({ ok: true });
    expect(seen).not.toBeNull();
    const headers = seen as unknown as Headers;
    expect(headers.get("authorization")).toBe("Bearer abc");
    expect(headers.get("x-academic-year")).toBe("7");
    expect(credentials).toBe("include");
  });

  it("parses the error envelope into a typed ApiError", async () => {
    server.use(
      http.post(`${API}/things`, () =>
        HttpResponse.json(
          {
            error: {
              code: "validation_error",
              message: "Invalid",
              details: [{ loc: ["body", "name"], msg: "Too short" }],
            },
          },
          { status: 422 },
        ),
      ),
    );
    setupClient("abc");
    const error = await api.post("/things", { name: "x" }).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    const apiError = error as ApiError;
    expect(apiError.status).toBe(422);
    expect(apiError.code).toBe("validation_error");
    expect(apiError.fieldErrors).toEqual({ name: "Too short" });
  });

  it("refreshes once on 401 and retries the request with the new token", async () => {
    let refreshCalls = 0;
    server.use(
      http.post(`${API}/auth/refresh`, () => {
        refreshCalls += 1;
        return HttpResponse.json(tokenResponse("fresh"));
      }),
      http.get(`${API}/secure`, ({ request }) =>
        request.headers.get("authorization") === "Bearer fresh"
          ? HttpResponse.json({ ok: true })
          : HttpResponse.json({ error: { code: "unauthorized", message: "No" } }, { status: 401 }),
      ),
    );
    const client = setupClient("stale");

    await expect(api.get("/secure")).resolves.toEqual({ ok: true });
    expect(refreshCalls).toBe(1);
    expect(client.getToken()).toBe("fresh");
    expect(client.onSessionExpired).not.toHaveBeenCalled();
  });

  it("shares a single refresh between concurrent 401s", async () => {
    let refreshCalls = 0;
    server.use(
      http.post(`${API}/auth/refresh`, async () => {
        refreshCalls += 1;
        await new Promise((resolve) => setTimeout(resolve, 20));
        return HttpResponse.json(tokenResponse("fresh"));
      }),
      http.get(`${API}/secure/:n`, ({ request }) =>
        request.headers.get("authorization") === "Bearer fresh"
          ? HttpResponse.json({ ok: true })
          : HttpResponse.json({ error: { code: "unauthorized", message: "No" } }, { status: 401 }),
      ),
    );
    setupClient("stale");

    const results = await Promise.all([
      api.get("/secure/1"),
      api.get("/secure/2"),
      api.get("/secure/3"),
      refreshSession(),
    ]);
    expect(results.slice(0, 3)).toEqual([{ ok: true }, { ok: true }, { ok: true }]);
    expect(refreshCalls).toBe(1);
  });

  it("logs out when the refresh fails", async () => {
    server.use(
      http.post(`${API}/auth/refresh`, () =>
        HttpResponse.json(
          { error: { code: "invalid_refresh_token", message: "Expired" } },
          { status: 401 },
        ),
      ),
      http.get(`${API}/secure`, () =>
        HttpResponse.json({ error: { code: "unauthorized", message: "No" } }, { status: 401 }),
      ),
    );
    const client = setupClient("stale");

    const error = await api.get("/secure").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(401);
    expect(client.onSessionExpired).toHaveBeenCalledTimes(1);
  });

  it("does not try to refresh for auth endpoints", async () => {
    let refreshCalls = 0;
    server.use(
      http.post(`${API}/auth/refresh`, () => {
        refreshCalls += 1;
        return HttpResponse.json(tokenResponse("fresh"));
      }),
    );
    setupClient(null);
    const error = await api
      .post(
        "/auth/login",
        { username: "admin", password: "wrong" },
        { skipAuthRefresh: true, anonymous: true },
      )
      .catch((e: unknown) => e);
    expect((error as ApiError).code).toBe("invalid_credentials");
    expect(refreshCalls).toBe(0);
  });

  it("wraps network failures", async () => {
    server.use(http.get(`${API}/down`, () => HttpResponse.error()));
    setupClient("abc");
    const error = await api.get("/down").catch((e: unknown) => e);
    expect((error as ApiError).code).toBe("network_error");
  });

  it("extracts field errors from a {field: message} map", () => {
    expect(extractFieldErrors({ name: "Required", tags: ["Too many"] })).toEqual({
      name: "Required",
      tags: "Too many",
    });
    expect(extractFieldErrors(null)).toEqual({});
  });
});
