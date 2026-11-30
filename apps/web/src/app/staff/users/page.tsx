import type { Metadata } from "next";
import { Suspense } from "react";
import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { buttonClasses } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/field";
import { EmptyState, NoAccess, PageHeader } from "@/components/ui/page-header";
import { Pagination } from "@/components/ui/pagination";
import { Table, Td, Th } from "@/components/ui/table";
import { serverFetch } from "@/lib/api/server";
import type { Page, StaffUser } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatDateTime } from "@/lib/format";

import { StaffStatusBadge } from "../status-badges";

import { PageSkeleton } from "../page-skeleton";

export const metadata: Metadata = { title: "Staff & roles" };

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

async function StaffUsersPageContent(props: PageProps<"/staff/users">) {
  const me = await requireStaff();
  if (!can(me, "staff.users.read")) return <NoAccess />;

  const sp = await props.searchParams;
  const q = first(sp.q);
  const status = first(sp.status);
  const page = Number(first(sp.page) ?? "1") || 1;

  const qs = new URLSearchParams({ page: String(page), page_size: "25" });
  if (q) qs.set("q", q);
  if (status === "active") qs.set("is_active", "true");
  if (status === "deactivated") qs.set("is_active", "false");
  const data = await serverFetch<Page<StaffUser>>(`/staff/users?${qs.toString()}`);

  return (
    <>
      <PageHeader
        title="Staff & roles"
        description="Who can use the system and what each person is allowed to do."
        actions={
          can(me, "staff.users.manage") && (
            <Link href="/staff/users/invite" className={buttonClasses()}>
              Invite staff member
            </Link>
          )
        }
      />

      <form className="mb-4 flex flex-wrap gap-2" role="search">
        <div className="w-full sm:w-72">
          <Input name="q" defaultValue={q} placeholder="Search name or email" aria-label="Search staff" />
        </div>
        <div className="w-44">
          <Select name="status" defaultValue={status ?? ""} aria-label="Status">
            <option value="">All statuses</option>
            <option value="active">Active</option>
            <option value="deactivated">Deactivated</option>
          </Select>
        </div>
        <button type="submit" className={buttonClasses("secondary")}>
          Filter
        </button>
      </form>

      {data.items.length === 0 ? (
        <EmptyState title="No staff found">Try a different search.</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Name</Th>
              <Th>Roles</Th>
              <Th>Status</Th>
              <Th>Two-step</Th>
              <Th>Last sign-in</Th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((u) => (
              <tr key={u.id} className="hover:bg-surface-muted/60">
                <Td>
                  <Link href={`/staff/users/${u.id}`} className="font-medium text-brand-800 hover:underline">
                    {u.full_name}
                  </Link>
                  <p className="text-xs text-fg-muted">{u.email}</p>
                </Td>
                <Td>
                  <div className="flex flex-wrap gap-1">
                    {u.roles.length ? (
                      u.roles.map((r) => <Badge key={r.key}>{r.name}</Badge>)
                    ) : (
                      <span className="text-fg-muted">—</span>
                    )}
                  </div>
                </Td>
                <Td>
                  <StaffStatusBadge user={u} />
                </Td>
                <Td>{u.mfa_enabled ? <Badge tone="success">On</Badge> : <Badge>Off</Badge>}</Td>
                <Td className="whitespace-nowrap text-fg-muted">{formatDateTime(u.last_login_at)}</Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination
        page={data.page}
        pageSize={data.page_size}
        total={data.total}
        basePath="/staff/users"
        params={{ q, status }}
      />
    </>
  );
}

// Each page has its own boundary: on navigation between staff pages only the
// page re-renders, so a boundary in the shared layout would not cover it.
export default function StaffUsersPage(props: PageProps<"/staff/users">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <StaffUsersPageContent {...props} />
    </Suspense>
  );
}
