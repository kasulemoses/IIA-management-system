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
  /** Set while sign-in is blocked after too many wrong attempts. */
  locked_until: string | null;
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
  renewal_reminder_days: number[];
  letter_signatory_name: string;
  letter_signatory_title: string;
  reactivation_after_years: number;
  event_reminder_days: number[];
  event_payment_reminder_every_days: number;
  birthday_greetings: boolean;
  daily_jobs_hour: number;
  cpd_annual_target_hours: number;
  cpd_reminder_month: number;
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
  portal_access: PortalAccessState;
  portal_last_login_at: string | null;
  pending_profile_change_id: string | null;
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

// --- Events -------------------------------------------------------------------

export type EventStatus = "draft" | "published" | "closed" | "cancelled";
export type EventMode = "in_person" | "online" | "hybrid";
export type Audience = "member" | "non_member" | "student" | "anyone" | "complimentary";
export type RegistrationStatus = "pending_payment" | "confirmed" | "cancelled";

export interface EventSession {
  id: string;
  title: string;
  description: string | null;
  starts_at: string;
  ends_at: string;
  track: string | null;
  room: string | null;
  speakers: string | null;
  cpd_hours: string | null;
}

export interface EventSpeaker {
  id: string;
  name: string;
  role: string | null;
  organisation: string | null;
  bio: string | null;
  photo_url: string | null;
  position: number;
}

export interface EventSponsor {
  id: string;
  name: string;
  tier: string | null;
  logo_url: string | null;
  website: string | null;
  position: number;
}

export interface TicketTypeRecord {
  id: string;
  name: string;
  description: string | null;
  audience: Audience;
  price: string;
  currency: string;
  capacity: number | null;
  sales_start_at: string | null;
  sales_end_at: string | null;
  is_active: boolean;
  position: number;
  sold: number;
  on_sale: boolean;
}

export interface EventStats {
  places_taken: number;
  confirmed: number;
  pending_payment: number;
  registrations: number;
  expected_income: string;
}

export interface EventSummary {
  id: string;
  slug: string;
  title: string;
  theme: string | null;
  starts_at: string;
  ends_at: string;
  venue_name: string | null;
  mode: EventMode;
  status: EventStatus;
  visibility: "public" | "unlisted";
  capacity: number | null;
  stats: EventStats | null;
}

export interface EventRecord extends EventSummary {
  summary: string | null;
  description: string;
  banner_url: string | null;
  registration_opens_at: string | null;
  registration_closes_at: string | null;
  venue_address: string | null;
  map_url: string | null;
  online_url: string | null;
  cpd_hours: string | null;
  contact_name: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  accommodation_info: string | null;
  accessibility_info: string | null;
  terms: string | null;
  published_at: string | null;
  cancelled_reason: string | null;
  created_at: string;
  registration_open: boolean;
  registration_closed_reason: string | null;
  sessions: EventSession[];
  speakers: EventSpeaker[];
  sponsors: EventSponsor[];
  ticket_types: TicketTypeRecord[];
}

export interface PublicTicket {
  id: string;
  name: string;
  description: string | null;
  audience: Audience;
  price: string;
  currency: string;
  sales_end_at: string | null;
  remaining: number | null;
  sold_out: boolean;
}

export interface PublicEventSummary {
  slug: string;
  title: string;
  theme: string | null;
  summary: string | null;
  banner_url: string | null;
  starts_at: string;
  ends_at: string;
  mode: EventMode;
  venue_name: string | null;
  cpd_hours: string | null;
  from_price: string | null;
  currency: string;
  registration_open: boolean;
  registration_closed_reason: string | null;
  places_left: number | null;
}

export interface PublicEvent extends PublicEventSummary {
  description: string;
  venue_address: string | null;
  map_url: string | null;
  registration_closes_at: string | null;
  contact_name: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  accommodation_info: string | null;
  accessibility_info: string | null;
  terms: string | null;
  sessions: EventSession[];
  speakers: EventSpeaker[];
  sponsors: EventSponsor[];
  tickets: PublicTicket[];
}

