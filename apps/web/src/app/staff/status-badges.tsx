import { Badge } from "@/components/ui/badge";
import type { ApprovalStatus, GrantStatus, StaffUser } from "@/lib/api/types";

export function StaffStatusBadge({ user }: { user: StaffUser }) {
  if (!user.is_active) return <Badge tone="danger">Deactivated</Badge>;
  if (user.invitation_pending) return <Badge tone="warning">Invited</Badge>;
  if (user.locked_until) return <Badge tone="danger">Sign-in locked</Badge>;
  return <Badge tone="success">Active</Badge>;
}

const grantTones = {
  active: "success",
  scheduled: "brand",
  expired: "neutral",
  revoked: "danger",
} as const;

export function GrantStatusBadge({ status }: { status: GrantStatus }) {
  return <Badge tone={grantTones[status]}>{status.charAt(0).toUpperCase() + status.slice(1)}</Badge>;
}

const approvalTones = {
  pending: "warning",
  approved: "success",
  rejected: "danger",
  cancelled: "neutral",
} as const;

export function ApprovalStatusBadge({ status }: { status: ApprovalStatus }) {
  return (
    <Badge tone={approvalTones[status]}>{status.charAt(0).toUpperCase() + status.slice(1)}</Badge>
  );
}

const invoiceTones = {
  draft: "neutral",
  issued: "brand",
  partially_paid: "warning",
  paid: "success",
  void: "danger",
} as const;

const invoiceLabels = {
  draft: "Draft",
  issued: "Issued",
  partially_paid: "Part paid",
  paid: "Paid",
  void: "Void",
} as const;

export function InvoiceStatusBadge({
  status,
  overdue = false,
}: {
  status: keyof typeof invoiceTones;
  overdue?: boolean;
}) {
  if (overdue) return <Badge tone="danger">Overdue</Badge>;
  return <Badge tone={invoiceTones[status]}>{invoiceLabels[status]}</Badge>;
}

const paymentTones = {
  pending: "warning",
  confirmed: "success",
  rejected: "neutral",
  reversed: "danger",
} as const;

export function PaymentStatusBadge({ status }: { status: keyof typeof paymentTones }) {
  return (
    <Badge tone={paymentTones[status]}>
      {status === "pending" ? "Awaiting confirmation" : status.charAt(0).toUpperCase() + status.slice(1)}
    </Badge>
  );
}

const memberTones = {
  active: "success",
  grace: "warning",
  expired: "danger",
  lapsed: "danger",
  never_paid: "neutral",
  suspended: "warning",
  resigned: "neutral",
  deceased: "neutral",
} as const;

export function MemberStatusBadge({ status, label }: { status: keyof typeof memberTones; label: string }) {
  return <Badge tone={memberTones[status]}>{label}</Badge>;
}

const eventTones = { draft: "neutral", published: "success", closed: "warning", cancelled: "danger" } as const;
const eventLabels = { draft: "Draft", published: "Published", closed: "Registration closed", cancelled: "Cancelled" } as const;

export function EventStatusBadge({ status }: { status: keyof typeof eventTones }) {
  return <Badge tone={eventTones[status]}>{eventLabels[status]}</Badge>;
}

const registrationTones = { pending_payment: "warning", confirmed: "success", cancelled: "neutral" } as const;
const registrationLabels = { pending_payment: "Awaiting payment", confirmed: "Confirmed", cancelled: "Cancelled" } as const;

export function RegistrationStatusBadge({ status }: { status: keyof typeof registrationTones }) {
  return <Badge tone={registrationTones[status]}>{registrationLabels[status]}</Badge>;
}
