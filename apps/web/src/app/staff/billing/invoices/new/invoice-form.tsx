"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import type { CatalogItem, Invoice } from "@/lib/api/types";
import { errorMessage } from "@/lib/errors";
import { formatMoney } from "@/lib/money";

interface Line {
  key: number;
  itemId: string; // "" = custom line
  description: string;
  quantity: string;
  amount: string; // only for custom lines / custom-amount items
}

let nextKey = 1;
const blankLine = (): Line => ({ key: nextKey++, itemId: "", description: "", quantity: "1", amount: "" });

export function InvoiceForm({ items }: { items: CatalogItem[] }) {
  const router = useRouter();
  const [lines, setLines] = useState<Line[]>([blankLine()]);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const byId = new Map(items.map((i) => [i.id, i]));

  const update = (key: number, patch: Partial<Line>) =>
    setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...patch } : l)));

  const unitPrice = (line: Line): number => {
    const item = byId.get(line.itemId);
    if (item && !item.allow_custom_amount) return Number(item.unit_price);
    return Number(line.amount) || 0;
  };
  const total = lines.reduce((sum, l) => sum + unitPrice(l) * (Number(l.quantity) || 0), 0);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name) ?? "").trim() || null;
    setPending(true);
    setError(null);
    try {
      const invoice = await apiFetch<Invoice>("/billing/invoices", {
        method: "POST",
        json: {
          customer_name: text("customer_name"),
          customer_email: text("customer_email"),
          customer_phone: text("customer_phone"),
          customer_address: text("customer_address"),
          customer_tin: text("customer_tin"),
          customer_reference: text("customer_reference"),
          notes: text("notes"),
          lines: lines.map((l) => {
            const item = byId.get(l.itemId);
            return {
              catalog_item_id: item?.id ?? null,
              description: l.description || null,
              quantity: l.quantity || "1",
              unit_price: !item || item.allow_custom_amount ? l.amount || null : null,
            };
          }),
        },
      });
      window.scrollTo(0, 0);
      router.push(`/staff/billing/invoices/${invoice.id}`);
    } catch (err) {
      setError(errorMessage(err));
      setPending(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-6">
      {error && <Alert tone="danger">{error}</Alert>}
      <Card>
        <CardTitle>Billed to</CardTitle>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field label="Name (person or organisation)" htmlFor="customer_name">
            <Input id="customer_name" name="customer_name" required minLength={2} />
          </Field>
          <Field label="Email" htmlFor="customer_email" hint="The invoice PDF is emailed here when issued.">
            <Input id="customer_email" name="customer_email" type="email" />
          </Field>
          <Field label="Phone" htmlFor="customer_phone">
            <Input id="customer_phone" name="customer_phone" />
          </Field>
          <Field label="Reference" htmlFor="customer_reference" hint="e.g. IIA Global member ID or LPO number">
            <Input id="customer_reference" name="customer_reference" />
          </Field>
          <Field label="Address" htmlFor="customer_address">
            <Textarea id="customer_address" name="customer_address" className="min-h-16" />
          </Field>
          <Field label="TIN (organisations)" htmlFor="customer_tin">
            <Input id="customer_tin" name="customer_tin" />
          </Field>
        </div>
      </Card>

      <Card>
        <CardTitle>Items</CardTitle>
        <div className="mt-4 space-y-3">
          {lines.map((line, index) => {
            const item = byId.get(line.itemId);
            const needsAmount = !item || item.allow_custom_amount;
            return (
              <div key={line.key} className="grid gap-2 rounded-lg border border-border p-3 sm:grid-cols-12 sm:items-end">
                <div className="sm:col-span-5">
                  <Field label={`Item ${index + 1}`} htmlFor={`item-${line.key}`}>
                    <Select
                      id={`item-${line.key}`}
                      value={line.itemId}
                      onChange={(e) => update(line.key, { itemId: e.target.value })}
                    >
                      <option value="">Other (type a description)</option>
                      {items.map((i) => (
                        <option key={i.id} value={i.id}>
                          {i.name}
                          {i.allow_custom_amount ? "" : ` – ${formatMoney(i.unit_price, i.currency)}`}
                        </option>
                      ))}
                    </Select>
                  </Field>
                </div>
                <div className="sm:col-span-3">
                  <Field label="Description" htmlFor={`desc-${line.key}`}>
                    <Input
                      id={`desc-${line.key}`}
                      value={line.description}
                      placeholder={item?.name ?? "Required"}
                      required={!item}
                      onChange={(e) => update(line.key, { description: e.target.value })}
                    />
                  </Field>
                </div>
                <div className="sm:col-span-1">
                  <Field label="Qty" htmlFor={`qty-${line.key}`}>
                    <Input
                      id={`qty-${line.key}`}
                      type="number"
                      min="1"
                      step="1"
                      value={line.quantity}
                      onChange={(e) => update(line.key, { quantity: e.target.value })}
                    />
                  </Field>
                </div>
                <div className="sm:col-span-2">
                  <Field label="Amount (UGX)" htmlFor={`amt-${line.key}`}>
                    {needsAmount ? (
                      <Input
                        id={`amt-${line.key}`}
                        type="number"
                        min="1"
                        step="1"
                        required
                        value={line.amount}
                        onChange={(e) => update(line.key, { amount: e.target.value })}
                      />
                    ) : (
                      <p id={`amt-${line.key}`} className="flex h-10 items-center text-sm">
                        {formatMoney(item.unit_price, item.currency)}
                      </p>
                    )}
                  </Field>
                </div>
                <div className="sm:col-span-1 sm:text-right">
                  {lines.length > 1 && (
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label={`Remove item ${index + 1}`}
                      onClick={() => setLines((ls) => ls.filter((l) => l.key !== line.key))}
                    >
                      Remove
                    </Button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
        <div className="mt-4 flex items-center justify-between">
          <Button variant="secondary" size="sm" onClick={() => setLines((ls) => [...ls, blankLine()])}>
            Add item
          </Button>
          <p className="text-lg font-semibold">Total {formatMoney(total)}</p>
        </div>
        <p className="mt-2 text-xs text-fg-muted">
          Catalog prices are fixed. To change a price, use Fees &amp; categories (needs approval).
        </p>
      </Card>

      <Card>
        <Field label="Notes on the invoice" htmlFor="notes">
          <Textarea id="notes" name="notes" maxLength={2000} />
        </Field>
      </Card>

      <Button type="submit" disabled={pending}>
        {pending ? "Saving…" : "Save draft"}
      </Button>
    </form>
  );
}
