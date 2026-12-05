/** IIA Uganda operates in East Africa Time (UTC+3, no daylight saving). */
export const TIME_ZONE = "Africa/Kampala";
const EAT_OFFSET = "+03:00";

const dateTime = new Intl.DateTimeFormat("en-GB", {
  timeZone: TIME_ZONE,
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

const dateOnly = new Intl.DateTimeFormat("en-GB", {
  timeZone: TIME_ZONE,
  day: "numeric",
  month: "short",
  year: "numeric",
});

export function formatDateTime(iso: string | null | undefined): string {
  return iso ? dateTime.format(new Date(iso)) : "—";
}

export function formatDate(iso: string | null | undefined): string {
  return iso ? dateOnly.format(new Date(iso)) : "—";
}

/** Value from <input type="datetime-local"> (Kampala time) → ISO 8601 with offset. */
export function kampalaLocalToIso(local: string): string {
  return `${local.length === 16 ? `${local}:00` : local}${EAT_OFFSET}`;
}

export function humanizeAction(action: string): string {
  const label = action.split(".").slice(1).join(" ").replaceAll("_", " ");
  return label.charAt(0).toUpperCase() + label.slice(1);
}

const timeOnly = new Intl.DateTimeFormat("en-GB", { timeZone: TIME_ZONE, hour: "2-digit", minute: "2-digit" });
const dayLong = new Intl.DateTimeFormat("en-GB", {
  timeZone: TIME_ZONE,
  weekday: "long",
  day: "numeric",
  month: "long",
  year: "numeric",
});

export function formatTime(iso: string): string {
  return timeOnly.format(new Date(iso));
}

export function formatDayLong(iso: string): string {
  return dayLong.format(new Date(iso));
}

/** "Tue 5 – Thu 7 May 2027" style range in Kampala time. */
export function formatDateRange(startIso: string, endIso: string): string {
  const a = new Date(startIso);
  const b = new Date(endIso);
  const day = (d: Date, opts: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat("en-GB", { timeZone: TIME_ZONE, ...opts }).format(d);
  const sameDay = day(a, { dateStyle: "short" }) === day(b, { dateStyle: "short" });
  if (sameDay) return `${day(a, { weekday: "short", day: "numeric", month: "long", year: "numeric" })}, ${formatTime(startIso)}–${formatTime(endIso)}`;
  return `${day(a, { weekday: "short", day: "numeric", month: "short" })} – ${day(b, { weekday: "short", day: "numeric", month: "short", year: "numeric" })}`;
}

/** ISO instant → value for <input type="datetime-local"> in Kampala time. */
export function isoToKampalaLocal(iso: string | null | undefined): string {
  if (!iso) return "";
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: TIME_ZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(iso));
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  return `${get("year")}-${get("month")}-${get("day")}T${get("hour")}:${get("minute")}`;
}

/** Kampala calendar day key, for grouping a programme by day. */
export function kampalaDayKey(iso: string): string {
  return isoToKampalaLocal(iso).slice(0, 10);
}

/** "just now", "5 min ago", "3 h ago", "yesterday", then the date. */
export function formatAgo(iso: string, now: number = Date.now()): string {
  const minutes = Math.round((now - new Date(iso).getTime()) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  if (hours < 48) return "yesterday";
  return formatDate(iso);
}
