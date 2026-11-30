"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button, buttonClasses } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { apiFetch } from "@/lib/api/client";
import type { Invoice } from "@/lib/api/types";

import { useMutation } from "../../../use-mutation";

export function InvoiceActions({
  invoice,
  canManage,
  canRecord,
}: {
  invoice: Invoice;
  canManage: boolean;
  canRecord: boolean;
}) {
  const router = useRouter();
  const { run, pending, error } = useMutation();
  const [notice, setNotice] = useState<string | null>(null);
  const base = `/billing/invoices/${invoice.id}`;
  const open = invoice.status === "issued" || invoice.status === "partially_paid";

  if (!canManage && !(canRecord && open)) return null;

  return (
    <Card>
      <CardTitle>Actions</CardTitle>
      <div className="mt-4 space-y-2">
        {error && <Alert tone="danger">{error}</Alert>}
        {notice && <Alert tone="success">{notice}</Alert>}

        {invoice.status === "draft" && canManage && (
          <>
            <Button
              className="w-full"
              disabled={pending}
              onClick={async () => {
                const emailNote = invoice.customer_email
                  ? ` and email it to ${invoice.customer_email}`
                  : "";
                if (!window.confirm(`Issue this invoice${emailNote}? It can't be edited afterwards.`)) return;
                await run(() => apiFetch(`${base}/issue`, { method: "POST", json: { send_email: true } }));
              }}
            >
              Issue invoice
            </Button>
            <Button
              variant="secondary"
              className="w-full"
              disabled={pending}
              onClick={async () => {
                if (!window.confirm("Delete this draft?")) return;
                const ok = await run(async () => {
                  await apiFetch(base, { method: "DELETE" });
                  return true;
                });
                if (ok) router.push("/staff/billing/invoices");
              }}
            >
              Delete draft
            </Button>
          </>
        )}

        {open && canRecord && (
          <Link
            href={`/staff/billing/payments/new?invoice=${invoice.id}`}
            className={`${buttonClasses()} w-full`}
          >
            Record a payment
          </Link>
        )}

        {invoice.status !== "draft" && invoice.status !== "void" && canManage && (
          <Button
            variant="secondary"
            className="w-full"
            disabled={pending}
            onClick={async () => {
              const reason = window.prompt("Why should this invoice be voided? (A second person must approve.)");
              if (!reason || reason.trim().length < 3) return;
              const ok = await run(async () => {
                await apiFetch(`${base}/void`, { method: "POST", json: { reason } });
                return true;
              });
              if (ok) setNotice("Void request sent for approval.");
            }}
          >
            Request void
          </Button>
        )}
      </div>
    </Card>
  );
}
