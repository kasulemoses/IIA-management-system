"use client";

import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { Field, Input, Textarea } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import type { PortalProfile, ProfileChange } from "@/lib/api/types";
import { formatDate, formatDateTime } from "@/lib/format";

import { useMutation } from "../../staff/use-mutation";

const CONTACT: [keyof PortalProfile, string, string?][] = [
  ["phone", "Phone", "tel"],
  ["alt_phone", "Other phone", "tel"],
  ["district", "District"],
  ["employer_name", "Employer"],
  ["job_title", "Job title"],
  ["sector", "Sector"],
];

const IDENTITY: [keyof PortalProfile, string][] = [
  ["title", "Title"],
  ["first_name", "First name"],
  ["last_name", "Last name"],
  ["other_names", "Other names"],
  ["email", "Email (used to sign in)"],
  ["gender", "Gender"],
  ["date_of_birth", "Date of birth"],
  ["nationality", "Nationality"],
  ["national_id", "National ID / passport"],
];

const CHANGE_TONES = { pending: "warning", approved: "success", rejected: "danger", withdrawn: "neutral" } as const;

function text(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function ChangeList({ change }: { change: ProfileChange }) {
  return (
    <ul className="mt-2 space-y-1 text-sm">
      {change.changes.map((c) => (
        <li key={c.field}>
          <span className="text-fg-muted">{c.label}:</span>{" "}
          <span className="line-through decoration-fg-muted/60">{c.from_value ?? "—"}</span> →{" "}
          <span className="font-medium">{c.to_value ?? "—"}</span>
        </li>
      ))}
    </ul>
  );
}

export function ProfileEditor({ profile, history }: { profile: PortalProfile; history: ProfileChange[] }) {
  const contact = useMutation();
  const change = useMutation();
  const [saved, setSaved] = useState(false);
  const [editing, setEditing] = useState(false);
  const pending = profile.pending_change;

  async function saveContact(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    setSaved(false);
    const body: Record<string, unknown> = { newsletter_opt_in: f.get("newsletter_opt_in") === "on" };
    for (const [key] of CONTACT) body[key] = f.get(key);
    body.address = f.get("address");
    const ok = await contact.run(() => apiFetch("/portal/profile", { method: "PATCH", json: body }));
    if (ok) setSaved(true);
  }

  async function requestChange(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const changes: Record<string, string | null> = {};
    for (const [key] of IDENTITY) changes[key] = String(f.get(key) ?? "").trim() || null;
    const ok = await change.run(() =>
      apiFetch("/portal/profile/changes", { method: "POST", json: { changes, note: f.get("note") || null } }),
    );
    if (ok) setEditing(false);
  }

  async function withdraw() {
    if (!pending) return;
    await change.run(() => apiFetch(`/portal/profile/changes/${pending.id}/withdraw`, { method: "POST" }));
  }

  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <Card>
        <CardTitle>Contact & work details</CardTitle>
        <CardDescription>These update straight away.</CardDescription>
        <form onSubmit={saveContact} className="mt-4 space-y-4">
          {contact.error && <Alert tone="danger">{contact.error}</Alert>}
          {saved && <Alert tone="success">Your details are saved.</Alert>}
          <div className="grid gap-4 sm:grid-cols-2">
            {CONTACT.map(([key, label, type]) => (
              <Field key={key} label={label} htmlFor={key}>
                <Input id={key} name={key} type={type ?? "text"} defaultValue={text(profile[key])} />
              </Field>
            ))}
          </div>
          <Field label="Postal / physical address" htmlFor="address">
            <Textarea id="address" name="address" defaultValue={profile.address ?? ""} />
          </Field>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" name="newsletter_opt_in" defaultChecked={profile.newsletter_opt_in} className="size-4" />
            Send me the IIA Uganda newsletter
          </label>
          <Button type="submit" disabled={contact.pending}>
            {contact.pending ? "Saving…" : "Save details"}
          </Button>
        </form>
      </Card>

      <div className="space-y-6">
        <Card>
          <div className="flex items-start justify-between gap-3">
            <div>
              <CardTitle>Personal details</CardTitle>
              <CardDescription>Checked by the secretariat before they change.</CardDescription>
            </div>
            {!pending && !editing && (
              <Button variant="secondary" size="sm" onClick={() => setEditing(true)}>
                Request a change
              </Button>
            )}
          </div>
          {change.error && <Alert tone="danger" className="mt-4">{change.error}</Alert>}

          {pending && (
            <div className="mt-4 rounded-lg border border-warning-600/30 bg-warning-50 p-4">
              <div className="flex items-center justify-between gap-3">
                <p className="text-sm font-medium">Waiting for review since {formatDateTime(pending.requested_at)}</p>
                <Button variant="ghost" size="sm" onClick={() => void withdraw()} disabled={change.pending}>
                  Withdraw
                </Button>
              </div>
              <ChangeList change={pending} />
            </div>
          )}

          {editing ? (
            <form onSubmit={requestChange} className="mt-4 space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                {IDENTITY.map(([key, label]) => (
                  <Field key={key} label={label} htmlFor={`id-${key}`}>
                    <Input
                      id={`id-${key}`}
                      name={key}
                      type={key === "date_of_birth" ? "date" : key === "email" ? "email" : "text"}
                      defaultValue={text(profile[key])}
                      required={key === "first_name" || key === "last_name" || key === "email"}
                    />
                  </Field>
                ))}
              </div>
              <Field label="Note for the secretariat" htmlFor="note" hint="For example, why your name changed.">
                <Textarea id="note" name="note" maxLength={1000} />
              </Field>
              <div className="flex gap-2">
                <Button type="submit" disabled={change.pending}>
                  {change.pending ? "Sending…" : "Send for review"}
                </Button>
                <Button variant="ghost" onClick={() => setEditing(false)}>
                  Cancel
                </Button>
              </div>
            </form>
          ) : (
            <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2">
              {IDENTITY.map(([key, label]) => (
                <div key={key}>
                  <dt className="text-xs text-fg-muted">{label}</dt>
                  <dd>{key === "date_of_birth" ? formatDate(profile.date_of_birth) : text(profile[key]) || "—"}</dd>
                </div>
              ))}
            </dl>
          )}
        </Card>

        <Card>
          <CardTitle>Membership record</CardTitle>
          <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-xs text-fg-muted">Membership number</dt>
              <dd>{profile.iia_global_id ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-xs text-fg-muted">Category</dt>
              <dd>{profile.category ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-xs text-fg-muted">Organisation</dt>
              <dd>{profile.organisation ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-xs text-fg-muted">Member since</dt>
              <dd>{formatDate(profile.first_joined_on)}</dd>
            </div>
          </dl>
          <p className="mt-3 text-xs text-fg-muted">Contact the secretariat to change these.</p>
        </Card>

        {history.length > 0 && (
          <Card>
            <CardTitle>Earlier change requests</CardTitle>
            <ul className="mt-3 divide-y divide-border">
              {history.map((h) => (
                <li key={h.id} className="py-3">
                  <div className="flex items-center justify-between gap-3 text-sm">
                    <span className="text-fg-muted">{formatDateTime(h.requested_at)}</span>
                    <Badge tone={CHANGE_TONES[h.status]}>{h.status.charAt(0).toUpperCase() + h.status.slice(1)}</Badge>
                  </div>
                  <ChangeList change={h} />
                  {h.decision_note && <p className="mt-1 text-sm text-fg-muted">Secretariat: {h.decision_note}</p>}
                </li>
              ))}
            </ul>
          </Card>
        )}
      </div>
    </div>
  );
}
