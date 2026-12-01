import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { Table, Td, Th } from "@/components/ui/table";
import { serverFetch } from "@/lib/api/server";
import type { MemberSummary, OrganisationRecord, Page } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatDate } from "@/lib/format";

import { PageSkeleton } from "../../page-skeleton";
import { MemberStatusBadge } from "../../status-badges";
import { OrganisationForm } from "../organisation-form";

export const metadata: Metadata = { title: "Organisation" };

async function OrganisationContent(props: PageProps<"/staff/organisations/[id]">) {
  const me = await requireStaff();
  if (!can(me, "members.read")) return <NoAccess />;
  const { id } = await props.params;
  const [org, members] = await Promise.all([
    serverFetch<OrganisationRecord>(`/organisations/${id}`),
    serverFetch<Page<MemberSummary>>(`/members?organisation_id=${id}&page_size=100`),
  ]);
  return (
    <>
      <p className="mb-2 text-sm">
        <Link href="/staff/organisations" className="text-brand-700 hover:underline">
          ← Organisations
        </Link>
      </p>
      <PageHeader title={org.name} description={`${org.member_count} linked member${org.member_count === 1 ? "" : "s"}`} />
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="min-w-0 xl:col-span-2">
          {members.items.length === 0 ? (
            <p className="text-sm text-fg-muted">No members linked. Choose this organisation as the employer on a member&apos;s record.</p>
          ) : (
            <Table>
              <thead>
                <tr>
                  <Th>Member</Th>
                  <Th>Status</Th>
                  <Th>Paid through</Th>
                </tr>
              </thead>
              <tbody>
                {members.items.map((m) => (
                  <tr key={m.id}>
                    <Td>
                      <Link href={`/staff/members/${m.id}`} className="text-brand-800 hover:underline">
                        {m.full_name}
                      </Link>
                    </Td>
                    <Td>
                      <MemberStatusBadge status={m.status} label={m.status_label} />
                    </Td>
                    <Td className="text-fg-muted">{formatDate(m.paid_through)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </div>
        {can(me, "members.manage") ? (
          <OrganisationForm organisation={org} />
        ) : (
          <div className="text-sm text-fg-muted">{org.email}</div>
        )}
      </div>
    </>
  );
}

export default function OrganisationPage(props: PageProps<"/staff/organisations/[id]">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <OrganisationContent {...props} />
    </Suspense>
  );
}
