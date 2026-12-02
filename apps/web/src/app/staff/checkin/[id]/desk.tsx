"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/field";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { CheckInManifest, ManifestAttendee, SyncResponse } from "@/lib/api/types";
import {
  activeFor,
  applyScan,
  applySync,
  countCheckedIn,
  countExpected,
  type DeskScan,
  type DeskState,
  fromManifest,
  pendingPayloads,
  searchAttendees,
  shownVerdict,
  type ScanInput,
  type Verdict,
} from "@/lib/checkin/engine";
import { loadDesk, loadDeskName, saveDesk, saveDeskName } from "@/lib/checkin/storage";
import { cn } from "@/lib/cn";
import { errorMessage } from "@/lib/errors";
import { formatDayLong, formatTime, kampalaDayKey } from "@/lib/format";

import { CameraScanner } from "./camera";
import { feedback } from "./feedback";

const SYNC_EVERY_MS = 5_000;
const IDLE_SYNC_MS = 15_000; // pick up other desks' check-ins even when this desk is quiet
const MANIFEST_EVERY_MS = 5 * 60_000; // new registrations, undone check-ins
const SYNC_BATCH = 200;

type Tab = "scan" | "search";

const TONE: Record<Verdict["result"], string> = {
  accepted: "border-success-600 bg-success-50 text-success-700",
  duplicate: "border-warning-600 bg-warning-50 text-warning-700",
  rejected: "border-danger-600 bg-danger-50 text-danger-700",
};
const HEADLINE: Record<Verdict["result"], string> = {
  accepted: "Checked in",
  duplicate: "Already checked in",
  rejected: "Not admitted",
};

function newId(): string {
  return crypto.randomUUID();
}

