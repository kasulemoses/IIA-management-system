/**
 * Offline check-in, decided on the device.
 *
 * A desk keeps the event manifest (attendees, ticket codes, check-ins so far)
 * and a queue of scans not yet sent. Each scan is decided here at once with
 * the same rules as the server, then synced; the server's verdict replaces
 * the local one when it arrives. Everything is plain data so it can be saved
 * to localStorage and unit-tested.
 */
import type {
  CheckInManifest,
  CheckInMethod,
  CheckInRecord,
  CheckInResult,
  ManifestAttendee,
  RejectReason,
  ScanPayload,
  ScanResult,
  SyncResponse,
} from "@/lib/api/types";
import { kampalaDayKey } from "@/lib/format";

const CODE = /^[A-HJ-NP-Z2-9]{10}$/;

/** Same rules as the API: bare code, "ABCDE-FGHJK", or the ticket URL from the QR. */
export function normaliseCode(raw: string): string | null {
  let text = raw.trim().replace(/\/+$/, "");
  if (text.includes("/")) text = text.slice(text.lastIndexOf("/") + 1);
  text = text.replace(/[\s-]/g, "").toUpperCase();
  return CODE.test(text) ? text : null;
}

export interface Verdict {
  result: CheckInResult;
  reason: RejectReason | null;
  message: string;
  attendeeId: string | null;
  override: boolean;
}

export interface DeskScan {
  payload: ScanPayload;
  local: Verdict;
  server: ScanResult | null;
}

export interface DeskState {
  manifest: CheckInManifest;
  /** Active check-ins by id: from the server, plus this desk's provisional ones. */
  checkins: Record<string, CheckInRecord>;
  queue: string[]; // ids of scans waiting to be sent
  scans: DeskScan[]; // newest first, capped
  cursor: string;
  lastSyncAt: string | null;
}

const KEEP_SCANS = 200;

const MESSAGES: Record<RejectReason, string> = {
  unknown_ticket: "Ticket not recognised. Check the code or search by name.",
  other_event: "This ticket is for a different event.",
  cancelled: "This registration was cancelled. Send to the help desk.",
  payment_pending: "Payment not received yet. Send to the help desk.",
  not_event_day: "The event is not on today.",
  unknown_session: "That session is not part of this event.",
};

export function fromManifest(manifest: CheckInManifest, previous?: DeskState | null): DeskState {
  const checkins: Record<string, CheckInRecord> = {};
  for (const c of manifest.checkins) checkins[c.id] = c;
  // Keep this desk's unsent check-ins: the server hasn't seen them yet.
  const queue = previous?.queue ?? [];
  for (const id of queue) {
    const pending = previous?.checkins[id];
    if (pending) checkins[id] = pending;
  }
  return {
    manifest,
    checkins,
    queue,
    scans: previous?.scans ?? [],
    cursor: manifest.cursor,
    lastSyncAt: manifest.generated_at,
  };
}

export function attendeeIndex(manifest: CheckInManifest) {
  const byCode = new Map<string, ManifestAttendee>();
  const byId = new Map<string, ManifestAttendee>();
  for (const a of manifest.attendees) {
    byCode.set(a.code, a);
    byId.set(a.id, a);
  }
  return { byCode, byId };
}

export function activeFor(
  state: DeskState,
  attendeeId: string,
  day: string,
  sessionId: string | null,
): CheckInRecord | undefined {
  return Object.values(state.checkins).find(
    (c) => c.active && c.attendee_id === attendeeId && c.day === day && c.session_id === sessionId,
  );
}

export interface ScanInput {
  id: string;
  at: Date;
  desk: string;
  method: CheckInMethod;
  sessionId: string | null;
  code?: string;
  attendeeId?: string;
  override?: boolean;
}

function verdict(result: CheckInResult, reason: RejectReason | null, message: string, attendeeId: string | null, override = false): Verdict {
  return { result, reason, message, attendeeId, override };
}

export function decide(state: DeskState, input: ScanInput, attendee: ManifestAttendee | undefined, day: string): Verdict {
  const m = state.manifest;
  if (!attendee) {
    return verdict("rejected", "unknown_ticket", MESSAGES.unknown_ticket, null);
  }
  if (input.sessionId && !m.sessions.some((s) => s.id === input.sessionId)) {
    return verdict("rejected", "unknown_session", MESSAGES.unknown_session, attendee.id);
  }
  if (!m.days.includes(day)) return verdict("rejected", "not_event_day", MESSAGES.not_event_day, attendee.id);
  if (attendee.status === "cancelled") return verdict("rejected", "cancelled", MESSAGES.cancelled, attendee.id);
  let override = false;
  if (attendee.status === "pending_payment") {
    if (!(input.override && m.can_override)) {
      return verdict("rejected", "payment_pending", MESSAGES.payment_pending, attendee.id);
    }
    override = true;
  }
  const first = activeFor(state, attendee.id, day, input.sessionId);
  if (first) {
    const at = new Date(first.scanned_at).toLocaleTimeString("en-GB", {
      timeZone: "Africa/Kampala",
      hour: "2-digit",
      minute: "2-digit",
    });
    return verdict("duplicate", null, `Already checked in at ${at} (${first.desk}).`, attendee.id);
  }
  const welcome = `Welcome, ${attendee.name}.${override ? " (admitted by override)" : ""}`;
  return verdict("accepted", null, welcome, attendee.id, override);
}

