"use client";

import { apiFetch, type ApiRequestInit } from "@/lib/api/client";
import { toApiError } from "@/lib/api/errors";
import type { ApplicantView, DocumentKind } from "@/lib/api/types";

/**
 * Applicants have no login. The secret from their emailed link is kept in this
 * browser and sent as a header, so it never sits in page URLs or server logs.
 */
const KEY = "iia-application-token";
const HEADER = "X-Application-Token";

export function saveApplicationToken(token: string): void {
  window.localStorage.setItem(KEY, token);
}

export function applicationToken(): string | null {
  return window.localStorage.getItem(KEY);
}

export function forgetApplication(): void {
  window.localStorage.removeItem(KEY);
}

export function applicantFetch<T>(path: string, init: ApiRequestInit = {}): Promise<T> {
  return apiFetch<T>(`/public/applications/current${path}`, {
    ...init,
    headers: { [HEADER]: applicationToken() ?? "", ...init.headers },
  });
}

export async function uploadDocument(kind: DocumentKind, file: File): Promise<ApplicantView> {
  const body = new FormData();
  body.append("kind", kind);
  body.append("file", file);
  const response = await fetch("/api/v1/public/applications/current/documents", {
    method: "POST",
    body,
    headers: { "X-Requested-With": "fetch", [HEADER]: applicationToken() ?? "" },
  });
  const json: unknown = await response.json().catch(() => null);
  if (!response.ok) throw toApiError(response.status, json);
  return json as ApplicantView;
}

/**
 * Open one of the applicant's own files (needs the header, so a plain link won't do).
 * The window is opened straight away, inside the click, so pop-up blockers allow it.
 */
export async function openApplicantFile(path: string): Promise<void> {
  const win = window.open("", "_blank");
  try {
    const response = await fetch(`/api/v1/public/applications/current${path}`, {
      headers: { [HEADER]: applicationToken() ?? "" },
    });
    if (!response.ok) throw toApiError(response.status, await response.json().catch(() => null));
    const url = URL.createObjectURL(await response.blob());
    if (win) win.location.href = url;
    else window.location.href = url;
    window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
  } catch (error) {
    win?.close();
    throw error;
  }
}
