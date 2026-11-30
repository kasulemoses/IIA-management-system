"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonClasses } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import type { Role, StaffInviteResult } from "@/lib/api/types";

import { useMutation } from "../../use-mutation";

export function InviteForm({ roles }: { roles: Role[] }) {
  const { run, pending, error } = useMutation();
  const [result, setResult] = useState<StaffInviteResult | null>(null);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const created = await run(() =>
      apiFetch<StaffInviteResult>("/staff/users", {
        method: "POST",
        json: {
          email: form.get("email"),
          full_name: form.get("full_name"),
          roles: form.getAll("roles"),
        },
      }),
    );
    if (created) setResult(created);
  }

  if (result) {
    const pendingApprovals = result.role_changes.filter((c) => c.approval);
    return (
      <Card className="max-w-2xl space-y-4">
        <Alert tone="success" title={`Invitation sent to ${result.user.email}`}>
          The link is valid for 72 hours.
        </Alert>
        {pendingApprovals.length > 0 && (
          <Alert tone="warning" title="Some roles need a second person's approval">
            {pendingApprovals.map((c) => c.approval?.summary).join("; ")}. Another administrator or
            manager must approve them in Approvals.
          </Alert>
        )}
        <div className="flex gap-2">
          <Link href={`/staff/users/${result.user.id}`} className={buttonClasses()}>
            View {result.user.full_name}
          </Link>
          <Link href="/staff/users" className={buttonClasses("secondary")}>
            Back to staff list
          </Link>
        </div>
      </Card>
    );
  }

  return (
    <Card className="max-w-2xl">
      <form onSubmit={onSubmit} className="space-y-5">
        {error && <Alert tone="danger">{error}</Alert>}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Full name" htmlFor="full_name">
            <Input id="full_name" name="full_name" required minLength={2} autoFocus />
          </Field>
          <Field label="Work email" htmlFor="email">
            <Input id="email" name="email" type="email" required />
          </Field>
        </div>

        {roles.length > 0 && (
          <fieldset>
            <legend className="text-sm font-medium text-fg">Roles</legend>
            <p className="text-xs text-fg-muted">You can also add or remove roles later.</p>
            <div className="mt-3 grid gap-2 sm:grid-cols-2">
              {roles.map((role) => (
                <label
                  key={role.key}
                  className="flex cursor-pointer gap-3 rounded-lg border border-border p-3 hover:bg-surface-muted has-checked:border-brand-500 has-checked:bg-brand-50"
                >
                  <input type="checkbox" name="roles" value={role.key} className="mt-1" />
                  <span>
                    <span className="flex items-center gap-2 text-sm font-medium text-fg">
                      {role.name}
                      {role.requires_approval && <Badge tone="warning">Needs approval</Badge>}
                    </span>
                    <span className="block text-xs text-fg-muted">{role.description}</span>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
        )}

        <div className="flex gap-2">
          <Button type="submit" disabled={pending}>
            {pending ? "Sending invitation…" : "Send invitation"}
          </Button>
          <Link href="/staff/users" className={buttonClasses("ghost")}>
            Cancel
          </Link>
        </div>
      </form>
    </Card>
  );
}
