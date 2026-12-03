"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { EmptyState } from "@/components/ui/page-header";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";
import type { Announcement, AnnouncementAudience, AnnouncementReach } from "@/lib/api/types";
import { errorMessage } from "@/lib/errors";
import { formatDate, formatDateTime } from "@/lib/format";

import { useMutation } from "../use-mutation";

export interface EventOption {
  id: string;
  title: string;
  starts_at: string;
}

const STATUS = {
  draft: { label: "Draft", tone: "neutral" },
  pending_approval: { label: "Waiting for approval", tone: "brand" },
  sent: { label: "Sent", tone: "success" },
  rejected: { label: "Sent back", tone: "warning" },
} as const;

const AUDIENCES: { value: AnnouncementAudience; label: string }[] = [
  { value: "all_members", label: "All members" },
  { value: "good_standing", label: "Members in good standing" },
  { value: "not_good_standing", label: "Members not in good standing (expired, lapsed, unpaid)" },
  { value: "event_attendees", label: "Confirmed attendees of an event" },
];

interface Draft {
  title: string;
  body: string;
  sms_body: string | null;
  audience: AnnouncementAudience;
  event_id: string | null;
  send_email: boolean;
  send_sms: boolean;
  post_notice: boolean;
}

function readForm(form: HTMLFormElement): Draft {
  const f = new FormData(form);
  const audience = String(f.get("audience")) as AnnouncementAudience;
  return {
    title: String(f.get("title") ?? "").trim(),
    body: String(f.get("body") ?? "").trim(),
    sms_body: String(f.get("sms_body") ?? "").trim() || null,
    audience,
    event_id: audience === "event_attendees" ? String(f.get("event_id") ?? "") || null : null,
    send_email: f.get("send_email") === "on",
    send_sms: f.get("send_sms") === "on",
    post_notice: audience !== "event_attendees" && audience !== "not_good_standing" && f.get("post_notice") === "on",
  };
}

function reachText(r: AnnouncementReach): string {
  return `${r.people} ${r.people === 1 ? "person" : "people"}: ${r.emails} with an email address, ${r.phones} with a phone number.`;
}

function AnnouncementForm({
  announcement: a,
  events,
  onDone,
}: {
  announcement?: Announcement;
  events: EventOption[];
  onDone: () => void;
}) {
  const { run, pending, error, setError } = useMutation();
  const { confirm } = useConfirm();
  const [audience, setAudience] = useState<AnnouncementAudience>(a?.audience ?? "all_members");
  const [sendSms, setSendSms] = useState(a?.send_sms ?? false);
  const [smsLength, setSmsLength] = useState(a?.sms_body?.length ?? 0);
  const [reach, setReach] = useState<AnnouncementReach | null>(null);
  const [checking, setChecking] = useState(false);
  const noticeAllowed = audience === "all_members" || audience === "good_standing";
  const fid = (name: string) => `${name}-${a?.id ?? "new"}`;

  async function checkReach(form: HTMLFormElement) {
    setChecking(true);
    setError(null);
    try {
      setReach(await apiFetch<AnnouncementReach>("/messaging/announcements/reach", { method: "POST", json: readForm(form) }));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setChecking(false);
    }
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const submitter = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null;
    const forApproval = submitter?.value === "submit";
    const body = readForm(form);

    if (forApproval) {
      let counts: AnnouncementReach;
      try {
        counts = await apiFetch<AnnouncementReach>("/messaging/announcements/reach", { method: "POST", json: body });
      } catch (err) {
        setError(errorMessage(err));
        return;
      }
      setReach(counts);
      const ok = await confirm({
        title: "Send for approval?",
        message: `It will go to ${reachText(counts)} Management must approve it before anything is sent, and you can't change it while it waits.`,
        confirmLabel: "Send for approval",
      });
      if (!ok) return;
    }

    const done = await run(async () => {
      const saved = a
        ? await apiFetch<Announcement>(`/messaging/announcements/${a.id}`, { method: "PUT", json: body })
        : await apiFetch<Announcement>("/messaging/announcements", { method: "POST", json: body });
      if (forApproval) {
        await apiFetch(`/messaging/announcements/${saved.id}/submit`, { method: "POST" });
      }
      return true;
    });
    if (done) onDone();
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      {error && <Alert tone="danger">{error}</Alert>}
      {a?.status === "rejected" && a.decision_note && (
        <Alert tone="warning" title="Sent back by management">
          {a.decision_note}
        </Alert>
      )}
      <Field label="Subject / title" htmlFor={fid("title")}>
        <Input id={fid("title")} name="title" required minLength={3} maxLength={200} defaultValue={a?.title} />
      </Field>
      <Field
        label="Message"
        htmlFor={fid("body")}
        hint="Emails start with “Dear <first name>,” and end with the organisation's name, so leave those out."
      >
        <Textarea id={fid("body")} name="body" required rows={8} defaultValue={a?.body} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Send to" htmlFor={fid("audience")}>
          <Select
            id={fid("audience")}
            name="audience"
            value={audience}
            onChange={(e) => {
              setAudience(e.currentTarget.value as AnnouncementAudience);
              setReach(null);
            }}
          >
            {AUDIENCES.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </Select>
        </Field>
        {audience === "event_attendees" && (
          <Field label="Event" htmlFor={fid("event")}>
            <Select id={fid("event")} name="event_id" required defaultValue={a?.event_id ?? ""} onChange={() => setReach(null)}>
              <option value="" disabled>
                Choose an event
              </option>
              {events.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.title} ({formatDate(e.starts_at)})
                </option>
              ))}
            </Select>
          </Field>
        )}
      </div>

      <fieldset className="space-y-2">
        <legend className="mb-1 text-sm font-medium">Send by</legend>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" name="send_email" defaultChecked={a?.send_email ?? true} className="size-4" />
          Email
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            name="send_sms"
            checked={sendSms}
            onChange={(e) => setSendSms(e.currentTarget.checked)}
            className="size-4"
          />
          SMS
        </label>
        <label className={`flex items-center gap-2 text-sm ${noticeAllowed ? "" : "text-fg-muted"}`}>
          <input
            type="checkbox"
            name="post_notice"
            defaultChecked={a?.post_notice}
            disabled={!noticeAllowed}
            className="size-4"
          />
          Also post it on the member portal
          {!noticeAllowed && <span className="text-xs">(only for all members or members in good standing)</span>}
        </label>
      </fieldset>

      {sendSms && (
        <Field
          label="SMS text"
          htmlFor={fid("sms")}
          hint={`${smsLength} characters. One SMS holds about 160; longer texts are sent as several and cost more.`}
        >
          <Textarea
            id={fid("sms")}
            name="sms_body"
            rows={3}
            required
            maxLength={480}
            defaultValue={a?.sms_body ?? ""}
            onChange={(e) => setSmsLength(e.currentTarget.value.length)}
          />
        </Field>
      )}

      <div className="flex flex-wrap items-center gap-3 rounded-lg bg-surface-muted p-3 text-sm">
        {reach ? <span>Reaches {reachText(reach)}</span> : <span className="text-fg-muted">How many people will get it?</span>}
        <Button
          size="sm"
          variant="secondary"
          disabled={checking}
          onClick={(e) => {
            const form = e.currentTarget.form;
            if (form) void checkReach(form);
          }}
        >
          {checking ? "Counting…" : "Count"}
        </Button>
      </div>

      <div className="flex flex-wrap gap-2">
        <Button type="submit" name="action" value="submit" disabled={pending}>
          Send for approval
        </Button>
        <Button type="submit" name="action" value="draft" variant="secondary" disabled={pending}>
          Save draft
        </Button>
        <Button variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function channels(a: Announcement): string {
  return [a.send_email && "email", a.send_sms && "SMS", a.post_notice && "portal"].filter(Boolean).join(", ");
}

