"use client";

import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { Field, Textarea } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import type { Lifecycle } from "@/lib/api/types";

import { useMutation } from "../../staff/use-mutation";

type Choice = "suspended" | "resigned";

const TEXT: Record<Choice, { button: string; explain: string }> = {
  suspended: {
    button: "Suspend my membership",
    explain:
      "Your membership is paused: you are not in good standing and don't receive renewal invoices. Contact the secretariat when you want to come back.",
  },
  resigned: {
    button: "Resign from IIA Uganda",
    explain:
      "Your membership ends. If you want to rejoin later you contact the secretariat and pay the reactivation fee with the subscription.",
  },
};

export function LeaveMembership({ lifecycle }: { lifecycle: Lifecycle }) {
  const { run, pending, error } = useMutation();
  const [choice, setChoice] = useState<Choice | null>(null);

  if (lifecycle !== "member") {
    return (
      <Card>
        <CardTitle>Membership</CardTitle>
        <p className="mt-2 text-sm">
          Your membership is <span className="font-medium">{lifecycle}</span>. Contact the secretariat through Help &
          support to reinstate it.
        </p>
      </Card>
    );
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    await run(() =>
      apiFetch("/portal/membership/leave", {
        method: "POST",
        json: { action: choice, reason: f.get("reason"), confirm: f.get("confirm") === "on" },
      }),
    );
  }

  return (
    <Card>
      <CardTitle>Suspend or resign</CardTitle>
      <CardDescription>Fees already paid are not refunded.</CardDescription>
      {!choice ? (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button variant="secondary" size="sm" onClick={() => setChoice("suspended")}>
            Suspend my membership…
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setChoice("resigned")}>
            Resign…
          </Button>
        </div>
      ) : (
        <form onSubmit={onSubmit} className="mt-4 space-y-3 rounded-lg bg-surface-muted p-4">
          {error && <Alert tone="danger">{error}</Alert>}
          <p className="text-sm">{TEXT[choice].explain}</p>
          <Field label="Reason" htmlFor="leave-reason">
            <Textarea id="leave-reason" name="reason" required minLength={3} rows={3} />
          </Field>
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" name="confirm" required className="mt-0.5 size-4" />I understand that fees already paid are
            not refunded.
          </label>
          <div className="flex gap-2">
            <Button type="submit" variant="danger" size="sm" disabled={pending}>
              {TEXT[choice].button}
            </Button>
            <Button variant="ghost" size="sm" onClick={() => setChoice(null)}>
              Cancel
            </Button>
          </div>
        </form>
      )}
    </Card>
  );
}