export interface AttendeeRecord {
  id: string;
  full_name: string;
  certificate_name: string | null;
  email: string | null;
  phone: string | null;
  organisation: string | null;
  job_title: string | null;
  ticket_type: string;
  ticket_code: string;
  unit_price: string;
  is_member: boolean;
  attendance_mode: string;
  dietary_needs: string | null;
  accessibility_needs: string | null;
  status: RegistrationStatus;
}

export interface BookingConfirmation {
  reference: string;
  status: RegistrationStatus;
  event_title: string;
  event_slug: string;
  total: string;
  currency: string;
  invoice_number: string | null;
  invoice_balance: string | null;
  payment_instructions: string | null;
  attendees: AttendeeRecord[];
}

export interface RegistrationRecord {
  id: string;
  reference: string;
  status: RegistrationStatus;
  source: "online" | "staff" | "walk_in";
  booker_name: string;
  booker_email: string;
  booker_phone: string | null;
  bill_to_name: string | null;
  purchase_order: string | null;
  total: string;
  currency: string;
  invoice_id: string | null;
  invoice_number: string | null;
  invoice_status: string | null;
  notes: string | null;
  created_at: string;
  confirmed_at: string | null;
  cancelled_at: string | null;
  cancel_reason: string | null;
  tickets_sent_at: string | null;
  attendees: AttendeeRecord[];
}

// --- Tickets & check-in ------------------------------------------------------------

export interface PublicTicketView {
  code: string;
  display_code: string;
  attendee_name: string;
  organisation: string | null;
  ticket_type: string;
  status: RegistrationStatus;
  reference: string;
  event_title: string;
  event_slug: string;
  starts_at: string;
  ends_at: string;
  mode: EventMode;
  venue_name: string | null;
  venue_address: string | null;
  map_url: string | null;
  online_url: string | null;
}

export interface CheckInEvent {
  id: string;
  title: string;
  starts_at: string;
  ends_at: string;
  venue_name: string | null;
  status: EventStatus;
  is_today: boolean;
}

export type CheckInMethod = "scan" | "search" | "manual";
export type CheckInResult = "accepted" | "duplicate" | "rejected";
export type RejectReason =
  | "unknown_ticket"
  | "other_event"
  | "cancelled"
  | "payment_pending"
  | "not_event_day"
  | "unknown_session";

export interface ManifestAttendee {
  id: string;
  code: string;
  name: string;
  organisation: string | null;
  email: string | null;
  ticket_type_id: string;
  status: RegistrationStatus;
  reference: string;
  online_only: boolean;
}

export interface CheckInRecord {
  id: string;
  attendee_id: string;
  day: string;
  session_id: string | null;
  scanned_at: string;
  desk: string;
  active: boolean;
}

export interface CheckInManifest {
  event_id: string;
  title: string;
  starts_at: string;
  ends_at: string;
  venue_name: string | null;
  days: string[];
  sessions: { id: string; title: string; starts_at: string; ends_at: string; room: string | null }[];
  ticket_types: { id: string; name: string }[];
  attendees: ManifestAttendee[];
  checkins: CheckInRecord[];
  can_override: boolean;
  generated_at: string;
  cursor: string;
}

export interface ScanPayload {
  id: string;
  code?: string | null;
  attendee_id?: string | null;
  session_id: string | null;
  scanned_at: string;
  desk: string;
  method: CheckInMethod;
  override: boolean;
}

export interface ScanResult {
  id: string;
  result: CheckInResult;
  reason: RejectReason | null;
  message: string;
  override: boolean;
  attendee_id: string | null;
  attendee_name: string | null;
  organisation: string | null;
  ticket_type: string | null;
  day: string;
  session_id: string | null;
  scanned_at: string;
  desk: string;
}

export interface SyncResponse {
  results: ScanResult[];
  checkins: CheckInRecord[];
  cursor: string;
}

export interface CountRow {
  key: string;
  label: string;
  expected: number;
  checked_in: number;
}

export interface RecentScan {
  id: string;
  result: CheckInResult;
  reason: RejectReason | null;
  override: boolean;
  attendee_name: string | null;
  ticket_type: string | null;
  code: string | null;
  desk: string;
  method: CheckInMethod;
  day: string;
  session_id: string | null;
  scanned_at: string;
  scanned_by: string | null;
  undone: boolean;
}

