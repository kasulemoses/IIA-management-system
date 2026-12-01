"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/cn";

export interface NavItem {
  href: string;
  label: string;
  count?: number;
}

/** Side navigation for the staff area and the member portal. `home` only matches exactly. */
export function StaffNav({
  items,
  label = "Staff",
  home = "/staff",
}: {
  items: NavItem[];
  label?: string;
  home?: string;
}) {
  const pathname = usePathname();
  return (
    <nav aria-label={label} className="flex gap-1 overflow-x-auto md:flex-col">
      {items.map((item) => {
        const active = item.href === home ? pathname === home : pathname.startsWith(item.href);
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "whitespace-nowrap rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              active ? "bg-brand-800 text-white" : "text-fg-muted hover:bg-brand-50 hover:text-fg",
            )}
          >
            {item.label}
            {item.count ? (
              <span
                className={cn(
                  "ml-2 rounded-full px-1.5 text-xs",
                  active ? "bg-white/20" : "bg-brand-100 text-brand-800",
                )}
              >
                {item.count}
              </span>
            ) : null}
          </Link>
        );
      })}
    </nav>
  );
}
