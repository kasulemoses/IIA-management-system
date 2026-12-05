import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { buttonClasses } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { Table, Td, Th } from "@/components/ui/table";
import { ApiError } from "@/lib/api/errors";
import { serverFetch } from "@/lib/api/server";
import type { AttendanceCertificate, CpdYear, GoodStandingLetter, Member } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatDate, kampalaDayKey } from "@/lib/format";
import { formatMoney } from "@/lib/money";

import { PageSkeleton } from "../../page-skeleton";
import { InvoiceStatusBadge, MemberStatusBadge } from "../../status-badges";
import { MemberActions } from "./member-actions";
import { MemberCpd } from "./member-cpd";
import { MemberLetters } from "./member-letters";
import { PortalCard } from "./portal-card";

export const metadata: Metadata = { title: "Member" };

const SOURCE_LABELS = { invoice: "Invoice", import: "Imported", manual: "Recorded (approved)" } as const;
const PERIOD_TONES = { paid: "success", pending: "warning", cancelled: "neutral" } as const;

async function MemberContent(props: PageProps<"/staff/members/[id]">) {
  const me = await requireStaff();
  if (!can(me, "members.read")) return <NoAccess />;
  const { id } = await props.params;
  let m: Member;
  let letters: GoodStandingLetter[];
  let cpd: CpdYear;
  let certificates: AttendanceCertificate[];
  try {
    [m, letters, cpd, certificates] = await Promise.all([
      serverFetch<Member>(`/members/${id}`),
      serverFetch<GoodStandingLetter[]>(`/members/${id}/letters`),
      serverFetch<CpdYear>(`/members/${id}/cpd`),
      serverFetch<AttendanceCertificate[]>(`/members/${id}/certificates`),
    ]);
  } catch (error) {
    if (error instanceof ApiError && [404, 422].includes(error.status)) notFound();
    throw error;
  }

  const details: [string, string | null][] = [
    ["IIA Global ID", m.iia_global_id],
    ["Email", m.email],
    ["Phone", [m.phone, m.alt_phone].filter(Boolean).join(" · ") || null],
    ["Employer", m.organisation?.name ?? m.employer_name],
    ["Job title", m.job_title],
    ["Sector", m.sector],
    ["District", m.district],
    ["Gender", m.gender],
    ["Date of birth", m.date_of_birth ? formatDate(m.date_of_birth) : null],
    ["National ID", m.national_id],
    ["Member since", m.first_joined_on ? formatDate(m.first_joined_on) : null],
    ["Record source", m.source],
  ];

  return (
    <>
      <p className="mb-2 text-sm">
        <Link href="/staff/members" className="text-brand-700 hover:underline">
          ← Members
        </Link>
      </p>
      <PageHeader
        title={m.full_name}
        description={
          <span className="flex flex-wrap items-center gap-2">
            <MemberStatusBadge status={m.status} label={m.status_label} />
            {m.category && <Badge>{m.category.name}</Badge>}
            {m.paid_through && <span>Paid through {formatDate(m.paid_through)}</span>}
          </span>
        }
        actions={
          can(me, "members.manage") && (
            <Link href={`/staff/members/${m.id}/edit`} className={buttonClasses("secondary")}>
              Edit details
            </Link>
          )
        }
      />
      {m.lifecycle_reason && m.lifecycle !== "member" && (
        <p className="mb-4 rounded-lg bg-surface-muted px-4 py-2 text-sm text-fg-muted">
          {m.status_label}: {m.lifecycle_reason}
        </p>
      )}

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="min-w-0 space-y-6 xl:col-span-2">
          <section>
            <h2 className="mb-3 text-lg font-semibold">Membership years</h2>
            {m.periods.length === 0 ? (
              <p className="text-sm text-fg-muted">No membership years recorded yet.</p>
            ) : (
              <Table>
                <thead>
                  <tr>
                    <Th>Year</Th>
                    <Th>Status</Th>
                    <Th>How</Th>
                    <Th>Invoice</Th>
                  </tr>
                </thead>
                <tbody>
                  {m.periods.map((p) => (
                    <tr key={p.id}>
                      <Td className="font-medium">
                        {p.label}
                        <p className="text-xs font-normal text-fg-muted">
                          {formatDate(p.year_start)} – {formatDate(p.year_end)}
                        </p>
                      </Td>
                      <Td>
                        <Badge tone={PERIOD_TONES[p.status]}>{p.status === "pending" ? "Awaiting payment" : p.status}</Badge>
                      </Td>
                      <Td className="text-fg-muted">
                        {SOURCE_LABELS[p.source]}
                        {p.notes && <p className="text-xs">{p.notes}</p>}
                      </Td>
                      <Td>
                        {p.invoice_id ? (
                          <Link href={`/staff/billing/invoices/${p.invoice_id}`} className="font-mono text-xs text-brand-700 hover:underline">
                            {p.invoice_number ?? "Draft"}
                          </Link>
                        ) : (
                          "—"
                        )}
                      </Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
          </section>

          {m.invoices.length > 0 && (
            <section>
              <h2 className="mb-3 text-lg font-semibold">Invoices</h2>
              <Table>
                <thead>
                  <tr>
                    <Th>Invoice</Th>
                    <Th>Status</Th>
                    <Th className="text-right">Total</Th>
                    <Th className="text-right">Balance</Th>
                  </tr>
                </thead>
                <tbody>
                  {m.invoices.map((inv) => (
                    <tr key={inv.id}>
                      <Td>
                        <Link href={`/staff/billing/invoices/${inv.id}`} className="font-mono text-xs text-brand-700 hover:underline">
                          {inv.number ?? "Draft"}
                        </Link>
                      </Td>
                      <Td>
                        <InvoiceStatusBadge status={inv.status} overdue={inv.is_overdue} />
                      </Td>
                      <Td className="whitespace-nowrap text-right">{formatMoney(inv.total, inv.currency)}</Td>
                      <Td className="whitespace-nowrap text-right">
                        {inv.status === "void" ? "—" : formatMoney(inv.balance, inv.currency)}
                      </Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            </section>
          )}
        </div>

        <div className="space-y-6">
          <MemberActions
            member={m}
            canBill={can(me, "billing.invoices.manage")}
            canManage={can(me, "members.manage")}
          />
          <PortalCard member={m} canManage={can(me, "members.manage")} />
          <MemberLetters memberId={m.id} letters={letters} canManage={can(me, "members.manage")} />
          <MemberCpd
            memberId={m.id}
            data={cpd}
            certificates={certificates}
            canManage={can(me, "cpd.manage")}
            today={kampalaDayKey(new Date().toISOString())}
          />
          <Card>
            <CardTitle>Details</CardTitle>
            <dl className="mt-3 space-y-2 text-sm">
              {details.map(([k, val]) => (
                <div key={k} className="flex justify-between gap-4">
                  <dt className="text-fg-muted">{k}</dt>
                  <dd className="text-right">{val || "—"}</dd>
                </div>
              ))}
            </dl>
            {m.notes && <p className="mt-3 border-t border-border pt-3 text-sm text-fg-muted">{m.notes}</p>}
          </Card>
        </div>
      </div>
    </>
  );
}

export default function MemberPage(props: PageProps<"/staff/members/[id]">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <MemberContent {...props} />
    </Suspense>
  );
}
