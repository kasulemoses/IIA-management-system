/** Types mirroring the API's response schemas. */

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface UserRef {
  id: string;
  full_name: string;
  email: string;
}

export interface RoleRef {
  key: string;
  name: string;
}

export type SessionState = "active" | "mfa_required" | "mfa_setup_required";

export interface Me {
  user: {
    id: string;
    email: string;
    full_name: string;
    user_type: "staff" | "member";
    mfa_enabled: boolean;
  };
  session_state: SessionState;
  permissions: string[];
  roles: RoleRef[];
  recovery_codes_left: number;
}

export interface MfaSetup {
  secret: string;
  otpauth_uri: string;
  qr_svg_data_uri: string;
}

export interface StaffUser {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  mfa_enabled: boolean;
  invitation_pending: boolean;
  last_login_at: string | null;
  created_at: string;
  roles: RoleRef[];
}

export interface Role {
  id: string;
  key: string;
  name: string;
  description: string;
  is_system: boolean;
  requires_approval: boolean;
  permissions: string[];
}

export type GrantStatus = "active" | "scheduled" | "expired" | "revoked";

export interface Grant {
  id: string;
  role: RoleRef;
  status: GrantStatus;
  valid_from: string;
  valid_until: string | null;
  reason: string | null;
  granted_by: UserRef | null;
  approval_request_id: string | null;
  created_at: string;
  revoked_at: string | null;
  revoked_by: UserRef | null;
  revoke_reason: string | null;
}

export type ApprovalStatus = "pending" | "approved" | "rejected" | "cancelled";

export interface Approval {
  id: string;
  action: string;
  status: ApprovalStatus;
  summary: string;
  payload: Record<string, unknown>;
  entity_type: string | null;
  entity_id: string | null;
  target_user: UserRef | null;
  requested_by: UserRef;
  requested_at: string;
  request_note: string | null;
  decided_by: UserRef | null;
  decided_at: string | null;
  decision_note: string | null;
  result: Record<string, unknown> | null;
}

export interface GrantResult {
  grant: Grant | null;
  approval: Approval | null;
}

export interface StaffInviteResult {
  user: StaffUser;
  role_changes: GrantResult[];
}

export interface StaffSession {
  id: string;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  ip_address: string | null;
  user_agent: string | null;
}

export interface AuditEvent {
  id: number;
  occurred_at: string;
  actor_user_id: string | null;
  actor_label: string;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  summary: string;
  changes: Record<string, unknown> | null;
  ip_address: string | null;
  request_id: string | null;
}
