"use client";

import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api/client";
import type { PortalInvoice, RenewalInfo } from "@/lib/api/types";
import { formatMoney } from "@/lib/money";

import { useMutation } from "../staff/use-mutation";

/** Renewal prompt on the dashboard: create the invoice in one click, then show how to pay. */
export function RenewBox({ renewal, instructions }: { renewal: RenewalInfo; instructions: string }) {
  const { run, pending, error } = useMutation();
  const [created, setCreated] = useState<PortalInvoice | null>(null);
  const number = created?.number ?? renewal.invoice_number;
  const invoiceId = created?.id ?? renewal.invoice_id;
  const balance = created?.balance ?? renewal.balance;

  return (
    <section aria-labelledby="renew" className="rounded-card border border-brand-200 bg-brand-50 p-6">
      <h2 id="renew" className="text-lg font-semibold text-brand-900">
        Renew for {renewal.year_label}
      </h2>
      {error && (
        <Alert tone="danger" className="mt-3">
          {error}
        </Alert>
      )}
      {invoiceId ? (
        <>
          <p className="mt-2 text-sm">
            Invoice <span className="font-mono">{number}</span> is waiting for payment:{" "}
            <span className="font-semibold">{formatMoney(balance, renewal.currency)}</span>.
          </p>
          {instructions && (
            <p className="mt-2 rounded-lg bg-surface px-3 py-2 text-sm whitespace-pre-line">{instructions}</p>
          )}
          <a
            href={`/api/v1/portal/invoices/${invoiceId}/pdf`}
            target="_blank"
            rel="noreferrer"
            className="mt-3 inline-block text-sm font-medium text-brand-700 hover:underline"
          >
            Download invoice (PDF)
          </a>
        </>
      ) : (
        <>
          <p className="mt-2 text-sm">
            Your membership year is ending. Renew now to stay in good standing and keep member prices at events.
          </p>
          <Button
            className="mt-3"
            disabled={pending}
            onClick={async () => {
              const invoice = await run(() => apiFetch<PortalInvoice>("/portal/renew", { method: "POST" }));
              if (invoice) setCreated(invoice);
            }}
          >
            {pending ? "Creating your invoice…" : "Renew my membership"}
          </Button>
        </>
      )}
    </section>
  );
}
