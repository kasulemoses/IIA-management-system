"use client";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";
import type { EventCertificates } from "@/lib/api/types";

import { CERTIFICATE_STATE, hours } from "../../../portal/cpd/labels";
import { useMutation } from "../../use-mutation";

export function CertificatesCard({
  eventId,
  data,
  canManage,
}: {
  eventId: string;
  data: EventCertificates;
  canManage: boolean;
}) {
  const { run, pending, error } = useMutation();
  const { confirm, prompt } = useConfirm();
  const issued = data.rows.filter((r) => r.state === "issued").length;
  const due = data.rows.filter((r) => r.state === "awaiting_event").length;
  const unpaid = data.rows.filter((r) => r.state === "awaiting_payment" || r.state === "clearance_requested");

  async function issue() {
    if (
      !(await confirm({
        title: `Issue ${due} certificate${due === 1 ? "" : "s"}?`,
        message: "Each paid attendee who was checked in gets their certificate by email, and members get the CPD hours.",
        confirmLabel: "Issue and email",
      }))
    )
      return;
    await run(() => apiFetch(`/events/${eventId}/certificates/issue`, { method: "POST" }));
  }

  async function clear(attendeeId: string, name: string) {
    const reason = await prompt({
      title: `Certificate for ${name} without payment`,
      message: "Management must approve this. Say why the fee should not stop the certificate.",
      label: "Reason",
      minLength: 3,
      required: true,
      multiline: true,
      confirmLabel: "Ask management",
    });
    if (!reason) return;
    await run(() =>
      apiFetch(`/events/${eventId}/attendees/${attendeeId}/clear-certificate`, { method: "POST", json: { reason } }),
    );
  }

  return (
    <Card>
      <CardTitle>Certificates</CardTitle>
      <CardDescription>
        {data.finished
          ? "Emailed automatically each morning to attendees who were checked in and paid."
          : "Emailed after the event ends to attendees who were checked in and paid."}
      </CardDescription>
      <p className="mt-2 text-sm">
        {data.cpd_hours && Number(data.cpd_hours) > 0 ? (
          <>
            Members get <span className="font-medium">{hours(data.cpd_hours)} CPD hours</span>.
          </>
        ) : (
          <span className="text-fg-muted">No CPD hours are set for this event, so certificates show none.</span>
        )}
      </p>
      {error && (
        <Alert tone="danger" className="mt-3">
          {error}
        </Alert>
      )}
      {(data.finished || data.rows.length > 0) && (
      <dl className="mt-3 space-y-1 border-t border-border pt-3 text-sm">
        <div className="flex justify-between">
          <dt className="text-fg-muted">Issued</dt>
          <dd className="tabular-nums">{issued}</dd>
        </div>
        <div className="flex justify-between">
          <dt className="text-fg-muted">{data.finished ? "Ready to issue" : "Due after the event"}</dt>
          <dd className="tabular-nums">{due}</dd>
        </div>
        <div className="flex justify-between">
          <dt className="text-fg-muted">Attended but not paid</dt>
          <dd className="tabular-nums">{unpaid.length}</dd>
        </div>
      </dl>
      )}
      {canManage && data.finished && due > 0 && (
        <Button size="sm" className="mt-3" onClick={issue} disabled={pending}>
          {pending ? "Issuing…" : `Issue ${due} now`}
        </Button>
      )}
      {unpaid.length > 0 && (
        <ul className="mt-4 divide-y divide-border border-t border-border text-sm">
          {unpaid.map((r) => (
            <li key={r.attendee_id} className="flex items-center justify-between gap-3 py-2">
              <span className="min-w-0 truncate">{r.full_name}</span>
              {r.state === "awaiting_payment" && canManage && data.finished ? (
                <button
                  type="button"
                  onClick={() => clear(r.attendee_id, r.full_name)}
                  disabled={pending}
                  className="shrink-0 text-xs font-medium text-brand-700 hover:underline"
                >
                  Ask to clear
                </button>
              ) : (
                <Badge tone={CERTIFICATE_STATE[r.state].tone}>{CERTIFICATE_STATE[r.state].label}</Badge>
              )}
            </li>
          ))}
        </ul>
      )}
      {issued > 0 && (
        <details className="mt-3 text-sm">
          <summary className="cursor-pointer text-brand-700">Issued certificates</summary>
          <ul className="mt-2 space-y-1">
            {data.rows
              .filter((r) => r.certificate_id)
              .map((r) => (
                <li key={r.attendee_id} className="flex justify-between gap-3">
                  <span className="min-w-0 truncate">
                    {r.certificate_name || r.full_name}
                    {r.cleared && <span className="text-fg-muted"> (cleared)</span>}
                  </span>
                  <a
                    href={`/api/v1/certificates/${r.certificate_id}/pdf`}
                    target="_blank"
                    rel="noreferrer"
                    className="shrink-0 text-brand-700 hover:underline"
                  >
                    {r.certificate_number}
                  </a>
                </li>
              ))}
          </ul>
        </details>
      )}
    </Card>
  );
}
