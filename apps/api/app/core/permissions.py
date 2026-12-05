"""Permission registry and built-in (system) roles.

Permissions are defined in code so every check is typo-safe. System roles get
their permissions from this file at runtime, so adding a permission here
updates every system role without a data migration. Custom roles (created by
admins later) store their own permission list in the database.
"""

from enum import StrEnum


class Permission(StrEnum):
    # Staff & access control
    STAFF_USERS_READ = "staff.users.read"
    STAFF_USERS_MANAGE = "staff.users.manage"
    ACCESS_ROLES_READ = "access.roles.read"
    ACCESS_GRANTS_MANAGE = "access.grants.manage"
    APPROVALS_READ = "approvals.read"
    APPROVALS_DECIDE = "approvals.decide"
    AUDIT_READ = "audit.read"
    SETTINGS_MANAGE = "settings.manage"

    # Membership
    MEMBERS_READ = "members.read"
    MEMBERS_MANAGE = "members.manage"
    APPLICATIONS_REVIEW = "applications.review"
    APPLICATIONS_APPROVE = "applications.approve"
    CPD_MANAGE = "cpd.manage"

    # Billing
    BILLING_READ = "billing.read"
    BILLING_INVOICES_MANAGE = "billing.invoices.manage"
    BILLING_PAYMENTS_RECORD = "billing.payments.record"
    BILLING_PAYMENTS_CONFIRM = "billing.payments.confirm"
    BILLING_FEES_MANAGE = "billing.fees.manage"

    # Events
    EVENTS_READ = "events.read"
    EVENTS_MANAGE = "events.manage"
    CHECKIN_SCAN = "checkin.scan"

    # Reporting, content & communications
    REPORTS_READ = "reports.read"
    REPORTS_FINANCE = "reports.finance"
    CONTENT_MANAGE = "content.manage"
    NOTIFICATIONS_SEND = "notifications.send"
    MESSAGES_READ = "messages.read"
    ANNOUNCEMENTS_WRITE = "announcements.write"
    SUPPORT_MANAGE = "support.manage"


PERMISSION_DESCRIPTIONS: dict[Permission, str] = {
    Permission.STAFF_USERS_READ: "View staff accounts",
    Permission.STAFF_USERS_MANAGE: "Invite, edit and deactivate staff accounts",
    Permission.ACCESS_ROLES_READ: "View roles and their permissions",
    Permission.ACCESS_GRANTS_MANAGE: "Grant, delegate and revoke staff roles",
    Permission.APPROVALS_READ: "View approval requests",
    Permission.APPROVALS_DECIDE: "Approve or reject other staff members' requests",
    Permission.AUDIT_READ: "View the activity log",
    Permission.SETTINGS_MANAGE: "Change organisation settings",
    Permission.MEMBERS_READ: "View member records",
    Permission.MEMBERS_MANAGE: "Create and edit member records",
    Permission.APPLICATIONS_REVIEW: "Review membership applications",
    Permission.APPLICATIONS_APPROVE: "Approve or reject membership applications",
    Permission.CPD_MANAGE: "Review members' CPD submissions and add or remove CPD hours",
    Permission.BILLING_READ: "View invoices, payments and receipts",
    Permission.BILLING_INVOICES_MANAGE: "Create, issue and request voiding of invoices",
    Permission.BILLING_PAYMENTS_RECORD: "Record offline payments",
    Permission.BILLING_PAYMENTS_CONFIRM: "Confirm payments and issue receipts",
    Permission.BILLING_FEES_MANAGE: "Manage membership categories and fees",
    Permission.EVENTS_READ: "View events and registrations",
    Permission.EVENTS_MANAGE: "Create, publish and manage events",
    Permission.CHECKIN_SCAN: "Check attendees in at events",
    Permission.REPORTS_READ: "View operational reports",
    Permission.REPORTS_FINANCE: "View financial reports",
    Permission.CONTENT_MANAGE: "Edit website pages, news and announcements",
    Permission.NOTIFICATIONS_SEND: "Publish portal notices and edit reminder wording",
    Permission.ANNOUNCEMENTS_WRITE: "Write announcements (sent only after approval)",
    Permission.MESSAGES_READ: "View the log of emails and SMS sent",
    Permission.SUPPORT_MANAGE: "Read and answer member support requests",
}

ALL_PERMISSIONS: frozenset[str] = frozenset(Permission)


