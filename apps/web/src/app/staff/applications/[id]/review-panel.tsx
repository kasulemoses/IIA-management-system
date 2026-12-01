"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Field, Input, Textarea } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { ApplicationRecord } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";
import { formatMoney } from "@/lib/money";

import { useMutation } from "../../use-mutation";

type Panel = "return" | "approve" | "reject" | null;

export function ReviewPanel({
  application: a,
  canReview,
  canDecide,
}: {
  application: ApplicationRecord;
  canReview: boolean;
  canDecide: boolean;
}) {
  const { run, pending, error, setError } = useMutation();
  const [panel, setPanel] = useState<Panel>(null);
  const [missing, setMissing] = useState<string[]>([]);
  const base = `/applications/${a.id}`;
  const reviewing = a.status === "submitted";
  const allChecked = a.checklist.every((c) => c.done);

  async function act(path: string, json: unknown) {
    setMissing([]);
    const ok = await run(async () => {
      try {
        return await apiFetch(path, { method: "POST", json });
      } catch (err) {
        if (err instanceof ApiError) setMissing(((err.details as { missing?: string[] } | null)?.missing) ?? []);
        throw err;
      }
    });
    if (ok) setPanel(null);
  }

  function onForm(path: string, field: string) {
    return (event: FormEvent<HTMLFormElement>) => {
      event.preventDefault();
      const value = new FormData(event.currentTarget).get(field);
      void act(path, { [field]: value || null });
    };
  }

  function toggle(panelName: Panel) {
    setPanel(panel === panelName ? null : panelName);
    setError(null);
    setMissing([]);
  }

  return (
    <>
      <Card>
        <CardTitle>Review</CardTitle>
        {error && (
          <Alert tone="danger" className="mt-3">
            {error}
            {missing.length > 0 && (
              <ul className="mt-1 list-disc pl-5">
                {missing.map((m) => (
                  <li key={m}>{m}</li>
                ))}
              </ul>
            )}
          </Alert>
        )}
        <ul className="mt-3 space-y-2">
          {a.checklist.map((c) => (
            <li key={c.key}>
              <label className="flex items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  className="mt-0.5 size-4"
                  checked={c.done}
                  disabled={c.automatic || !reviewing || !canReview || pending}
                  onChange={(e) =>
                    void run(() => apiFetch(`${base}/checklist`, { method: "PUT", json: { key: c.key, done: e.target.checked } }))
                  }
                />
                <span>
                  {c.label}
                  {c.automatic && <span className="text-xs text-fg-muted"> (automatic)</span>}
                  {c.by && c.done && (
                    <span className="block text-xs text-fg-muted">
                      {c.by}, {formatDateTime(c.at)}
                    </span>
                  )}
                </span>
              </label>
            </li>
          ))}
        </ul>

        {a.invoice && (
          <p className="mt-4 text-sm">
            Application fee:{" "}
            <Link href={`/staff/billing/invoices/${a.invoice.id}`} className="font-mono text-brand-700 hover:underline">
              {a.invoice.number}
            </Link>{" "}
            {a.invoice.status === "paid" ? (
              <Badge tone="success">Paid</Badge>
            ) : (
              <span className="text-fg-muted">{formatMoney(a.invoice.balance, a.invoice.currency)} unpaid</span>
            )}
          </p>
        )}

        {reviewing && (
          <div className="mt-4 space-y-2 border-t border-border pt-4">
            {canDecide && (
              <Button className="w-full" disabled={pending || !allChecked} onClick={() => toggle("approve")}>
                Approve…
              </Button>
            )}
            {canDecide && !allChecked && (
              <p className="text-xs text-fg-muted">Tick every item (and wait for the fee) before approving.</p>
            )}
            {canReview && (
              <Button variant="secondary" className="w-full" disabled={pending} onClick={() => toggle("return")}>
                Return for correction…
              </Button>
            )}
            {canDecide && (
              <Button variant="ghost" className="w-full" disabled={pending} onClick={() => toggle("reject")}>
                Reject…
              </Button>
            )}
          </div>
        )}
        {a.status === "returned" && canDecide && (
          <Button variant="ghost" className="mt-4 w-full" disabled={pending} onClick={() => toggle("reject")}>
            Reject…
          </Button>
        )}

        {panel === "approve" && (
          <form onSubmit={onForm(`${base}/approve`, "note")} className="mt-4 space-y-3 rounded-lg bg-surface-muted p-3">
            <p className="text-sm">
              Approving creates the member record, emails the first subscription invoice and a portal activation link.
            </p>
            <Field label="Note (optional)" htmlFor="approve-note">
              <Input id="approve-note" name="note" />
            </Field>
            <Button type="submit" size="sm" disabled={pending}>
              Approve and create member
            </Button>
          </form>
        )}
        {panel === "return" && (
          <form onSubmit={onForm(`${base}/return`, "message")} className="mt-4 space-y-3 rounded-lg bg-surface-muted p-3">
            <Field label="What should the applicant change?" htmlFor="return-message" hint="Emailed to the applicant with a link back to the form.">
              <Textarea id="return-message" name="message" required minLength={10} rows={4} />
            </Field>
            <Button type="submit" size="sm" disabled={pending}>
              Send back to applicant
            </Button>
          </form>
        )}
        {panel === "reject" && (
          <form onSubmit={onForm(`${base}/reject`, "reason")} className="mt-4 space-y-3 rounded-lg bg-surface-muted p-3">
            <Field label="Reason (emailed to the applicant)" htmlFor="reject-reason">
              <Textarea id="reject-reason" name="reason" required minLength={10} rows={3} />
            </Field>
            <Button type="submit" size="sm" variant="danger" disabled={pending}>
              Reject application
            </Button>
          </form>
        )}
      </Card>

      {a.status === "approved" && a.member_id && <GlobalIdCard application={a} canReview={canReview} />}

      {canReview && <NotesCard application={a} />}
    </>
  );
}

