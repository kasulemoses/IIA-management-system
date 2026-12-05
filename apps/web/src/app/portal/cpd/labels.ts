import type { CertificateState, CpdSource, CpdStatus } from "@/lib/api/types";

export const ACTIVITY_TYPES: { value: string; label: string }[] = [
  { value: "conference", label: "Conference or seminar" },
  { value: "training", label: "Training course" },
  { value: "workshop", label: "Workshop" },
  { value: "webinar", label: "Webinar" },
  { value: "self_study", label: "Structured self-study" },
  { value: "teaching", label: "Teaching or presenting" },
  { value: "other", label: "Other" },
];

export function activityLabel(value: string): string {
  return ACTIVITY_TYPES.find((a) => a.value === value)?.label ?? value;
}

export const SOURCE_LABELS: Record<CpdSource, string> = {
  event: "IIA Uganda event",
  external: "Submitted",
  manual: "Added by staff",
};

export const CPD_STATUS: Record<CpdStatus, { label: string; tone: "success" | "warning" | "danger" }> = {
  approved: { label: "Approved", tone: "success" },
  pending: { label: "Waiting for review", tone: "warning" },
  rejected: { label: "Not accepted", tone: "danger" },
};

export const CERTIFICATE_STATE: Record<
  CertificateState,
  { label: string; tone: "success" | "warning" | "neutral" | "brand" }
> = {
  issued: { label: "Issued", tone: "success" },
  awaiting_event: { label: "After the event", tone: "neutral" },
  awaiting_payment: { label: "Not paid", tone: "warning" },
  clearance_requested: { label: "Clearance requested", tone: "brand" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

/** "8.0" -> "8", "1.5" -> "1.5". */
export function hours(value: string | number | null | undefined): string {
  return value === null || value === undefined ? "0" : String(Number(value));
}
