"use client";

import type { FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, Textarea } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";

import { useMutation } from "../../../staff/use-mutation";

export function MemberReply({ id, closed }: { id: string; closed: boolean }) {
  const { run, pending, error } = useMutation();

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const body = new FormData(form).get("body");
    const ok = await run(() => apiFetch(`/portal/support/${id}/messages`, { method: "POST", json: { body } }));
    if (ok) form.reset();
  }

  return (
    <form onSubmit={onSubmit} className="space-y-3">
      {error && <Alert tone="danger">{error}</Alert>}
      <Field
        label={closed ? "Reopen with a new message" : "Reply"}
        htmlFor="body"
      >
        <Textarea id="body" name="body" required rows={4} />
      </Field>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={pending}>
          {pending ? "Sending…" : "Send"}
        </Button>
        {!closed && (
          <Button
            variant="ghost"
            disabled={pending}
            onClick={() => void run(() => apiFetch(`/portal/support/${id}/close`, { method: "POST" }))}
          >
            My question is answered — close
          </Button>
        )}
      </div>
    </form>
  );
}
