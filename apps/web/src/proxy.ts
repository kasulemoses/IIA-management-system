import { NextResponse, type NextRequest } from "next/server";

const SESSION_COOKIE = "iia_session";

/**
 * Optimistic check only: send visitors without a session cookie straight to
 * the login page. The real authorisation happens in the API on every request.
 */
export function proxy(request: NextRequest) {
  if (request.cookies.has(SESSION_COOKIE)) return NextResponse.next();
  const login = new URL("/login", request.url);
  login.searchParams.set("next", request.nextUrl.pathname + request.nextUrl.search);
  return NextResponse.redirect(login);
}

export const config = {
  matcher: ["/staff/:path*", "/portal/:path*"],
};
