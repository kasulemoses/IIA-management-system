import type { Audience, EventMode } from "./api/types";

export const AUDIENCE_LABELS: Record<Audience, string> = {
  member: "IIA Uganda members",
  non_member: "Non-members",
  student: "Students",
  anyone: "Everyone",
  complimentary: "Complimentary (staff-issued)",
};

export const MODE_LABELS: Record<EventMode, string> = {
  in_person: "In person",
  online: "Online",
  hybrid: "In person & online",
};
