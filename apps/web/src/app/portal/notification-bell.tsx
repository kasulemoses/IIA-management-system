"use client";

import { Bell, BellOff, Check, MessageSquareText } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { apiFetch } from "@/lib/api/client";
import type { MemberNotifications } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { formatAgo } from "@/lib/format";

const PANEL_WIDTH = 360;

/**
 * The member's bell: news about their invoices, payments, CPD, letters and
 * support requests. Refreshes on each page change; opening it does not mark
 * anything read, so a quick look loses nothing.
 */
export function NotificationBell() {
  const pathname = usePathname();
  const router = useRouter();
  const [data, setData] = useState<MemberNotifications | null>(null);
  const [open, setOpen] = useState(false);
  const [place, setPlace] = useState<{ top: number; left: number } | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);

  // Close the panel when the page changes.
  const [seenPath, setSeenPath] = useState(pathname);
  if (seenPath !== pathname) {
    setSeenPath(pathname);
    setOpen(false);
  }

  // Refresh on every page change. A failed refresh just keeps the old list.
  useEffect(() => {
    let live = true;
    apiFetch<MemberNotifications>("/portal/notifications?limit=15")
      .then((next) => live && setData(next))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [pathname]);

  useLayoutEffect(() => {
    if (!open || !button.current) return;
    const place = () => {
      const r = button.current!.getBoundingClientRect();
      const width = Math.min(PANEL_WIDTH, window.innerWidth - 16);
      const left = Math.max(8, Math.min(r.left, window.innerWidth - width - 8));
      setPlace({ top: r.bottom + 8, left });
    };
    place();
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        button.current?.focus();
      }
    };
    const onClick = (e: MouseEvent) => {
      const target = e.target as Node;
      if (!panel.current?.contains(target) && !button.current?.contains(target)) setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onClick);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onClick);
    };
  }, [open]);

  async function markRead(ids?: string[]) {
    const result = await apiFetch<{ unread: number }>("/portal/notifications/read", {
      method: "POST",
      json: { ids: ids ?? null },
    }).catch(() => null);
    if (!result || !data) return;
    const now = new Date().toISOString();
    setData({
      ...data,
      unread: result.unread,
      items: data.items.map((n) => (!ids || ids.includes(n.id) ? { ...n, read_at: n.read_at ?? now } : n)),
    });
  }

  async function follow(id: string, link: string | null, unread: boolean) {
    if (unread) await markRead([id]);
    setOpen(false);
    if (link) router.push(link);
  }

  const unread = data?.unread ?? 0;
  const label = unread ? `Notifications, ${unread} unread` : "Notifications";

  return (
    <>
      <button
        ref={button}
        type="button"
        aria-label={label}
        aria-expanded={open}
        aria-haspopup="dialog"
        onClick={() => setOpen(!open)}
        className={cn(
          "relative grid size-10 place-items-center rounded-lg text-fg-muted hover:bg-surface-muted hover:text-fg",
          open && "bg-surface-muted text-fg",
        )}
      >
        <Bell className="size-5" aria-hidden />
        {unread > 0 && (
          <span className="absolute top-1.5 right-1.5 grid min-w-4 place-items-center rounded-full bg-danger-600 px-1 text-[10px] leading-4 font-semibold text-white tabular-nums ring-2 ring-surface">
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>
      {open &&
        place &&
        createPortal(
          <div
            ref={panel}
            role="dialog"
            aria-label="Notifications"
            style={{ top: place.top, left: place.left, width: Math.min(PANEL_WIDTH, window.innerWidth - 16) }}
            className="fixed z-50 overflow-hidden rounded-card border border-border bg-surface shadow-xl"
          >
            <div className="flex items-center justify-between gap-3 border-b border-border px-4 py-3">
              <p className="font-semibold">Notifications</p>
              {unread > 0 && (
                <button
                  type="button"
                  onClick={() => markRead()}
                  className="inline-flex items-center gap-1 text-xs font-medium text-brand-700 hover:underline"
                >
                  <Check className="size-3.5" aria-hidden /> Mark all read
                </button>
              )}
            </div>
            {data && data.unread_notices > 0 && (
              <Link
                href="/portal/notices"
                className="flex items-center gap-3 border-b border-border bg-brand-50/60 px-4 py-2.5 text-sm hover:bg-brand-50"
              >
                <MessageSquareText className="size-4 shrink-0 text-brand-700" aria-hidden />
                <span>
                  {data.unread_notices} unread notice{data.unread_notices === 1 ? "" : "s"} from IIA Uganda
                </span>
              </Link>
            )}
            {!data || data.items.length === 0 ? (
              <div className="px-4 py-10 text-center text-sm text-fg-muted">
                <BellOff className="mx-auto mb-2 size-5" aria-hidden />
                Nothing yet. Invoices, payments, CPD and replies to your requests show up here.
              </div>
            ) : (
              <ul className="max-h-[min(28rem,70vh)] divide-y divide-border overflow-y-auto">
                {data.items.map((n) => {
                  const isUnread = !n.read_at;
                  return (
                    <li key={n.id}>
                      <button
                        type="button"
                        onClick={() => follow(n.id, n.link, isUnread)}
                        className={cn(
                          "flex w-full gap-3 px-4 py-3 text-left hover:bg-surface-muted",
                          isUnread && "bg-brand-50/40",
                        )}
                      >
                        <span
                          className={cn("mt-1.5 size-2 shrink-0 rounded-full", isUnread ? "bg-brand-600" : "bg-transparent")}
                          aria-hidden
                        />
                        <span className="min-w-0 flex-1">
                          <span className={cn("block text-sm", isUnread ? "font-semibold" : "font-medium")}>
                            {n.title}
                            {isUnread && <span className="sr-only"> (unread)</span>}
                          </span>
                          {n.body && <span className="mt-0.5 line-clamp-2 block text-xs text-fg-muted">{n.body}</span>}
                          <span className="mt-1 block text-xs text-fg-muted">{formatAgo(n.created_at)}</span>
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>,
          document.body,
        )}
    </>
  );
}

/** Shown while the bell loads, so the header does not shift. */
export function BellPlaceholder() {
  return (
    <span className="grid size-10 place-items-center text-fg-muted" aria-hidden>
      <Bell className="size-5" />
    </span>
  );
}
