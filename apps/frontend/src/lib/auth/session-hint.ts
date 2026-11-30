/**
 * Non-sensitive "a session probably exists" hint for middleware.ts.
 *
 * The real refresh token is an httpOnly cookie scoped to `/api/v1/auth` on the API
 * origin, so Next.js middleware never sees it. After every successful login/refresh
 * the client writes this marker; logout / failed refresh clears it. It carries no
 * credentials: it only decides whether to bounce a visitor to /login before render.
 */
export const SESSION_HINT_COOKIE = "ss_session";
const MAX_AGE_SECONDS = 60 * 60 * 24 * 7; // matches the refresh-token lifetime

export function setSessionHint(): void {
  if (typeof document === "undefined") return;
  document.cookie = `${SESSION_HINT_COOKIE}=1; path=/; max-age=${MAX_AGE_SECONDS}; samesite=lax`;
}

export function clearSessionHint(): void {
  if (typeof document === "undefined") return;
  document.cookie = `${SESSION_HINT_COOKIE}=; path=/; max-age=0; samesite=lax`;
}
