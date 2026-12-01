import { describe, expect, it } from "vitest";

import type { CheckInManifest, SyncResponse } from "@/lib/api/types";
import { kampalaDayKey } from "@/lib/format";

import {
  applyScan,
  applySync,
  countCheckedIn,
  countExpected,
  fromManifest,
  normaliseCode,
  pendingPayloads,
  searchAttendees,
  shownVerdict,
} from "./engine";

const now = new Date();
const today = kampalaDayKey(now.toISOString());

function manifest(overrides: Partial<CheckInManifest> = {}): CheckInManifest {
  return {
    event_id: "e1",
    title: "Summit",
    starts_at: now.toISOString(),
    ends_at: now.toISOString(),
    venue_name: null,
    days: [today],
    sessions: [{ id: "s1", title: "Keynote", starts_at: now.toISOString(), ends_at: now.toISOString(), room: null }],
    ticket_types: [{ id: "t1", name: "Delegate" }],
    attendees: [
      { id: "a1", code: "ABCDEFGHJK", name: "Jane Nakato", organisation: "URA", email: "jane@example.com", ticket_type_id: "t1", status: "confirmed", reference: "REG-1", online_only: false },
      { id: "a2", code: "BCDEFGHJKL", name: "Unpaid Person", organisation: null, email: null, ticket_type_id: "t1", status: "pending_payment", reference: "REG-2", online_only: false },
      { id: "a3", code: "CDEFGHJKLM", name: "Gone Person", organisation: null, email: null, ticket_type_id: "t1", status: "cancelled", reference: "REG-3", online_only: false },
    ],
    checkins: [],
    can_override: false,
    generated_at: now.toISOString(),
    cursor: now.toISOString(),
    ...overrides,
  };
}

const base = { at: now, desk: "Desk 1", method: "scan" as const, sessionId: null };

describe("normaliseCode", () => {
  it("accepts codes, dashed codes and ticket URLs", () => {
    expect(normaliseCode("abcde-fghjk")).toBe("ABCDEFGHJK");
    expect(normaliseCode("https://iia.example.org/t/ABCDEFGHJK/")).toBe("ABCDEFGHJK");
    expect(normaliseCode("ABCDEFGHJ0")).toBeNull();
    expect(normaliseCode("")).toBeNull();
  });
});

describe("deciding scans offline", () => {
  it("admits once a day, then flags duplicates", () => {
    let state = fromManifest(manifest());
    const first = applyScan(state, { ...base, id: "x1", code: "https://x/t/ABCDEFGHJK" });
    expect(first.scan.local.result).toBe("accepted");
    expect(first.scan.local.message).toBe("Welcome, Jane Nakato.");
    state = first.state;
    expect(countCheckedIn(state, today, null)).toBe(1);

    const again = applyScan(state, { ...base, id: "x2", code: "ABCDE-FGHJK", desk: "Desk 2" });
    expect(again.scan.local.result).toBe("duplicate");
    expect(again.scan.local.message).toContain("Desk 1");

    const session = applyScan(again.state, { ...base, id: "x3", code: "ABCDEFGHJK", sessionId: "s1" });
    expect(session.scan.local.result).toBe("accepted"); // sessions are counted separately
    expect(pendingPayloads(session.state).map((p) => p.id)).toEqual(["x1", "x2", "x3"]);
  });

  it("turns away unknown, unpaid and cancelled tickets", () => {
    const state = fromManifest(manifest());
    expect(applyScan(state, { ...base, id: "1", code: "ZZZZZZZZZZ" }).scan.local.reason).toBe("unknown_ticket");
    expect(applyScan(state, { ...base, id: "2", code: "BCDEFGHJKL" }).scan.local.reason).toBe("payment_pending");
    expect(applyScan(state, { ...base, id: "3", code: "BCDEFGHJKL", override: true }).scan.local.reason).toBe(
      "payment_pending",
    );
    expect(applyScan(state, { ...base, id: "4", code: "CDEFGHJKLM" }).scan.local.reason).toBe("cancelled");
    expect(applyScan(state, { ...base, id: "5", code: "ABCDEFGHJK", sessionId: "nope" }).scan.local.reason).toBe(
      "unknown_session",
    );
    const tomorrow = new Date(now.getTime() + 2 * 86_400_000);
    expect(applyScan(state, { ...base, id: "6", code: "ABCDEFGHJK", at: tomorrow }).scan.local.reason).toBe(
      "not_event_day",
    );
  });

  it("lets managers admit unpaid tickets", () => {
    const state = fromManifest(manifest({ can_override: true }));
    const out = applyScan(state, { ...base, id: "1", attendeeId: "a2", method: "search", override: true });
    expect(out.scan.local.result).toBe("accepted");
    expect(out.scan.local.override).toBe(true);
    expect(out.scan.payload.code).toBeNull();
  });
});

describe("syncing", () => {
  it("takes the server's verdict and other desks' check-ins", () => {
    const scanned = applyScan(fromManifest(manifest()), { ...base, id: "x1", code: "ABCDEFGHJK" });
    const response: SyncResponse = {
      results: [
        {
          id: "x1",
          result: "duplicate",
          reason: null,
          message: "Already checked in at 08:00 (Desk 9).",
          override: false,
          attendee_id: "a1",
          attendee_name: "Jane Nakato",
          organisation: null,
          ticket_type: "Delegate",
          day: today,
          session_id: null,
          scanned_at: now.toISOString(),
          desk: "Desk 1",
        },
      ],
      checkins: [
        { id: "other", attendee_id: "a1", day: today, session_id: null, scanned_at: now.toISOString(), desk: "Desk 9", active: true },
      ],
      cursor: "c2",
    };
    const synced = applySync(scanned.state, ["x1"], response, now);
    expect(synced.queue).toEqual([]);
    expect(synced.cursor).toBe("c2");
    expect(synced.checkins.x1).toBeUndefined(); // provisional check-in overruled
    expect(synced.checkins.other).toBeDefined();
    expect(shownVerdict(synced.scans[0]).result).toBe("duplicate");
    expect(countCheckedIn(synced, today, null)).toBe(1);
  });

  it("keeps unsent scans when the manifest is refreshed", () => {
    const scanned = applyScan(fromManifest(manifest()), { ...base, id: "x1", code: "ABCDEFGHJK" });
    const refreshed = fromManifest(manifest(), scanned.state);
    expect(refreshed.queue).toEqual(["x1"]);
    expect(countCheckedIn(refreshed, today, null)).toBe(1);
  });
});

describe("search and counts", () => {
  it("finds by name, organisation, booking and code", () => {
    const m = manifest();
    expect(searchAttendees(m, "nakato").map((a) => a.id)).toEqual(["a1"]);
    expect(searchAttendees(m, "ura").map((a) => a.id)).toEqual(["a1"]);
    expect(searchAttendees(m, "REG-2").map((a) => a.id)).toEqual(["a2"]);
    expect(searchAttendees(m, "abcde-fghjk").map((a) => a.id)).toEqual(["a1"]);
    expect(searchAttendees(m, "j")).toEqual([]);
    expect(countExpected(fromManifest(m), today, null)).toBe(1);
  });
});
