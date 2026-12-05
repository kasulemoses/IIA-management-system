"use client";

import {
  Bell,
  Building2,
  CalendarDays,
  ClipboardCheck,
  FileBarChart,
  FileText,
  History,
  IdCard,
  LayoutDashboard,
  LifeBuoy,
  Mail,
  ListChecks,
  Megaphone,
  MessageSquareText,
  Receipt,
  RefreshCcw,
  ScanLine,
  Settings,
  ShieldCheck,
  Tags,
  Ticket,
  UserCircle,
  UserRound,
  Users,
  Wallet,
  type LucideIcon,
  GraduationCap,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/cn";

/** Icons are named, because server components can't hand components to client ones. */
const ICONS = {
  dashboard: LayoutDashboard,
  reports: FileBarChart,
  applications: ClipboardCheck,
  members: Users,
  renewals: RefreshCcw,
  organisations: Building2,
  events: CalendarDays,
  checkin: ScanLine,
  billing: Wallet,
  fees: Tags,
  support: LifeBuoy,
  notices: MessageSquareText,
  announce: Megaphone,
  mail: Mail,
  staff: ShieldCheck,
  approvals: ListChecks,
  audit: History,
  settings: Settings,
  account: UserCircle,
  profile: UserRound,
  invoices: Receipt,
  tickets: Ticket,
  card: IdCard,
  bell: Bell,
  file: FileText,
  cpd: GraduationCap,
} satisfies Record<string, LucideIcon>;

export type IconName = keyof typeof ICONS;

export interface SideNavItem {
  href: string;
  label: string;
  icon: IconName;
  count?: number;
}

export interface SideNavGroup {
  label?: string;
  items: SideNavItem[];
}

export function SideNav({ groups, home, label }: { groups: SideNavGroup[]; home: string; label: string }) {
  const pathname = usePathname();
  return (
    <nav aria-label={label} className="space-y-5">
      {groups
        .filter((g) => g.items.length > 0)
        .map((group, i) => (
          <div key={group.label ?? i}>
            {group.label && (
              <p className="px-3 pb-1.5 text-[11px] font-semibold uppercase tracking-wider text-fg-muted/80">
                {group.label}
              </p>
            )}
            <ul className="space-y-0.5">
              {group.items.map((item) => {
                const active = item.href === home ? pathname === home : pathname.startsWith(item.href);
                const Icon = ICONS[item.icon];
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "group flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                        active ? "bg-brand-50 text-brand-800" : "text-fg-muted hover:bg-surface-muted hover:text-fg",
                      )}
                    >
                      <Icon
                        aria-hidden
                        className={cn(
                          "size-[18px] shrink-0",
                          active ? "text-brand-700" : "text-fg-muted/80 group-hover:text-fg-muted",
                        )}
                      />
                      <span className="flex-1 truncate">{item.label}</span>
                      {item.count ? (
                        <span className="rounded-full bg-primary px-1.5 py-px text-[11px] font-semibold text-white tabular-nums">
                          {item.count}
                        </span>
                      ) : null}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
    </nav>
  );
}

export function SideNavSkeleton() {
  return (
    <div className="space-y-2" aria-busy>
      {Array.from({ length: 7 }, (_, i) => (
        <div key={i} className="h-9 animate-pulse rounded-lg bg-border/50" />
      ))}
    </div>
  );
}
