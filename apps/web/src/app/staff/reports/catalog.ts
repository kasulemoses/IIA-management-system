/** The reports staff can open, and what each needs. */
export interface ReportInfo {
  key: string;
  title: string;
  description: string;
  /** How the period is chosen. */
  period: "range" | "month" | "event" | "year" | "none";
  permission?: string;
}

export const REPORTS: ReportInfo[] = [
  {
    key: "monthly",
    title: "Monthly report",
    description: "One pack for a month: membership, applications, events and (with finance access) money in and owed.",
    period: "month",
  },
  {
    key: "membership",
    title: "Membership report",
    description: "Members by status and category, who joined, who renewed, and who left good standing.",
    period: "range",
  },
  {
    key: "finance",
    title: "Finance report",
    description: "Money received by type and method, invoices issued, and what is owed by age.",
    period: "range",
    permission: "reports.finance",
  },
  {
    key: "events",
    title: "Events report",
    description: "Every event in a period: confirmed attendees, check-ins and turnout.",
    period: "range",
  },
  {
    key: "event",
    title: "Event report",
    description: "One event in detail: tickets, attendance by day, attendee list and unpaid bookings.",
    period: "event",
  },
  {
    key: "cpd",
    title: "CPD compliance",
    description: "CPD hours of every member in good standing for a year, against the yearly target.",
    period: "year",
    permission: "members.read",
  },
  {
    key: "register",
    title: "Member register",
    description: "Every member with status, paid-up date and contact details, for export.",
    period: "none",
    permission: "members.read",
  },
];

export function reportInfo(key: string): ReportInfo | undefined {
  return REPORTS.find((r) => r.key === key);
}
