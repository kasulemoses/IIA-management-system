"use client";

import { useRouter } from "next/navigation";
import type { FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import type { SupportThread } from "@/lib/api/types";

import { useMutation } from "../../staff/use-mutation";
import { CATEGORY_LABELS } from "./labels";

export function NewRequest() {
  const router = useRouter();
  const { run, pending, error } = useMutation();

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const created = await run(() =>
      apiFetch<SupportThread>("/portal/support", {
        method: "POST",
        json: { subject: f.get("subject"), category: f.get("category"), body: f.get("body") },
      }),
    );
    if (created) router.push(`/portal/support/${created.id}`);
  }

  return (
    <Card>
      <CardTitle>New request</CardTitle>
      <form onSubmit={onSubmit} className="mt-4 space-y-4">
        {error && <Alert tone="danger">{error}</Alert>}
        <Field label="About" htmlFor="category">
          <Select id="category" name="category" defaultValue="membership">
            {Object.entries(CATEGORY_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Subject" htmlFor="subject">
          <Input id="subject" name="subject" required minLength={3} maxLength={200} />
        </Field>
        <Field label="Message" htmlFor="body" hint="Include invoice numbers or payment references if it is about a payment.">
          <Textarea id="body" name="body" required minLength={3} rows={6} />
        </Field>
        <Button type="submit" disabled={pending}>
          {pending ? "Sending…" : "Send request"}
        </Button>
      </form>
    </Card>
  );
}
