"use client";

import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";
import type { CatalogItem } from "@/lib/api/types";
import { formatMoney, KIND_LABELS } from "@/lib/money";

import { useMutation } from "../use-mutation";

const SENT = "Sent for approval. It applies once another administrator or manager approves it in Approvals.";

export function ItemRowActions({ item }: { item: CatalogItem }) {
  const { run, pending, error } = useMutation();
  const { prompt } = useConfirm();
  const [notice, setNotice] = useState<string | null>(null);
  return (
    <div className="flex flex-col items-end gap-1">
      {error && <span className="text-xs text-danger-700">{error}</span>}
      {notice && <span className="text-xs text-success-700">{notice}</span>}
      <div className="flex gap-1">
        {!item.allow_custom_amount && (
          <Button
            size="sm"
            variant="ghost"
            disabled={pending}
            onClick={async () => {
              const value = await prompt({
                title: `Change the price of ${item.name}`,
                message: `Currently ${formatMoney(item.unit_price, item.currency)}. A second person must approve the change.`,
                label: "New price (UGX)",
                confirmLabel: "Continue",
              });
              if (!value) return;
              const note =
                (await prompt({
                  title: "Reason for the change",
                  message: "Shown to the person who approves it.",
                  label: "Reason",
                  required: false,
                  multiline: true,
                  confirmLabel: "Send for approval",
                })) ?? undefined;
              const ok = await run(async () => {
                await apiFetch(`/billing/catalog/${item.id}/price`, {
                  method: "POST",
                  json: { unit_price: value.replace(/[^\d.]/g, ""), note: note || null },
                });
                return true;
              });
              if (ok) setNotice("Price change sent for approval.");
            }}
          >
            Change price
          </Button>
        )}
        <Button
          size="sm"
          variant="ghost"
          disabled={pending}
          onClick={() =>
            run(() => apiFetch(`/billing/catalog/${item.id}`, { method: "PATCH", json: { is_active: !item.is_active } }))
          }
        >
          {item.is_active ? "Deactivate" : "Activate"}
        </Button>
      </div>
    </div>
  );
}

export function FeeRequestForms() {
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <NewItemForm />
      <NewCategoryForm />
    </div>
  );
}

function NewItemForm() {
  const { run, pending, error } = useMutation();
  const [notice, setNotice] = useState<string | null>(null);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formEl = event.currentTarget;
    const f = new FormData(formEl);
    setNotice(null);
    const ok = await run(async () => {
      await apiFetch("/billing/catalog", {
        method: "POST",
        json: {
          code: f.get("code"),
          name: f.get("name"),
          kind: f.get("kind"),
          unit_price: f.get("allow_custom_amount") ? "0" : f.get("unit_price"),
          allow_custom_amount: Boolean(f.get("allow_custom_amount")),
          description: f.get("description") || null,
          note: f.get("note") || null,
        },
      });
      return true;
    });
    if (ok) {
      setNotice(SENT);
      formEl.reset();
    }
  }

  return (
    <Card>
      <CardTitle>Request a new fee item</CardTitle>
      <CardDescription>For example a training course fee or a letter of good standing.</CardDescription>
      <form onSubmit={onSubmit} className="mt-4 space-y-3">
        {error && <Alert tone="danger">{error}</Alert>}
        {notice && <Alert tone="success">{notice}</Alert>}
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Code" htmlFor="item-code" hint="Letters, numbers and dashes, e.g. CPD-WORKSHOP">
            <Input id="item-code" name="code" required pattern="[A-Za-z0-9_-]+" />
          </Field>
          <Field label="Type" htmlFor="item-kind">
            <Select id="item-kind" name="kind" defaultValue="training">
              {Object.entries(KIND_LABELS).map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
        </div>
        <Field label="Name" htmlFor="item-name">
          <Input id="item-name" name="name" required minLength={2} />
        </Field>
        <Field label="Price (UGX)" htmlFor="item-price">
          <Input id="item-price" name="unit_price" type="number" min="0" step="1" />
        </Field>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" name="allow_custom_amount" /> Payer chooses the amount (e.g. donations)
        </label>
        <Field label="Description" htmlFor="item-desc">
          <Input id="item-desc" name="description" />
        </Field>
        <Field label="Reason for the approver" htmlFor="item-note">
          <Textarea id="item-note" name="note" className="min-h-14" />
        </Field>
        <Button type="submit" disabled={pending}>
          Send for approval
        </Button>
      </form>
    </Card>
  );
}

function NewCategoryForm() {
  const { run, pending, error } = useMutation();
  const [notice, setNotice] = useState<string | null>(null);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formEl = event.currentTarget;
    const f = new FormData(formEl);
    setNotice(null);
    const ok = await run(async () => {
      await apiFetch("/membership/categories", {
        method: "POST",
        json: {
          code: f.get("code"),
          name: f.get("name"),
          requirements: f.get("requirements") || null,
          joining_fee: f.get("joining_fee"),
          annual_fee: f.get("annual_fee"),
          reactivation_fee: f.get("reactivation_fee"),
          note: f.get("note") || null,
        },
      });
      return true;
    });
    if (ok) {
      setNotice(SENT);
      formEl.reset();
    }
  }

  return (
    <Card>
      <CardTitle>Request a new membership category</CardTitle>
      <CardDescription>Its three fees are added to the catalog when approved.</CardDescription>
      <form onSubmit={onSubmit} className="mt-4 space-y-3">
        {error && <Alert tone="danger">{error}</Alert>}
        {notice && <Alert tone="success">{notice}</Alert>}
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Code" htmlFor="cat-code" hint="e.g. STUDENT">
            <Input id="cat-code" name="code" required pattern="[A-Za-z0-9_-]+" />
          </Field>
          <Field label="Name" htmlFor="cat-name">
            <Input id="cat-name" name="name" required minLength={2} />
          </Field>
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          {[
            ["joining_fee", "Joining fee"],
            ["annual_fee", "Annual fee"],
            ["reactivation_fee", "Reactivation"],
          ].map(([name, label]) => (
            <Field key={name} label={`${label} (UGX)`} htmlFor={`cat-${name}`}>
              <Input id={`cat-${name}`} name={name} type="number" min="0" step="1" required />
            </Field>
          ))}
        </div>
        <Field label="Who qualifies" htmlFor="cat-req">
          <Textarea id="cat-req" name="requirements" className="min-h-14" />
        </Field>
        <Field label="Reason for the approver" htmlFor="cat-note">
          <Textarea id="cat-note" name="note" className="min-h-14" />
        </Field>
        <Button type="submit" disabled={pending}>
          Send for approval
        </Button>
      </form>
    </Card>
  );
}