export interface CheckInStats {
  day: string;
  session_id: string | null;
  days: string[];
  expected: number;
  checked_in: number;
  pending_payment: number;
  rejected: number;
  duplicates: number;
  by_ticket_type: CountRow[];
  by_desk: { desk: string; checked_in: number }[];
  by_day: { day: string; checked_in: number }[];
  by_session: CountRow[];
  recent: RecentScan[];
}

export interface AttendanceRow {
  attendee_id: string;
  name: string;
  organisation: string | null;
  email: string | null;
  ticket_type: string;
  ticket_code: string;
  reference: string;
  status: RegistrationStatus;
  days: string[];
  sessions: string[];
  first_check_in: string | null;
}

// --- Member portal -------------------------------------------------------------

export type PortalAccessState = "none" | "invited" | "active" | "disabled";

export interface PortalAccess {
  state: PortalAccessState;
  email: string | null;
  last_login_at: string | null;
}

export type ChangeStatus = "pending" | "approved" | "rejected" | "withdrawn";

export interface FieldChange {
  field: string;
  label: string;
  from_value: string | null;
  to_value: string | null;
}

export interface ProfileChange {
  id: string;
  member_id: string;
  member_name: string;
  status: ChangeStatus;
  changes: FieldChange[];
  note: string | null;
  requested_at: string;
  decided_by: UserRef | null;
  decided_at: string | null;
  decision_note: string | null;
}

export interface PortalProfile {
  id: string;
  iia_global_id: string | null;
  title: string | null;
  first_name: string;
  last_name: string;
  other_names: string | null;
  full_name: string;
  email: string | null;
  phone: string | null;
  alt_phone: string | null;
  gender: string | null;
  date_of_birth: string | null;
  nationality: string | null;
  national_id: string | null;
  address: string | null;
  district: string | null;
  organisation: string | null;
  employer_name: string | null;
  job_title: string | null;
  sector: string | null;
  category: string | null;
  first_joined_on: string | null;
  newsletter_opt_in: boolean;
  pending_change: ProfileChange | null;
  lifecycle: Lifecycle;
}

export interface Standing {
  status: MemberStatus;
  label: string;
  good_standing: boolean;
  paid_through: string | null;
  category: string | null;
  iia_global_id: string | null;
  member_since: string | null;
  message: string;
}

export interface PortalTicket {
  attendee_id: string;
  name: string;
  ticket_type: string;
  code: string | null;
  status: RegistrationStatus;
}

export interface PortalRegistration {
  id: string;
  reference: string;
  status: RegistrationStatus;
  is_booker: boolean;
  event_id: string;
  event_title: string;
  event_slug: string;
  starts_at: string;
  ends_at: string;
  is_past: boolean;
  venue: string | null;
  online_url: string | null;
  total: string;
  currency: string;
  invoice_id: string | null;
  invoice_number: string | null;
  tickets: PortalTicket[];
}

export interface Notice {
  id: string;
  title: string;
  body: string;
  pinned: boolean;
  published_at: string | null;
  expires_at: string | null;
  is_read: boolean;
}

export type NoticeAudience = "all_members" | "good_standing";

export interface StaffNotice extends Notice {
  audience: NoticeAudience;
  state: "draft" | "scheduled" | "live" | "expired";
  read_count: number;
  created_by: UserRef | null;
  updated_at: string;
}

export interface PortalOverview {
  full_name: string;
  first_name: string;
  email: string | null;
  standing: Standing;
  outstanding: { count: number; amount: string; currency: string };
  upcoming: PortalRegistration[];
  notices: Notice[];
  unread_notices: number;
  open_support: number;
  pending_change: boolean;
  payment_instructions: string;
  renewal: RenewalInfo | null;
  lifecycle: Lifecycle;
}

export interface PortalInvoice {
  id: string;
  number: string | null;
  status: InvoiceStatus;
  description: string;
  issue_date: string | null;
  due_date: string | null;
  currency: string;
  total: string;
  amount_paid: string;
  balance: string;
  is_overdue: boolean;
}

