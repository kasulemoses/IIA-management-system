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

// --- Settings -----------------------------------------------------------------

export interface Organisation {
  legal_name: string;
  short_name: string;
  tin: string | null;
  address: string;
  phone: string | null;
  email: string | null;
  website: string | null;
  currency: string;
  membership_year_start_month: number;
  invoice_prefix: string;
  receipt_prefix: string;
  invoice_due_days: number;
  payment_instructions: string;
  invoice_footer: string;
  payments_require_second_person: boolean;
  grace_period_days: number;
  reactivation_after_years: number;
  updated_at: string;
}

// --- Billing (amounts are decimal strings, e.g. "450000.00") -----------------

export type ItemKind =
  | "membership_joining"
  | "membership_subscription"
  | "membership_reactivation"
  | "event"
  | "training"
  | "letter"
  | "donation"
  | "sponsorship"
  | "advertising"
  | "other";

export interface CatalogItem {
  id: string;
  code: string;
  name: string;
  description: string;
  kind: ItemKind;
  unit_price: string;
  currency: string;
  tax_rate: string;
  allow_custom_amount: boolean;
  is_active: boolean;
  revenue_account: string | null;
}

export interface MembershipCategory {
  id: string;
  code: string;
  name: string;
  description: string;
  requirements: string;
  is_active: boolean;
  sort_order: number;
  joining_fee: CatalogItem | null;
  annual_fee: CatalogItem | null;
  reactivation_fee: CatalogItem | null;
}

export type InvoiceStatus = "draft" | "issued" | "partially_paid" | "paid" | "void";
export type PaymentStatus = "pending" | "confirmed" | "rejected" | "reversed";
export type PaymentMethod =
  | "mtn_mobile_money"
  | "airtel_money"
  | "bank_transfer"
  | "cash"
  | "cheque"
  | "card"
  | "other";

export interface InvoiceSummary {
  id: string;
  number: string | null;
  status: InvoiceStatus;
  customer_name: string;
  customer_email: string | null;
  customer_reference: string | null;
  member_id: string | null;
  organisation_id: string | null;
  currency: string;
  total: string;
  amount_paid: string;
  balance: string;
  issue_date: string | null;
  due_date: string | null;
  is_overdue: boolean;
  source: string;
  created_at: string;
}

export interface InvoiceLine {
  id: string;
  position: number;
  catalog_item_id: string | null;
  description: string;
  quantity: string;
  unit_price: string;
  tax_rate: string;
  line_subtotal: string;
  line_tax: string;
  line_total: string;
}

export interface InvoicePayment {
  payment_id: string;
  amount: string;
  status: PaymentStatus;
  method: PaymentMethod;
  received_on: string;
  external_reference: string | null;
  receipt_number: string | null;
}

export interface Invoice extends InvoiceSummary {
  customer_phone: string | null;
  customer_address: string | null;
  customer_tin: string | null;
  notes: string | null;
  subtotal: string;
  tax_total: string;
  source_ref: string | null;
  lines: InvoiceLine[];
  payments: InvoicePayment[];
  issued_at: string | null;
  issued_by: UserRef | null;
  created_by: UserRef | null;
  voided_at: string | null;
  void_reason: string | null;
}

export interface Payment {
  id: string;
  method: PaymentMethod;
  status: PaymentStatus;
  source: string;
  amount: string;
  currency: string;
  allocated: string;
  unallocated: string;
  received_on: string;
  payer_name: string | null;
  payer_phone: string | null;
  external_reference: string | null;
  notes: string | null;
  statement_verified: boolean;
  allocations: { invoice_id: string; invoice_number: string | null; customer_name: string; amount: string }[];
  receipt_number: string | null;
  recorded_by: UserRef | null;
  confirmed_by: UserRef | null;
  confirmed_at: string | null;
  rejected_reason: string | null;
  reversal_reason: string | null;
  created_at: string;
}

export type StatementSource = "mtn" | "airtel" | "bank";
export type StatementLineStatus = "unmatched" | "matched" | "ignored" | "duplicate";

