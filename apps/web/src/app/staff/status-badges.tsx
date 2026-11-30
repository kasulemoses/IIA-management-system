import { Badge } from "@/components/ui/badge";
import type { ApprovalStatus, GrantStatus, StaffUser } from "@/lib/api/types";

export function StaffStatusBadge({ user }: { user: StaffUser }) {
  if (!user.is_active) return <Badge tone="danger">Deactivated</Badge>;
  if (user.invitation_pending) return <Badge tone="warning">Invited</Badge>;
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
