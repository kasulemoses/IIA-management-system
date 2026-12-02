"use client";

import Link from "next/link";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";
import type { RegistrationRecord } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";
import { formatMoney } from "@/lib/money";

import { RegistrationStatusBadge } from "../../../status-badges";
import { useMutation } from "../../../use-mutation";

const SOURCE = { online: "Online", staff: "Staff", walk_in: "Walk-in" } as const;

export function RegistrationCard({ registration: r, canManage }: { registration: RegistrationRecord; canManage: boolean }) {
  const [open, setOpen] = useState(false);
  const { run, pending, error } = useMutation();
  const { confirm, prompt } = useConfirm();
  return (
    <Card className="p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <button type="button" className="text-left" onClick={() => setOpen(!open)} aria-expanded={open}>
          <p className="font-medium text-brand-800">
            {r.booker_name} <span className="font-mono text-xs text-fg-muted">{r.reference}</span>
          </p>
          <p className="text-sm text-fg-muted">
            {r.attendees.length} {r.attendees.length === 1 ? "person" : "people"} · {r.booker_email}
            {r.bill_to_name && ` · billed to ${r.bill_to_name}`} · {SOURCE[r.source]} · {formatDateTime(r.created_at)}
          </p>
        </button>
        <div className="flex items-center gap-2">
          <span className="text-sm font-medium">{Number(r.total) === 0 ? "Free" : formatMoney(r.total, r.currency)}</span>
          <RegistrationStatusBadge status={r.status} />
          {r.invoice_id && (
            <Link href={`/staff/billing/invoices/${r.invoice_id}`} className="font-mono text-xs text-brand-700 hover:underline">
              {r.invoice_number}
            </Link>
          )}
        </div>
      </div>
      {open && (
        <div className="mt-3 space-y-3 border-t border-border pt-3">
          {error && <Alert tone="danger">{error}</Alert>}
          <ul className="space-y-2 text-sm">
            {r.attendees.map((a) => (
              <li key={a.id} className="flex flex-wrap justify-between gap-2">
                <span>
                  <span className="font-medium">{a.full_name}</span>
                  {a.is_member && <Badge tone="brand" className="ml-2">Member</Badge>}
                  <span className="block text-xs text-fg-muted">
                    {[a.ticket_type, a.email, a.organisation, a.job_title].filter(Boolean).join(" · ")}
                  </span>
                  {(a.dietary_needs || a.accessibility_needs) && (
                    <span className="block text-xs text-warning-700">
                      {[a.dietary_needs && `Diet: ${a.dietary_needs}`, a.accessibility_needs && `Access: ${a.accessibility_needs}`]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  )}
                </span>
                <span className="font-mono text-xs text-fg-muted">{a.ticket_code}</span>
              </li>
            ))}
          </ul>
          {r.status === "confirmed" && (
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <a
                href={`/api/v1/registrations/${r.id}/tickets.pdf`}
                target="_blank"
                rel="noreferrer"
                className="text-brand-700 hover:underline"
              >
                Tickets (PDF)
              </a>
              <span className="text-xs text-fg-muted">
                {r.tickets_sent_at ? `Emailed ${formatDateTime(r.tickets_sent_at)}` : "Not emailed yet"}
              </span>
              {canManage && (
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={pending}
                  onClick={async () => {
                    const ok = await confirm({
                      title: r.tickets_sent_at ? "Resend the tickets?" : "Send the tickets?",
                      message: `They are emailed to ${r.booker_email} and to each attendee with an email address.`,
                      confirmLabel: "Send tickets",
                    });
                    if (ok) void run(() => apiFetch(`/registrations/${r.id}/send-tickets`, { method: "POST" }));
                  }}
                >
                  {r.tickets_sent_at ? "Resend tickets" : "Send tickets"}
                </Button>
              )}
            </div>
          )}
          {r.notes && <p className="text-sm text-fg-muted">Note: {r.notes}</p>}
          {r.cancel_reason && <p className="text-sm text-fg-muted">Cancelled: {r.cancel_reason}</p>}
          {canManage && r.status !== "cancelled" && (
            <div className="flex items-center gap-3">
              <Button
                size="sm"
                variant="secondary"
                disabled={pending}
                onClick={async () => {
                  const reason = await prompt({
                    title: `Cancel booking ${r.reference}?`,
                    message: "The places are released and the tickets stop working. There are no refunds in the system.",
                    label: "Reason",
                    minLength: 3,
                    confirmLabel: "Cancel booking",
                    cancelLabel: "Keep booking",
                    tone: "danger",
                  });
                  if (reason) void run(() => apiFetch(`/registrations/${r.id}/cancel`, { method: "POST", json: { reason } }));
                }}
              >
                Cancel registration
              </Button>
              {r.invoice_id && (
                <span className="text-xs text-fg-muted">
                  Has an invoice: void it in Billing and this registration cancels automatically.
                </span>
              )}
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