export interface StatementPreview {
  headers: string[];
  sample: Record<string, string>[];
  suggested_mapping: Record<string, string | null>;
  row_count: number;
}

export interface StatementImport {
  id: string;
  source: StatementSource;
  filename: string;
  row_count: number;
  credit_count: number;
  matched_count: number;
  duplicate_count: number;
  uploaded_at: string;
  uploaded_by: UserRef | null;
}

export interface StatementLine {
  id: string;
  import_id: string;
  source: StatementSource;
  line_number: number;
  transaction_date: string | null;
  amount: string | null;
  reference: string | null;
  payer_name: string | null;
  payer_phone: string | null;
  narration: string | null;
  status: StatementLineStatus;
  payment_id: string | null;
  suggested_invoice_id: string | null;
  suggested_invoice_number: string | null;
  error: string | null;
}

export interface BillingAttention {
  payments_awaiting_confirmation: number;
  payments_with_unallocated_credit: number;
  unmatched_statement_lines: number;
  statement_lines_with_suggested_invoice: number;
  partially_paid_invoices: number;
  overdue_invoices: number;
}

export interface ApprovalPending {
  approval: Approval;
}

// --- Members ------------------------------------------------------------------

export type MemberStatus =
  | "active"
  | "grace"
  | "expired"
  | "lapsed"
  | "never_paid"
  | "suspended"
  | "resigned"
  | "deceased";

export type Lifecycle = "member" | "suspended" | "resigned" | "deceased";

export interface MemberSummary {
  id: string;
  full_name: string;
  iia_global_id: string | null;
  email: string | null;
  phone: string | null;
  employer: string | null;
  category: { id: string; code: string; name: string } | null;
  status: MemberStatus;
  status_label: string;
  paid_through: string | null;
}

export interface MembershipPeriod {
  id: string;
  year_start: string;
  year_end: string;
  label: string;
  status: "pending" | "paid" | "cancelled";
  source: "invoice" | "import" | "manual";
  invoice_id: string | null;
  invoice_number: string | null;
  paid_on: string | null;
  notes: string | null;
}

export interface Member extends MemberSummary {
  first_name: string;
  last_name: string;
  title: string | null;
  other_names: string | null;
  alt_phone: string | null;
  gender: string | null;
  date_of_birth: string | null;
  nationality: string | null;
  national_id: string | null;
  address: string | null;
  district: string | null;
  organisation: { id: string; name: string } | null;
  employer_name: string | null;
  job_title: string | null;
  sector: string | null;
  lifecycle: Lifecycle;
  lifecycle_reason: string | null;
  first_joined_on: string | null;
  newsletter_opt_in: boolean;
  source: string;
  notes: string | null;
  created_at: string;
  periods: MembershipPeriod[];
  invoices: InvoiceSummary[];
}

export interface StatusCount {
  status: MemberStatus;
  label: string;
  count: number;
}

export interface OrganisationRecord {
  id: string;
  name: string;
  tin: string | null;
  email: string | null;
  phone: string | null;
  address: string | null;
  sector: string | null;
  contact_name: string | null;
  notes: string | null;
  member_count: number;
}

export interface MemberImportPreview {
  headers: string[];
  sample: Record<string, string>[];
  suggested_mapping: Record<string, string | null>;
  labels: Record<string, string>;
  row_count: number;
}

export interface ImportRowReport {
  row: number;
  action: "create" | "update" | "unchanged" | "error";
  name: string;
  member_id: string | null;
  changed: string[];
  paid_year: string | null;
  errors: string[];
  warnings: string[];
}

export interface MemberImportCheck {
  summary: { rows: number; create: number; update: number; unchanged: number; error: number; warnings: number };
  rows: ImportRowReport[];
}

export interface MemberImportResult {
  id: string;
  filename: string;
  row_count: number;
  created_count: number;
  updated_count: number;
  skipped_count: number;
  imported_at: string;
}
