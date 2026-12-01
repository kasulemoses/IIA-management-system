import { NextResponse, type NextRequest } from "next/server";

const SESSION_COOKIE = "iia_session";

/**
 * Optimistic check only: send visitors without a session cookie straight to
 * the login page. The real authorisation happens in the API on every request.
 */
export function proxy(request: NextRequest) {
  if (request.cookies.has(SESSION_COOKIE)) {
    // Pages use this to send an expired session back here after signing in.
    const headers = new Headers(request.headers);
    headers.set("x-requested-path", request.nextUrl.pathname + request.nextUrl.search);
    return NextResponse.next({ request: { headers } });
  }
  const login = new URL("/login", request.url);
  login.searchParams.set("next", request.nextUrl.pathname + request.nextUrl.search);
  return NextResponse.redirect(login);
}

export const config = {
  matcher: ["/staff/:path*", "/portal/:path*"],
};
