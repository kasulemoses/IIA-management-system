import { cookies, headers } from "next/headers";
import { redirect } from "next/navigation";
import { cache } from "react";

import { apiFetch } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { Me } from "@/lib/api/types";

export const SESSION_COOKIE = "iia_session";

/** The signed-in user, or null. Deduplicated per request. */
export const getMe = cache(async (): Promise<Me | null> => {
  const store = await cookies();
  if (!store.get(SESSION_COOKIE)) return null;
  try {
    return await apiFetch<Me>("/auth/me", {
      cache: "no-store",
      headers: { cookie: store.toString() },
    });
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
});

/** Sign-in URL that comes back to the page being opened (set by proxy.ts). */
async function loginUrl(fallback: string): Promise<string> {
  const path = (await headers()).get("x-requested-path") ?? fallback;
  return `/login?next=${encodeURIComponent(path)}`;
}

/** For staff pages: a fully signed-in staff member, or a redirect to the right step. */
export async function requireStaff(): Promise<Me> {
  const me = await getMe();
  if (!me) redirect(await loginUrl("/staff"));
  if (me.session_state === "mfa_required") redirect("/login/verify");
  if (me.session_state === "mfa_setup_required") redirect("/setup-2fa");
  if (me.user.user_type !== "staff") redirect("/portal");
  return me;
}

/** For member portal pages: a signed-in member, or a redirect. */
export async function requireMember(): Promise<Me> {
  const me = await getMe();
  if (!me) redirect(await loginUrl("/portal"));
  if (me.session_state === "mfa_required") redirect("/login/verify?next=/portal");
  if (me.user.user_type !== "member") redirect("/staff");
  return me;
}

export function can(me: Me, ...permissions: string[]): boolean {
  return permissions.every((p) => me.permissions.includes(p));
}
