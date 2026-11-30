import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { apiFetch, type ApiRequestInit } from "./client";
import { ApiError } from "./errors";

/**
 * Server Components only: call the API as the signed-in user by forwarding
 * the browser's cookies. Must run inside a <Suspense> boundary.
 */
export async function serverFetch<T>(path: string, init: ApiRequestInit = {}): Promise<T> {
  const cookieHeader = (await cookies()).toString();
  try {
    return await apiFetch<T>(path, {
      cache: "no-store",
      ...init,
      headers: { ...(cookieHeader ? { cookie: cookieHeader } : {}), ...init.headers },
    });
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) redirect("/login");
    throw error;
  }
}
