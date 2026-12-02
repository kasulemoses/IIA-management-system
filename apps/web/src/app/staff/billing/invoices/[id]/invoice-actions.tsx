"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button, buttonClasses } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { useConfirm } from "@/components/ui/confirm";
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
  const { confirm, prompt } = useConfirm();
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
                const ok = await confirm({
                  title: "Issue this invoice?",
                  message: `It gets its number${invoice.customer_email ? ` and is emailed to ${invoice.customer_email}` : ""}. It can't be edited afterwards.`,
                  confirmLabel: "Issue invoice",
                });
                if (!ok) return;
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
                if (!(await confirm({ title: "Delete this draft invoice?", confirmLabel: "Delete draft", tone: "danger" })))
                  return;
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
              const reason = await prompt({
                title: `Void invoice ${invoice.number}?`,
                message: "A second person must approve. Bookings or membership years on it are cancelled once it is void.",
                label: "Reason",
                minLength: 3,
                confirmLabel: "Send for approval",
                tone: "danger",
              });
              if (!reason) return;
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
