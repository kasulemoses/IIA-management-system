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
