"use client";

import { useCallback, useEffect, useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/field";
import { Table, Td, Th } from "@/components/ui/table";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";
import type { CheckInStats, RecentScan } from "@/lib/api/types";
import { errorMessage } from "@/lib/errors";
import { formatTime } from "@/lib/format";

const REFRESH_MS = 5_000;

const REASONS: Record<string, string> = {
  unknown_ticket: "Unknown ticket",
  other_event: "Other event",
  cancelled: "Cancelled",
  payment_pending: "Unpaid",
  not_event_day: "Wrong day",
  unknown_session: "Unknown session",
};

function dayLabel(day: string): string {
  return new Date(`${day}T12:00:00+03:00`).toLocaleDateString("en-GB", {
    timeZone: "Africa/Kampala",
    weekday: "short",
    day: "numeric",
    month: "short",
  });
}

export function LiveStats({
  eventId,
  sessions,
  canManage,
}: {
  eventId: string;
  sessions: { id: string; title: string }[];
  canManage: boolean;
}) {
  const [stats, setStats] = useState<CheckInStats | null>(null);
  const [day, setDay] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { prompt } = useConfirm();

  const load = useCallback(async () => {
    const params = new URLSearchParams();
    if (day) params.set("day", day);
    if (sessionId) params.set("session_id", sessionId);
    try {
      setStats(await apiFetch<CheckInStats>(`/events/${eventId}/checkin/stats?${params}`));
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    }
  }, [eventId, day, sessionId]);

  useEffect(() => {
    const first = window.setTimeout(() => void load(), 0);
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") void load();
    }, REFRESH_MS);
    return () => {
      window.clearTimeout(first);
      window.clearInterval(timer);
    };
  }, [load]);

  async function undo(scan: RecentScan) {
    const reason = await prompt({
      title: `Undo the check-in of ${scan.attendee_name ?? "this attendee"}?`,
      message: "They will count as not arrived. The undo is recorded.",
      label: "Reason",
      minLength: 3,
      confirmLabel: "Undo check-in",
      tone: "danger",
    });
    if (!reason) return;
    try {
      await apiFetch(`/events/${eventId}/checkins/${scan.id}/undo`, { method: "POST", json: { reason } });
      await load();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  if (!stats) return error ? <Alert tone="danger">{error}</Alert> : <p className="text-sm text-fg-muted">Loading…</p>;
  const percent = stats.expected ? Math.round((stats.checked_in / stats.expected) * 100) : 0;

  return (
    <div className="space-y-6">
      {error && <Alert tone="warning">Couldn&apos;t refresh: {error}</Alert>}
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm">
          <span className="block text-xs text-fg-muted">Day</span>
          <Select value={day ?? stats.day} onChange={(e) => setDay(e.target.value)} className="mt-1">
            {stats.days.map((d) => (
              <option key={d} value={d}>
                {dayLabel(d)}
              </option>
            ))}
          </Select>
        </label>
        <label className="text-sm">
          <span className="block text-xs text-fg-muted">Attendance for</span>
          <Select value={sessionId ?? ""} onChange={(e) => setSessionId(e.target.value || null)} className="mt-1 min-w-56">
            <option value="">Arrival (day check-in)</option>
            {sessions.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title}
              </option>
            ))}
          </Select>
        </label>
        <span className="pb-2 text-xs text-fg-muted">Updates every 5 seconds</span>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[
          ["Checked in", `${stats.checked_in} / ${stats.expected}`, `${percent}% of confirmed attendees`],
          ["Still to arrive", String(Math.max(0, stats.expected - stats.checked_in)), "Confirmed, in person"],
          ["Unpaid registrations", String(stats.pending_payment), "Sent to the help desk if they come"],
          ["Turned away / repeats", `${stats.rejected} / ${stats.duplicates}`, "Rejected and duplicate scans"],
        ].map(([label, value, hint]) => (
          <Card key={label} className="p-4">
            <p className="text-xs text-fg-muted">{label}</p>
            <p className="mt-1 text-2xl font-semibold text-brand-800">{value}</p>
            <p className="text-xs text-fg-muted">{hint}</p>
          </Card>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardTitle>By ticket type</CardTitle>
          <ul className="mt-3 space-y-3">
            {stats.by_ticket_type.map((row) => {
              const pct = row.expected ? Math.min(100, Math.round((row.checked_in / row.expected) * 100)) : 0;
              return (
                <li key={row.key}>
                  <div className="flex justify-between text-sm">
                    <span>{row.label}</span>
                    <span className="tabular-nums text-fg-muted">
                      {row.checked_in} / {row.expected}
                    </span>
                  </div>
                  <div className="mt-1 h-2 overflow-hidden rounded-full bg-surface-muted">
                    <div className="h-full rounded-full bg-brand-600" style={{ width: `${pct}%` }} />
                  </div>
                </li>
              );
            })}
            {stats.by_ticket_type.length === 0 && <li className="text-sm text-fg-muted">No confirmed attendees yet.</li>}
          </ul>
        </Card>
        <Card>
          <CardTitle>By desk</CardTitle>
          <ul className="mt-3 space-y-1 text-sm">
            {stats.by_desk.map((d) => (
              <li key={d.desk} className="flex justify-between">
                <span>{d.desk}</span>
                <span className="tabular-nums">{d.checked_in}</span>
              </li>
            ))}
            {stats.by_desk.length === 0 && <li className="text-fg-muted">No check-ins yet.</li>}
          </ul>
          {stats.days.length > 1 && (
            <>
              <h3 className="mt-5 text-sm font-medium">Arrivals by day</h3>
              <ul className="mt-2 space-y-1 text-sm">
                {stats.by_day.map((d) => (
                  <li key={d.day} className="flex justify-between">
                    <span>{dayLabel(d.day)}</span>
                    <span className="tabular-nums">{d.checked_in}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
          {stats.by_session.length > 0 && (
            <>
              <h3 className="mt-5 text-sm font-medium">Session attendance</h3>
              <ul className="mt-2 space-y-1 text-sm">
                {stats.by_session.map((s) => (
                  <li key={s.key} className="flex justify-between gap-3">
                    <span className="truncate">{s.label}</span>
                    <span className="tabular-nums">{s.checked_in}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </Card>
      </div>

      <section>
        <h2 className="mb-3 text-lg font-semibold">Latest scans</h2>
        <Table>
          <thead>
            <tr>
              <Th>Time</Th>
              <Th>Attendee</Th>
              <Th>Result</Th>
              <Th>Desk</Th>
              <Th>
                <span className="sr-only">Actions</span>
              </Th>
            </tr>
          </thead>
          <tbody>
            {stats.recent.map((s) => (
              <tr key={s.id}>
                <Td className="whitespace-nowrap tabular-nums">{formatTime(s.scanned_at)}</Td>
                <Td>
                  {s.attendee_name ?? <span className="font-mono text-xs">{s.code ?? "—"}</span>}
                  {s.ticket_type && <span className="block text-xs text-fg-muted">{s.ticket_type}</span>}
                </Td>
                <Td>
                  {s.undone ? (
                    <Badge>Undone</Badge>
                  ) : s.result === "accepted" ? (
                    <Badge tone="success">{s.override ? "Admitted (override)" : "Checked in"}</Badge>
                  ) : s.result === "duplicate" ? (
                    <Badge tone="warning">Already in</Badge>
                  ) : (
                    <Badge tone="danger">{REASONS[s.reason ?? ""] ?? "Rejected"}</Badge>
                  )}
                </Td>
                <Td className="text-sm">
                  {s.desk}
                  {s.scanned_by && <span className="block text-xs text-fg-muted">{s.scanned_by}</span>}
                </Td>
                <Td className="text-right">
                  {canManage && s.result === "accepted" && !s.undone && (
                    <Button size="sm" variant="ghost" onClick={() => void undo(s)}>
                      Undo
                    </Button>
                  )}
                </Td>
              </tr>
            ))}
            {stats.recent.length === 0 && (
              <tr>
                <Td colSpan={5} className="text-center text-fg-muted">
                  No scans yet.
                </Td>
              </tr>
            )}
          </tbody>
        </Table>
      </section>
    </div>
  );
}
