import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { Table, Td, Th } from "@/components/ui/table";
import { serverFetch } from "@/lib/api/server";
import type { AttendanceCertificate, CpdYear } from "@/lib/api/types";
import { requireMember } from "@/lib/auth/session";
import { cn } from "@/lib/cn";
import { formatDate, kampalaDayKey } from "@/lib/format";

import { PageSkeleton } from "../../staff/page-skeleton";
import { CpdProgress } from "./cpd-progress";
import { CpdSubmit, WithdrawButton } from "./cpd-submit";
import { CPD_STATUS, SOURCE_LABELS, activityLabel, hours } from "./labels";

export const metadata: Metadata = { title: "CPD & certificates" };

async function CpdContent(props: PageProps<"/portal/cpd">) {
  await requireMember();
  const today = kampalaDayKey(new Date().toISOString());
  const thisYear = Number(today.slice(0, 4));
  const sp = await props.searchParams;
  const asked = Number(Array.isArray(sp.year) ? sp.year[0] : sp.year);
  const year = asked >= thisYear - 5 && asked <= thisYear ? asked : thisYear;
  const [data, certificates] = await Promise.all([
    serverFetch<CpdYear>(`/portal/cpd?year=${year}`),
    serverFetch<AttendanceCertificate[]>("/portal/certificates"),
  ]);

  return (
    <>
      <PageHeader
        title="CPD & certificates"
        description="Your continuing professional development hours. IIA Uganda events you attend and pay for count automatically."
      />
      <nav aria-label="CPD year" className="mb-6 flex gap-2">
        {[thisYear, thisYear - 1, thisYear - 2].map((y) => (
          <Link
            key={y}
            href={y === thisYear ? "/portal/cpd" : `/portal/cpd?year=${y}`}
            aria-current={y === year ? "page" : undefined}
            className={cn(
              "rounded-full px-3 py-1 text-sm font-medium",
              y === year ? "bg-brand-600 text-white" : "bg-surface-muted text-fg-muted hover:text-fg",
            )}
          >
            {y}
          </Link>
        ))}
      </nav>

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="space-y-6 xl:col-span-2">
          <Card>
            <CpdProgress data={data} />
          </Card>

          <Card className="p-0">
            <div className="px-5 pt-5">
              <CardTitle>Hours in {year}</CardTitle>
            </div>
            {data.records.length === 0 ? (
              <p className="px-5 pt-2 pb-5 text-sm text-fg-muted">Nothing recorded for {year} yet.</p>
            ) : (
              <div className="mt-3 overflow-x-auto">
                <Table>
                  <thead>
                    <tr>
                      <Th>Activity</Th>
                      <Th>Date</Th>
                      <Th className="text-right">Hours</Th>
                      <Th>Status</Th>
                      <Th>
                        <span className="sr-only">Actions</span>
                      </Th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.records.map((r) => (
                      <tr key={r.id}>
                        <Td>
                          <p className="font-medium">{r.title}</p>
                          <p className="text-xs text-fg-muted">
                            {SOURCE_LABELS[r.source]} · {activityLabel(r.activity_type)}
                            {r.provider && ` · ${r.provider}`}
                          </p>
                          {r.review_note && <p className="mt-1 text-xs text-fg-muted">Note: {r.review_note}</p>}
                        </Td>
                        <Td className="whitespace-nowrap">{formatDate(r.activity_date)}</Td>
                        <Td className="text-right tabular-nums">
                          {hours(r.hours)}
                          {r.hours_claimed && (
                            <span className="block text-xs text-fg-muted">claimed {hours(r.hours_claimed)}</span>
                          )}
                        </Td>
                        <Td>
                          <Badge tone={CPD_STATUS[r.status].tone}>{CPD_STATUS[r.status].label}</Badge>
                        </Td>
                        <Td className="space-x-3 text-right whitespace-nowrap">
                          {r.has_evidence && (
                            <a
                              href={`/api/v1/portal/cpd/${r.id}/evidence`}
                              target="_blank"
                              rel="noreferrer"
                              className="text-sm font-medium text-brand-700 hover:underline"
                            >
                              Evidence
                            </a>
                          )}
                          {r.status === "pending" && <WithdrawButton id={r.id} />}
                        </Td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              </div>
            )}
          </Card>

          <Card>
            <CardTitle>Certificates of attendance</CardTitle>
            <CardDescription>
              Issued after each IIA Uganda event you were checked in at and paid for. Each one has a QR code anyone can
              scan to check it.
            </CardDescription>
            {certificates.length === 0 ? (
              <p className="mt-4 text-sm text-fg-muted">No certificates yet.</p>
            ) : (
              <ul className="mt-4 divide-y divide-border">
                {certificates.map((c) => (
                  <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                    <div>
                      <p className="font-medium">{c.event_title}</p>
                      <p className="text-xs text-fg-muted">
                        {c.event_dates}
                        {c.cpd_hours && Number(c.cpd_hours) > 0 && ` · ${hours(c.cpd_hours)} CPD hours`} · {c.number}
                      </p>
                    </div>
                    <a
                      href={`/api/v1/portal/certificates/${c.id}/pdf`}
                      target="_blank"
                      rel="noreferrer"
                      className="font-medium text-brand-700 hover:underline"
                    >
                      PDF
                    </a>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <Card className="self-start">
          <CardTitle>Add other CPD</CardTitle>
          <CardDescription>
            Courses, webinars and other learning outside IIA Uganda events. Attach a certificate or other proof.
          </CardDescription>
          <div className="mt-4">
            <CpdSubmit today={today} />
          </div>
        </Card>
      </div>
    </>
  );
}

export default function CpdPage(props: PageProps<"/portal/cpd">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <CpdContent {...props} />
    </Suspense>
  );
}
