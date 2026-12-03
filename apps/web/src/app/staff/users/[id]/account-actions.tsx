"use client";

import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";
import type { StaffUser } from "@/lib/api/types";

import { useMutation } from "../../use-mutation";

export function AccountActions({ user }: { user: StaffUser }) {
  const { run, pending, error } = useMutation();
  const { confirm } = useConfirm();
  const [notice, setNotice] = useState<string | null>(null);

  async function act(confirmText: string, call: () => Promise<unknown>, done: string) {
    if (!(await confirm({ title: "Please confirm", message: confirmText, confirmLabel: "Yes, continue" }))) return;
    setNotice(null);
    const ok = await run(async () => {
      await call();
      return true;
    });
    if (ok) setNotice(done);
  }

  const base = `/staff/users/${user.id}`;
  return (
    <div className="mt-4 space-y-2 border-t border-border pt-4">
      {error && <Alert tone="danger">{error}</Alert>}
      {notice && <Alert tone="success">{notice}</Alert>}
      {user.invitation_pending && user.is_active && (
        <Button
          variant="secondary"
          size="sm"
          className="w-full"
          disabled={pending}
          onClick={() =>
            act(
              `Send a new invitation email to ${user.email}? The old link will stop working.`,
              () => apiFetch(`${base}/invitation`, { method: "POST" }),
              "Invitation sent again.",
            )
          }
        >
          Resend invitation
        </Button>
      )}
      {user.is_active && !user.invitation_pending && (
        <Button
          variant={user.locked_until ? "primary" : "secondary"}
          size="sm"
          className="w-full"
          disabled={pending}
          onClick={() =>
            act(
              `${user.locked_until ? `Unlock sign-in for ${user.full_name} and email` : `Email ${user.full_name}`} a password reset link at ${user.email}? Only they receive the link. Their current password keeps working until they change it.`,
              () => apiFetch(`${base}/password-reset`, { method: "POST" }),
              user.locked_until
                ? "Unlocked. A password reset link has been emailed to them."
                : "A password reset link has been emailed to them.",
            )
          }
        >
          {user.locked_until ? "Unlock and send reset link" : "Send password reset link"}
        </Button>
      )}
      {user.is_active && (
        <Button
          variant="secondary"
          size="sm"
          className="w-full"
          disabled={pending}
          onClick={() =>
            act(
              `Sign ${user.full_name} out of all devices?`,
              () => apiFetch(`${base}/sessions/revoke`, { method: "POST" }),
              "Signed out everywhere.",
            )
          }
        >
          Sign out of all devices
        </Button>
      )}
      {user.mfa_enabled && (
        <Button
          variant="secondary"
          size="sm"
          className="w-full"
          disabled={pending}
          onClick={() =>
            act(
              `Reset two-step verification for ${user.full_name}? Use this if they lost their phone. They will set it up again at next sign-in.`,
              () => apiFetch(`${base}/mfa/reset`, { method: "POST" }),
              "Two-step verification reset.",
            )
          }
        >
          Reset two-step verification
        </Button>
      )}
      <Button
        variant={user.is_active ? "danger" : "secondary"}
        size="sm"
        className="w-full"
        disabled={pending}
        onClick={() =>
          act(
            user.is_active
              ? `Deactivate ${user.full_name}? They will be signed out and unable to sign in.`
              : `Reactivate ${user.full_name}?`,
            () => apiFetch(base, { method: "PATCH", json: { is_active: !user.is_active } }),
            user.is_active ? "Account deactivated." : "Account reactivated.",
          )
        }
      >
        {user.is_active ? "Deactivate account" : "Reactivate account"}
      </Button>
    </div>
  );
}
