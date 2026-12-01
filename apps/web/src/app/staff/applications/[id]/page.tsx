import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardTitle } from "@/components/ui/card";
import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { ApiError } from "@/lib/api/errors";
import { serverFetch } from "@/lib/api/server";
import type { ApplicationRecord } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatDate, formatDateTime } from "@/lib/format";

import { PageSkeleton } from "../../page-skeleton";
import { APPLICATION_STATUS } from "../labels";
import { ReviewPanel } from "./review-panel";

export const metadata: Metadata = { title: "Application" };

const DOC_LABELS = {
  photo: "Photo",
  certificate: "Academic certificate",
  reference: "Reference letter",
  cv: "CV",
  other: "Other",
} as const;

function Section({ title, rows }: { title: string; rows: [string, string | number | null | undefined][] }) {
  return (
    <Card>
      <CardTitle>{title}</CardTitle>
      <dl className="mt-3 grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
        {rows.map(([k, v]) => (
          <div key={k}>
            <dt className="text-xs text-fg-muted">{k}</dt>
            <dd className="whitespace-pre-line">{v === null || v === undefined || v === "" ? "—" : String(v)}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}

async function ApplicationContent(props: PageProps<"/staff/applications/[id]">) {
  const me = await requireStaff();
  if (!can(me, "applications.review")) return <NoAccess />;
  const { id } = await props.params;
  let a: ApplicationRecord;
  try {
    a = await serverFetch<ApplicationRecord>(`/applications/${id}`);
  } catch (error) {
    if (error instanceof ApiError && [404, 422].includes(error.status)) notFound();
    throw error;
  }
  const d = a.details;
  const status = APPLICATION_STATUS[a.status];

  return (
    <>
      <p className="mb-2 text-sm">
        <Link href="/staff/applications" className="text-brand-700 hover:underline">
          ← Applications
        </Link>
      </p>
      <PageHeader
        title={`${a.first_name} ${a.last_name}`}
        description={
          <span className="flex flex-wrap items-center gap-2">
            <span>
              {a.reference} · {a.category_name}
            </span>
            <Badge tone={status.tone}>{status.label}</Badge>
            {a.days_waiting !== null && (
              <Badge tone={a.overdue ? "danger" : "neutral"}>
                {a.days_waiting} day{a.days_waiting === 1 ? "" : "s"} since submission
              </Badge>
            )}
            {a.due_at && a.status === "submitted" && <span>Decide by {formatDate(a.due_at)}</span>}
          </span>
        }
      />
      <div className="mb-6 space-y-3">
        {a.matched_member_id && (
          <Alert tone="warning" title="Possible existing member">
            This matches the member record of{" "}
            <Link href={`/staff/members/${a.matched_member_id}`} className="underline">
              {a.matched_member_name}
            </Link>{" "}
            (same email or old member ID). Former members are reactivated rather than re-admitted.
          </Alert>
        )}
        {a.warnings.map((w) => (
          <Alert key={w} tone="warning">
            {w}
          </Alert>
        ))}
        {a.status === "returned" && a.return_message && (
          <Alert tone="info" title={`Returned to the applicant ${formatDateTime(a.returned_at)}`}>
            <p className="whitespace-pre-line">{a.return_message}</p>
          </Alert>
        )}
        {a.decision_note && (a.status === "approved" || a.status === "rejected") && (
          <Alert tone={a.status === "approved" ? "success" : "danger"} title={`${status.label} by ${a.decided_by ?? "—"}, ${formatDateTime(a.decided_at)}`}>
            {a.decision_note}
          </Alert>
        )}
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="min-w-0 space-y-6 xl:col-span-2">
          <Section
            title="About the applicant"
            rows={[
              ["Name", [d.title, a.first_name, d.other_names, a.last_name].filter(Boolean).join(" ")],
              ["Email", a.email],
              ["Phone", [a.phone, d.alt_phone].filter(Boolean).join(" · ")],
              ["Gender", d.gender],
              ["Date of birth", d.date_of_birth ? formatDate(d.date_of_birth) : null],
              ["Nationality", d.nationality],
              ["National ID / passport", d.national_id],
              ["District", d.district],
              ["Address", d.address],
              ["Previous IIA member", d.previous_member ? `Yes${d.previous_member_id ? ` (ID ${d.previous_member_id})` : ", ID not given"}` : "No"],
            ]}
          />
          <Section
            title="Work & education"
            rows={[
              ["Employer", d.employer_name],
              ["Job title", d.job_title],
              ["Sector", d.sector],
              ["Years of experience", d.years_experience],
              ["Highest qualification", d.highest_qualification],
              ["Institution", [d.institution, d.year_completed].filter(Boolean).join(", ")],
              ["Professional qualifications", d.professional_qualifications],
            ]}
          />
          <Section
            title="Referee"
            rows={[
              ["Name", d.referee_name],
              ["Relationship", d.referee_relationship === "supervisor" ? "Supervisor" : d.referee_relationship === "iia_member" ? "IIA Uganda member" : null],
              ["Organisation", d.referee_organisation],
              ["IIA member ID", d.referee_member_id],
              ["Email", d.referee_email],
              ["Phone", d.referee_phone],
            ]}
          />
          <Card>
            <CardTitle>Documents</CardTitle>
            {a.documents.length === 0 ? (
              <p className="mt-2 text-sm text-fg-muted">No documents uploaded.</p>
            ) : (
              <ul className="mt-3 divide-y divide-border text-sm">
                {a.documents.map((doc) => (
                  <li key={doc.id} className="flex flex-wrap items-center justify-between gap-3 py-2">
                    <span>
                      <span className="text-fg-muted">{DOC_LABELS[doc.kind]}: </span>
                      <a
                        href={`/api/v1/applications/${a.id}/documents/${doc.id}`}
                        target="_blank"
                        rel="noreferrer"
                        className="text-brand-700 hover:underline"
                      >
                        {doc.filename}
                      </a>
                    </span>
                    <span className="text-xs text-fg-muted">
                      {Math.ceil(doc.size / 1024)} KB · {formatDateTime(doc.uploaded_at)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            <p className="mt-3 text-xs text-fg-muted">
              Declarations {a.declarations_accepted_at ? `accepted ${formatDateTime(a.declarations_accepted_at)}` : "not yet accepted"}.
            </p>
          </Card>
        </div>
        <div className="space-y-6">
          <ReviewPanel
            application={a}
            canReview={can(me, "applications.review")}
            canDecide={can(me, "applications.approve")}
          />
        </div>
      </div>
    </>
  );
}

export default function ApplicationPage(props: PageProps<"/staff/applications/[id]">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <ApplicationContent {...props} />
    </Suspense>
  );
}
