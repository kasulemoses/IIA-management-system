"use client";

import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";

import { useMutation } from "../../staff/use-mutation";
import { ACTIVITY_TYPES } from "./labels";

export function CpdSubmit({ today }: { today: string }) {
  const { run, pending, error } = useMutation();
  const [done, setDone] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    for (const key of ["provider", "description"]) {
      if (!String(data.get(key) ?? "").trim()) data.delete(key);
    }
    const saved = await run(() => apiFetch("/portal/cpd", { method: "POST", form: data }));
    if (saved) {
      setDone(true);
      form.reset();
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-3" onChange={() => setDone(false)}>
      {error && <Alert tone="danger">{error}</Alert>}
      {done && <Alert tone="success">Sent for review. The hours count once the membership office approves them.</Alert>}
      <Field label="What did you do?" htmlFor="title" hint="e.g. Data analytics for auditors (online course)">
        <Input id="title" name="title" required minLength={3} maxLength={300} />
      </Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Type" htmlFor="activity_type">
          <Select id="activity_type" name="activity_type" defaultValue="training">
            {ACTIVITY_TYPES.map((a) => (
              <option key={a.value} value={a.value}>
                {a.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Provider (optional)" htmlFor="provider">
          <Input id="provider" name="provider" maxLength={200} />
        </Field>
        <Field label="Date" htmlFor="activity_date" hint="The last day, for a course over several days">
          <Input id="activity_date" name="activity_date" type="date" required max={today} />
        </Field>
        <Field label="Hours" htmlFor="hours">
          <Input id="hours" name="hours" type="number" required min={0.5} max={200} step={0.5} inputMode="decimal" />
        </Field>
      </div>
      <Field label="Evidence" htmlFor="evidence" hint="Certificate or attendance record: PDF, PNG or JPEG, up to 5 MB">
        <Input id="evidence" name="evidence" type="file" required accept="application/pdf,image/png,image/jpeg" />
      </Field>
      <Field label="Notes (optional)" htmlFor="description">
        <Textarea id="description" name="description" rows={2} maxLength={2000} />
      </Field>
      <Button type="submit" disabled={pending}>
        {pending ? "Sending…" : "Send for review"}
      </Button>
    </form>
  );
}

export function WithdrawButton({ id }: { id: string }) {
  const { run, pending, error } = useMutation();
  return (
    <>
      <button
        type="button"
        disabled={pending}
        onClick={() => run(() => apiFetch(`/portal/cpd/${id}`, { method: "DELETE" }))}
        className="text-sm font-medium text-danger-700 hover:underline disabled:opacity-50"
      >
        {pending ? "Withdrawing…" : "Withdraw"}
      </button>
      {error && <span className="ml-2 text-xs text-danger-700">{error}</span>}
    </>
  );
}
