"use client";

import { Button } from "@/components/ui/button";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";

import { hours } from "../../portal/cpd/labels";
import { useMutation } from "../use-mutation";

export function ReviewActions({ id, claimed, title }: { id: string; claimed: string; title: string }) {
  const { run, pending, error } = useMutation();
  const { prompt } = useConfirm();

  async function approve() {
    const value = await prompt({
      title: `Approve “${title}”`,
      message: `The member claimed ${hours(claimed)} hours. Change the number if fewer hours count as CPD.`,
      label: "Hours to credit",
      defaultValue: hours(claimed),
      required: true,
      confirmLabel: "Approve",
    });
    if (!value) return;
    const credited = Number(value);
    if (!(credited > 0)) return;
    const note =
      credited !== Number(claimed)
        ? await prompt({
            title: "Reason for the change",
            message: "Shown to the member.",
            label: "Note",
            minLength: 3,
            required: true,
            multiline: true,
          })
        : null;
    if (credited !== Number(claimed) && !note) return;
    await run(() =>
      apiFetch(`/cpd/records/${id}/approve`, {
        method: "POST",
        json: { hours: credited !== Number(claimed) ? credited.toFixed(1) : null, note },
      }),
    );
  }

  async function reject() {
    const note = await prompt({
      title: `Not accept “${title}”`,
      message: "Tell the member why, so they can send better evidence if they want to.",
      label: "Reason",
      minLength: 3,
      required: true,
      multiline: true,
      tone: "danger",
      confirmLabel: "Not accept",
    });
    if (!note) return;
    await run(() => apiFetch(`/cpd/records/${id}/reject`, { method: "POST", json: { note } }));
  }

  return (
    <div className="flex flex-wrap items-center justify-end gap-2">
      {error && <span className="text-xs text-danger-700">{error}</span>}
      <Button size="sm" onClick={approve} disabled={pending}>
        Approve
      </Button>
      <Button size="sm" variant="secondary" onClick={reject} disabled={pending}>
        Not accept
      </Button>
    </div>
  );
}
