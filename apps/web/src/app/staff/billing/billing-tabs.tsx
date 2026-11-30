"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/cn";

const TABS = [
  { href: "/staff/billing", label: "Overview" },
  { href: "/staff/billing/invoices", label: "Invoices" },
  { href: "/staff/billing/payments", label: "Payments" },
  { href: "/staff/billing/reconciliation", label: "Statements" },
];

function isActive(href: string, pathname: string | null): boolean {
  if (!pathname) return false;
  return href === "/staff/billing" ? pathname === href : pathname.startsWith(href);
}

/** Tab links; `pathname` is null in the pre-rendered placeholder (no tab highlighted). */
export function BillingTabsView({ pathname }: { pathname: string | null }) {
  return (
    <nav aria-label="Billing" className="mb-6 flex gap-1 overflow-x-auto border-b border-border">
      {TABS.map((tab) => {
        const active = isActive(tab.href, pathname);
        return (
          <Link
            key={tab.href}
            href={tab.href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium",
              active
                ? "border-brand-700 text-brand-800"
                : "border-transparent text-fg-muted hover:text-fg",
            )}
          >
            {tab.label}
          </Link>
        );
      })}
    </nav>
  );
}

export function BillingTabs() {
  return <BillingTabsView pathname={usePathname()} />;
}
