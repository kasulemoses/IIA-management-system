import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Download, FileText } from "lucide-react";
import { Suspense } from "react";

import { Alert } from "@/components/ui/alert";
import { buttonClasses } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/field";
import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { ApiError } from "@/lib/api/errors";
import { serverFetch } from "@/lib/api/server";
import type { EventSummary, Page, ReportData } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatDate, kampalaDayKey } from "@/lib/format";

import { PageSkeleton } from "../../page-skeleton";
import { reportInfo, type ReportInfo } from "../catalog";
import { ReportView } from "../report-view";

export async function generateMetadata(props: PageProps<"/staff/reports/[key]">): Promise<Metadata> {
  const { key } = await props.params;
  return { title: reportInfo(key)?.title ?? "Report" };
}

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

async function EventPicker({ selected }: { selected?: string }) {
  const [upcoming, past] = await Promise.all([
    serverFetch<Page<EventSummary>>("/events?upcoming=true&page=1&page_size=50"),
    serverFetch<Page<EventSummary>>("/events?upcoming=false&page=1&page_size=50"),
  ]);
  const events = [...upcoming.items, ...past.items].filter((e) => e.status !== "draft");
  return (
    <Field label="Event" htmlFor="event_id">
      <Select id="event_id" name="event_id" defaultValue={selected ?? ""} required>
        <option value="" disabled>
          Choose an event
        </option>
        {events.map((e) => (
          <option key={e.id} value={e.id}>
            {e.title} ({formatDate(e.starts_at)}){e.status === "cancelled" ? " (cancelled)" : ""}
          </option>
        ))}
      </Select>
    </Field>
  );
}

function Filters({
  info,
  today,
  params,
  canPickEvent,
}: {
  info: ReportInfo;
  today: string;
  params: Record<string, string | undefined>;
  canPickEvent: boolean;
}) {
  if (info.period === "none") return null;
  return (
    <form className="mb-8 flex flex-wrap items-end gap-3 rounded-card border border-border bg-surface p-4" role="search">
      {info.period === "month" && (
        <div className="w-48">
          <Field label="Month" htmlFor="month">
            <Input id="month" name="month" type="month" defaultValue={params.month ?? today.slice(0, 7)} max={today.slice(0, 7)} />
          </Field>
        </div>
      )}
      {info.period === "range" && (
        <>
          <div className="w-44">
            <Field label="From" htmlFor="from">
              <Input id="from" name="from" type="date" defaultValue={params.from ?? `${today.slice(0, 8)}01`} />
            </Field>
          </div>
          <div className="w-44">
            <Field label="To" htmlFor="to">
              <Input id="to" name="to" type="date" defaultValue={params.to ?? today} />
            </Field>
          </div>
        </>
      )}
      {info.period === "year" && (
        <div className="w-32">
          <Field label="Year" htmlFor="year">
            <Input id="year" name="year" type="number" min={2000} max={Number(today.slice(0, 4))} defaultValue={params.year ?? today.slice(0, 4)} />
          </Field>
        </div>
      )}
      {info.period === "event" &&
        (canPickEvent ? (
          <div className="w-full sm:w-96">
            <EventPicker selected={params.event_id} />
          </div>
        ) : (
          <p className="text-sm text-fg-muted">You need access to events to choose one.</p>
        ))}
      <button type="submit" className={buttonClasses("secondary")}>
        Show
      </button>
    </form>
  );
}

async function ReportContent(props: PageProps<"/staff/reports/[key]">) {
  const { key } = await props.params;
  const info = reportInfo(key);
  if (!info) notFound();
  const me = await requireStaff();
  if (!can(me, "reports.read") || (info.permission && !can(me, info.permission))) return <NoAccess />;

  const sp = await props.searchParams;
  const params = {
    from: first(sp.from),
    to: first(sp.to),
    month: first(sp.month),
    event_id: first(sp.event_id),
    year: first(sp.year),
  };
  const today = kampalaDayKey(new Date().toISOString());
  const qs = new URLSearchParams();
  if (info.period === "range") {
    qs.set("from", params.from ?? `${today.slice(0, 8)}01`);
    qs.set("to", params.to ?? today);
  }
  if (info.period === "month") qs.set("month", params.month ?? today.slice(0, 7));
  if (info.period === "event" && params.event_id) qs.set("event_id", params.event_id);
  if (info.period === "year") qs.set("year", params.year ?? today.slice(0, 4));

  const waitingForEvent = info.period === "event" && !params.event_id;
  let report: ReportData | null = null;
  let problem: string | null = null;
  if (!waitingForEvent) {
    try {
      report = await serverFetch<ReportData>(`/reports/${key}?${qs.toString()}`);
    } catch (error) {
      if (!(error instanceof ApiError) || error.status >= 500) throw error;
      problem = error.message;
    }
  }
  const download = (format: "xlsx" | "pdf") => {
    const q = new URLSearchParams(qs);
    q.set("format", format);
    return `/api/v1/reports/${key}?${q.toString()}`;
  };

  return (
    <>
      <PageHeader
        title={report?.title ?? info.title}
        description={
          <>
            <Link href="/staff/reports" className="text-brand-700 hover:text-brand-900">
              Reports
            </Link>
            {report && <> · {report.period}</>}
          </>
        }
        actions={
          report ? (
            <>
              <a href={download("xlsx")} className={buttonClasses("secondary")}>
                <Download className="size-4" aria-hidden /> Excel
              </a>
              <a href={download("pdf")} className={buttonClasses("secondary")}>
                <FileText className="size-4" aria-hidden /> PDF
              </a>
            </>
          ) : undefined
        }
      />
      <Filters info={info} today={today} params={params} canPickEvent={can(me, "events.read")} />
      {problem && <Alert tone="danger">{problem}</Alert>}
      {waitingForEvent && <p className="text-sm text-fg-muted">Choose an event to see its report.</p>}
      {report && <ReportView report={report} />}
    </>
  );
}

export default function ReportPage(props: PageProps<"/staff/reports/[key]">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <ReportContent {...props} />
    </Suspense>
  );
}