/** Decide a scan, record it locally and queue it for the server. */
export function applyScan(state: DeskState, input: ScanInput): { state: DeskState; scan: DeskScan } {
  const { byCode, byId } = attendeeIndex(state.manifest);
  const code = input.code !== undefined ? normaliseCode(input.code) : null;
  const attendee = input.attendeeId ? byId.get(input.attendeeId) : code ? byCode.get(code) : undefined;
  const day = kampalaDayKey(input.at.toISOString());
  const local = decide(state, input, attendee, day);
  const payload: ScanPayload = {
    id: input.id,
    code: input.attendeeId ? null : (input.code ?? null),
    attendee_id: input.attendeeId ?? null,
    session_id: input.sessionId,
    scanned_at: input.at.toISOString(),
    desk: input.desk,
    method: input.method,
    override: Boolean(input.override),
  };
  const checkins = { ...state.checkins };
  if (local.result === "accepted" && attendee) {
    checkins[input.id] = {
      id: input.id,
      attendee_id: attendee.id,
      day,
      session_id: input.sessionId,
      scanned_at: payload.scanned_at,
      desk: input.desk,
      active: true,
    };
  }
  const scan: DeskScan = { payload, local, server: null };
  const queue = [...state.queue, input.id];
  return { scan, state: { ...state, checkins, queue, scans: trimScans([scan, ...state.scans], queue) } };
}

/** Keep the latest scans for the history list, but never drop one that is still unsent. */
function trimScans(scans: DeskScan[], queue: string[]): DeskScan[] {
  const queued = new Set(queue);
  return scans.filter((s, i) => i < KEEP_SCANS || queued.has(s.payload.id));
}

/** Queued scans, oldest first (the order they were made). */
export function pendingPayloads(state: DeskState): ScanPayload[] {
  const byId = new Map(state.scans.map((s) => [s.payload.id, s.payload]));
  return state.queue.flatMap((id) => {
    const payload = byId.get(id);
    return payload ? [payload] : [];
  });
}

/** Apply the server's verdicts and other desks' check-ins. */
export function applySync(state: DeskState, sent: string[], response: SyncResponse, at: Date): DeskState {
  const checkins = { ...state.checkins };
  const results = new Map(response.results.map((r) => [r.id, r]));
  for (const r of response.results) {
    if (r.result === "accepted" && r.attendee_id) {
      checkins[r.id] = {
        id: r.id,
        attendee_id: r.attendee_id,
        day: r.day,
        session_id: r.session_id,
        scanned_at: r.scanned_at,
        desk: r.desk,
        active: true,
      };
    } else {
      delete checkins[r.id]; // the server overruled a provisional check-in
    }
  }
  for (const c of response.checkins) {
    if (c.active) checkins[c.id] = c;
    else delete checkins[c.id];
  }
  const done = new Set(sent.filter((id) => results.has(id)));
  return {
    ...state,
    checkins,
    queue: state.queue.filter((id) => !done.has(id)),
    scans: state.scans.map((s) => (results.has(s.payload.id) ? { ...s, server: results.get(s.payload.id)! } : s)),
    cursor: response.cursor,
    lastSyncAt: at.toISOString(),
  };
}

/** The verdict to show: the server's once known, otherwise the desk's own. */
export function shownVerdict(scan: DeskScan): Verdict {
  if (!scan.server) return scan.local;
  const s = scan.server;
  return { result: s.result, reason: s.reason, message: s.message, attendeeId: s.attendee_id, override: s.override };
}

export function countCheckedIn(state: DeskState, day: string, sessionId: string | null): number {
  const seen = new Set<string>();
  for (const c of Object.values(state.checkins)) {
    if (c.active && c.day === day && c.session_id === sessionId) seen.add(c.attendee_id);
  }
  return seen.size;
}

/** Paid in-person attendees, plus anyone unpaid who was admitted by override (as the server counts). */
export function countExpected(state: DeskState, day: string, sessionId: string | null): number {
  const admitted = new Set(
    Object.values(state.checkins)
      .filter((c) => c.active && c.day === day && c.session_id === sessionId)
      .map((c) => c.attendee_id),
  );
  return state.manifest.attendees.filter(
    (a) => (a.status === "confirmed" && !a.online_only) || (a.status !== "confirmed" && admitted.has(a.id)),
  ).length;
}

export function searchAttendees(manifest: CheckInManifest, query: string, limit = 25): ManifestAttendee[] {
  const q = query.trim().toLowerCase();
  if (q.length < 2) return [];
  const code = normaliseCode(query);
  return manifest.attendees
    .filter(
      (a) =>
        (code && a.code === code) ||
        a.name.toLowerCase().includes(q) ||
        (a.organisation ?? "").toLowerCase().includes(q) ||
        (a.email ?? "").toLowerCase().includes(q) ||
        a.reference.toLowerCase().includes(q) ||
        a.code.toLowerCase().startsWith(q.replace(/[\s-]/g, "")),
    )
    .slice(0, limit);
}
