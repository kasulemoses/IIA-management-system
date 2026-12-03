"use client";

import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";
import type { OutboundMessage, OutboundMessageDetail } from "@/lib/api/types";
import { errorMessage } from "@/lib/errors";

import { useMutation } from "../use-mutation";

export function MessageActions({ message, canManage }: { message: OutboundMessage; canManage: boolean }) {
  const { run, pending, error } = useMutation();
  const { confirm } = useConfirm();
  const [detail, setDetail] = useState<OutboundMessageDetail | null>(null);
  const [open, setOpen] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  async function toggle() {
    if (open) return setOpen(false);
    setOpen(true);
    if (detail) return;
    try {
      setDetail(await apiFetch<OutboundMessageDetail>(`/messaging/messages/${message.id}`));
    } catch (err) {
      setLoadError(errorMessage(err));
    }
  }

  async function cancel() {
    const ok = await confirm({
      title: "Cancel this message?",
      message: `It will not be sent to ${message.to}. This can't be undone.`,
      confirmLabel: "Cancel message",
      cancelLabel: "Keep it",
      tone: "danger",
    });
    if (ok) void run(() => apiFetch(`/messaging/messages/${message.id}/cancel`, { method: "POST" }));
  }

  return (
    <div className="flex flex-col items-end gap-2">
      <div className="flex justify-end gap-1">
        <Button size="sm" variant="ghost" onClick={() => void toggle()} aria-expanded={open}>
          {open ? "Hide" : "View"}
        </Button>
        {canManage && message.status === "failed" && (
          <Button
            size="sm"
            variant="secondary"
            disabled={pending}
            onClick={() => void run(() => apiFetch(`/messaging/messages/${message.id}/retry`, { method: "POST" }))}
          >
            Send again
          </Button>
        )}
        {canManage && message.status === "queued" && (
          <Button size="sm" variant="ghost" disabled={pending} onClick={() => void cancel()}>
            Cancel
          </Button>
        )}
      </div>
      {error && <Alert tone="danger">{error}</Alert>}
      {open && (
        <div className="w-full max-w-md rounded-lg border border-border bg-surface-muted p-3 text-left text-xs">
          {loadError ? (
            <p className="text-danger-700">{loadError}</p>
          ) : !detail ? (
            <p className="text-fg-muted">Loading…</p>
          ) : (
            <>
              {detail.body === null ? (
                <p className="text-fg-muted">
                  This message contains a private sign-in or password link, so its text is not shown.
                </p>
              ) : (
                <pre className="max-h-72 overflow-auto whitespace-pre-wrap font-sans">{detail.body}</pre>
              )}
              {detail.attachments.length > 0 && (
                <p className="mt-2 text-fg-muted">Attached: {detail.attachments.join(", ")}</p>
              )}
              {detail.backend && (
                <p className="mt-2 text-fg-muted">
                  Handled by: {detail.backend}
                  {detail.provider_ref && ` · ref ${detail.provider_ref}`}
                </p>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
