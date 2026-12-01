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
