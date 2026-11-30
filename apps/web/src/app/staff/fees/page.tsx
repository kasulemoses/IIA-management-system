import type { Metadata } from "next";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { Table, Td, Th } from "@/components/ui/table";
import { serverFetch } from "@/lib/api/server";
import type { CatalogItem, MembershipCategory } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";
import { formatMoney, KIND_LABELS } from "@/lib/money";

import { PageSkeleton } from "../page-skeleton";
import { FeeRequestForms, ItemRowActions } from "./fee-forms";

export const metadata: Metadata = { title: "Fees & categories" };

async function FeesContent() {
  const me = await requireStaff();
  const canManage = can(me, "billing.fees.manage");
  if (!canManage && !can(me, "billing.read")) return <NoAccess />;
  const [items, categories] = await Promise.all([
    serverFetch<CatalogItem[]>("/billing/catalog"),
    serverFetch<MembershipCategory[]>("/membership/categories"),
  ]);

  return (
    <>
      <PageHeader
        title="Fees & categories"
        description="Every price change or new fee needs approval by a second person before it applies."
      />

      <section className="mb-8">
        <h2 className="mb-3 text-lg font-semibold">Membership categories</h2>
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {categories.map((c) => (
            <Card key={c.id}>
              <div className="flex items-start justify-between gap-2">
                <CardTitle>{c.name}</CardTitle>
                {!c.is_active && <Badge>Inactive</Badge>}
              </div>
              <CardDescription>{c.requirements || c.description}</CardDescription>
              <dl className="mt-3 space-y-1 text-sm">
                {[
                  ["Joining", c.joining_fee],
                  ["Annual", c.annual_fee],
                  ["Reactivation", c.reactivation_fee],
                ].map(([label, item]) => (
                  <div key={label as string} className="flex justify-between">
                    <dt className="text-fg-muted">{label as string}</dt>
                    <dd className="font-medium">
                      {item ? formatMoney((item as CatalogItem).unit_price, (item as CatalogItem).currency) : "—"}
                    </dd>
                  </div>
                ))}
              </dl>
            </Card>
          ))}
        </div>
      </section>

      <section className="mb-8">
        <h2 className="mb-3 text-lg font-semibold">Fee catalog</h2>
        <Table>
          <thead>
            <tr>
              <Th>Item</Th>
              <Th>Type</Th>
              <Th className="text-right">Price</Th>
              <Th>Status</Th>
              {canManage && <Th><span className="sr-only">Actions</span></Th>}
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.id}>
                <Td>
                  <p className="font-medium">{item.name}</p>
                  <p className="font-mono text-xs text-fg-muted">{item.code}</p>
                  {item.description && <p className="text-xs text-fg-muted">{item.description}</p>}
                </Td>
                <Td className="text-fg-muted">{KIND_LABELS[item.kind]}</Td>
                <Td className="whitespace-nowrap text-right">
                  {item.allow_custom_amount ? "Any amount" : formatMoney(item.unit_price, item.currency)}
                </Td>
                <Td>{item.is_active ? <Badge tone="success">Active</Badge> : <Badge>Inactive</Badge>}</Td>
                {canManage && (
                  <Td className="text-right">
                    <ItemRowActions item={item} />
                  </Td>
                )}
              </tr>
            ))}
          </tbody>
        </Table>
      </section>

      {canManage && <FeeRequestForms />}
    </>
  );
}

export default function FeesPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <FeesContent />
    </Suspense>
  );
}
