import { NextResponse, type NextRequest } from "next/server";

import { SESSION_HINT_COOKIE } from "@/lib/auth/session-hint";

/**
 * UX guard only: bounce visitors without a session to /login before rendering a
 * protected shell. The backend enforces every permission.
 *
 * The httpOnly refresh cookie is scoped to /api/v1/auth on the API, so it is not
 * visible here; we check the client-written session hint (and a refresh cookie, in
 * case the API is ever served same-origin with a wider path).
 */
const REFRESH_COOKIE_NAMES = ["refresh_token", SESSION_HINT_COOKIE];

export function middleware(request: NextRequest) {
  const hasSession = REFRESH_COOKIE_NAMES.some((name) => request.cookies.has(name));
  if (hasSession) return NextResponse.next();

  const url = request.nextUrl.clone();
  const next = `${request.nextUrl.pathname}${request.nextUrl.search}`;
  url.pathname = "/login";
  url.search = "";
  url.searchParams.set("next", next);
  return NextResponse.redirect(url);
}

export const config = {
  matcher: ["/admin/:path*", "/portal/:path*"],
};
