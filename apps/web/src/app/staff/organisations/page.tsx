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
import type { OrganisationRecord, Page } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";

import { PageSkeleton } from "../page-skeleton";
import { OrganisationForm } from "./organisation-form";

export const metadata: Metadata = { title: "Organisations" };

function first(v: string | string[] | undefined) {
  return Array.isArray(v) ? v[0] : v;
}

async function OrganisationsContent(props: PageProps<"/staff/organisations">) {
  const me = await requireStaff();
  if (!can(me, "members.read")) return <NoAccess />;
  const sp = await props.searchParams;
  const q = first(sp.q);
  const page = Number(first(sp.page) ?? "1") || 1;
  const qs = new URLSearchParams({ page: String(page), page_size: "25" });
  if (q) qs.set("q", q);
  const data = await serverFetch<Page<OrganisationRecord>>(`/organisations?${qs.toString()}`);

  return (
    <>
      <PageHeader title="Organisations" description="Employers and corporate payers. Link members to invoice their employer." />
      <form className="mb-4 flex flex-wrap gap-2" role="search">
        <div className="w-full sm:w-72">
          <Input name="q" defaultValue={q} placeholder="Search organisations" aria-label="Search organisations" />
        </div>
        <button type="submit" className={buttonClasses("secondary")}>
          Search
        </button>
      </form>
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="min-w-0 xl:col-span-2">
          {data.items.length === 0 ? (
            <EmptyState title="No organisations yet" />
          ) : (
            <Table>
              <thead>
                <tr>
                  <Th>Organisation</Th>
                  <Th>Contact</Th>
                  <Th className="text-right">Members</Th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((o) => (
                  <RowLink key={o.id} href={`/staff/organisations/${o.id}`}>
                    <Td>
                      <Link href={`/staff/organisations/${o.id}`} className="font-medium text-brand-800 hover:underline">
                        {o.name}
                      </Link>
                      {o.sector && <p className="text-xs text-fg-muted">{o.sector}</p>}
                    </Td>
                    <Td className="text-xs text-fg-muted">
                      {[o.contact_name, o.email, o.phone].filter(Boolean).join(" · ") || "—"}
                    </Td>
                    <Td className="text-right">{o.member_count}</Td>
                  </RowLink>
                ))}
              </tbody>
            </Table>
          )}
          <Pagination page={data.page} pageSize={data.page_size} total={data.total} basePath="/staff/organisations" params={{ q }} />
        </div>
        {can(me, "members.manage") && <OrganisationForm />}
      </div>
    </>
  );
}

export default function OrganisationsPage(props: PageProps<"/staff/organisations">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <OrganisationsContent {...props} />
    </Suspense>
  );
}
