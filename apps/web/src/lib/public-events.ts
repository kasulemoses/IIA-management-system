import type { Metadata } from "next";
import { cacheLife } from "next/cache";
import { notFound } from "next/navigation";

import { apiFetch } from "./api/client";
import { ApiError } from "./api/errors";
import type { PublicEvent } from "./api/types";

/** Server-side: a published event by slug, or the 404 page. */
export async function loadPublicEvent(slug: string): Promise<PublicEvent> {
  try {
    return await apiFetch<PublicEvent>(`/public/events/${encodeURIComponent(slug)}`, { cache: "no-store" });
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    throw error;
  }
}

/** Page title and description for an event (cached briefly; titles rarely change). */
export async function eventMetadata(slug: string): Promise<Metadata> {
  "use cache";
  cacheLife("minutes");
  try {
    const event = await apiFetch<PublicEvent>(`/public/events/${encodeURIComponent(slug)}`);
    return {
      title: event.title,
      description: event.summary ?? event.theme ?? `${event.title}: IIA Uganda event`,
      openGraph: { title: event.title, description: event.summary ?? undefined, images: event.banner_url ? [event.banner_url] : undefined },
    };
  } catch {
    return { title: "Event" };
  }
}
