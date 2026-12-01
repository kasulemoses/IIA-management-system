"use client";

import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";

import { useMutation } from "../../use-mutation";

export function ChangeDecision({ id }: { id: string }) {
  const { run, pending, error } = useMutation();
  const [note, setNote] = useState("");

  function decide(approve: boolean) {
    void run(() =>
      apiFetch(`/profile-changes/${id}/${approve ? "approve" : "reject"}`, {
        method: "POST",
        json: { note: note.trim() || null },
      }),
    );
  }

  return (
    <div className="mt-4 space-y-3 border-t border-border pt-4">
      {error && <Alert tone="danger">{error}</Alert>}
      <Field label="Note to the member" htmlFor={`note-${id}`} hint="Required when rejecting. Emailed to the member.">
        <Input id={`note-${id}`} value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} />
      </Field>
      <div className="flex gap-2">
        <Button size="sm" disabled={pending} onClick={() => decide(true)}>
          Approve and update record
        </Button>
        <Button size="sm" variant="danger" disabled={pending || note.trim().length < 3} onClick={() => decide(false)}>
          Reject
        </Button>
      </div>
    </div>
  );
}