export function CheckInDesk({ eventId }: { eventId: string }) {
  const [state, setState] = useState<DeskState | null>(null);
  const stateRef = useRef<DeskState | null>(null);
  const [loading, setLoading] = useState(true);
  const [online, setOnline] = useState(true);
  const [problem, setProblem] = useState<string | null>(null);
  const [desk, setDesk] = useState("");
  const [deskDraft, setDeskDraft] = useState("");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("scan");
  const [code, setCode] = useState("");
  const [query, setQuery] = useState("");
  const [lastId, setLastId] = useState<string | null>(null);
  const syncing = useRef(false);
  const lastSyncTry = useRef(0);
  const codeInput = useRef<HTMLInputElement>(null);

  const update = useCallback(
    (next: (current: DeskState) => DeskState) => {
      const current = stateRef.current;
      if (!current) return;
      const value = next(current);
      stateRef.current = value;
      setState(value);
      saveDesk(eventId, value);
    },
    [eventId],
  );

  const replace = useCallback(
    (value: DeskState) => {
      stateRef.current = value;
      setState(value);
      saveDesk(eventId, value);
    },
    [eventId],
  );

  const handleFailure = useCallback((error: unknown) => {
    if (error instanceof ApiError) {
      setOnline(true);
      setProblem(
        error.status === 401 || error.status === 403
          ? "You've been signed out. Sign in again to sync; scans are kept on this device."
          : errorMessage(error),
      );
    } else {
      setOnline(false);
    }
  }, []);

  const refreshManifest = useCallback(async () => {
    try {
      const manifest = await apiFetch<CheckInManifest>(`/events/${eventId}/checkin/manifest`);
      replace(fromManifest(manifest, stateRef.current));
      setOnline(true);
      setProblem(null);
    } catch (error) {
      handleFailure(error);
    }
  }, [eventId, replace, handleFailure]);

  const sync = useCallback(async () => {
    const current = stateRef.current;
    if (!current || syncing.current) return;
    syncing.current = true;
    lastSyncTry.current = Date.now();
    const scans = pendingPayloads(current).slice(0, SYNC_BATCH);
    try {
      const response = await apiFetch<SyncResponse>(`/events/${eventId}/checkin/sync`, {
        method: "POST",
        json: { scans, since: current.cursor },
      });
      update((s) => applySync(s, scans.map((p) => p.id), response, new Date()));
      setOnline(true);
      setProblem(null);
    } catch (error) {
      handleFailure(error);
    } finally {
      syncing.current = false;
    }
  }, [eventId, update, handleFailure]);

  // Start: saved desk state first (works offline), then a fresh list if we can get one.
  // (Deferred a tick: localStorage only exists in the browser, after hydration.)
  useEffect(() => {
    const start = window.setTimeout(() => {
      const saved = loadDesk(eventId);
      if (saved) {
        stateRef.current = saved;
        setState(saved);
      }
      const name = loadDeskName();
      setDesk(name);
      setDeskDraft(name);
      void refreshManifest().finally(() => setLoading(false));
    }, 0);
    return () => window.clearTimeout(start);
  }, [eventId, refreshManifest]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      const s = stateRef.current;
      if (!s) return;
      if (s.queue.length > 0 || Date.now() - lastSyncTry.current > IDLE_SYNC_MS) void sync();
      if (s.lastSyncAt && Date.now() - new Date(s.manifest.generated_at).getTime() > MANIFEST_EVERY_MS) {
        void refreshManifest();
      }
    }, SYNC_EVERY_MS);
    const back = () => void sync();
    window.addEventListener("online", back);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("online", back);
    };
  }, [sync, refreshManifest]);

  const scan = useCallback(
    (input: Omit<ScanInput, "id" | "at" | "desk" | "sessionId">) => {
      if (!stateRef.current || !desk) return;
      const id = newId();
      update((s) => applyScan(s, { ...input, id, at: new Date(), desk, sessionId }).state);
      setLastId(id);
      const made = stateRef.current?.scans.find((x) => x.payload.id === id);
      if (made) feedback(made.local.result);
      void sync();
    },
    [desk, sessionId, update, sync],
  );

  const today = kampalaDayKey(new Date().toISOString());
  const last = useMemo(() => state?.scans.find((s) => s.payload.id === lastId) ?? null, [state, lastId]);
  const results = useMemo(() => (state ? searchAttendees(state.manifest, query) : []), [state, query]);

  if (!state) {
    return loading ? (
      <p className="text-sm text-fg-muted">Loading the attendee list…</p>
    ) : (
      <Alert tone="danger">
        {problem ?? "Can't download the attendee list. Connect to the internet once to set up this desk."}
      </Alert>
    );
  }

  const m = state.manifest;
  const isEventDay = m.days.includes(today);
  const checkedIn = countCheckedIn(state, today, sessionId);
  const expected = countExpected(state, today, sessionId);
  const typeName = new Map(m.ticket_types.map((t) => [t.id, t.name]));
  const people = new Map(m.attendees.map((a) => [a.id, a]));
  const who: Who = (id) => {
    const a = id ? people.get(id) : undefined;
    return a ? { name: a.name, detail: [typeName.get(a.ticket_type_id), a.organisation].filter(Boolean).join(" · ") } : null;
  };

  if (!desk) {
    return (
      <Card className="mx-auto max-w-md">
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            const name = deskDraft.trim().slice(0, 60);
            if (!name) return;
            saveDeskName(name);
            setDesk(name);
          }}
        >
          <label htmlFor="desk" className="block font-medium">
            Name this desk
          </label>
          <p className="text-sm text-fg-muted">Shown on each check-in, e.g. &ldquo;Main entrance 1&rdquo;.</p>
          <Input id="desk" value={deskDraft} onChange={(e) => setDeskDraft(e.target.value)} autoFocus maxLength={60} />
          <Button type="submit" className="w-full">
            Start checking in
          </Button>
        </form>
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm">
            <Link href="/staff/checkin" className="text-brand-700 hover:underline">
              ← Events
            </Link>
          </p>
          <h1 className="truncate text-xl font-semibold text-brand-800">{m.title}</h1>
          <p className="text-sm text-fg-muted">
            {desk}{" "}
            <button
              type="button"
              className="text-brand-700 hover:underline"
              onClick={() => {
                setDeskDraft(desk);
                setDesk("");
              }}
            >
              (change)
            </button>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <Badge tone={online ? "success" : "warning"}>{online ? "Online" : "Offline: scans saved on this device"}</Badge>
          {state.queue.length > 0 && <Badge tone="warning">{state.queue.length} to sync</Badge>}
          <span className="text-fg-muted">
            List updated {formatTime(m.generated_at)}
            {state.lastSyncAt && ` · synced ${formatTime(state.lastSyncAt)}`}
          </span>
          <Button size="sm" variant="secondary" onClick={() => void refreshManifest()}>
            Refresh list
          </Button>
        </div>
      </div>

      {problem && <Alert tone="danger">{problem}</Alert>}
      {!isEventDay && (
        <Alert tone="warning">
          The event isn&apos;t on today ({m.days.map((d) => formatDayLong(`${d}T12:00:00+03:00`)).join(", ")}), so scans
          will be turned away.
        </Alert>
      )}

      {/* Phones: verdict, controls, history. Wide screens: controls left, verdict and history right. */}
      <div className="grid gap-4 lg:grid-cols-2 lg:items-start">
        <div className="lg:col-start-2 lg:row-start-1">
          {last ? <ResultCard scan={last} who={who} /> : <ReadyCard />}
        </div>
        <div className="lg:col-start-1 lg:row-span-2 lg:row-start-1">
          <Card className="space-y-3 p-4">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div>
                <label htmlFor="mode" className="text-xs text-fg-muted">
                  Checking in for
                </label>
                <Select
                  id="mode"
                  value={sessionId ?? ""}
                  onChange={(e) => setSessionId(e.target.value || null)}
                  className="mt-1 min-w-56"
                >
                  <option value="">Arrival today</option>
                  {m.sessions
                    .filter((s) => kampalaDayKey(s.starts_at) === today)
                    .map((s) => (
                      <option key={s.id} value={s.id}>
                        {formatTime(s.starts_at)} {s.title}
                      </option>
                    ))}
                </Select>
              </div>
              <p className="text-right">
                <span className="block text-3xl font-semibold text-brand-800">
                  {checkedIn}
                  <span className="text-lg text-fg-muted"> / {expected}</span>
                </span>
                <span className="text-xs text-fg-muted">checked in</span>
              </p>
            </div>
            <div role="tablist" className="flex gap-1 rounded-lg bg-surface-muted p-1">
              {(["scan", "search"] as const).map((t) => (
                <button
                  key={t}
                  type="button"
                  role="tab"
                  aria-selected={tab === t}
                  onClick={() => setTab(t)}
                  className={cn(
                    "flex-1 rounded-md px-3 py-2 text-sm font-medium",
                    tab === t ? "bg-surface text-fg shadow-xs" : "text-fg-muted",
                  )}
                >
                  {t === "scan" ? "Scan ticket" : "Find by name"}
                </button>
              ))}
            </div>

            {tab === "scan" ? (
              <div className="space-y-3">
                <CameraScanner onCode={(text) => scan({ code: text, method: "scan" })} />
                <form
                  className="flex gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (!code.trim()) return;
                    // Handheld scanners type the QR text and press Enter.
                    scan({ code, method: code.includes("/") ? "scan" : "manual" });
                    setCode("");
                    codeInput.current?.focus();
                  }}
                >
                  <Input
                    ref={codeInput}
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    placeholder="Ticket code, e.g. ABCDE-FGHJK"
                    aria-label="Ticket code"
                    autoComplete="off"
                    autoCapitalize="characters"
                    spellCheck={false}
                  />
                  <Button type="submit" variant="secondary">
                    Check
                  </Button>
                </form>
              </div>
            ) : (
              <div className="space-y-2">
                <Input
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Name, organisation, email or booking"
                  aria-label="Search attendees"
                  autoFocus
                />
                {query.trim().length >= 2 && results.length === 0 && (
                  <p className="text-sm text-fg-muted">No one found. Try another spelling, or refresh the list.</p>
                )}
                <ul className="divide-y divide-border">
                  {results.map((a) => (
                    <SearchRow
                      key={a.id}
                      attendee={a}
                      ticketType={typeName.get(a.ticket_type_id) ?? ""}
                      state={state}
                      day={today}
                      sessionId={sessionId}
                      canOverride={m.can_override}
                      onCheckIn={(override) => {
                        scan({ attendeeId: a.id, method: "search", override });
                        setQuery("");
                      }}
                    />
                  ))}
                </ul>
              </div>
            )}
          </Card>
        </div>

        <div className="lg:col-start-2">
          <RecentScans scans={state.scans.slice(0, 8)} queue={state.queue} who={who} />
        </div>
      </div>
    </div>
  );
}

