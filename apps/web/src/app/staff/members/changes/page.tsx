import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { EmptyState, NoAccess, PageHeader } from "@/components/ui/page-header";
import { Pagination } from "@/components/ui/pagination";
import { serverFetch } from "@/lib/api/server";
import type { Page, ProfileChange } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { cn } from "@/lib/cn";
import { formatDateTime } from "@/lib/format";

import { PageSkeleton } from "../../page-skeleton";
import { ChangeDecision } from "./change-decision";

export const metadata: Metadata = { title: "Profile changes" };

const TABS = [
  ["pending", "Waiting"],
  ["approved", "Approved"],
  ["rejected", "Rejected"],
  ["withdrawn", "Withdrawn"],
] as const;
const TONES = { pending: "warning", approved: "success", rejected: "danger", withdrawn: "neutral" } as const;

async function ChangesContent(props: PageProps<"/staff/members/changes">) {
  const me = await requireStaff();
  if (!can(me, "members.read")) return <NoAccess />;
  const sp = await props.searchParams;
  const status = (Array.isArray(sp.status) ? sp.status[0] : sp.status) ?? "pending";
  const page = Number(sp.page ?? "1") || 1;
  const data = await serverFetch<Page<ProfileChange>>(
    `/profile-changes?status=${encodeURIComponent(status)}&page=${page}&page_size=20`,
  );
  const canDecide = can(me, "members.manage");

  return (
    <>
      <p className="mb-2 text-sm">
        <Link href="/staff/members" className="text-brand-700 hover:underline">
          ← Members
        </Link>
      </p>
      <PageHeader
        title="Profile changes"
        description="Members ask to change their name, email or ID details in the portal. Check them against documents before approving."
      />
      <nav aria-label="Change status" className="mb-4 flex flex-wrap gap-2">
        {TABS.map(([value, label]) => (
          <Link
            key={value}
            href={`/staff/members/changes?status=${value}`}
            className={cn(
              "rounded-full px-3 py-1 text-sm",
              status === value ? "bg-brand-800 text-white" : "bg-surface-muted text-fg-muted hover:text-fg",
            )}
          >
            {label}
          </Link>
        ))}
      </nav>
      {data.items.length === 0 ? (
        <EmptyState title={status === "pending" ? "Nothing waiting for review" : "No requests"} />
      ) : (
        <div className="space-y-4">
          {data.items.map((c) => (
            <Card key={c.id}>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <Link href={`/staff/members/${c.member_id}`} className="font-semibold text-brand-700 hover:underline">
                    {c.member_name}
                  </Link>
                  <p className="text-xs text-fg-muted">Asked {formatDateTime(c.requested_at)}</p>
                </div>
                <Badge tone={TONES[c.status]}>{c.status.charAt(0).toUpperCase() + c.status.slice(1)}</Badge>
              </div>
              <table className="mt-3 w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-fg-muted">
                    <th className="py-1 font-medium">Field</th>
                    <th className="py-1 font-medium">Now</th>
                    <th className="py-1 font-medium">Change to</th>
                  </tr>
                </thead>
                <tbody>
                  {c.changes.map((f) => (
                    <tr key={f.field} className="border-t border-border">
                      <td className="py-1.5 pr-3 text-fg-muted">{f.label}</td>
                      <td className="py-1.5 pr-3">{f.from_value ?? "—"}</td>
                      <td className="py-1.5 font-medium">{f.to_value ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {c.note && <p className="mt-3 text-sm"><span className="text-fg-muted">Member&apos;s note:</span> {c.note}</p>}
              {c.decided_by && (
                <p className="mt-3 text-sm text-fg-muted">
                  {c.status === "approved" ? "Approved" : "Rejected"} by {c.decided_by.full_name}, {formatDateTime(c.decided_at)}
                  {c.decision_note && ` — ${c.decision_note}`}
                </p>
              )}
              {c.status === "pending" && canDecide && <ChangeDecision id={c.id} />}
            </Card>
          ))}
        </div>
      )}
      <Pagination page={page} pageSize={20} total={data.total} basePath="/staff/members/changes" params={{ status }} />
    </>
  );
}

export default function ChangesPage(props: PageProps<"/staff/members/changes">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <ChangesContent {...props} />
    </Suspense>
  );
}
