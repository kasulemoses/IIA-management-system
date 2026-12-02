"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { useConfirm } from "@/components/ui/confirm";
import { toApiError } from "@/lib/api/errors";
import { errorMessage } from "@/lib/errors";

export function IiaGlobalExport({ awaitingExport, awaitingId }: { awaitingExport: number; awaitingId: number }) {
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { confirm } = useConfirm();

  /** One step: the file holds exactly the people it marks as sent. */
  async function exportNew() {
    const ok = await confirm({
      title: `Download ${awaitingExport} new member(s) and mark them as sent?`,
      message: "Upload the file to IIA Global. They won't appear in the next download; use “All approved” to get them again.",
      confirmLabel: "Download and mark as sent",
    });
    if (!ok) return;
    setPending(true);
    setError(null);
    try {
      const response = await fetch("/api/v1/applications/iia-global/export", {
        method: "POST",
        headers: { "X-Requested-With": "fetch" },
      });
      if (!response.ok) throw toApiError(response.status, await response.json().catch(() => null));
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = `iia-global-new-members-${new Date().toISOString().slice(0, 10)}.csv`;
      link.click();
      URL.revokeObjectURL(url);
      router.refresh();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setPending(false);
    }
  }

  return (
    <Card className="mb-6">
      <CardTitle>IIA Global</CardTitle>
      <p className="mt-1 text-sm text-fg-muted">
        Approved members are registered with IIA Global, which issues their membership number. Upload the file
        to IIA Global, then enter each number on the application once you have it.
      </p>
      {error && (
        <Alert tone="danger" className="mt-3">
          {error}
        </Alert>
      )}
      <div className="mt-4 flex flex-wrap items-center gap-3">
        {awaitingExport > 0 && (
          <Button size="sm" disabled={pending} onClick={() => void exportNew()}>
            {pending ? "Preparing…" : `Download ${awaitingExport} new and mark as sent`}
          </Button>
        )}
        <a href="/api/v1/applications/iia-global.csv" className="text-sm text-brand-700 hover:underline">
          All approved (CSV)
        </a>
        {awaitingId > 0 && (
          <span className="text-sm text-warning-700">{awaitingId} approved without an IIA Global ID yet</span>
        )}
      </div>
    </Card>
  );
}
