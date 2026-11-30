import type { Metadata } from "next";
import { Suspense } from "react";

import { buttonClasses } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/field";
import { EmptyState, NoAccess, PageHeader } from "@/components/ui/page-header";
import { Pagination } from "@/components/ui/pagination";
import { Table, Td, Th } from "@/components/ui/table";
import { serverFetch } from "@/lib/api/server";
import type { AuditEvent, Page } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatDateTime } from "@/lib/format";

import { PageSkeleton } from "../page-skeleton";

export const metadata: Metadata = { title: "Activity log" };

const CATEGORIES = [
  { value: "", label: "All activity" },
  { value: "auth.", label: "Sign-ins & security" },
  { value: "staff.", label: "Staff accounts" },
  { value: "access.", label: "Roles & delegation" },
  { value: "approval.", label: "Approvals" },
];

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

async function AuditPageContent(props: PageProps<"/staff/audit">) {
  const me = await requireStaff();
  if (!can(me, "audit.read")) return <NoAccess />;

  const sp = await props.searchParams;
  const action = first(sp.action);
  const entityId = first(sp.entity_id);
  const page = Number(first(sp.page) ?? "1") || 1;

  const qs = new URLSearchParams({ page: String(page), page_size: "50" });
  if (action) qs.set("action", action);
  if (entityId) qs.set("entity_id", entityId);
  const data = await serverFetch<Page<AuditEvent>>(`/audit-events?${qs.toString()}`);

  return (
    <>
      <PageHeader
        title="Activity log"
        description="Every important action, with who did it and when. Entries cannot be edited or deleted."
      />
      <form className="mb-4 flex flex-wrap gap-2" role="search">
        <div className="w-56">
          <Select name="action" defaultValue={action ?? ""} aria-label="Category">
            {CATEGORIES.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </Select>
        </div>
        <div className="w-full sm:w-80">
          <Input
            name="entity_id"
            defaultValue={entityId}
            placeholder="Record ID"
            aria-label="Record ID"
            className="font-mono text-xs"
          />
        </div>
        <button type="submit" className={buttonClasses("secondary")}>
          Filter
        </button>
      </form>

      {data.items.length === 0 ? (
        <EmptyState title="No activity matches these filters" />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>When (Kampala)</Th>
              <Th>Who</Th>
              <Th>What</Th>
              <Th>Details</Th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((e) => (
              <tr key={e.id}>
                <Td className="whitespace-nowrap text-xs text-fg-muted">
                  {formatDateTime(e.occurred_at)}
                </Td>
                <Td className="text-xs">{e.actor_label}</Td>
                <Td>
                  <p>{e.summary}</p>
                  <p className="font-mono text-xs text-fg-muted">{e.action}</p>
                </Td>
                <Td className="text-xs text-fg-muted">
                  {e.changes && (
                    <details>
                      <summary className="cursor-pointer text-brand-700">Changes</summary>
                      <pre className="mt-1 max-w-xs overflow-x-auto whitespace-pre-wrap rounded bg-surface-muted p-2">
                        {JSON.stringify(e.changes, null, 2)}
                      </pre>
                    </details>
                  )}
                  {e.ip_address && <p>IP {e.ip_address}</p>}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination
        page={data.page}
        pageSize={data.page_size}
        total={data.total}
        basePath="/staff/audit"
        params={{ action, entity_id: entityId }}
      />
    </>
  );
}

// Each page has its own boundary: on navigation between staff pages only the
// page re-renders, so a boundary in the shared layout would not cover it.
export default function AuditPage(props: PageProps<"/staff/audit">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <AuditPageContent {...props} />
    </Suspense>
  );
}
