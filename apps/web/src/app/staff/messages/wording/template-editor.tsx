"use client";

import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Field, Input, Textarea } from "@/components/ui/field";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";
import type { MessageTemplate } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";

import { useMutation } from "../../use-mutation";

export function TemplateEditor({ template: t, canEdit }: { template: MessageTemplate; canEdit: boolean }) {
  const [editing, setEditing] = useState(false);
  const [smsLength, setSmsLength] = useState(t.sms_body?.length ?? 0);
  const { run, pending, error } = useMutation();
  const { confirm } = useConfirm();

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const ok = await run(() =>
      apiFetch(`/messaging/templates/${t.key}`, {
        method: "PUT",
        json: {
          subject: String(f.get("subject") ?? ""),
          body: String(f.get("body") ?? ""),
          sms_body: String(f.get("sms_body") ?? "").trim() || null,
          enabled: f.get("enabled") === "on",
        },
      }),
    );
    if (ok) setEditing(false);
  }

  async function reset() {
    const ok = await confirm({
      title: `Go back to the standard wording for “${t.name}”?`,
      message: "Your changes to this message will be lost.",
      confirmLabel: "Use standard wording",
      tone: "danger",
    });
    if (!ok) return;
    const done = await run(() => apiFetch(`/messaging/templates/${t.key}`, { method: "DELETE" }));
    if (done) setEditing(false);
  }

  const id = (name: string) => `${name}-${t.key}`;

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-semibold">{t.name}</h2>
            {t.customised && <Badge tone="brand">Changed</Badge>}
            {!t.enabled && <Badge tone="warning">Turned off</Badge>}
          </div>
          <p className="text-sm text-fg-muted">{t.description}</p>
          {t.updated_at && <p className="text-xs text-fg-muted">Last changed {formatDateTime(t.updated_at)}</p>}
        </div>
        {canEdit && !editing && (
          <Button size="sm" variant="secondary" onClick={() => setEditing(true)}>
            Edit wording
          </Button>
        )}
      </div>

      {editing ? (
        <form onSubmit={onSubmit} className="mt-4 space-y-4">
          {error && <Alert tone="danger">{error}</Alert>}
          <div className="rounded-lg bg-surface-muted p-3 text-xs">
            <p className="mb-1 font-medium text-fg">Words you can use</p>
            <ul className="grid gap-x-4 gap-y-0.5 sm:grid-cols-2">
              {Object.entries(t.placeholders).map(([name, meaning]) => (
                <li key={name}>
                  <code className="font-mono text-brand-700">{`{${name}}`}</code>{" "}
                  <span className="text-fg-muted">{meaning}</span>
                </li>
              ))}
            </ul>
          </div>
          <Field label="Email subject" htmlFor={id("subject")}>
            <Input id={id("subject")} name="subject" required maxLength={300} defaultValue={t.subject} />
          </Field>
          <Field label="Email text" htmlFor={id("body")}>
            <Textarea id={id("body")} name="body" required rows={10} defaultValue={t.body} />
          </Field>
          <Field
            label="SMS text (optional)"
            htmlFor={id("sms")}
            hint={`Leave empty to send no SMS. ${smsLength} characters before filling in names; one SMS holds about 160.`}
          >
            <Textarea
              id={id("sms")}
              name="sms_body"
              rows={3}
              maxLength={480}
              defaultValue={t.sms_body ?? ""}
              onChange={(e) => setSmsLength(e.currentTarget.value.length)}
            />
          </Field>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" name="enabled" defaultChecked={t.enabled} className="size-4" />
            Send this message
          </label>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={pending}>
              {pending ? "Saving…" : "Save wording"}
            </Button>
            {t.customised && (
              <Button variant="secondary" disabled={pending} onClick={() => void reset()}>
                Use standard wording
              </Button>
            )}
            <Button variant="ghost" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </div>
        </form>
      ) : (
        <details className="mt-3 text-sm">
          <summary className="cursor-pointer text-brand-700">Show the wording</summary>
          <div className="mt-2 space-y-2 rounded-lg bg-surface-muted p-3">
            <p className="font-medium">{t.subject}</p>
            <pre className="whitespace-pre-wrap font-sans text-fg-muted">{t.body}</pre>
            {t.sms_body && (
              <p className="border-t border-border pt-2 text-xs">
                <span className="font-medium">SMS:</span> {t.sms_body}
              </p>
            )}
          </div>
        </details>
      )}
    </Card>
  );
}
