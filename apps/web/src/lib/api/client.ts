import { toApiError } from "./errors";

export const API_PREFIX = "/api/v1";

/**
 * Base URL for API calls. In the browser we use relative URLs (proxied by
 * Next.js rewrites); on the server we call the API service directly.
 */
function baseUrl(): string {
  if (typeof window !== "undefined") return "";
  return process.env.API_URL ?? "http://localhost:8000";
}

export interface ApiRequestInit extends Omit<RequestInit, "body"> {
  /** JSON-serialisable request body. */
  json?: unknown;
  /** Multipart body (file uploads). The browser sets the content type. */
  form?: FormData;
}

/** Typed fetch against the IIA API. Throws ApiError for non-2xx responses. */
export async function apiFetch<T>(path: string, init: ApiRequestInit = {}): Promise<T> {
  const { json, form, headers, ...rest } = init;
  const response = await fetch(`${baseUrl()}${API_PREFIX}${path}`, {
    ...rest,
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      // Required by the API on requests that change data (CSRF protection).
      "X-Requested-With": "fetch",
      ...(json !== undefined ? { "Content-Type": "application/json" } : {}),
      ...headers,
    },
    body: form ?? (json !== undefined ? JSON.stringify(json) : undefined),
  });

  const text = await response.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }

  if (!response.ok) throw toApiError(response.status, body);
  return (response.status === 204 ? undefined : body) as T;
}
