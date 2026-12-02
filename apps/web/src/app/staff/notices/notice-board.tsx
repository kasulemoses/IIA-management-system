"use client";

import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { EmptyState } from "@/components/ui/page-header";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";
import type { StaffNotice } from "@/lib/api/types";
import { formatDateTime, isoToKampalaLocal, kampalaLocalToIso } from "@/lib/format";

import { useMutation } from "../use-mutation";

const STATE = {
  draft: { label: "Draft", tone: "neutral" },
  scheduled: { label: "Scheduled", tone: "brand" },
  live: { label: "Live", tone: "success" },
  expired: { label: "Expired", tone: "warning" },
} as const;

function NoticeForm({ notice, onDone }: { notice?: StaffNotice; onDone: () => void }) {
  const { run, pending, error } = useMutation();
  const { confirm } = useConfirm();

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const submitter = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null;
    const expires = String(f.get("expires_at") ?? "");
    const body = {
      title: f.get("title"),
      body: f.get("body"),
      audience: f.get("audience"),
      pinned: f.get("pinned") === "on",
      publish: submitter?.value === "publish",
      expires_at: expires ? kampalaLocalToIso(expires) : null,
    };
    if (
      body.publish &&
      !notice?.published_at &&
      !(await confirm({
        title: "Publish this notice now?",
        message:
          body.audience === "good_standing"
            ? "Members in good standing see it on their portal dashboard straight away."
            : "Every member with a portal login sees it on their dashboard straight away.",
        confirmLabel: "Publish",
      }))
    )
      return;
    const ok = await run(() =>
      notice
        ? apiFetch(`/notices/${notice.id}`, { method: "PUT", json: body })
        : apiFetch("/notices", { method: "POST", json: body }),
    );
    if (ok) onDone();
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      {error && <Alert tone="danger">{error}</Alert>}
      <Field label="Title" htmlFor={`title-${notice?.id ?? "new"}`}>
        <Input id={`title-${notice?.id ?? "new"}`} name="title" required minLength={3} maxLength={200} defaultValue={notice?.title} />
      </Field>
      <Field label="Message" htmlFor={`body-${notice?.id ?? "new"}`}>
        <Textarea id={`body-${notice?.id ?? "new"}`} name="body" required rows={6} defaultValue={notice?.body} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Who sees it" htmlFor={`aud-${notice?.id ?? "new"}`}>
          <Select id={`aud-${notice?.id ?? "new"}`} name="audience" defaultValue={notice?.audience ?? "all_members"}>
            <option value="all_members">All members with a portal login</option>
            <option value="good_standing">Members in good standing only</option>
          </Select>
        </Field>
        <Field label="Hide after (optional)" htmlFor={`exp-${notice?.id ?? "new"}`}>
          <Input
            id={`exp-${notice?.id ?? "new"}`}
            name="expires_at"
            type="datetime-local"
            defaultValue={isoToKampalaLocal(notice?.expires_at)}
          />
        </Field>
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" name="pinned" defaultChecked={notice?.pinned} className="size-4" />
        Pin to the top
      </label>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" name="action" value="publish" disabled={pending}>
          {notice?.published_at ? "Save" : "Publish now"}
        </Button>
        <Button type="submit" name="action" value="draft" variant="secondary" disabled={pending}>
          {notice?.published_at ? "Unpublish (save as draft)" : "Save draft"}
        </Button>
        <Button variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

export function NoticeBoard({ notices }: { notices: StaffNotice[] }) {
  const [editing, setEditing] = useState<string | null>(null);
  const { run, error } = useMutation();
  const { confirm } = useConfirm();

  async function remove(n: StaffNotice) {
    const ok = await confirm({
      title: `Delete “${n.title}”?`,
      message: "Members will no longer see it. This can't be undone.",
      confirmLabel: "Delete notice",
      tone: "danger",
    });
    if (!ok) return;
    void run(() => apiFetch(`/notices/${n.id}`, { method: "DELETE" }));
  }

  return (
    <div className="space-y-6">
      {editing === "new" ? (
        <Card>
          <CardTitle>New notice</CardTitle>
          <div className="mt-4">
            <NoticeForm onDone={() => setEditing(null)} />
          </div>
        </Card>
      ) : (
        <Button onClick={() => setEditing("new")}>New notice</Button>
      )}
      {error && <Alert tone="danger">{error}</Alert>}
      {notices.length === 0 ? (
        <EmptyState title="No notices yet" />
      ) : (
        notices.map((n) =>
          editing === n.id ? (
            <Card key={n.id}>
              <NoticeForm notice={n} onDone={() => setEditing(null)} />
            </Card>
          ) : (
            <Card key={n.id}>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="font-semibold">{n.title}</h2>
                    <Badge tone={STATE[n.state].tone}>{STATE[n.state].label}</Badge>
                    {n.pinned && <Badge tone="brand">Pinned</Badge>}
                    {n.audience === "good_standing" && <Badge>Good standing only</Badge>}
                  </div>
                  <p className="text-xs text-fg-muted">
                    {n.published_at ? `Published ${formatDateTime(n.published_at)}` : `Last saved ${formatDateTime(n.updated_at)}`}
                    {n.expires_at && ` · hides ${formatDateTime(n.expires_at)}`}
                    {n.published_at && ` · read by ${n.read_count}`}
                    {n.created_by && ` · by ${n.created_by.full_name}`}
                  </p>
                </div>
                <div className="flex gap-2">
                  <Button size="sm" variant="secondary" onClick={() => setEditing(n.id)}>
                    Edit
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => void remove(n)}>
                    Delete
                  </Button>
                </div>
              </div>
              <p className="mt-3 line-clamp-4 text-sm whitespace-pre-line">{n.body}</p>
            </Card>
          ),
        )
      )}
    </div>
  );
}
