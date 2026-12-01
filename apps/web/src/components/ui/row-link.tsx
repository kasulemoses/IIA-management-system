"use client";

import { useRouter } from "next/navigation";
import type { MouseEvent, ReactNode } from "react";

import { cn } from "@/lib/cn";

/**
 * A table row that opens `href` when clicked anywhere on it. Keep a normal
 * <Link> in one cell too: it is what keyboard and screen-reader users follow,
 * and what opens in a new tab with Ctrl/Cmd-click.
 */
export function RowLink({ href, className, children }: { href: string; className?: string; children: ReactNode }) {
  const router = useRouter();

  function onClick(event: MouseEvent<HTMLTableRowElement>) {
    const target = event.target as HTMLElement;
    if (target.closest("a, button, input, select, textarea, label")) return;
    if (window.getSelection()?.toString()) return; // the user is selecting text
    if (event.metaKey || event.ctrlKey) {
      window.open(href, "_blank", "noopener");
      return;
    }
    router.push(href);
  }

  return (
    <tr onClick={onClick} className={cn("cursor-pointer hover:bg-surface-muted/60", className)}>
      {children}
    </tr>
  );
}