export interface PortalPayment {
  id: string;
  received_on: string;
  method: string;
  amount: string;
  currency: string;
  external_reference: string | null;
  receipt_number: string | null;
  invoices: string[];
}

export type SupportCategory = "membership" | "billing" | "events" | "cpd" | "account" | "other";
export type SupportStatus = "open" | "answered" | "closed";

export interface SupportSummary {
  id: string;
  reference: string;
  subject: string;
  category: SupportCategory;
  status: SupportStatus;
  member_id: string;
  member_name: string;
  created_at: string;
  last_message_at: string;
  message_count: number;
}

export interface SupportMessage {
  id: string;
  from_staff: boolean;
  author_name: string;
  body: string;
  created_at: string;
}

export interface SupportThread extends SupportSummary {
  messages: SupportMessage[];
  closed_at: string | null;
}

// --- Membership applications --------------------------------------------------------

export type ApplicationStatus = "draft" | "submitted" | "returned" | "approved" | "rejected" | "withdrawn";
export type DocumentKind = "photo" | "certificate" | "reference" | "cv" | "other";

export interface PublicCategory {
  id: string;
  code: string;
  name: string;
  description: string;
  requirements: string;
  joining_fee: string | null;
  annual_fee: string | null;
  currency: string;
}

export interface ApplicationDetails {
  title?: string | null;
  other_names?: string | null;
  gender?: string | null;
  date_of_birth?: string | null;
  nationality?: string | null;
  national_id?: string | null;
  alt_phone?: string | null;
  address?: string | null;
  district?: string | null;
  employer_name?: string | null;
  job_title?: string | null;
  sector?: string | null;
  years_experience?: number | null;
  highest_qualification?: string | null;
  institution?: string | null;
  year_completed?: number | null;
  professional_qualifications?: string | null;
  referee_name?: string | null;
  referee_relationship?: "supervisor" | "iia_member" | null;
  referee_organisation?: string | null;
  referee_email?: string | null;
  referee_phone?: string | null;
  referee_member_id?: string | null;
  previous_member?: boolean | null;
  previous_member_id?: string | null;
}

export interface ApplicationDocument {
  id: string;
  kind: DocumentKind;
  filename: string;
  content_type: string;
  size: number;
  uploaded_at: string;
}

export interface InvoiceBrief {
  id: string;
  number: string | null;
  status: InvoiceStatus;
  total: string;
  balance: string;
  currency: string;
}

export interface ApplicantView {
  id: string;
  reference: string;
  status: ApplicationStatus;
  category_id: string;
  category_name: string;
  first_name: string;
  last_name: string;
  email: string;
  phone: string | null;
  details: ApplicationDetails;
  declarations: string[];
  declaration_texts: Record<string, string>;
  documents: ApplicationDocument[];
  missing: string[];
  warnings: string[];
  editable: boolean;
  submitted_at: string | null;
  return_message: string | null;
  decision_note: string | null;
  invoice: InvoiceBrief | null;
  payment_instructions: string;
}

export interface ChecklistItem {
  key: string;
  label: string;
  done: boolean;
  automatic: boolean;
  by: string | null;
  at: string | null;
}

export interface ApplicationSummary {
  id: string;
  reference: string;
  status: ApplicationStatus;
  full_name: string;
  email: string;
  category_name: string;
  submitted_at: string | null;
  due_at: string | null;
  days_waiting: number | null;
  overdue: boolean;
  fee_paid: boolean;
  returned_count: number;
  created_at: string;
}

export interface ApplicationRecord extends ApplicationSummary {
  category_id: string;
  first_name: string;
  last_name: string;
  phone: string | null;
  details: ApplicationDetails;
  declarations: string[];
  declarations_accepted_at: string | null;
  documents: ApplicationDocument[];
  checklist: ChecklistItem[];
  reviewer_notes: string | null;
  return_message: string | null;
  returned_at: string | null;
  decided_at: string | null;
  decided_by: string | null;
  decision_note: string | null;
  invoice: InvoiceBrief | null;
  member_id: string | null;
  member_iia_global_id: string | null;
  matched_member_id: string | null;
  matched_member_name: string | null;
  exported_at: string | null;
  missing: string[];
  warnings: string[];
}

