"use client";

import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import type { GoodStandingLetter } from "@/lib/api/types";

import { useMutation } from "../../staff/use-mutation";

export function LetterRequest({ canRequest }: { canRequest: boolean }) {
  const { run, pending, error } = useMutation();
  const [done, setDone] = useState<GoodStandingLetter | null>(null);

  if (!canRequest) {
    return <Alert tone="info">Letters are issued while your membership is paid up. Renew first to request one.</Alert>;
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const f = new FormData(form);
    const letter = await run(() =>
      apiFetch<GoodStandingLetter>("/portal/letters", {
        method: "POST",
        json: { addressed_to: f.get("addressed_to") || null, purpose: f.get("purpose") || null },
      }),
    );
    if (letter) {
      setDone(letter);
      form.reset();
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-3">
      {error && <Alert tone="danger">{error}</Alert>}
      {done && (
        <Alert tone="success">
          {done.status === "issued"
            ? `Letter ${done.number} is ready and has been emailed to you.`
            : `Letter ${done.number} is issued once its invoice is paid. The invoice has been emailed to you.`}
        </Alert>
      )}
      <Field label="Addressed to (optional)" htmlFor="addressed_to" hint="e.g. The Embassy of …, or a future employer. Leave empty for “To whom it may concern”.">
        <Input id="addressed_to" name="addressed_to" maxLength={300} />
      </Field>
      <Field label="What it is for (optional)" htmlFor="purpose">
        <Input id="purpose" name="purpose" maxLength={1000} />
      </Field>
      <Button type="submit" disabled={pending}>
        {pending ? "Requesting…" : "Request a letter"}
      </Button>
    </form>
  );
}
