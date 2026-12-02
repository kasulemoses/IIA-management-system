import type { LucideIcon } from "lucide-react";
import { ArrowRight } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { cn } from "@/lib/cn";

type Tone = "brand" | "success" | "warning" | "danger";

const iconTones: Record<Tone, string> = {
  brand: "bg-brand-50 text-brand-700 ring-brand-100",
  success: "bg-success-50 text-success-700 ring-success-600/15",
  warning: "bg-warning-50 text-warning-700 ring-warning-600/15",
  danger: "bg-danger-50 text-danger-700 ring-danger-600/15",
};

/** A dashboard figure: icon, label, big number, a line of context and a link. */
export function StatTile({
  label,
  value,
  icon: Icon,
  href,
  linkLabel,
  tone = "brand",
  children,
}: {
  label: string;
  value: ReactNode;
  icon: LucideIcon;
  href?: string;
  linkLabel?: string;
  tone?: Tone;
  children?: ReactNode;
}) {
  return (
    <div className="flex flex-col rounded-card border border-border/80 bg-surface p-5 shadow-[0_1px_2px_rgb(15_23_42/0.04),0_1px_3px_rgb(15_23_42/0.03)]">
      <div className="flex items-start justify-between gap-3">
        <p className="text-sm font-medium text-fg-muted">{label}</p>
        <span className={cn("grid size-9 shrink-0 place-items-center rounded-lg ring-1", iconTones[tone])}>
          <Icon className="size-[18px]" aria-hidden />
        </span>
      </div>
      <p className="mt-1 text-3xl font-semibold tracking-tight text-brand-950 tabular-nums">{value}</p>
      {children && <div className="mt-1 text-sm text-fg-muted">{children}</div>}
      {href && (
        <Link
          href={href}
          className="group mt-auto inline-flex items-center gap-1 pt-4 text-sm font-medium text-brand-700 hover:text-brand-900"
        >
          {linkLabel ?? "Open"}
          <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-0.5" aria-hidden />
        </Link>
      )}
    </div>
  );
}