export function AnnouncementBoard({ announcements, events }: { announcements: Announcement[]; events: EventOption[] }) {
  const [editing, setEditing] = useState<string | null>(null);
  const { run, error } = useMutation();
  const { confirm } = useConfirm();

  async function remove(a: Announcement) {
    const ok = await confirm({
      title: `Delete the draft “${a.title}”?`,
      message: "This can't be undone.",
      confirmLabel: "Delete draft",
      tone: "danger",
    });
    if (ok) void run(() => apiFetch(`/messaging/announcements/${a.id}`, { method: "DELETE" }));
  }

  return (
    <div className="space-y-6">
      {editing === "new" ? (
        <Card>
          <CardTitle>New announcement</CardTitle>
          <div className="mt-4">
            <AnnouncementForm events={events} onDone={() => setEditing(null)} />
          </div>
        </Card>
      ) : (
        <Button onClick={() => setEditing("new")}>New announcement</Button>
      )}
      {error && <Alert tone="danger">{error}</Alert>}
      {announcements.length === 0 ? (
        <EmptyState title="No announcements yet" />
      ) : (
        announcements.map((a) =>
          editing === a.id ? (
            <Card key={a.id}>
              <AnnouncementForm announcement={a} events={events} onDone={() => setEditing(null)} />
            </Card>
          ) : (
            <Card key={a.id} id={`a-${a.id}`} className="scroll-mt-20">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="font-semibold">{a.title}</h2>
                    <Badge tone={STATUS[a.status].tone}>{STATUS[a.status].label}</Badge>
                  </div>
                  <p className="text-xs text-fg-muted">
                    To {a.event_title ? `confirmed attendees of ${a.event_title}` : a.audience_label} by {channels(a)}
                    {a.created_by && ` · written by ${a.created_by}`}
                    {a.sent_at ? ` · approved ${formatDateTime(a.sent_at)}` : ` · ${formatDateTime(a.created_at)}`}
                  </p>
                </div>
                {(a.status === "draft" || a.status === "rejected") && (
                  <div className="flex gap-2">
                    <Button size="sm" variant="secondary" onClick={() => setEditing(a.id)}>
                      Edit
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => void remove(a)}>
                      Delete
                    </Button>
                  </div>
                )}
                {a.status === "pending_approval" && a.approval_request_id && (
                  <Link href="/staff/approvals" className="text-sm font-medium text-brand-700 hover:text-brand-900">
                    View in Approvals
                  </Link>
                )}
              </div>
              {a.status === "rejected" && a.decision_note && (
                <Alert tone="warning" className="mt-3" title="Sent back by management">
                  {a.decision_note}
                </Alert>
              )}
              <p className={`mt-3 text-sm whitespace-pre-line ${a.status === "pending_approval" ? "" : "line-clamp-4"}`}>
                {a.body}
              </p>
              {a.status === "pending_approval" && a.sms_body && (
                <p className="mt-2 rounded-lg bg-surface-muted px-3 py-2 text-xs">
                  <span className="font-medium">SMS:</span> {a.sms_body}
                </p>
              )}
              {a.status === "sent" && (
                <p className="mt-3 text-xs text-fg-muted">
                  Queued {a.email_count} email{a.email_count === 1 ? "" : "s"} and {a.sms_count} SMS · {a.delivered}{" "}
                  delivered
                  {a.failed > 0 && <span className="text-danger-700"> · {a.failed} failed</span>} ·{" "}
                  <Link href={`/staff/messages?announcement=${a.id}`} className="font-medium text-brand-700 hover:text-brand-900">
                    See each message
                  </Link>
                </p>
              )}
            </Card>
          ),
        )
      )}
    </div>
  );
}
