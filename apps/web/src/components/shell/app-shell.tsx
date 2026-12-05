"use client";

import { Menu, X } from "lucide-react";
import { useState, type ReactNode } from "react";

import { BrandMark } from "@/components/brand";
import { ThemeToggle } from "@/components/theme-toggle";
import { cn } from "@/lib/cn";

/**
 * Frame for the staff area and the member portal: a sidebar on desktop and a
 * slide-out menu on phones. The sidebar content streams in on its own, so pages
 * never wait for it.
 */
export function AppShell({
  sidebar,
  home,
  subtitle,
  action,
  children,
}: {
  sidebar: ReactNode;
  /** Shown beside the brand on desktop and in the phone top bar (e.g. the bell). */
  action?: ReactNode;
  home: string;
  subtitle: string;
  children: ReactNode;
}) {
  // Phone menu. Following any link in it closes it.
  const [open, setOpen] = useState(false);

  return (
    <div className="flex min-h-screen flex-1">
      <div className="fixed inset-x-0 top-0 z-30 flex h-14 items-center justify-between border-b border-border bg-surface/95 px-4 backdrop-blur md:hidden">
        <BrandMark href={home} subtitle={subtitle} />
        <div className="flex items-center gap-1">
          {action}
          <button
          type="button"
          className="grid size-10 place-items-center rounded-lg hover:bg-surface-muted"
          aria-label={open ? "Close menu" : "Open menu"}
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          {open ? <X className="size-5" /> : <Menu className="size-5" />}
        </button>
        </div>
      </div>

      {open && (
        <button
          type="button"
          aria-label="Close menu"
          className="fixed inset-0 z-30 bg-navy-950/50 md:hidden"
          onClick={() => setOpen(false)}
        />
      )}

      <aside
        onClick={(e) => {
          if ((e.target as HTMLElement).closest("a")) setOpen(false);
        }}
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex w-72 flex-col border-r border-border bg-surface transition-transform md:sticky md:top-0 md:z-auto md:h-screen md:w-64 md:translate-x-0",
          open ? "translate-x-0 shadow-2xl" : "-translate-x-full",
        )}
      >
        <div className="flex h-16 shrink-0 items-center justify-between gap-2 border-b border-border px-5">
          <BrandMark href={home} subtitle={subtitle} />
          {action && <div className="-mr-2 hidden md:block">{action}</div>}
        </div>
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-3 py-5">{sidebar}</div>
      </aside>

      <div className="min-w-0 flex-1 pt-14 md:pt-0">
        <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8 lg:py-8">{children}</div>
      </div>
    </div>
  );
}

/** Signed-in person and sign out, pinned to the bottom of the sidebar. */
export function SidebarFooter({ children }: { children: ReactNode }) {
  return (
    <div className="mt-auto border-t border-border pt-4">
      <div className="mb-4 flex items-center justify-between gap-2 px-2">
        <span className="text-xs font-medium text-fg-muted">Theme</span>
        <ThemeToggle />
      </div>
      {children}
    </div>
  );
}
