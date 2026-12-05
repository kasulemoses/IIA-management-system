import { CalendarDays, CircleDollarSign, RefreshCcw, UserCheck, UserPlus, Wallet } from "lucide-react";
import Link from "next/link";

import { Card, CardTitle } from "@/components/ui/card";
import { StatTile } from "@/components/ui/stat-tile";
import type { ReportsOverview } from "@/lib/api/types";
import { formatDayLong } from "@/lib/format";
import { formatMoney } from "@/lib/money";

function compact(amount: number): string {
  if (amount >= 1_000_000) return `${(amount / 1_000_000).toFixed(amount >= 10_000_000 ? 0 : 1)}M`;
  if (amount >= 1_000) return `${Math.round(amount / 1_000)}K`;
  return String(Math.round(amount));
}

/** Money received per month: one series, one hue, value on hover and for the latest month. */
function IncomeChart({ months }: { months: { month: string; label: string; amount: string }[] }) {
  const values = months.map((m) => Number(m.amount));
  const max = Math.max(...values, 1);
  return (
    <figure>
      <div className="flex h-40 items-end gap-2" role="img" aria-label="Money received in each of the last six months">
        {months.map((m, i) => {
          const value = values[i] ?? 0;
          const last = i === months.length - 1;
          return (
            <div key={m.month} className="group relative flex h-full flex-1 flex-col items-center justify-end">
              <span
                className={
                  last
                    ? "mb-1 text-xs font-medium text-fg tabular-nums"
                    : "pointer-events-none absolute -top-1 z-10 rounded bg-fg px-1.5 py-0.5 text-xs whitespace-nowrap text-surface opacity-0 transition-opacity group-hover:opacity-100"
                }
              >
                {last ? compact(value) : formatMoney(value)}
              </span>
              <div
                className="w-full max-w-10 rounded-t-[4px] bg-brand-500 transition-opacity group-hover:opacity-80"
                style={{ height: `${Math.max((value / max) * 100, value > 0 ? 2 : 0)}%` }}
              />
            </div>
          );
        })}
      </div>
      <div className="mt-1 flex gap-2 border-t border-border pt-1">
        {months.map((m) => (
          <span key={m.month} className="flex-1 text-center text-xs text-fg-muted">
            {m.label}
          </span>
        ))}
      </div>
      <table className="sr-only">
        <caption>Money received by month</caption>
        <tbody>
          {months.map((m) => (
            <tr key={m.month}>
              <th scope="row">{m.month}</th>
              <td>{formatMoney(m.amount)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}

export function DashboardFigures({ data, canSeeMembers }: { data: ReportsOverview; canSeeMembers: boolean }) {
  const m = data.members;
  const goodShare = m.on_register ? Math.round((100 * m.good_standing) / m.on_register) : 0;
  const f = data.finance;
  const change =
    f && Number(f.received_last_month) > 0
      ? Math.round((100 * (Number(f.received_this_month) - Number(f.received_last_month))) / Number(f.received_last_month))
      : null;

  return (
    <div className="mt-8 space-y-8">
      <section aria-labelledby="dash-members">
        <h2 id="dash-members" className="mb-3 text-sm font-semibold tracking-wide text-fg-muted uppercase">
          Membership
        </h2>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatTile
            label="In good standing"
            value={m.good_standing.toLocaleString("en-US")}
            icon={UserCheck}
            tone="success"
            href={canSeeMembers ? "/staff/members" : undefined}
            linkLabel="View members"
          >
            {goodShare}% of {m.on_register.toLocaleString("en-US")} on the register
          </StatTile>
          <StatTile
            label="Not in good standing"
            value={m.not_good_standing.toLocaleString("en-US")}
            icon={Wallet}
            tone={m.not_good_standing > 0 ? "warning" : "brand"}
            href={canSeeMembers ? "/staff/renewals" : undefined}
            linkLabel="Open renewals"
          >
            Expired, lapsed or never paid
          </StatTile>
          <StatTile label="Joined this month" value={m.joined_this_month} icon={UserPlus}>
            {m.renewals_this_month} renewal{m.renewals_this_month === 1 ? "" : "s"} paid this month
          </StatTile>
          <StatTile
            label="Due to renew"
            value={m.due_next_30_days}
            icon={RefreshCcw}
            href={canSeeMembers ? "/staff/renewals" : undefined}
            linkLabel="Open renewals"
          >
            Paid-up date in the next 30 days
          </StatTile>
        </div>
      </section>

      {f && (
        <section aria-labelledby="dash-finance">
          <h2 id="dash-finance" className="mb-3 text-sm font-semibold tracking-wide text-fg-muted uppercase">
            Finance
          </h2>
          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <CardTitle>Money received</CardTitle>
                <p className="text-sm text-fg-muted">
                  This month <span className="font-semibold text-fg">{formatMoney(f.received_this_month)}</span>
                  {change !== null && (
                    <span> ({change >= 0 ? "+" : ""}{change}% on last month)</span>
                  )}
                </p>
              </div>
              <div className="mt-4">
                <IncomeChart months={f.income_by_month} />
              </div>
            </Card>
            <div className="grid gap-4">
              <StatTile label="Owed to us" value={formatMoney(f.owed)} icon={CircleDollarSign} href="/staff/reports/finance" linkLabel="Finance report">
                {Number(f.overdue) > 0 ? (
                  <span className="font-medium text-danger-700">{formatMoney(f.overdue)} overdue</span>
                ) : (
                  "Nothing overdue"
                )}
              </StatTile>
              <StatTile
                label="Payments to confirm"
                value={f.pending_confirmation}
                icon={Wallet}
                tone={f.pending_confirmation > 0 ? "warning" : "brand"}
                href="/staff/billing/payments?status=pending"
                linkLabel="Open payments"
              >
                Recorded, waiting for Finance
              </StatTile>
            </div>
          </div>
        </section>
      )}

      <section aria-labelledby="dash-events">
        <h2 id="dash-events" className="mb-3 text-sm font-semibold tracking-wide text-fg-muted uppercase">
          Coming up
        </h2>
        {data.upcoming_events.length === 0 ? (
          <Card className="flex items-center gap-3 text-sm text-fg-muted">
            <CalendarDays className="size-5" aria-hidden /> No published events in the next three months.
          </Card>
        ) : (
          <Card className="divide-y divide-border p-0">
            {data.upcoming_events.map((e) => {
              const fill = e.capacity ? Math.min(100, Math.round((100 * e.confirmed) / e.capacity)) : null;
              return (
                <Link
                  key={e.id}
                  href={`/staff/events/${e.id}`}
                  className="flex flex-wrap items-center gap-x-6 gap-y-2 px-5 py-3 hover:bg-surface-muted"
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium text-fg">{e.title}</p>
                    <p className="text-xs text-fg-muted">{formatDayLong(e.starts_at)}</p>
                  </div>
                  <div className="w-full text-sm sm:w-64">
                    <p className="text-fg">
                      <span className="font-semibold tabular-nums">{e.confirmed}</span> confirmed
                      {e.capacity ? ` of ${e.capacity}` : ""}
                      {e.pending > 0 && <span className="text-fg-muted"> · {e.pending} awaiting payment</span>}
                    </p>
                    {fill !== null && (
                      <div className="mt-1 h-1.5 rounded-full bg-border/70" aria-hidden>
                        <div className="h-full rounded-full bg-brand-500" style={{ width: `${fill}%` }} />
                      </div>
                    )}
                  </div>
                </Link>
              );
            })}
          </Card>
        )}
      </section>
    </div>
  );
}
