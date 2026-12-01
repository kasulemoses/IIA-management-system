/** Only allow same-site relative paths as post-login destinations (no open redirects). */
export function safeNext(next: string | null | undefined, fallback = "/staff"): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) {
    return fallback;
  }
  return next;
}

/**
 * Full page load. Used after signing in or out: the server then renders the
 * next page with the new session cookie, and no client-side cache can serve
 * a page from before the change. (Calling router.push and router.refresh
 * together can cancel the navigation on slower connections.)
 */
export function goTo(url: string): void {
  window.location.assign(url);
}

/** After sign-in: the requested page if it is in the user's own area, else their home. */
export function destinationFor(userType: "staff" | "member", next: string | null | undefined): string {
  const home = userType === "member" ? "/portal" : "/staff";
  const wanted = safeNext(next, home);
  const otherArea = userType === "member" ? "/staff" : "/portal";
  return wanted === otherArea || wanted.startsWith(`${otherArea}/`) ? home : wanted;
}