function GlobalIdCard({ application: a, canReview }: { application: ApplicationRecord; canReview: boolean }) {
  const { run, pending, error } = useMutation();
  return (
    <Card>
      <CardTitle>Member record</CardTitle>
      <p className="mt-2 text-sm">
        <Link href={`/staff/members/${a.member_id}`} className="text-brand-700 hover:underline">
          Open member record
        </Link>
        {a.exported_at ? ` · sent to IIA Global ${formatDateTime(a.exported_at)}` : " · not yet sent to IIA Global"}
      </p>
      {error && <Alert tone="danger" className="mt-3">{error}</Alert>}
      {a.member_iia_global_id ? (
        <p className="mt-3 text-sm">
          IIA Global ID: <span className="font-mono font-medium">{a.member_iia_global_id}</span>
        </p>
      ) : (
        canReview && (
          <form
            className="mt-3 flex items-end gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              const value = new FormData(event.currentTarget).get("iia_global_id");
              void run(() => apiFetch(`/applications/${a.id}/iia-global-id`, { method: "PUT", json: { iia_global_id: value } }));
            }}
          >
            <div className="flex-1">
              <Field label="IIA Global ID" htmlFor="iia-global-id" hint="Issued by IIA Global after registration.">
                <Input id="iia-global-id" name="iia_global_id" required minLength={2} />
              </Field>
            </div>
            <Button type="submit" size="sm" disabled={pending}>
              Save
            </Button>
          </form>
        )
      )}
    </Card>
  );
}

function NotesCard({ application: a }: { application: ApplicationRecord }) {
  const { run, pending, error } = useMutation();
  const [saved, setSaved] = useState(false);
  return (
    <Card>
      <CardTitle>Reviewer notes</CardTitle>
      <form
        className="mt-3 space-y-2"
        onSubmit={async (event) => {
          event.preventDefault();
          setSaved(false);
          const value = new FormData(event.currentTarget).get("notes");
          const ok = await run(() =>
            apiFetch(`/applications/${a.id}/notes`, { method: "PUT", json: { reviewer_notes: value || null } }),
          );
          if (ok) setSaved(true);
        }}
      >
        {error && <Alert tone="danger">{error}</Alert>}
        <Textarea name="notes" defaultValue={a.reviewer_notes ?? ""} rows={4} aria-label="Reviewer notes" placeholder="Only staff see these." />
        <div className="flex items-center gap-3">
          <Button type="submit" size="sm" variant="secondary" disabled={pending}>
            Save notes
          </Button>
          {saved && <span className="text-sm text-success-700">Saved</span>}
        </div>
      </form>
    </Card>
  );
}