export interface ApplicationCounts {
  counts: Record<ApplicationStatus, number>;
  overdue: number;
  awaiting_global_id: number;
  awaiting_export: number;
}

// --- Renewals, card, verification, letters -----------------------------------------

export interface YearRef {
  label: string;
  start: string;
  end: string;
}

export interface RenewalOverview {
  year: YearRef;
  next_year: YearRef;
  members: number;
  paid: number;
  invoiced_unpaid: number;
  not_billed: number;
  no_category: number;
  reminder_days: number[];
  reminders_due_today: number;
}

export interface BulkPreview {
  year: YearRef;
  to_bill: number;
  by_status: Record<string, number>;
  already_billed: number;
  no_category: number;
  other_status: number;
  sample: string[];
}

export interface BulkResult {
  billed: { member_id: string; member_name: string; invoice_number: string | null; total: string; notes: string[] }[];
  failed: { member_id: string; member_name: string; reason: string }[];
  remaining: number;
}

export interface DueReminder {
  member_id: string;
  member_name: string;
  email: string | null;
  paid_through: string | null;
  when: string;
}

export interface RenewalInfo {
  year_label: string;
  invoice_id: string | null;
  invoice_number: string | null;
  balance: string | null;
  currency: string;
}

export interface Verification {
  name: string;
  membership_number: string | null;
  status: MemberStatus;
  status_label: string;
  good_standing: boolean;
  checked_at: string;
}

export interface LetterCheck {
  number: string;
  member_name: string;
  issued_on: string | null;
  valid_until: string | null;
  status: "issued" | "cancelled" | "pending_payment";
  currently_valid: boolean;
  member_status_label: string;
}

export interface GoodStandingLetter {
  id: string;
  number: string;
  status: "pending_payment" | "issued" | "cancelled";
  addressed_to: string | null;
  purpose: string | null;
  invoice_id: string | null;
  issued_at: string | null;
  valid_until: string | null;
  created_at: string;
  verify_url: string;
}

export interface MembershipCard {
  full_name: string;
  membership_number: string | null;
  category: string | null;
  status: MemberStatus;
  status_label: string;
  good_standing: boolean;
  paid_through: string | null;
  verify_url: string;
  has_photo: boolean;
}

// --- Messaging --------------------------------------------------------------

export type MessageStatus = "queued" | "sent" | "failed" | "cancelled";

export interface OutboundMessage {
  id: string;
  channel: "email" | "sms";
  status: MessageStatus;
  to: string;
  subject: string;
  category: string;
  sensitive: boolean;
  attempts: number;
  last_error: string | null;
  created_at: string;
  sent_at: string | null;
  next_attempt_at: string | null;
  backend: string | null;
  /** Only written to the server log, not delivered. */
  log_only: boolean;
}

export interface OutboundMessageDetail extends OutboundMessage {
  body: string | null;
  attachments: string[];
  provider_ref: string | null;
}

export interface DeliverySummary {
  email_backend: string;
  sms_backend: string;
  email_delivers: boolean;
  sms_delivers: boolean;
  queued: number;
  failed: number;
  sent_last_24h: number;
}

export interface MessageTemplate {
  key: string;
  name: string;
  description: string;
  placeholders: Record<string, string>;
  subject: string;
  body: string;
  sms_body: string | null;
  enabled: boolean;
  customised: boolean;
  default_subject: string;
  default_body: string;
  default_sms_body: string | null;
  updated_at: string | null;
}

export interface DailyJob {
  key: string;
  name: string;
  last_run_date: string | null;
  last_finished_at: string | null;
  last_result: string | null;
}

export interface DailyJobs {
  daily_hour: number;
  worker_running: boolean;
  jobs: DailyJob[];
}

export type AnnouncementAudience = "all_members" | "good_standing" | "not_good_standing" | "event_attendees";
export type AnnouncementStatus = "draft" | "pending_approval" | "sent" | "rejected";

