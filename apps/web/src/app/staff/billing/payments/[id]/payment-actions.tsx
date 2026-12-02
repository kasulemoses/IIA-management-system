"use client";

import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Field, Input, Select } from "@/components/ui/field";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";
import type { InvoiceSummary, Payment } from "@/lib/api/types";
import { formatMoney } from "@/lib/money";

import { useMutation } from "../../../use-mutation";

export function PaymentActions({
  payment,
  currentUserId,
  openInvoices,
  secondPersonRequired,
}: {
  payment: Payment;
  currentUserId: string;
  openInvoices: InvoiceSummary[];
  secondPersonRequired: boolean;
}) {
  const { run, pending, error } = useMutation();
  const { confirm, prompt } = useConfirm();
  const [notice, setNotice] = useState<string | null>(null);
  const [creditInvoice, setCreditInvoice] = useState("");
  const [creditAmount, setCreditAmount] = useState(String(Number(payment.unallocated)));
  const base = `/billing/payments/${payment.id}`;
  const recordedByMe = payment.recorded_by?.id === currentUserId;
  const mustLeaveToSomeoneElse = recordedByMe && payment.source === "manual" && secondPersonRequired;

  if (payment.status === "rejected" || payment.status === "reversed") return null;

  return (
    <Card>
      <CardTitle>Actions</CardTitle>
      <div className="mt-4 space-y-3">
        {error && <Alert tone="danger">{error}</Alert>}
        {notice && <Alert tone="success">{notice}</Alert>}

        {payment.status === "pending" && (
          <>
            {mustLeaveToSomeoneElse ? (
              <p className="text-sm text-fg-muted">
                You recorded this payment, so another finance officer must confirm it and issue the receipt.
              </p>
            ) : (
              <Button
                className="w-full"
                disabled={pending}
                onClick={async () => {
                  const ok = await confirm({
                    title: "Confirm this payment?",
                    message: `Only confirm once ${formatMoney(payment.amount, payment.currency)} is seen in the bank or mobile money account. A receipt is issued and emailed, and the invoices it pays are updated.`,
                    confirmLabel: "Confirm & issue receipt",
                  });
                  if (ok) void run(() => apiFetch(`${base}/confirm`, { method: "POST" }));
                }}
              >
                Confirm &amp; issue receipt
              </Button>
            )}
            <Button
              variant="secondary"
              className="w-full"
              disabled={pending}
              onClick={async () => {
                const reason = await prompt({
                  title: "Reject this payment?",
                  message: "Use this when the money was not actually received. No receipt is issued.",
                  label: "Reason",
                  minLength: 3,
                  confirmLabel: "Reject payment",
                  tone: "danger",
                });
                if (!reason) return;
                await run(() => apiFetch(`${base}/reject`, { method: "POST", json: { reason } }));
              }}
            >
              Reject
            </Button>
          </>
        )}

        {payment.status === "confirmed" && Number(payment.unallocated) > 0 && (
          <div className="space-y-2 rounded-lg border border-warning-600/30 bg-warning-50 p-3">
            <p className="text-sm font-medium text-warning-700">
              {formatMoney(payment.unallocated, payment.currency)} is not applied to any invoice.
            </p>
            <Field label="Apply to invoice" htmlFor="credit-invoice">
              <Select id="credit-invoice" value={creditInvoice} onChange={(e) => setCreditInvoice(e.target.value)}>
                <option value="">Choose…</option>
                {openInvoices.map((i) => (
                  <option key={i.id} value={i.id}>
                    {i.number} · {i.customer_name} · {formatMoney(i.balance, i.currency)}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Amount" htmlFor="credit-amount">
              <Input id="credit-amount" type="number" min="1" value={creditAmount} onChange={(e) => setCreditAmount(e.target.value)} />
            </Field>
            <Button
              size="sm"
              disabled={pending || !creditInvoice}
              onClick={() =>
                run(() =>
                  apiFetch(`${base}/allocate`, {
                    method: "POST",
                    json: { invoice_id: creditInvoice, amount: creditAmount },
                  }),
                )
              }
            >
              Apply credit
            </Button>
          </div>
        )}

        {payment.status === "confirmed" && (
          <Button
            variant="secondary"
            className="w-full"
            disabled={pending}
            onClick={async () => {
              const reason = await prompt({
                title: "Request a reversal?",
                message: "For money that came back, e.g. a bounced cheque. The receipt is cancelled once a second person approves.",
                label: "Reason",
                minLength: 3,
                confirmLabel: "Send for approval",
                tone: "danger",
              });
              if (!reason) return;
              const ok = await run(async () => {
                await apiFetch(`${base}/reverse`, { method: "POST", json: { reason } });
                return true;
              });
              if (ok) setNotice("Reversal sent for approval.");
            }}
          >
            Request reversal
          </Button>
        )}
      </div>
    </Card>
  );
}
