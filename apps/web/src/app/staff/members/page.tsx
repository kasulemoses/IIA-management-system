import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { buttonClasses } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import { EmptyState, NoAccess, PageHeader } from "@/components/ui/page-header";
import { Pagination } from "@/components/ui/pagination";
import { RowLink } from "@/components/ui/row-link";
import { Table, Td, Th } from "@/components/ui/table";
import { serverFetch } from "@/lib/api/server";
import type { MemberSummary, Page, StatusCount } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";

import { PageSkeleton } from "../page-skeleton";
import { MemberStatusBadge } from "../status-badges";

export const metadata: Metadata = { title: "Members" };

function first(v: string | string[] | undefined) {
  return Array.isArray(v) ? v[0] : v;
}

async function MembersContent(props: PageProps<"/staff/members">) {
  const me = await requireStaff();
  if (!can(me, "members.read")) return <NoAccess />;
  const sp = await props.searchParams;
  const q = first(sp.q);
  const status = first(sp.status);
  const page = Number(first(sp.page) ?? "1") || 1;

  const qs = new URLSearchParams({ page: String(page), page_size: "25" });
  if (q) qs.set("q", q);
  if (status) qs.set("status", status);
  const [data, counts, changes] = await Promise.all([
    serverFetch<Page<MemberSummary>>(`/members?${qs.toString()}`),
    serverFetch<StatusCount[]>("/members/status-counts"),
    serverFetch<Page<unknown>>("/profile-changes?status=pending&page_size=1"),
  ]);
  const total = counts.reduce((s, c) => s + c.count, 0);
  const exportQs = new URLSearchParams();
  if (q) exportQs.set("q", q);
  if (status) exportQs.set("status", status);
  const tabHref = (s?: string) => {
    const p = new URLSearchParams();
    if (q) p.set("q", q);
    if (s) p.set("status", s);
    return `/staff/members${p.size ? `?${p.toString()}` : ""}`;
  };

  return (
    <>
      <PageHeader
        title="Members"
        description="Standing is worked out from paid membership years and today's date."
        actions={
          <>
            <Link href="/staff/members/changes" className={buttonClasses("secondary")}>
              Profile changes{changes.total > 0 && ` (${changes.total})`}
            </Link>
            <a href={`/api/v1/members/export.csv?${exportQs.toString()}`} className={buttonClasses("secondary")}>
              Export CSV
            </a>
            {can(me, "members.manage") && (
              <>
                <Link href="/staff/members/import" className={buttonClasses("secondary")}>
                  Import
                </Link>
                <Link href="/staff/members/new" className={buttonClasses()}>
                  Add member
                </Link>
              </>
            )}
          </>
        }
      />

      <nav aria-label="Member status" className="mb-4 flex flex-wrap gap-2">
        {[{ status: undefined, label: "All", count: total }, ...counts.filter((c) => c.count > 0)].map((c) => {
          const active = (c.status ?? undefined) === (status ?? undefined);
          return (
            <Link
              key={c.label}
              href={tabHref(c.status)}
              aria-current={active ? "page" : undefined}
              className={cn(
                "rounded-full border px-3 py-1 text-sm",
                active ? "border-brand-700 bg-brand-700 text-white" : "border-border bg-surface text-fg-muted hover:text-fg",
              )}
            >
              {c.label} <span className={active ? "text-white/80" : "text-fg-muted/70"}>{c.count}</span>
            </Link>
          );
        })}
      </nav>

      <form className="mb-4 flex flex-wrap gap-2" role="search">
        {status && <input type="hidden" name="status" value={status} />}
        <div className="w-full sm:w-80">
          <Input name="q" defaultValue={q} placeholder="Name, email, IIA Global ID, phone or employer" aria-label="Search members" />
        </div>
        <button type="submit" className={buttonClasses("secondary")}>
          Search
        </button>
      </form>

      {data.items.length === 0 ? (
        <EmptyState title={total === 0 ? "No members yet" : "No members match"}>
          {total === 0 && can(me, "members.manage") ? (
            <>
              <Link href="/staff/members/import" className="text-brand-700 underline">Import your member list</Link> or add
              members one by one.
            </>
          ) : (
            "Try a different search."
          )}
        </EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Member</Th>
              <Th>IIA Global ID</Th>
              <Th>Category</Th>
              <Th>Employer</Th>
              <Th>Status</Th>
              <Th>Paid through</Th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((m) => (
              <RowLink key={m.id} href={`/staff/members/${m.id}`}>
                <Td>
                  <Link href={`/staff/members/${m.id}`} className="font-medium text-brand-800 hover:underline">
                    {m.full_name}
                  </Link>
                  {m.email && <p className="text-xs text-fg-muted">{m.email}</p>}
                </Td>
                <Td className="font-mono text-xs">{m.iia_global_id ?? "—"}</Td>
                <Td className="text-fg-muted">{m.category?.name ?? "—"}</Td>
                <Td className="text-fg-muted">{m.employer ?? "—"}</Td>
                <Td>
                  <MemberStatusBadge status={m.status} label={m.status_label} />
                </Td>
                <Td className="whitespace-nowrap text-fg-muted">{formatDate(m.paid_through)}</Td>
              </RowLink>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination page={data.page} pageSize={data.page_size} total={data.total} basePath="/staff/members" params={{ q, status }} />
    </>
  );
}

export default function MembersPage(props: PageProps<"/staff/members">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <MembersContent {...props} />
    </Suspense>
  );
}
