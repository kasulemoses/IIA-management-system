"use client";

import Link from "next/link";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";
import type { Member, PortalAccess } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";

import { useMutation } from "../../use-mutation";

const STATES = {
  none: { label: "No login yet", tone: "neutral" },
  invited: { label: "Invited", tone: "warning" },
  active: { label: "Active", tone: "success" },
  disabled: { label: "Switched off", tone: "danger" },
} as const;

export function PortalCard({ member, canManage }: { member: Member; canManage: boolean }) {
  const { run, pending, error } = useMutation();
  const { confirm } = useConfirm();
  const [sent, setSent] = useState(false);
  const state = STATES[member.portal_access];

  async function invite() {
    setSent(false);
    const ok = await run(() => apiFetch<PortalAccess>(`/members/${member.id}/portal-invite`, { method: "POST" }));
    if (ok) setSent(true);
  }

  async function setAccess(enabled: boolean) {
    if (
      !enabled &&
      !(await confirm({
        title: `Switch off portal access for ${member.full_name}?`,
        message: "They are signed out at once and can't sign in until access is turned back on.",
        confirmLabel: "Switch off access",
        tone: "danger",
      }))
    )
      return;
    void run(() => apiFetch(`/members/${member.id}/portal-access`, { method: "POST", json: { enabled } }));
  }

  return (
    <Card>
      <div className="flex items-center justify-between gap-3">
        <CardTitle>Member portal</CardTitle>
        <Badge tone={state.tone}>{state.label}</Badge>
      </div>
      <p className="mt-2 text-sm text-fg-muted">
        {member.portal_access === "active"
          ? `Last signed in ${member.portal_last_login_at ? formatDateTime(member.portal_last_login_at) : "never"}.`
          : member.portal_access === "invited"
            ? "An activation link was sent. It expires after a few days."
            : member.portal_access === "disabled"
              ? "This member cannot sign in."
              : member.email
                ? "Members can activate their own login from the sign-in page, or you can send them a link."
                : "Add an email address before inviting this member."}
      </p>
      {member.pending_profile_change_id && (
        <Alert tone="warning" className="mt-3">
          A profile change is waiting for review.{" "}
          <Link href="/staff/members/changes" className="font-medium underline">
            Review it
          </Link>
        </Alert>
      )}
      {error && <Alert tone="danger" className="mt-3">{error}</Alert>}
      {sent && <Alert tone="success" className="mt-3">Activation link sent to {member.email}.</Alert>}
      {canManage && (
        <div className="mt-4 flex flex-wrap gap-2">
          {(member.portal_access === "none" || member.portal_access === "invited") && member.email && (
            <Button size="sm" variant="secondary" disabled={pending} onClick={() => void invite()}>
              {member.portal_access === "invited" ? "Resend activation link" : "Send activation link"}
            </Button>
          )}
          {member.portal_access === "disabled" ? (
            <Button size="sm" variant="secondary" disabled={pending} onClick={() => void setAccess(true)}>
              Turn access back on
            </Button>
          ) : (
            member.portal_access !== "none" && (
              <Button size="sm" variant="ghost" disabled={pending} onClick={() => void setAccess(false)}>
                Switch off access
              </Button>
            )
          )}
        </div>
      )}
    </Card>
  );
}
