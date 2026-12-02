"use client";

import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/field";
import { Td } from "@/components/ui/table";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";
import type { InvoiceSummary, StatementLine } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { formatMoney } from "@/lib/money";

import { useMutation } from "../../use-mutation";

export function StatementLineRow({
  line,
  invoices,
  canResolve,
}: {
  line: StatementLine;
  invoices: InvoiceSummary[];
  canResolve: boolean;
}) {
  const { run, pending, error } = useMutation();
  const { confirm, prompt } = useConfirm();
  const [invoiceId, setInvoiceId] = useState(line.suggested_invoice_id ?? "");
  const invoice = invoices.find((i) => i.id === invoiceId);
  const amount = Number(line.amount ?? 0);
  const applied = invoice ? Math.min(amount, Number(invoice.balance)) : 0;

  return (
    <tr className="align-top">
      <Td className="whitespace-nowrap">{formatDate(line.transaction_date)}</Td>
      <Td>
        {line.payer_name ?? "—"}
        {line.payer_phone && <p className="text-xs text-fg-muted">{line.payer_phone}</p>}
      </Td>
      <Td className="max-w-xs">
        <p className="font-mono text-xs">{line.reference ?? "—"}</p>
        {line.narration && <p className="text-xs text-fg-muted">{line.narration}</p>}
        {line.suggested_invoice_number && (
          <p className="mt-1 text-xs text-success-700">Mentions {line.suggested_invoice_number}</p>
        )}
      </Td>
      <Td className="whitespace-nowrap text-right font-medium">{formatMoney(line.amount)}</Td>
      {canResolve && (
        <Td className="min-w-64">
          <div className="space-y-2">
            {error && <Alert tone="danger">{error}</Alert>}
            <Select aria-label="Invoice this pays" value={invoiceId} onChange={(e) => setInvoiceId(e.target.value)}>
              <option value="">No invoice (keep as credit)</option>
              {invoices.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.number} · {i.customer_name} · {formatMoney(i.balance)}
                </option>
              ))}
            </Select>
            {invoice && applied < amount && (
              <p className="text-xs text-warning-700">{formatMoney(amount - applied)} will be kept as credit.</p>
            )}
            <div className="flex gap-2">
              <Button
                size="sm"
                disabled={pending}
                onClick={async () => {
                  const ok = await confirm({
                    title: "Record this payment and issue a receipt?",
                    message: invoice
                      ? `${formatMoney(amount)} is recorded as paid towards ${invoice.number} (${invoice.customer_name}), and a receipt is issued.`
                      : `${formatMoney(amount)} is recorded as credit with no invoice, and a receipt is issued.`,
                    confirmLabel: "Record & receipt",
                  });
                  if (!ok) return;
                  await run(() =>
                    apiFetch(`/billing/statement-lines/${line.id}/create-payment`, {
                      method: "POST",
                      json: {
                        allocations: invoice ? [{ invoice_id: invoice.id, amount: applied.toFixed(2) }] : [],
                      },
                    }),
                  );
                }}
              >
                Record &amp; receipt
              </Button>
              <Button
                size="sm"
                variant="ghost"
                disabled={pending}
                onClick={async () => {
                  const reason = await prompt({
                    title: "Ignore this statement line?",
                    message: "Use this for money that isn't IIA income, e.g. a refund or a transfer between accounts.",
                    label: "Reason",
                    minLength: 3,
                    confirmLabel: "Ignore line",
                  });
                  if (!reason) return;
                  await run(() =>
                    apiFetch(`/billing/statement-lines/${line.id}/ignore`, { method: "POST", json: { reason } }),
                  );
                }}
              >
                Ignore
              </Button>
            </div>
          </div>
        </Td>
      )}
    </tr>
  );
}