export interface Announcement {
  id: string;
  title: string;
  body: string;
  sms_body: string | null;
  audience: AnnouncementAudience;
  audience_label: string;
  event_id: string | null;
  event_title: string | null;
  send_email: boolean;
  send_sms: boolean;
  post_notice: boolean;
  status: AnnouncementStatus;
  approval_request_id: string | null;
  decision_note: string | null;
  email_count: number;
  sms_count: number;
  sent_at: string | null;
  created_at: string;
  created_by: string | null;
  delivered: number;
  failed: number;
}

export interface AnnouncementReach {
  people: number;
  emails: number;
  phones: number;
}

// --- Reports ----------------------------------------------------------------

export type ReportKind = "text" | "number" | "money" | "date" | "percent";
export type ReportCell = string | number | null;

export interface ReportColumn {
  key: string;
  label: string;
  kind: ReportKind;
}

export interface ReportFigure {
  label: string;
  value: ReportCell;
  kind: ReportKind;
  note: string | null;
}

export interface ReportSection {
  title: string;
  columns: ReportColumn[];
  rows: Record<string, ReportCell>[];
  total: Record<string, ReportCell> | null;
  note: string | null;
  empty: string;
  truncated: boolean;
}

export interface ReportData {
  key: string;
  title: string;
  period: string;
  figures: ReportFigure[];
  sections: ReportSection[];
  notes: string[];
}

export interface ReportsOverview {
  members: {
    on_register: number;
    good_standing: number;
    not_good_standing: number;
    joined_this_month: number;
    renewals_this_month: number;
    due_next_30_days: number;
    by_status: { status: string; label: string; count: number }[];
  };
  finance: {
    received_this_month: string;
    received_last_month: string;
    owed: string;
    overdue: string;
    pending_confirmation: number;
    income_by_month: { month: string; label: string; amount: string }[];
  } | null;
  upcoming_events: {
    id: string;
    title: string;
    starts_at: string;
    confirmed: number;
    pending: number;
    capacity: number | null;
  }[];
  applications_waiting: number;
}

// --- CPD and certificates -------------------------------------------------------------

export type CpdSource = "event" | "external" | "manual";
export type CpdStatus = "pending" | "approved" | "rejected";

export interface CpdRecord {
  id: string;
  source: CpdSource;
  status: CpdStatus;
  title: string;
  provider: string | null;
  activity_type: string;
  activity_date: string;
  hours: string;
  hours_claimed: string | null;
  description: string | null;
  event_id: string | null;
  has_evidence: boolean;
  review_note: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export interface CpdYear {
  year: number;
  target: number;
  approved: string;
  pending: string;
  remaining: string;
  records: CpdRecord[];
}

export interface CpdSubmission extends CpdRecord {
  member_id: string;
  member_name: string;
  membership_number: string | null;
  submitted_by_id: string | null;
}

export interface AttendanceCertificate {
  id: string;
  number: string;
  name: string;
  event_id: string;
  event_title: string;
  event_dates: string;
  cpd_hours: string | null;
  issued_at: string;
  verify_url: string;
}

export type CertificateState =
  | "issued"
  | "awaiting_event"
  | "awaiting_payment"
  | "clearance_requested"
  | "cancelled";

export interface EventCertificateRow {
  attendee_id: string;
  full_name: string;
  certificate_name: string | null;
  email: string | null;
  member_id: string | null;
  state: CertificateState;
  certificate_id: string | null;
  certificate_number: string | null;
  cleared: boolean;
  emailed_at: string | null;
}

export interface EventCertificates {
  finished: boolean;
  cpd_hours: string | null;
  rows: EventCertificateRow[];
}

export interface CertificateCheck {
  valid: boolean;
  number: string;
  name: string;
  event_title: string;
  event_dates: string;
  cpd_hours: string | null;
  issued_on: string;
}

// --- Member notifications (the bell) ---------------------------------------------------

export interface MemberNotification {
  id: string;
  kind: string;
  title: string;
  body: string;
  link: string | null;
  created_at: string;
  read_at: string | null;
}

export interface MemberNotifications {
  unread: number;
  unread_notices: number;
  items: MemberNotification[];
}
