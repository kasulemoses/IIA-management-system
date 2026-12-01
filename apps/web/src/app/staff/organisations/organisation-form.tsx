"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Field, Input, Textarea } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import type { OrganisationRecord } from "@/lib/api/types";

import { useMutation } from "../use-mutation";

const FIELDS = ["name", "tin", "email", "phone", "contact_name", "sector", "address", "notes"] as const;

export function OrganisationForm({ organisation }: { organisation?: OrganisationRecord }) {
  const router = useRouter();
  const { run, pending, error } = useMutation();
  const [saved, setSaved] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formEl = event.currentTarget;
    const f = new FormData(formEl);
    const body = Object.fromEntries(FIELDS.map((k) => [k, String(f.get(k) ?? "").trim() || null]));
    setSaved(false);
    const result = await run(() =>
      apiFetch<OrganisationRecord>(organisation ? `/organisations/${organisation.id}` : "/organisations", {
        method: organisation ? "PATCH" : "POST",
        json: body,
      }),
    );
    if (result && !organisation) {
      window.scrollTo(0, 0);
      router.push(`/staff/organisations/${result.id}`);
    }
    if (result && organisation) setSaved(true);
  }

  const v = (k: (typeof FIELDS)[number]) => organisation?.[k] ?? "";
  return (
    <Card>
      <CardTitle>{organisation ? "Details" : "Add organisation"}</CardTitle>
      <form onSubmit={onSubmit} className="mt-4 space-y-3">
        {error && <Alert tone="danger">{error}</Alert>}
        {saved && <Alert tone="success">Saved.</Alert>}
        <Field label="Name" htmlFor="org-name">
          <Input id="org-name" name="name" required minLength={2} defaultValue={v("name")} />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="TIN" htmlFor="org-tin">
            <Input id="org-tin" name="tin" defaultValue={v("tin")} />
          </Field>
          <Field label="Sector" htmlFor="org-sector">
            <Input id="org-sector" name="sector" defaultValue={v("sector")} />
          </Field>
          <Field label="Billing email" htmlFor="org-email">
            <Input id="org-email" name="email" type="email" defaultValue={v("email")} />
          </Field>
          <Field label="Phone" htmlFor="org-phone">
            <Input id="org-phone" name="phone" defaultValue={v("phone")} />
          </Field>
        </div>
        <Field label="Contact person" htmlFor="org-contact">
          <Input id="org-contact" name="contact_name" defaultValue={v("contact_name")} />
        </Field>
        <Field label="Address" htmlFor="org-address">
          <Textarea id="org-address" name="address" defaultValue={v("address")} className="min-h-14" />
        </Field>
        <Field label="Notes" htmlFor="org-notes">
          <Textarea id="org-notes" name="notes" defaultValue={v("notes")} className="min-h-14" />
        </Field>
        <Button type="submit" disabled={pending}>
          {pending ? "Saving…" : organisation ? "Save" : "Add organisation"}
        </Button>
      </form>
    </Card>
  );
}
