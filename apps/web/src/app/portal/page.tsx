import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Alert } from "@/components/ui/alert";
import { buttonClasses } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { serverFetch } from "@/lib/api/server";
import type { CpdYear, PortalOverview, Standing } from "@/lib/api/types";
import { requireMember } from "@/lib/auth/session";
import { cn } from "@/lib/cn";
import { formatDate, formatDateRange } from "@/lib/format";
import { formatMoney } from "@/lib/money";

import { PageSkeleton } from "../staff/page-skeleton";
import { MemberStatusBadge, RegistrationStatusBadge } from "../staff/status-badges";
import { CpdProgress } from "./cpd/cpd-progress";
import { RenewBox } from "./renew-box";

export const metadata: Metadata = { title: "Member portal" };

const STANDING_PANEL: Record<string, string> = {
  good: "border-success-600/30 bg-success-50",
  warn: "border-warning-600/30 bg-warning-50",
  bad: "border-danger-600/30 bg-danger-50",
  neutral: "border-border bg-surface",
};

function panelTone(s: Standing): string {
  if (s.status === "active") return "good";
  if (s.status === "grace" || s.status === "suspended") return "warn";
  if (s.status === "expired" || s.status === "lapsed") return "bad";
  return "neutral";
}

function StandingCard({ s, name }: { s: Standing; name: string }) {
  const facts: [string, string | null][] = [
    ["Membership number", s.iia_global_id],
    ["Category", s.category],
    ["Paid up to", s.paid_through ? formatDate(s.paid_through) : null],
    ["Member since", s.member_since ? formatDate(s.member_since) : null],
  ];
  return (
    <section
      aria-labelledby="standing"
      className={cn("rounded-card border p-6 shadow-sm", STANDING_PANEL[panelTone(s)])}
    >
      <div className="flex flex-wrap items-center gap-3">
        <h2 id="standing" className="text-lg font-semibold text-fg">
          {name}
        </h2>
        <MemberStatusBadge status={s.status} label={s.label} />
        {s.good_standing && <span className="text-sm text-success-700">In good standing</span>}
      </div>
      <p className="mt-2 text-sm text-fg">{s.message}</p>
      <dl className="mt-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
        {facts.map(([label, value]) => (
          <div key={label}>
            <dt className="text-xs text-fg-muted">{label}</dt>
            <dd className="font-medium">{value ?? "—"}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

async function DashboardContent() {
  await requireMember();
  const [o, cpd] = await Promise.all([
    serverFetch<PortalOverview>("/portal/overview"),
    serverFetch<CpdYear>("/portal/cpd").catch(() => null),
  ]);
  const owes = o.outstanding.count > 0;

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">Welcome, {o.first_name}</h1>
      <StandingCard s={o.standing} name={o.full_name} />
      {o.renewal && <RenewBox renewal={o.renewal} instructions={o.payment_instructions} />}

      {o.pending_change && (
        <Alert tone="info">
          Your profile change is waiting for the secretariat to review it.{" "}
          <Link href="/portal/profile" className="font-medium underline">
            See profile
          </Link>
        </Alert>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardTitle>Payments due</CardTitle>
          {owes ? (
            <>
              <p className="mt-2 text-2xl font-semibold text-brand-800">
                {formatMoney(o.outstanding.amount, o.outstanding.currency)}
              </p>
              <p className="text-sm text-fg-muted">
                on {o.outstanding.count} unpaid invoice{o.outstanding.count === 1 ? "" : "s"}
              </p>
              {o.payment_instructions && (
                <div className="mt-3 rounded-lg bg-surface-muted px-3 py-2 text-sm whitespace-pre-line">
                  <p className="mb-1 text-xs font-medium text-fg-muted">How to pay</p>
                  {o.payment_instructions}
                </div>
              )}
              <p className="mt-2 text-xs text-fg-muted">
                Quote the invoice number. Your receipt appears here once Finance confirms the payment.
              </p>
            </>
          ) : (
            <p className="mt-2 text-sm text-fg-muted">You have nothing to pay right now.</p>
          )}
          <Link href="/portal/billing" className={cn(buttonClasses("secondary", "sm"), "mt-4")}>
            Invoices & receipts
          </Link>
        </Card>

        <Card>
          <CardTitle>Upcoming events</CardTitle>
          {o.upcoming.length === 0 ? (
            <p className="mt-2 text-sm text-fg-muted">You are not booked on any upcoming event.</p>
          ) : (
            <ul className="mt-3 divide-y divide-border">
              {o.upcoming.map((r) => (
                <li key={r.id} className="py-2">
                  <div className="flex items-start justify-between gap-3">
                    <p className="font-medium">{r.event_title}</p>
                    <RegistrationStatusBadge status={r.status} />
                  </div>
                  <p className="text-sm text-fg-muted">{formatDateRange(r.starts_at, r.ends_at)}</p>
                </li>
              ))}
            </ul>
          )}
          <div className="mt-4 flex flex-wrap gap-2">
            <Link href="/portal/events" className={buttonClasses("secondary", "sm")}>
              My tickets
            </Link>
            <Link href="/events" className={buttonClasses("ghost", "sm")}>
              Browse events
            </Link>
          </div>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <div className="flex items-center justify-between gap-3">
            <CardTitle>Notices</CardTitle>
            {o.unread_notices > 0 && (
              <span className="text-xs text-fg-muted">{o.unread_notices} unread</span>
            )}
          </div>
          {o.notices.length === 0 ? (
            <p className="mt-2 text-sm text-fg-muted">No notices at the moment.</p>
          ) : (
            <ul className="mt-3 space-y-3">
              {o.notices.map((n) => (
                <li key={n.id}>
                  <p className="font-medium">
                    {!n.is_read && <span className="mr-2 inline-block size-2 rounded-full bg-brand-600" aria-label="Unread" />}
                    {n.title}
                  </p>
                  <p className="line-clamp-2 text-sm text-fg-muted">{n.body}</p>
                </li>
              ))}
            </ul>
          )}
          <Link href="/portal/notices" className={cn(buttonClasses("ghost", "sm"), "mt-3")}>
            All notices
          </Link>
        </Card>
        <div className="space-y-6">
        {cpd && (
          <Card>
            <CardTitle>CPD this year</CardTitle>
            <div className="mt-3">
              <CpdProgress data={cpd} size="sm" />
            </div>
            <Link href="/portal/cpd" className={cn(buttonClasses("secondary", "sm"), "mt-4")}>
              CPD & certificates
            </Link>
          </Card>
        )}
        <Card>
          <CardTitle>Need help?</CardTitle>
          <p className="mt-2 text-sm text-fg-muted">
            {o.open_support > 0
              ? `You have ${o.open_support} open support request${o.open_support === 1 ? "" : "s"}.`
              : "Ask the secretariat about membership, payments, events or CPD."}
          </p>
          <Link href="/portal/support" className={cn(buttonClasses("secondary", "sm"), "mt-4")}>
            Help & support
          </Link>
        </Card>
        </div>
      </div>
    </div>
  );
}

export default function PortalHome() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <DashboardContent />
    </Suspense>
  );
}
