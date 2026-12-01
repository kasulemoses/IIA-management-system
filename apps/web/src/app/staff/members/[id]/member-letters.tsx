"use client";

import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import type { GoodStandingLetter } from "@/lib/api/types";
import { formatDate } from "@/lib/format";

import { useMutation } from "../../use-mutation";

const STATUS = {
  pending_payment: { label: "Awaiting payment", tone: "warning" },
  issued: { label: "Issued", tone: "success" },
  cancelled: { label: "Cancelled", tone: "neutral" },
} as const;

export function MemberLetters({
  memberId,
  letters,
  canManage,
}: {
  memberId: string;
  letters: GoodStandingLetter[];
  canManage: boolean;
}) {
  const { run, pending, error } = useMutation();
  const [panel, setPanel] = useState<"issue" | string | null>(null);

  async function issue(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const ok = await run(() =>
      apiFetch(`/members/${memberId}/letters`, {
        method: "POST",
        json: { addressed_to: f.get("addressed_to") || null, purpose: f.get("purpose") || null },
      }),
    );
    if (ok) setPanel(null);
  }

  async function cancel(event: FormEvent<HTMLFormElement>, id: string) {
    event.preventDefault();
    const reason = new FormData(event.currentTarget).get("reason");
    const ok = await run(() => apiFetch(`/letters/${id}/cancel`, { method: "POST", json: { reason } }));
    if (ok) setPanel(null);
  }

  return (
    <Card>
      <CardTitle>Card & letters</CardTitle>
      <p className="mt-2 text-sm">
        <a href={`/api/v1/members/${memberId}/card.pdf`} target="_blank" rel="noreferrer" className="text-brand-700 hover:underline">
          Membership card (PDF)
        </a>
      </p>
      {error && <Alert tone="danger" className="mt-3">{error}</Alert>}
      {letters.length > 0 && (
        <ul className="mt-3 divide-y divide-border text-sm">
          {letters.map((l) => (
            <li key={l.id} className="py-2">
              <div className="flex items-center justify-between gap-2">
                <span>
                  {l.status === "issued" ? (
                    <a href={`/api/v1/letters/${l.id}/pdf`} target="_blank" rel="noreferrer" className="font-mono text-brand-700 hover:underline">
                      {l.number}
                    </a>
                  ) : (
                    <span className="font-mono">{l.number}</span>
                  )}{" "}
                  <Badge tone={STATUS[l.status].tone}>{STATUS[l.status].label}</Badge>
                </span>
                {canManage && l.status !== "cancelled" && (
                  <button type="button" className="text-xs text-fg-muted hover:text-danger-700" onClick={() => setPanel(panel === l.id ? null : l.id)}>
                    Cancel…
                  </button>
                )}
              </div>
              <p className="text-xs text-fg-muted">
                {l.addressed_to ?? "To whom it may concern"}
                {l.issued_at && ` · issued ${formatDate(l.issued_at)}`}
              </p>
              {panel === l.id && (
                <form onSubmit={(e) => void cancel(e, l.id)} className="mt-2 flex items-end gap-2">
                  <div className="flex-1">
                    <Field label="Reason" htmlFor={`cancel-${l.id}`}>
                      <Input id={`cancel-${l.id}`} name="reason" required minLength={3} />
                    </Field>
                  </div>
                  <Button type="submit" size="sm" variant="danger" disabled={pending}>
                    Cancel letter
                  </Button>
                </form>
              )}
            </li>
          ))}
        </ul>
      )}
      {canManage &&
        (panel === "issue" ? (
          <form onSubmit={issue} className="mt-4 space-y-3 rounded-lg bg-surface-muted p-3">
            <Field label="Addressed to (optional)" htmlFor="letter-to">
              <Input id="letter-to" name="addressed_to" maxLength={300} />
            </Field>
            <Field label="Purpose (optional)" htmlFor="letter-purpose">
              <Input id="letter-purpose" name="purpose" maxLength={1000} />
            </Field>
            <p className="text-xs text-fg-muted">If the letter has a fee, the member is invoiced and the letter is issued once it is paid.</p>
            <Button type="submit" size="sm" disabled={pending}>
              Issue letter of good standing
            </Button>
          </form>
        ) : (
          <Button size="sm" variant="secondary" className="mt-4" onClick={() => setPanel("issue")}>
            Letter of good standing…
          </Button>
        ))}
    </Card>
  );
}
