import { Award, Download, Plus } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { buttonClasses } from "@/components/ui/button";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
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
        actions={
          <a href="#add-cpd" className={buttonClasses("primary")}>
            <Plus className="size-4" aria-hidden /> Add other CPD
          </a>
        }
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
            <div className="flex items-center justify-between gap-3 px-5 pt-5">
              <CardTitle>Hours in {year}</CardTitle>
              <span className="text-xs text-fg-muted">
                {data.records.length} record{data.records.length === 1 ? "" : "s"}
              </span>
            </div>
            {data.records.length === 0 ? (
              <p className="px-5 pt-2 pb-5 text-sm text-fg-muted">
                Nothing recorded for {year} yet. Hours from IIA Uganda events appear here after each event.
              </p>
            ) : (
              <ul className="mt-3 divide-y divide-border border-t border-border">
                {data.records.map((r) => (
                  <li key={r.id} className="flex gap-4 px-5 py-3">
                    <div className="min-w-0 flex-1">
                      <p className="font-medium">{r.title}</p>
                      <p className="mt-0.5 text-xs text-fg-muted">
                        {formatDate(r.activity_date)} · {SOURCE_LABELS[r.source]} · {activityLabel(r.activity_type)}
                        {r.provider && ` · ${r.provider}`}
                      </p>
                      {r.review_note && (
                        <p className="mt-1 rounded-md bg-surface-muted px-2 py-1 text-xs text-fg-muted">
                          Note from the membership office: {r.review_note}
                        </p>
                      )}
                      {(r.has_evidence || r.status === "pending") && (
                        <p className="mt-1 space-x-3">
                          {r.has_evidence && (
                            <a
                              href={`/api/v1/portal/cpd/${r.id}/evidence`}
                              target="_blank"
                              rel="noreferrer"
                              className="text-xs font-medium text-brand-700 hover:underline"
                            >
                              View evidence
                            </a>
                          )}
                          {r.status === "pending" && <WithdrawButton id={r.id} />}
                        </p>
                      )}
                    </div>
                    <div className="shrink-0 text-right">
                      <p className="font-semibold tabular-nums">
                        {hours(r.hours)} <span className="text-xs font-normal text-fg-muted">h</span>
                      </p>
                      {r.hours_claimed && (
                        <p className="text-xs text-fg-muted">claimed {hours(r.hours_claimed)}</p>
                      )}
                      {r.status !== "approved" && (
                        <Badge tone={CPD_STATUS[r.status].tone} className="mt-1">
                          {CPD_STATUS[r.status].label}
                        </Badge>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card>
            <CardTitle>Certificates of attendance</CardTitle>
            <CardDescription>
              Issued after each IIA Uganda event you were checked in at and paid for. Each one has a QR code anyone can
              scan to check it.
            </CardDescription>
            {certificates.length === 0 ? (
              <p className="mt-4 text-sm text-fg-muted">
                No certificates yet. You get one by email after each IIA Uganda event you attend.
              </p>
            ) : (
              <ul className="mt-4 divide-y divide-border">
                {certificates.map((c) => (
                  <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                    <div className="flex min-w-0 items-start gap-3">
                      <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-brand-50 text-brand-700">
                        <Award className="size-4" aria-hidden />
                      </span>
                      <div className="min-w-0">
                      <p className="font-medium">{c.event_title}</p>
                      <p className="text-xs text-fg-muted">
                        {c.event_dates}
                        {c.cpd_hours && Number(c.cpd_hours) > 0 && ` · ${hours(c.cpd_hours)} CPD hours`} · {c.number}
                      </p>
                      </div>
                    </div>
                    <a
                      href={`/api/v1/portal/certificates/${c.id}/pdf`}
                      target="_blank"
                      rel="noreferrer"
                      className={buttonClasses("secondary", "sm")}
                    >
                      <Download className="size-4" aria-hidden /> PDF
                    </a>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <Card id="add-cpd" className="scroll-mt-20 self-start">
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
