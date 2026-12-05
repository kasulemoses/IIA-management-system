"use client";

import { FileText, Plus } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { useConfirm } from "@/components/ui/confirm";
import { Field, Input, Select } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import type { AttendanceCertificate, CpdYear } from "@/lib/api/types";
import { formatDate } from "@/lib/format";

import { CpdProgress } from "../../../portal/cpd/cpd-progress";
import { ACTIVITY_TYPES, CPD_STATUS, SOURCE_LABELS, hours } from "../../../portal/cpd/labels";
import { useMutation } from "../../use-mutation";

export function MemberCpd({
  memberId,
  data,
  certificates,
  canManage,
  today,
}: {
  memberId: string;
  data: CpdYear;
  certificates: AttendanceCertificate[];
  canManage: boolean;
  today: string;
}) {
  const { run, pending, error } = useMutation();
  const { confirm } = useConfirm();
  const [adding, setAdding] = useState(false);

  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const ok = await run(() =>
      apiFetch(`/members/${memberId}/cpd`, {
        method: "POST",
        json: {
          title: f.get("title"),
          provider: f.get("provider") || null,
          activity_type: f.get("activity_type"),
          activity_date: f.get("activity_date"),
          hours: Number(f.get("hours")).toFixed(1),
        },
      }),
    );
    if (ok) setAdding(false);
  }

  async function remove(id: string, title: string) {
    if (!(await confirm({ title: `Delete “${title}”?`, message: "The hours stop counting.", tone: "danger", confirmLabel: "Delete" })))
      return;
    await run(() => apiFetch(`/cpd/records/${id}`, { method: "DELETE" }));
  }

  return (
    <Card>
      <CardTitle>CPD {data.year}</CardTitle>
      <div className="mt-3">
        <CpdProgress data={data} size="sm" />
      </div>
      {error && (
        <Alert tone="danger" className="mt-3">
          {error}
        </Alert>
      )}
      {data.records.length > 0 && (
        <ul className="mt-4 divide-y divide-border border-t border-border text-sm">
          {data.records.map((r) => (
            <li key={r.id} className="flex items-start justify-between gap-3 py-2">
              <div className="min-w-0">
                <p className="truncate font-medium">{r.title}</p>
                <p className="text-xs text-fg-muted">
                  {formatDate(r.activity_date)} · {SOURCE_LABELS[r.source]}
                  {r.status !== "approved" && (
                    <>
                      {" "}
                      <Badge tone={CPD_STATUS[r.status].tone}>{CPD_STATUS[r.status].label}</Badge>
                    </>
                  )}
                </p>
              </div>
              <div className="shrink-0 text-right">
                <p className="font-medium tabular-nums">{hours(r.hours)} h</p>
                {canManage && r.source !== "event" && (
                  <button
                    type="button"
                    onClick={() => remove(r.id, r.title)}
                    disabled={pending}
                    className="text-xs text-danger-700 hover:underline"
                  >
                    Delete
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      {Number(data.pending) > 0 && canManage && (
        <p className="mt-2 text-sm">
          <Link href="/staff/cpd" className="text-brand-700 hover:underline">
            Review waiting submissions
          </Link>
        </p>
      )}
      {certificates.length > 0 && (
        <div className="mt-4 border-t border-border pt-3">
          <p className="text-xs font-medium tracking-wide text-fg-muted uppercase">Certificates of attendance</p>
          <ul className="mt-2 space-y-1.5 text-sm">
            {certificates.slice(0, 5).map((c) => (
              <li key={c.id} className="flex items-start gap-2">
                <FileText className="mt-0.5 size-4 shrink-0 text-fg-muted" aria-hidden />
                <a
                  href={`/api/v1/certificates/${c.id}/pdf`}
                  target="_blank"
                  rel="noreferrer"
                  className="min-w-0 text-brand-700 hover:underline"
                >
                  {c.event_title}
                  <span className="block text-xs text-fg-muted">
                    {c.event_dates}
                    {c.cpd_hours && Number(c.cpd_hours) > 0 && ` · ${hours(c.cpd_hours)} CPD hours`}
                  </span>
                </a>
              </li>
            ))}
          </ul>
          {certificates.length > 5 && (
            <p className="mt-1 text-xs text-fg-muted">and {certificates.length - 5} earlier</p>
          )}
        </div>
      )}
      {canManage &&
        (adding ? (
          <form onSubmit={add} className="mt-4 space-y-3 border-t border-border pt-4">
            <Field label="Activity" htmlFor="cpd-title">
              <Input id="cpd-title" name="title" required minLength={3} maxLength={300} />
            </Field>
            <Field label="Type" htmlFor="cpd-type">
              <Select id="cpd-type" name="activity_type" defaultValue="training">
                {ACTIVITY_TYPES.map((a) => (
                  <option key={a.value} value={a.value}>
                    {a.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Provider (optional)" htmlFor="cpd-provider">
              <Input id="cpd-provider" name="provider" maxLength={200} />
            </Field>
            <div className="grid grid-cols-[1fr_6rem] gap-3">
              <Field label="Date" htmlFor="cpd-date">
                <Input id="cpd-date" name="activity_date" type="date" required max={today} defaultValue={today} />
              </Field>
              <Field label="Hours" htmlFor="cpd-hours">
                <Input id="cpd-hours" name="hours" type="number" required min={0.5} max={200} step={0.5} />
              </Field>
            </div>
            <div className="flex gap-2">
              <Button type="submit" size="sm" disabled={pending}>
                {pending ? "Saving…" : "Add hours"}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setAdding(false)}>
                Cancel
              </Button>
            </div>
          </form>
        ) : (
          <Button size="sm" variant="secondary" className="mt-4" onClick={() => setAdding(true)}>
            <Plus className="size-4" aria-hidden /> Add CPD hours
          </Button>
        ))}
    </Card>
  );
}
