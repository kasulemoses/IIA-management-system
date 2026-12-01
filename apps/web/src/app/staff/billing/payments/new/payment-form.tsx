"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { InvoiceSummary, Payment } from "@/lib/api/types";
import { errorMessage } from "@/lib/errors";
import { TIME_ZONE } from "@/lib/format";
import { formatMoney, METHOD_LABELS } from "@/lib/money";

interface Allocation {
  key: number;
  invoiceId: string;
  amount: string;
}

let nextKey = 1;

function todayInKampala(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: TIME_ZONE }).format(new Date());
}

export function PaymentForm({ invoices, preselected }: { invoices: InvoiceSummary[]; preselected?: string }) {
  const router = useRouter();
  const byId = new Map(invoices.map((i) => [i.id, i]));
  const pre = preselected ? byId.get(preselected) : undefined;
  const [amount, setAmount] = useState(pre ? String(Number(pre.balance)) : "");
  const [allocations, setAllocations] = useState<Allocation[]>(
    pre ? [{ key: nextKey++, invoiceId: pre.id, amount: String(Number(pre.balance)) }] : [],
  );
  const [error, setError] = useState<string | null>(null);
  const [duplicateOf, setDuplicateOf] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const allocated = allocations.reduce((s, a) => s + (Number(a.amount) || 0), 0);
  const credit = (Number(amount) || 0) - allocated;
  const update = (key: number, patch: Partial<Allocation>) =>
    setAllocations((as) => as.map((a) => (a.key === key ? { ...a, ...patch } : a)));

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name) ?? "").trim() || null;
    setPending(true);
    setError(null);
    setDuplicateOf(null);
    try {
      const payment = await apiFetch<Payment>("/billing/payments", {
        method: "POST",
        json: {
          method: form.get("method"),
          amount,
          received_on: form.get("received_on"),
          payer_name: text("payer_name"),
          payer_phone: text("payer_phone"),
          external_reference: text("external_reference"),
          notes: text("notes"),
          allocations: allocations
            .filter((a) => a.invoiceId && Number(a.amount) > 0)
            .map((a) => ({ invoice_id: a.invoiceId, amount: a.amount })),
        },
      });
      window.scrollTo(0, 0);
      router.push(`/staff/billing/payments/${payment.id}`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setDuplicateOf((err.details as { payment_id?: string } | null)?.payment_id ?? null);
      }
      setError(errorMessage(err));
      setPending(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="max-w-3xl space-y-6">
      {error && (
        <Alert tone="danger">
          {error}{" "}
          {duplicateOf && (
            <a href={`/staff/billing/payments/${duplicateOf}`} className="underline">
              View the existing payment
            </a>
          )}
        </Alert>
      )}
      <Card>
        <CardTitle>Money received</CardTitle>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field label="Method" htmlFor="method">
            <Select id="method" name="method" defaultValue="mtn_mobile_money">
              {Object.entries(METHOD_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Amount (UGX)" htmlFor="amount">
            <Input id="amount" type="number" min="1" step="1" required value={amount} onChange={(e) => setAmount(e.target.value)} />
          </Field>
          <Field label="Date received" htmlFor="received_on">
            <Input id="received_on" name="received_on" type="date" required defaultValue={todayInKampala()} />
          </Field>
          <Field
            label="Transaction ID / reference"
            htmlFor="external_reference"
            hint="Mobile money transaction ID, bank reference or cheque number. Used to spot duplicates and match statements."
          >
            <Input id="external_reference" name="external_reference" />
          </Field>
          <Field label="Paid by (name)" htmlFor="payer_name">
            <Input id="payer_name" name="payer_name" defaultValue={pre?.customer_name} />
          </Field>
          <Field label="Payer phone" htmlFor="payer_phone">
            <Input id="payer_phone" name="payer_phone" />
          </Field>
        </div>
      </Card>

      <Card>
        <CardTitle>What it pays for</CardTitle>
        <div className="mt-4 space-y-3">
          {allocations.map((a) => {
            const inv = byId.get(a.invoiceId);
            return (
              <div key={a.key} className="grid gap-2 sm:grid-cols-12 sm:items-end">
                <div className="sm:col-span-7">
                  <Field label="Invoice" htmlFor={`inv-${a.key}`}>
                    <Select id={`inv-${a.key}`} value={a.invoiceId} onChange={(e) => update(a.key, { invoiceId: e.target.value })}>
                      <option value="">Choose an open invoice…</option>
                      {invoices.map((i) => (
                        <option key={i.id} value={i.id}>
                          {i.number} · {i.customer_name} · {formatMoney(i.balance, i.currency)} due
                        </option>
                      ))}
                    </Select>
                  </Field>
                </div>
                <div className="sm:col-span-3">
                  <Field label="Amount" htmlFor={`amt-${a.key}`}>
                    <Input
                      id={`amt-${a.key}`}
                      type="number"
                      min="1"
                      step="1"
                      max={inv ? Number(inv.balance) : undefined}
                      value={a.amount}
                      onChange={(e) => update(a.key, { amount: e.target.value })}
                    />
                  </Field>
                </div>
                <div className="sm:col-span-2">
                  <Button variant="ghost" size="sm" onClick={() => setAllocations((as) => as.filter((x) => x.key !== a.key))}>
                    Remove
                  </Button>
                </div>
              </div>
            );
          })}
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setAllocations((as) => [...as, { key: nextKey++, invoiceId: "", amount: "" }])}
          >
            Add invoice
          </Button>
          <p className="text-sm text-fg-muted">
            Allocated {formatMoney(allocated)}
            {credit > 0 && <> · <strong className="text-warning-700">{formatMoney(credit)} will be kept as credit</strong></>}
            {credit < 0 && <> · <strong className="text-danger-700">more than the amount received</strong></>}
          </p>
        </div>
      </Card>

      <Card>
        <Field label="Notes" htmlFor="notes">
          <Textarea id="notes" name="notes" maxLength={2000} />
        </Field>
      </Card>
      <Button type="submit" disabled={pending || credit < 0}>
        {pending ? "Saving…" : "Record payment"}
      </Button>
    </form>
  );
}
