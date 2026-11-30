"use client";

import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import type { GrantResult, Role } from "@/lib/api/types";
import { kampalaLocalToIso } from "@/lib/format";

import { useMutation } from "../../use-mutation";

export function AddRoleForm({ userId, roles }: { userId: string; roles: Role[] }) {
  const { run, pending, error } = useMutation();
  const [temporary, setTemporary] = useState(false);
  const [roleKey, setRoleKey] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const selected = roles.find((r) => r.key === roleKey);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formEl = event.currentTarget;
    const form = new FormData(formEl);
    const until = String(form.get("valid_until") ?? "");
    setNotice(null);
    const result = await run(() =>
      apiFetch<GrantResult>(`/staff/users/${userId}/grants`, {
        method: "POST",
        json: {
          role_key: roleKey,
          valid_until: temporary && until ? kampalaLocalToIso(until) : null,
          reason: String(form.get("reason") ?? "") || null,
        },
      }),
    );
    if (result) {
      setNotice(
        result.approval
          ? "Request sent. Another administrator or manager must approve it before it takes effect."
          : "Role added.",
      );
      formEl.reset();
      setRoleKey("");
      setTemporary(false);
    }
  }

  return (
    <Card>
      <CardTitle>Add a role</CardTitle>
      <CardDescription>
        Use an end date to <strong>delegate</strong> access temporarily, for example while someone
        is on leave. Access ends automatically.
      </CardDescription>
      <form onSubmit={onSubmit} className="mt-4 space-y-4">
        {error && <Alert tone="danger">{error}</Alert>}
        {notice && <Alert tone="success">{notice}</Alert>}
        <Field
          label="Role"
          htmlFor="role_key"
          hint={selected?.description}
        >
          <Select
            id="role_key"
            required
            value={roleKey}
            onChange={(e) => setRoleKey(e.target.value)}
          >
            <option value="" disabled>
              Choose a role…
            </option>
            {roles.map((r) => (
              <option key={r.key} value={r.key}>
                {r.name}
                {r.requires_approval ? " (needs approval)" : ""}
              </option>
            ))}
          </Select>
        </Field>
        {selected?.requires_approval && (
          <Alert tone="warning">
            This role is sensitive. Your request goes to another administrator or manager for
            approval.
          </Alert>
        )}
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={temporary} onChange={(e) => setTemporary(e.target.checked)} />
          Temporary (delegated) access
        </label>
        {temporary && (
          <Field label="Access ends (Kampala time)" htmlFor="valid_until">
            <Input id="valid_until" name="valid_until" type="datetime-local" required />
          </Field>
        )}
        <Field label="Reason" htmlFor="reason" hint="Recorded in the activity log.">
          <Textarea id="reason" name="reason" maxLength={1000} placeholder="e.g. Covering for Enock during leave" />
        </Field>
        <Button type="submit" disabled={pending || !roleKey}>
          {pending ? "Saving…" : selected?.requires_approval ? "Request approval" : "Add role"}
        </Button>
      </form>
    </Card>
  );
}