class SystemRole(StrEnum):
    SYSTEM_ADMIN = "system_admin"
    MANAGEMENT = "management"
    MEMBERSHIP_OFFICER = "membership_officer"
    FINANCE_OFFICER = "finance_officer"
    EVENTS_OFFICER = "events_officer"
    CHECKIN_STAFF = "checkin_staff"
    WEBSITE_EDITOR = "website_editor"
    BUSINESS_DEVELOPMENT = "business_development"


P = Permission

SYSTEM_ROLE_PERMISSIONS: dict[SystemRole, frozenset[str]] = {
    SystemRole.SYSTEM_ADMIN: ALL_PERMISSIONS,
    SystemRole.MANAGEMENT: frozenset(
        {
            P.STAFF_USERS_READ,
            P.STAFF_USERS_MANAGE,
            P.ACCESS_ROLES_READ,
            P.ACCESS_GRANTS_MANAGE,
            P.APPROVALS_READ,
            P.APPROVALS_DECIDE,
            P.AUDIT_READ,
            P.MEMBERS_READ,
            P.APPLICATIONS_REVIEW,
            P.APPLICATIONS_APPROVE,
            P.BILLING_READ,
            P.EVENTS_READ,
            P.REPORTS_READ,
            P.REPORTS_FINANCE,
            P.NOTIFICATIONS_SEND,
            P.ANNOUNCEMENTS_WRITE,
            P.MESSAGES_READ,
            P.SUPPORT_MANAGE,
        }
    ),
    SystemRole.MEMBERSHIP_OFFICER: frozenset(
        {
            P.MEMBERS_READ,
            P.MEMBERS_MANAGE,
            P.APPLICATIONS_REVIEW,
            P.CPD_MANAGE,
            P.APPROVALS_READ,
            P.EVENTS_READ,
            P.REPORTS_READ,
            P.SUPPORT_MANAGE,
            P.ANNOUNCEMENTS_WRITE,
            P.MESSAGES_READ,
        }
    ),
    SystemRole.FINANCE_OFFICER: frozenset(
        {
            P.MEMBERS_READ,
            P.BILLING_READ,
            P.BILLING_INVOICES_MANAGE,
            P.BILLING_PAYMENTS_RECORD,
            P.BILLING_PAYMENTS_CONFIRM,
            P.APPROVALS_READ,
            P.EVENTS_READ,
            P.REPORTS_READ,
            P.REPORTS_FINANCE,
            P.SUPPORT_MANAGE,
        }
    ),
    SystemRole.EVENTS_OFFICER: frozenset(
        {
            P.EVENTS_READ,
            P.EVENTS_MANAGE,
            P.CHECKIN_SCAN,
            P.MEMBERS_READ,
            P.APPROVALS_READ,
            P.REPORTS_READ,
            P.SUPPORT_MANAGE,
            P.ANNOUNCEMENTS_WRITE,
        }
    ),
    SystemRole.CHECKIN_STAFF: frozenset({P.CHECKIN_SCAN}),
    SystemRole.WEBSITE_EDITOR: frozenset({P.CONTENT_MANAGE, P.EVENTS_READ}),
    SystemRole.BUSINESS_DEVELOPMENT: frozenset(
        {P.BILLING_FEES_MANAGE, P.BILLING_READ, P.MEMBERS_READ, P.REPORTS_READ, P.APPROVALS_READ}
    ),
}

# Seed data for the roles table: (name, description, requires_approval).
# Granting a role that requires approval creates a maker-checker request.
SYSTEM_ROLE_DEFINITIONS: dict[SystemRole, tuple[str, str, bool]] = {
    SystemRole.SYSTEM_ADMIN: (
        "System administrator",
        "Full access, including staff accounts and settings.",
        True,
    ),
    SystemRole.MANAGEMENT: (
        "Management / Council",
        "Views all reports and gives final approvals.",
        True,
    ),
    SystemRole.MEMBERSHIP_OFFICER: (
        "Membership officer",
        "Reviews applications and maintains member records.",
        False,
    ),
    SystemRole.FINANCE_OFFICER: (
        "Finance officer",
        "Records and confirms payments, issues receipts, views finance reports.",
        True,
    ),
    SystemRole.EVENTS_OFFICER: (
        "Events officer",
        "Creates events and manages registrations and check-in.",
        False,
    ),
    SystemRole.CHECKIN_STAFF: (
        "Check-in staff",
        "Scans tickets at event entrances only.",
        False,
    ),
    SystemRole.WEBSITE_EDITOR: (
        "Website editor",
        "Updates pages, news and announcements.",
        False,
    ),
    SystemRole.BUSINESS_DEVELOPMENT: (
        "Business development",
        "Manages membership categories, fees and renewal rules.",
        False,
    ),
}
