import { Inbox, Lock } from "lucide-react";
import type { ReactNode } from "react";

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4 border-b border-border/70 pb-5">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight text-brand-950">{title}</h1>
        {description && <div className="mt-1.5 text-sm text-fg-muted">{description}</div>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function EmptyState({
  title,
  children,
  icon = "inbox",
}: {
  title: string;
  children?: ReactNode;
  icon?: "inbox" | "lock";
}) {
  const Icon = icon === "lock" ? Lock : Inbox;
  return (
    <div className="rounded-card border border-dashed border-border bg-surface px-6 py-12 text-center">
      <span className="mx-auto mb-3 grid size-11 place-items-center rounded-full bg-brand-50 text-brand-600">
        <Icon className="size-5" aria-hidden />
      </span>
      <p className="font-medium text-fg">{title}</p>
      {children && <div className="mt-1 text-sm text-fg-muted">{children}</div>}
    </div>
  );
}

export function NoAccess() {
  return (
    <EmptyState icon="lock" title="You don't have access to this page">
      Ask an administrator if you need it for your work.
    </EmptyState>
  );
}

export function Skeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-3" aria-busy>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-12 animate-pulse rounded-lg bg-border/60" />
      ))}
    </div>
  );
}
