"use client";

import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";

import { useMutation } from "../use-mutation";

export function ChangePasswordForm() {
  const { run, pending, error, setError } = useMutation();
  const [done, setDone] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formEl = event.currentTarget;
    const form = new FormData(formEl);
    setDone(false);
    if (form.get("new_password") !== form.get("confirm")) {
      setError("The two new passwords do not match.");
      return;
    }
    const ok = await run(async () => {
      await apiFetch("/auth/password/change", {
        method: "POST",
        json: {
          current_password: form.get("current_password"),
          new_password: form.get("new_password"),
        },
      });
      return true;
    });
    if (ok) {
      setDone(true);
      formEl.reset();
    }
  }

  return (
    <form onSubmit={onSubmit} className="mt-4 space-y-4">
      {error && <Alert tone="danger">{error}</Alert>}
      {done && <Alert tone="success">Password changed.</Alert>}
      <Field label="Current password" htmlFor="current_password">
        <Input id="current_password" name="current_password" type="password" autoComplete="current-password" required />
      </Field>
      <Field label="New password" htmlFor="new_password" hint="At least 12 characters.">
        <Input id="new_password" name="new_password" type="password" autoComplete="new-password" required />
      </Field>
      <Field label="Confirm new password" htmlFor="confirm">
        <Input id="confirm" name="confirm" type="password" autoComplete="new-password" required />
      </Field>
      <Button type="submit" disabled={pending}>
        {pending ? "Saving…" : "Change password"}
      </Button>
    </form>
  );
}
