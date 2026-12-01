import type { ApplicationStatus } from "@/lib/api/types";

export const APPLICATION_STATUS: Record<
  ApplicationStatus,
  { label: string; tone: "neutral" | "brand" | "success" | "warning" | "danger" }
> = {
  draft: { label: "Draft", tone: "neutral" },
  submitted: { label: "To review", tone: "brand" },
  returned: { label: "With applicant", tone: "warning" },
  approved: { label: "Approved", tone: "success" },
  rejected: { label: "Rejected", tone: "danger" },
  withdrawn: { label: "Withdrawn", tone: "neutral" },
};
