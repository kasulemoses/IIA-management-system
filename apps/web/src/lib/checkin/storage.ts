import type { DeskState } from "./engine";

/**
 * Desk state lives in localStorage so a desk keeps working, and keeps its
 * unsent scans, through a reload or a dropped connection. One key per event.
 */
const STATE_KEY = (eventId: string) => `iia-checkin:${eventId}`;
const DESK_KEY = "iia-checkin-desk";
const VERSION = 1;

export function loadDesk(eventId: string): DeskState | null {
  try {
    const raw = window.localStorage.getItem(STATE_KEY(eventId));
    if (!raw) return null;
    const parsed = JSON.parse(raw) as { v: number; state: DeskState };
    return parsed.v === VERSION ? parsed.state : null;
  } catch {
    return null;
  }
}

export function saveDesk(eventId: string, state: DeskState): boolean {
  try {
    window.localStorage.setItem(STATE_KEY(eventId), JSON.stringify({ v: VERSION, state }));
    return true;
  } catch {
    return false; // storage full or blocked: keep working in memory
  }
}

export function loadDeskName(): string {
  try {
    return window.localStorage.getItem(DESK_KEY) ?? "";
  } catch {
    return "";
  }
}

export function saveDeskName(name: string): void {
  try {
    window.localStorage.setItem(DESK_KEY, name);
  } catch {
    // ignore
  }
}