function ReadyCard() {
  return (
    <div className="flex min-h-40 items-center justify-center rounded-card border-2 border-dashed border-border p-6 text-center text-fg-muted">
      Ready. Scan a ticket QR code, type a code, or find someone by name.
    </div>
  );
}

type Who = (attendeeId: string | null) => { name: string; detail: string } | null;

function ResultCard({ scan, who }: { scan: DeskScan; who: Who }) {
  const v = shownVerdict(scan);
  const person = who(v.attendeeId);
  return (
    <div role="status" aria-live="assertive" className={cn("rounded-card border-2 p-6", TONE[v.result])}>
      <p className="text-sm font-semibold uppercase tracking-wide">{HEADLINE[v.result]}</p>
      {person && <p className="mt-2 text-2xl font-semibold text-fg">{person.name}</p>}
      {person?.detail && <p className="text-sm text-fg-muted">{person.detail}</p>}
      <p className={cn("mt-2 font-medium", person ? "text-base" : "text-2xl text-fg")}>{v.message}</p>
      <p className="mt-3 text-xs text-fg-muted">
        {scan.server ? "Confirmed by the server." : "Decided on this device; it will sync when online."}
      </p>
    </div>
  );
}

function RecentScans({ scans, queue, who }: { scans: DeskScan[]; queue: string[]; who: Who }) {
  if (scans.length === 0) return null;
  const waiting = new Set(queue);
  return (
    <Card className="p-4">
      <h2 className="mb-2 text-sm font-medium text-fg-muted">This desk&apos;s recent scans</h2>
      <ul className="space-y-1.5 text-sm">
        {scans.map((s) => {
          const v = shownVerdict(s);
          return (
            <li key={s.payload.id} className="flex items-center justify-between gap-2">
              <span className="min-w-0 truncate">
                <span
                  className={cn(
                    "mr-2 inline-block size-2 rounded-full",
                    v.result === "accepted" ? "bg-success-600" : v.result === "duplicate" ? "bg-warning-600" : "bg-danger-600",
                  )}
                  aria-hidden
                />
                {who(v.attendeeId)?.name ?? v.message}
              </span>
              <span className="shrink-0 text-xs text-fg-muted">
                {formatTime(s.payload.scanned_at)} {waiting.has(s.payload.id) ? "· waiting to sync" : ""}
              </span>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

function SearchRow({
  attendee: a,
  ticketType,
  state,
  day,
  sessionId,
  canOverride,
  onCheckIn,
}: {
  attendee: ManifestAttendee;
  ticketType: string;
  state: DeskState;
  day: string;
  sessionId: string | null;
  canOverride: boolean;
  onCheckIn: (override: boolean) => void;
}) {
  const { confirm } = useConfirm();
  const done = activeFor(state, a.id, day, sessionId);
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 py-2.5">
      <div className="min-w-0">
        <p className="font-medium">{a.name}</p>
        <p className="text-xs text-fg-muted">
          {[ticketType, a.organisation, a.reference].filter(Boolean).join(" · ")}
        </p>
      </div>
      <div className="flex items-center gap-2">
        {done ? (
          <Badge tone="success">
            In at {formatTime(done.scanned_at)} ({done.desk})
          </Badge>
        ) : a.status === "cancelled" ? (
          <Badge tone="danger">Cancelled</Badge>
        ) : a.status === "pending_payment" ? (
          canOverride ? (
            <Button
              size="sm"
              variant="secondary"
              onClick={async () => {
                const ok = await confirm({
                  title: `Admit ${a.name} without payment?`,
                  message: "This ticket is not paid. Admitting is recorded with your name.",
                  confirmLabel: "Admit anyway",
                  tone: "danger",
                });
                if (ok) onCheckIn(true);
              }}
            >
              Unpaid: admit anyway
            </Button>
          ) : (
            <Badge tone="warning">Unpaid: help desk</Badge>
          )
        ) : (
          <Button size="sm" onClick={() => onCheckIn(false)}>
            Check in
          </Button>
        )}
      </div>
    </li>
  );
}
