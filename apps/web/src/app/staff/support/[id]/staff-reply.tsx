"use client";

import type { FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, Textarea } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import type { SupportStatus } from "@/lib/api/types";

import { useMutation } from "../../use-mutation";

export function StaffReply({ id, status }: { id: string; status: SupportStatus }) {
  const { run, pending, error } = useMutation();

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const submitter = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null;
    const body = new FormData(form).get("body");
    const ok = await run(() =>
      apiFetch(`/support-requests/${id}/reply`, {
        method: "POST",
        json: { body, close: submitter?.value === "close" },
      }),
    );
    if (ok) form.reset();
  }

  return (
    <form onSubmit={onSubmit} className="space-y-3">
      {error && <Alert tone="danger">{error}</Alert>}
      <Field label="Reply to the member" htmlFor="body" hint="The member gets this by email and in the portal.">
        <Textarea id="body" name="body" required rows={5} />
      </Field>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" value="reply" disabled={pending}>
          {pending ? "Sending…" : "Send reply"}
        </Button>
        <Button type="submit" value="close" variant="secondary" disabled={pending}>
          Send and close
        </Button>
        {status === "closed" ? (
          <Button
            variant="ghost"
            disabled={pending}
            onClick={() => void run(() => apiFetch(`/support-requests/${id}/reopen`, { method: "POST" }))}
          >
            Reopen
          </Button>
        ) : (
          <Button
            variant="ghost"
            disabled={pending}
            onClick={() => void run(() => apiFetch(`/support-requests/${id}/close`, { method: "POST" }))}
          >
            Close without reply
          </Button>
        )}
      </div>
    </form>
  );
}
