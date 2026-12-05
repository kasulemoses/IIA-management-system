import type { MessageStatus } from "@/lib/api/types";

export const STATUS: Record<MessageStatus, { label: string; tone: "neutral" | "brand" | "success" | "danger" }> = {
  queued: { label: "Waiting", tone: "brand" },
  sent: { label: "Sent", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

/** Plain names for message categories (prefix match, longest first). */
const CATEGORIES: [string, string][] = [
  ["renewal.reminder", "Renewal reminder"],
  ["event.reminder", "Event reminder"],
  ["event.payment_reminder", "Event payment reminder"],
  ["event.certificate", "Attendance certificate"],
  ["event.", "Event"],
  ["member.birthday", "Birthday greeting"],
  ["cpd.", "CPD reminder"],
  ["announcement", "Announcement"],
  ["billing.invoice", "Invoice"],
  ["billing.receipt", "Receipt"],
  ["billing.", "Billing"],
  ["auth.", "Password reset"],
  ["staff.", "Staff invitation"],
  ["portal.", "Member portal"],
  ["application.", "Membership application"],
  ["membership.", "Membership"],
  ["standing.letter", "Good-standing letter"],
  ["support.", "Support request"],
];

export function categoryLabel(category: string): string {
  for (const [prefix, label] of CATEGORIES) if (category.startsWith(prefix)) return label;
  return category === "general" ? "Other" : category;
}

export const CATEGORY_FILTERS = [
  { value: "", label: "All kinds" },
  { value: "renewal.", label: "Renewal reminders" },
  { value: "event.", label: "Events" },
  { value: "announcement", label: "Announcements" },
  { value: "billing.", label: "Invoices & receipts" },
  { value: "member.birthday", label: "Birthday greetings" },
  { value: "cpd.", label: "CPD reminders" },
  { value: "application.", label: "Applications" },
];
