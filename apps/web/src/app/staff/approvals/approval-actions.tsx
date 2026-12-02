"use client";

import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, Textarea } from "@/components/ui/field";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";

import { useMutation } from "../use-mutation";

export function ApprovalActions({
  approvalId,
  canDecide,
  canCancel,
  blockedReason,
}: {
  approvalId: string;
  canDecide: boolean;
  canCancel: boolean;
  blockedReason: string | null;
}) {
  const { run, pending, error, setError } = useMutation();
  const { confirm } = useConfirm();
  const [note, setNote] = useState("");
  const base = `/approvals/${approvalId}`;

  if (!canDecide && !canCancel && !blockedReason) return null;

  return (
    <div className="mt-4 space-y-3 border-t border-border pt-4">
      {error && <Alert tone="danger">{error}</Alert>}
      {blockedReason && <p className="text-sm text-fg-muted">{blockedReason}</p>}
      {canDecide && (
        <Field label="Note" htmlFor={`note-${approvalId}`} hint="Required when rejecting.">
          <Textarea
            id={`note-${approvalId}`}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            maxLength={2000}
            className="min-h-16"
          />
        </Field>
      )}
      <div className="flex flex-wrap gap-2">
        {canDecide && (
          <>
            <Button
              size="sm"
              disabled={pending}
              onClick={async () => {
                const ok = await confirm({
                  title: "Approve this request?",
                  message: "The change takes effect straight away and is recorded with your name.",
                  confirmLabel: "Approve",
                });
                if (ok) void run(() => apiFetch(`${base}/approve`, { method: "POST", json: { note: note || null } }));
              }}
            >
              Approve
            </Button>
            <Button
              size="sm"
              variant="danger"
              disabled={pending}
              onClick={() => {
                if (note.trim().length < 3) {
                  setError("Please give a reason for rejecting.");
                  return;
                }
                void run(() => apiFetch(`${base}/reject`, { method: "POST", json: { note } }));
              }}
            >
              Reject
            </Button>
          </>
        )}
        {canCancel && (
          <Button
            size="sm"
            variant="secondary"
            disabled={pending}
            onClick={() => run(() => apiFetch(`${base}/cancel`, { method: "POST" }))}
          >
            Cancel my request
          </Button>
        )}
      </div>
    </div>
  );
}
