# GRPMS 2.0 development candidate • Implementation report

**25 December 2026 · Prepared by Codex for GRPMS · Awaiting development review**

| Item | Evidence |
| --- | --- |
| Source | [computedDodo/grpms.live](https://github.com/computedDodo/grpms.live), main at 8835733e1d5368c18e6cfa469d43d99b03dd0c6c |
| Local branch | `release/grpms-2.0` |
| Implementation commit | `ffa8356ac5f27e88704f7738f87a242d9bfd7885` (the documentation commit follows it) |
| GitHub | GitHub rejected tree creation with HTTP 403. No remote branch, PR or merge. |
| Implementation | Candidate built. Existing bulk and notification work retained. External classifier optional and off by default. |
| Verification | Local SQLite, synthetic data and Chromium. Development server and MariaDB rehearsal pending. |
| Deployment and backfill | No production deployment, migration, backfill or maintenance booking. No real student records changed. |

## Start on the development server

Use the included source directory in a new location or import the Git bundle into a separate checkout. Do not copy a production environment file into this checkout. Keep database credentials and keys outside Git.

```bash
git clone -b release/grpms-2.0 GRPMS-2.0.bundle grpms-v2-review
cd grpms-v2-review
git log -2 --oneline
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt pytest
DATABASE_URL=sqlite:// python -m pytest -q tests/test_v2.py tests/test_bulk_subject_allocations.py tests/test_notifications_ui.py
```

The bundle is self-contained. Its clone uses the bundle as origin. To publish after review, a maintainer with write access can add the GitHub remote and push only the candidate branch. Check for a newer main or an existing release branch first. Do not force push.

### Rehearse the database upgrade

1. Restore a verified backup to an isolated development database. Record the engine, version and current revision. Compare the totals for students, scores, coupons and activations before and after. Stop writes and calendar changes during the rehearsal.
2. Set DATABASE_URL explicitly for the development copy and set a development SECRET_KEY. The application reads these environment variables. In the MariaDB console verify the selected database and schema before running any write.

```sql
SELECT DATABASE(), VERSION();
SELECT version_num FROM alembic_version;
SHOW CREATE TABLE alembic_version;
SHOW CREATE TABLE students;
SHOW CREATE TABLE scores;
SHOW CREATE TABLE coupon_activations;
SELECT school_id, COUNT(*) FROM students GROUP BY school_id;
SELECT COUNT(*) FROM scores;
SELECT COUNT(*) FROM coupons WHERE is_used = 1;
SELECT COUNT(*) FROM coupon_activations;
```

3. Run the first two commands below. The expected current revision is `0004_enforce_school_code_uniqueness`, and head is `0005_grpms_v2`. The parent ID exceeds 32 characters. Verify the version column can store the parent before upgrading or reverting. If the schema is unversioned, divergent, missing the student/term unique constraint, or already partially migrated, stop and reconcile it. Do not blindly stamp a revision or run setup/reset scripts.

```bash
flask --app run db current
flask --app run db heads
```

4. Only after those checks pass, migrate the development copy and preview the backfill.

```bash
flask --app run db upgrade 0005_grpms_v2
flask --app run db current
flask --app run admission-backfill
```

5. Save the preview privately. Verify every school ID, active session, active term, missing count and skipped record. Resolve partial admission pairs and invalid calendars separately. The policy assigns each school's current active period to all existing students without a pair, including archived students. It cannot recover actual historical admissions. **Run before advancing to the next term.** Recheck that the calendar has not changed. Apply only on the reviewed development copy.

```bash
flask --app run admission-backfill --apply
flask --app run admission-backfill
```

6. The second preview should show zero missing for valid schools. Compare preflight totals and inspect sample admissions, activations, marks and release flags. Repeat the workflow tests below and record elapsed time. Do not publish private school counts or credentials in a public GitHub report.

### Recovery and production decision

If the upgrade fails, keep writes stopped. MariaDB DDL may commit in stages. Inspect the schema before retrying. Restore the tested backup and matching code for partial upgrades or any deployment that has accepted writes, reconciling new transactions first. A successful migration can be reversed on a disposable copy with `flask --app run db downgrade 0004_enforce_school_code_uniqueness`. This drops both admission fields and the submission evidence table. Preserve those records before rollback. Revert the application to the base commit in a separate checkout.

After development acceptance, obtain approval for a maintenance window of up to one week. Agree dates, notify schools, verify a fresh restorable backup and set a rollback deadline. Recheck the school mapping before advancing periods, pause writes, deploy the reviewed build, migrate, preview and separately approve the backfill. Check each role and compare counts before reopening. Keep any unused time for monitored support. No dates have been scheduled.

## Implementation record

- [Migration](../../../migrations/versions/0005_grpms_v2.py) adds nullable, indexed foreign keys from students.admission_session_id to academic_sessions.id and students.admission_term_id to terms.id. The score_entry_status primary key references scores.id with cascade on deletion. Allocation ID, assigned teacher ID, submitting user ID, component bit mask and latest UTC submission time are stored alongside it. Student, subject, term and session follow the unique score row. The migration performs no data backfill. The original unique activation key remains in place.
- app/models.py defines the new fields and ScoreEntryStatus. app/__init__.py registers the CLI. app/utils/periods.py validates exactly one active session and one matching active term. It sorts configured consecutive-year labels such as 2026/2027 by year and standard First, Second and Third terms by rank. Duplicate or unrecognised labels block activation for review. Missing calendar rows are never invented. Check for gaps manually.
- app/routes/admin.py uses this validation for manual and CSV admissions before account creation. Failed writes roll back. Bulk allocation now handles zero IDs, checks teacher ownership and rejects multiple teachers. app/templates/admin/allocations.html resets the review after teacher changes and wraps controls on small screens.
- app/routes/student.py and app/templates/student/dashboard.html show the earliest unactivated term from admission through the active term, including historical terms. Activations outside that range remain available through the original result gates. The server verifies school, student, term and unused code on every submission. It locks the student and coupon, conditionally claims the code and records activation in one transaction. It no longer calls the school-only validator with an unsupported second argument. Existing scores, release checks, activation history and transcript policy are retained.
- app/routes/platform.py and app/routes/cashier.py preserve zero IDs during historical generation, filtering and printing. app/templates/platform/coupon_register.html and app/templates/cashier/coupon_list.html preserve zero in print links.
- app/routes/teacher.py and app/templates/teacher/score_entry.html distinguish blanks from explicit zero before numeric conversion. Disabled fields are excluded. Legacy rows require an explicit review checkbox to save. Drafts are scoped by user, assignment, session and term. Existing grading and numeric blank handling remain. A sixth component has no input in the existing score form. Enabling it prevents a completed status pending review.
- app/utils/intelligence.py computes school-scoped counts and staff assignments. app/routes/admin.py exposes the read-only assistant to Admin and SuperAdmin. app/templates/admin/assistant.html, admin/base_admin.html, admin/dashboard.html, superadmin/base_superadmin.html and superadmin/dashboard.html provide navigation, filters, totals and expandable details. Exact section and All Sections matches count toward vacancies. Junior/Senior subjects against generic Secondary classes appear for review only. Inactive teacher profiles are excluded from the staff list. Current cohorts determine the denominator.
- app/utils/export.py and app/routes/admin.py add an active roster with registration numbers stored as text. app/templates/admin/students.html links it. app/routes/platform.py and app/routes/superadmin.py use Unicode-safe attachments. The SuperAdmin dashboard now shows the full export outside the title. The full workbook contains coupon codes and must be protected. requirements.txt adds openpyxl and the startup dependency PyMySQL. The precise original production export failure was not reproduced.
- app/templates/{student,cashier,teacher,superadmin}/notifications.html preserve whitespace, escape message text and wrap long words. Admin already had the formatting. No notification schema change.
- [Original handover](../handovers/GRPMS_Student_Admission_Period_and_Sequential_Coupon_Activation_Release_1_Handover.md) and [new tests](../../../tests/test_v2.py) accompany the candidate.

## Assistant configuration

The menu and local keyword interpretation work without a key. For optional classification, configure GRPMS_AI_ENDPOINT (trusted HTTPS chat-completions endpoint), GRPMS_AI_MODEL and GRPMS_AI_KEY in the environment after provider and retention review. Only words from a reporting vocabulary are sent. No school records or raw question are forwarded. A response can select only one of four report IDs. Counts and names are generated locally. Invalid or unavailable responses fall back to local classification. Use the dropdowns for exact parameters. This is a constrained reporting assistant, not a general chatbot. Configure application INFO logging for the minimal audit events. No live AI provider was called.

## Verification and open work

- Ran `DATABASE_URL=sqlite:// SECRET_KEY=testing python -m pytest -q --disable-warnings`. Baseline was 22 passing and two failures. Candidate was 45 passing and the same two failures. All 23 new cases passed. In tests/test_student_report_card_arabic.py the hidden-column and missing-name tests raise IndexError at line 22 before rendering. Left unchanged as unrelated. Existing SQLAlchemy deprecation warnings remain.
- Verified a local Flask CLI upgrade, preview, downgrade and re-upgrade against a disposable SQLite schema representing the parent. A separate populated round trip preserved the student registration number. Synthetic backfill assigned one inactive student at school 0, skipped school 2 without a valid calendar and staged zero changes on rerun. No real school mapping has been collected.
- Tests cover manual and CSV admissions, cross-session ordering, zero IDs, malformed calendars, prior-term redemption, duplicate/foreign codes, failed transactions, unreleased results, legacy marks, explicit zero, disabled components, staff and vacancy filters, access isolation, provider timeout, escaped notifications and both multilingual workbook downloads.
- Chromium layout checks at 360 and 1280 pixels showed no document overflow on the assistant, allocations, student directory, student dashboard and both admin dashboards. External assets were blocked. Repeat on a real phone with the school's longest names.
- Pending development checks include MariaDB migration and restore, simultaneous redemption of one code in two sessions, full-size Excel downloads, real academic calendars, live provider validation if selected, and school acceptance. Confirm only one concurrent claim succeeds, rejected coupons remain unused and results remain locked until released. Test a mid-term transfer, a school with ID zero, bulk re-submission, vacancies and corrected names against the roster. Record any exceptions before authorizing production.

**Sign-off** • Ready for development review only. Production, calendar rollover and maintenance scheduling remain pending.
