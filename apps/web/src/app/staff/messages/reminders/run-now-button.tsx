"use client";

import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";

import { useMutation } from "../../use-mutation";

export function RunNowButton() {
  const { run, pending, error } = useMutation();
  const { confirm } = useConfirm();
  const [result, setResult] = useState<Record<string, string> | null>(null);

  async function onClick() {
    const ok = await confirm({
      title: "Run today's reminders now?",
      message:
        "Anyone due a renewal, event, payment or birthday message today gets it now instead of later. People who already got today's message are skipped.",
      confirmLabel: "Run now",
    });
    if (!ok) return;
    const out = await run(() => apiFetch<Record<string, string>>("/messaging/jobs/run", { method: "POST" }));
    if (out) setResult(out);
  }

  return (
    <div className="flex flex-col items-end gap-2">
      <Button onClick={() => void onClick()} disabled={pending}>
        {pending ? "Running…" : "Run now"}
      </Button>
      {error && <Alert tone="danger">{error}</Alert>}
      {result && (
        <Alert tone="success">
          {Object.entries(result)
            .map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`)
            .join(" · ")}
        </Alert>
      )}
    </div>
  );
}
