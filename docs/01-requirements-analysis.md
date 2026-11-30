# IIA Uganda Membership & Events System: Requirements Analysis

Source: *IIA Uganda Enhanced System Requirements Questionnaire v2* (prepared by Ropa Tech Solutions Ltd, completed by Bridget Namakula, Manager Business Development).

> **Note on the source document.** None of the ☐ checkboxes in the returned questionnaire are ticked, so only the **written answers** are client decisions. Where a question was left blank, this analysis proposes a default and lists the question under [Open questions](#11-open-questions-to-confirm-with-iia-uganda).

---

## 1. Users and roles

| Role | Person(s) | Responsibilities |
|---|---|---|
| System administrator | Bridgette Namakula | Staff accounts, settings |
| Membership officer | Enock Segayi | Applications, member records |
| Finance officer | Naswiba Nakiyemba | Payment confirmation, receipts, finance reports, offline payments |
| Events officer | Sulaiman Nsubuga | Events and registrations |
| Check-in staff / volunteers | 6–10 per event (hired company or volunteers) | Scan tickets only |
| Management / Council | Bridgette Namakula | Reports, final approvals |
| Website editor | BN, SN, ES | Pages, news, announcements |
| Business Development | (dept.) | Edits membership categories, fees, renewal rules |

Answers that affect the design:
- About **4 staff users** at present. Access must differ by role (1.2).
- **Maker-checker approvals** are wanted for important actions (1.3). Final authority sits with Bridgette Namakula (1.4).
- **Individual named staff accounts**. Anything that needs approval goes to management (14.3).
- **Delegated access for a set period** (14.4): an administrator can grant another staff member access for a fixed time, after which it expires. This means time-bound role grants.
- Every important action is recorded with staff name, date and time (11.4, 14.8).

## 2. Problems the client wants solved (1.5, 13.4)

1. Make the membership application easier, with **PDF document upload**.
2. **Generate an invoice when someone applies**.
3. **Email IIA Uganda when an application is completed**.
4. Members apply for all IIA events efficiently, and staff upload events efficiently.
5. **Show events directly on the website**.
6. **Separate member and non-member fees**.
7. Today there are *"many small systems"*: Finance has to record the same thing in several places. The new system must be **one place** and sync with the ERP.

## 3. Money: what is charged (Section 2)

| Item | Fee (UGX) | Notes |
|---|---|---|
| Annual membership subscription | 450,000 | Professional/full member |
| Joining / application fee | 50,000 (§2) **or** 500,000 (§3 table) | ⚠️ **Conflict, must confirm** |
| Reinstatement / reactivation | 200,000 | Charged on top of 450,000; applies when lapsed **more than 2 years** |
| Late renewal penalty | none | |
| Annual conference | 1,500,000 member / 1,600,000 non-member | |
| Training / CPD / workshops | varies per event | |
| Webinars | sometimes free | Free tickets must be supported |
| Letter of good standing | "we need one" | Fee not stated |
| Sponsorship / exhibition | (image in doc) | Packages to be supplied |
| Donations | include | |
| Exams / certification | collected by IIA Global, not locally | |

Payment rules:
- Collect online for **everything except exams** (2.2).
- Finance can download MTN, Airtel and bank statements as **Excel/CSV**, so **statement import and reconciliation** is feasible (2.3).
- Invoice vs receipt (2.4): the answer says *"Only invoice"*, but 12 asks for *"Payment confirmation / receipt — after Finance approval"*. **Proposed:** invoices before payment and receipts issued once Finance confirms the payment.
- **No discounts, waivers or scholarships** (2.9). **No refund policy** (9.8, 11). Any such case goes to Finance by hand. We still model credit notes and adjustments so Finance can correct mistakes, but behind approval.
- Duplicate, under-, over- or unmatched payments **notify the administrator** (2.14).
- Mobile money **USSD with fixed amounts** is wanted if possible. A **Visa/card gateway** still needs discussion with third parties (15.3).
- Currency is not answered. **Proposed default:** UGX, with the currency stored on every amount so USD can be added later.

## 4. Membership (Sections 3–5)

- **Category confirmed:** Professional/full member. The other categories (student, associate, CIA, corporate, retired, honorary, life) were not confirmed. 16.7 asks for a **student membership portal**, so Student is very likely needed. Categories must be **configurable data**, not hard-coded.
- **No category changes** (3.2).
- **The membership year runs June to May** (3.4). Pro-rating is not answered.
- **Membership numbers are issued by IIA Global**, not by this system (3.7). IIA Uganda sends approved applicants to the IIA Global database. The system therefore:
  - gives each application its own **reference number**;
  - lets staff **enter the IIA Global member ID** after approval;
  - **exports approved applicants** in the format IIA Global's upload needs (1.6).
- **Eligibility:** at least **1 year of experience**, plus a **reference from a supervisor or an IIA Uganda member** (3.8, 4).
- Application form: the standard personal, contact, employer, education and qualification fields, plus a **photo**, **highest academic certificate**, **one supervisor reference**, and a **"forgot member ID" option** for returning members.
- **Incomplete applications:** staff email the applicant to complete it. This is the **"returned for correction"** status; no new application is needed (4.7).
- **Target turnaround is 7 days** from application (4.10). The dashboard should show SLA ageing.
- **Former members** do not reapply. They contact the Institute and pay **reactivation (200k) + subscription (450k)** (4.12, 5.7).
- Members **can cancel or suspend themselves. No refund** (5.8).
- Proposed defaults for unanswered items: reminders at 60/30/14/7/0 days before expiry and 30 days after, by email + SMS + portal; grace period configurable; after grace the member is **Not in Good Standing** and pays non-member event prices.

## 5. Member portal (Sections 6–7)

- **Most visible after login:** membership status and member details (6.1).
- The full suggested feature list is assumed to be kept: status, renewal, payment history, invoices/receipts, digital card with QR, certificate, good-standing letter, profile update, document upload, events/tickets, attendance certificates, CPD, notices, support requests and newsletter preferences.
- **Letter of good standing** confirms the annual subscription is paid and the member follows the Code of Ethics (7.7).
- Public **membership verification by QR or number** (7.6, proposed: name and current status only).
- CPD (priority 3): hours can come **automatically from attendance at paid events** (10, *"after successful payment"*). Hour targets have not been given.

## 6. Events (Sections 8–10)

- Main events are the **Board & Audit Committee Workshop** (Marriott Kampala) and the **Annual Internal Audit Conference** (Speke Resort Munyonyo), usually **April or May**. **Capacity is about 1,000 or more** (11). **AFFIA Conference 2029** is planned (15.4).
- The full event page feature list is assumed kept: banner, dates, venue and map, online link, agenda, speakers, CPD hours, prices, capacity, sponsors, hotel, contact and terms.
- **Register now, pay later.** A place is **held indefinitely** until payment (9.5, 9.6). Organisations can be invoiced.
- **No cancellations, refunds or transfers in the system.** These go to the secretariat/Finance (9.8).
- **Reminders roughly every 3 days**, on a configurable schedule (9.10).
- **QR ticket check-in.** Venue internet varies (10.2). Check-in runs with **6–10 people across several desks**. It must cope with an unreliable connection by working **offline-first and syncing**.
- QR tickets sent over SMS/WhatsApp must carry a **unique, verifiable code** to avoid duplicates.
- **Certificates are issued automatically only to fully paid attendees.** Unpaid attendees must pay or be cleared by management first. CPD hours are credited **after successful payment**.

## 7. Staff dashboard, reports, notifications (Sections 11–12)

- **Dashboard:** member counts by status, application queue, returned applications, members expiring soon, payments awaiting confirmation, **income today/month/year by category (editable by Finance)**, upcoming events with seat counts, and a recent activity feed.
- **Reports** are needed **per event** and **monthly**. Export to Excel and PDF.
- **Data visibility (11.3):** membership data is visible to Membership and Management. Financial data is visible to Finance and Management. This needs **field- and module-level permissions**.
- **Notifications** go by **email + SMS (Afro SMS, afrosms.ug)** and an in-portal notice. **Birthday emails** are also wanted. Announcements to all members are **approved by management** first.

## 8. Data and integrations (Sections 13, 15)

- About **800 active and 200 expired members**, roughly **1,000 in total**. Records are spread across **IIA Global**, the **EMiCros ERP** (accurate financial records), the **old Hostalite events app** and local files.
- Migrate **everything**. Active members then update their own details.
- **Integrations:** EMiCros ERP sync (essential), automated email, Afro SMS, payment gateway / MTN & Airtel mobile money (USSD wanted), and an IIA Global export.

## 9. Privacy and security (Section 14)

- PDPO registration status is unknown. Uganda's **Data Protection and Privacy Act 2019** applies regardless: consent capture, privacy notice, retention policy, and handling of access, correction and deletion requests (handled by Management and the CEO).
- **MFA for staff**, an **audit trail**, **regular backups**, and sensitive documents restricted by role.

## 10. Priorities (Section 16)

| Priority | Area |
|---|---|
| **1** | Event creation and registration · Event payment, tickets, check-in · Member portal · Staff dashboard and reports · Migration of existing records |
| **2** | Membership applications and approvals · Billing and renewals |
| **3** | CPD and certificates |

Future, but it shapes today's design: a **training and certification portal**, **student portal**, **job adverts**, **procurement**, **tutors for certifications** and **advisory services**. Each is its *own portal* sharing one identity, billing and notification core (15.2).

---

## 11. Open questions to confirm with IIA Uganda

1. **Joining fee:** UGX 50,000 or 500,000?
2. Which **membership categories** are offered, with their fees and requirements (Student? Associate? Corporate?)
3. **Pro-rating** for someone who joins part-way through the June–May year?
4. Does membership become active **after approval, after payment, or both**? When does it start?
5. Pay the joining fee **before review** or **after approval**? (*"Invoice on application"* suggests before.)
6. **Grace period** length, and the **reminder schedule**.
7. **Receipt number format**, and TIN/EFRIS requirements. Must receipts be fiscalised through URA EFRIS?
8. Who pays **gateway/mobile-money charges**? UGX only?
9. **Letter of good standing** fee and approver.
10. **CPD hour targets** per year/category. Are they required at all?
11. **Corporate membership** and **group event bookings**: one invoice for many people?
12. **EMiCros ERP:** does it have an API, or file import/export? Who is the vendor contact?
13. **IIA Global** upload format (CSV template?).
14. **Payment gateway** choice (Flutterwave, Pesapal, DPO, or direct MTN MoMo / Airtel Money APIs).
15. **Record retention** period after membership ends.
16. Website: is it separate (embed/link events) or should this system **replace the public site**?
