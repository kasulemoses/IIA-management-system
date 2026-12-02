"use client";

import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/page-header";
import { Table, Td, Th } from "@/components/ui/table";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";
import type { Grant } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";

import { GrantStatusBadge } from "../../status-badges";
import { useMutation } from "../../use-mutation";

export function GrantsTable({ grants, canRevoke }: { grants: Grant[]; canRevoke: boolean }) {
  const { run, pending, error } = useMutation();
  const { prompt } = useConfirm();
  const [showHistory, setShowHistory] = useState(false);

  const current = grants.filter((g) => g.status === "active" || g.status === "scheduled");
  const shown = showHistory ? grants : current;

  async function revoke(grant: Grant) {
    const reason = await prompt({
      title: `Remove the ${grant.role.name} role?`,
      message: "They lose its permissions straight away.",
      label: "Reason (optional)",
      required: false,
      confirmLabel: "Remove role",
      tone: "danger",
    });
    if (reason === null) return;
    await run(() =>
      apiFetch(`/access/grants/${grant.id}/revoke`, {
        method: "POST",
        json: { reason: reason || null },
      }),
    );
  }

  return (
    <div className="space-y-3">
      {error && <Alert tone="danger">{error}</Alert>}
      {shown.length === 0 ? (
        <EmptyState title="No current roles">This person can sign in but cannot do anything yet.</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Role</Th>
              <Th>Status</Th>
              <Th>Period</Th>
              <Th>Given by</Th>
              {canRevoke && <Th><span className="sr-only">Actions</span></Th>}
            </tr>
          </thead>
          <tbody>
            {shown.map((g) => (
              <tr key={g.id}>
                <Td>
                  <p className="font-medium">{g.role.name}</p>
                  {g.reason && <p className="text-xs text-fg-muted">{g.reason}</p>}
                  {g.revoke_reason && (
                    <p className="text-xs text-danger-700">Removed: {g.revoke_reason}</p>
                  )}
                </Td>
                <Td>
                  <GrantStatusBadge status={g.status} />
                </Td>
                <Td className="whitespace-nowrap text-xs text-fg-muted">
                  From {formatDateTime(g.valid_from)}
                  <br />
                  {g.valid_until ? (
                    <span className="font-medium text-warning-700">
                      Until {formatDateTime(g.valid_until)}
                    </span>
                  ) : (
                    "No end date"
                  )}
                </Td>
                <Td className="text-xs text-fg-muted">
                  {g.granted_by?.full_name ?? "System setup"}
                  {g.approval_request_id && <span className="block">(approved request)</span>}
                </Td>
                {canRevoke && (
                  <Td className="text-right">
                    {(g.status === "active" || g.status === "scheduled") && (
                      <Button variant="ghost" size="sm" disabled={pending} onClick={() => revoke(g)}>
                        Remove
                      </Button>
                    )}
                  </Td>
                )}
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      {grants.length > current.length && (
        <button
          type="button"
          className="text-sm text-brand-700 hover:underline"
          onClick={() => setShowHistory(!showHistory)}
        >
          {showHistory ? "Hide past roles" : `Show past roles (${grants.length - current.length})`}
        </button>
      )}
    </div>
  );
}
