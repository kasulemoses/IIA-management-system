"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { apiFetch } from "@/lib/api/client";

/** Marks the notices on screen as read, then refreshes the unread count in the menu. */
export function MarkRead({ ids }: { ids: string[] }) {
  const router = useRouter();
  const key = ids.join(",");
  useEffect(() => {
    if (!key) return;
    const timer = window.setTimeout(() => {
      apiFetch("/portal/notices/read", { method: "POST", json: { ids: key.split(",") } })
        .then(() => router.refresh())
        .catch(() => undefined);
    }, 1500);
    return () => window.clearTimeout(timer);
  }, [key, router]);
  return null;
}
