import type { SupportCategory, SupportStatus } from "@/lib/api/types";

export const CATEGORY_LABELS: Record<SupportCategory, string> = {
  membership: "Membership",
  billing: "Invoices & payments",
  events: "Events & tickets",
  cpd: "CPD & certificates",
  account: "My account / login",
  other: "Something else",
};

export const SUPPORT_STATUS: Record<SupportStatus, { label: string; tone: "warning" | "brand" | "neutral" }> = {
  open: { label: "Waiting for IIA", tone: "warning" },
  answered: { label: "Answered", tone: "brand" },
  closed: { label: "Closed", tone: "neutral" },
};
