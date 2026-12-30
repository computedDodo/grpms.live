# GRPMS 2.0 • Second development candidate

**Grade6ix Tech Solutions · 30 December 2026 · For Termux development testing**

The starting point is the tested local commit `a511fd7`. Implementation commit `28fba34e7550edb65e24d134db0d99f67ed62b53` is on the local branch `release/grpms-2.0-rc2`. A documentation commit follows it. No GitHub push, database change on your phone, production deployment or maintenance booking has taken place.

## What changed

| Area | Previous behaviour | New behaviour |
|---|---|---|
| School access | Deactivate changed schools.is_active. Login checked the user's flag. | Suspend blocks login and the next request in an existing session. Reactivate restores school access while preserving individual account states. |
| School archive | No separate archive | Archive removes the school from the working list, preserves its records and blocks school access. Platform Admin opens School archive, chooses Restore and separately chooses Reactivate. No permanent delete was added. |
| Marks | Numeric zero and blank had different tracking but no absence code. | Mark one enabled component ABS or choose Mark all ABS. Submit Scores saves explicit absence separately from the numeric marks. |
| Profile | Staff sent manual requests. | Registration numbers open a profile dialog in staff lists and score entry. Guardian name, phone and up to 12 additional label/value pairs are supported. |
| Approval | No structured review | School Admin and SuperAdmin see a pending count on their dashboard and in Notifications. System notifications shows the requester, previous and proposed records, and decision history. |
| Feedback | Easy-to-miss inline messages | Shared portal forms show animated feedback and block repeat submits while busy. Handled application failures show a clean page or JSON message. Unexpected failures include a reference, time and route to share with support. |
| Navigation | SuperAdmin downloads on the dashboard | Both SuperAdmin downloads moved to Exports in the sidebar and mobile navigation. The school Admin's roster remains in Students. |
| Appearance | Primary actions varied by role | A consistent navy and blue action palette, status colours, responsive forms, student score cards on narrow screens, reduced-motion support and no visible version on the assistant. |

## Decisions worth reviewing

- An existing inactive school becomes **Suspended**. Check such schools before rollout because the previous flag did not fully block logins. Restoring an archived school does not immediately grant access. User accounts, scores, coupons, release flags and student archives are preserved.
- ABS contributes zero marks. It counts as an explicitly recorded component for completion. An explicit 0 also counts. A blank remains incomplete. A completely absent subject displays ABS on the result while contributing zero to the existing total and remaining in the average denominator. Numeric grades, ranking rules and calculations remain in place. Detailed reports and the Excel scores sheet distinguish ABS from zero. No old zero has been reclassified.
- Form masters can propose changes for active students in their assigned class. Other teachers see assigned classes read-only. Cashiers can read school profiles, including guardian details. School Admin and SuperAdmin can save directly. Archived student profiles are read-only. Additional fields belong to one student and are plain text. Review whether cashier access to guardian contacts fits your policy.
- A proposal is stored separately. Approval rechecks current records and assignment. Reject an outdated proposal and ask for another. Decisions record reviewer and time. The system inbox is internal. No email, SMS or automatic external notification is sent.
- Successful submission messages, validation feedback and profile actions use the shared dashboard interface. Client-side busy states reduce duplicate clicks. They cannot guarantee exactly-once delivery across independent devices or network retries. Proxy outages and server startup failures can happen outside Flask. For an uncertain submission, check the record before retrying.
- The deployment version belongs in release records and Git history. The school-facing portal does not need it. No G6Cart assets or styles were copied.

## Upgrade on Termux

These are instructions for the existing checkout. Run one command at a time. Keep the extracted files in `~/grpms-rc2`. The bundle includes history. The patch and source directory are alternative reference copies. Do not apply the patch after importing the bundle.

### 1. Stop only the development web server and inspect the checkout

If running, use `grpms2-stop`. Check that MariaDB is running and that the current checkout is clean at `a511fd7`. Stop if there are unexpected changes. Preserve local work before switching branches.

```bash
cd ~/grpms-v2-dev
git status --short --branch
git log -1 --oneline
mariadb-admin -u root ping
mariadb -u root grpms_v2_dev -e "SELECT DATABASE(), version_num FROM alembic_version;"
```

Expect `grpms_v2_dev` at `0005_grpms_v2`. The much earlier dump of grpms_dev predates your 2.0 tests. Take a fresh private backup of **grpms_v2_dev**. The following command refuses to overwrite a file with the same name.

```bash
(umask 077; set -C; mariadb-dump -u root --single-transaction --quick --no-tablespaces grpms_v2_dev > ~/grpms_v2_before_rc2.sql)
tail -n 1 ~/grpms_v2_before_rc2.sql
```

Check dump completion and verify recovery using a disposable database before migration. Never put the dump or .env in Git.

### 2. Import the candidate on a separate branch

```bash
git bundle verify ~/grpms-rc2/GRPMS-RC2.bundle
git fetch ~/grpms-rc2/GRPMS-RC2.bundle refs/heads/release/grpms-2.0-rc2
git switch -c release/grpms-2.0-rc2 FETCH_HEAD
source .venv/bin/activate
DATABASE_URL=sqlite:// python -m pytest -q --disable-warnings
```

There are no new dependencies. The temporary SQLite override above is only for the test command. Your existing local .env and startup scripts remain in place.

### 3. Verify the actual connection, then migrate only the development copy

```bash
python -c "from dotenv import load_dotenv; load_dotenv('.env'); from run import app,db; from sqlalchemy import text; ctx=app.app_context(); ctx.push(); print(db.session.execute(text('SELECT DATABASE()')).scalar()); ctx.pop()"
python -m flask --app run db current
python -m flask --app run db heads
```

Continue only if the connection is grpms_v2_dev, current is 0005_grpms_v2 and the only head is 0006_school_profiles. Record row counts before and after. Do not repeat the admission backfill or database import.

```bash
mariadb -u root grpms_v2_dev -e "SELECT (SELECT COUNT(*) FROM students) students,(SELECT COUNT(*) FROM scores) scores,(SELECT COUNT(*) FROM coupon_activations) activations;"
python -m flask --app run db upgrade 0006_school_profiles
python -m flask --app run db current
mariadb -u root grpms_v2_dev -e "SELECT (SELECT COUNT(*) FROM students) students,(SELECT COUNT(*) FROM scores) scores,(SELECT COUNT(*) FROM coupon_activations) activations;"
grpms2
```

The new revision adds nullable schools.archived_at, students.guardian_name, guardian_phone and profile_fields, score_entry_status.absence_mask and required_mask, plus the indexed profile_requests table. No historical data update runs. MariaDB DDL can commit in stages. If an error occurs, stop and inspect the actual schema before retrying.

### 4. Acceptance checks

1. Use a demo school. With a school user already signed in, suspend the school from another browser. Refresh the school user's page and try a fresh login. Archive, restore and reactivate. Confirm records remain and individually disabled accounts stay disabled.
2. On a disposable score row enter 0, ABS and a blank in different components. Submit, reload, check the report and Excel, then test a whole-subject absence. Compare totals with the agreed formula. Check that old zeros remain zeros.
3. Open a registration number as a form master, propose a name, guardian and extra field. Verify the official record is unchanged. Reject one request and approve another. Confirm ordinary staff cannot save and another school cannot review.
4. Try a double tap and a failed validation. Check the dialog, reference on a server failure, mobile layout and SuperAdmin Exports. Redact student details from screenshots.
5. Review the implementation before pushing the new branch. Keep production on its approved revision until a separate deployment decision.

### Recovery

Keep writes paused. A downgrade drops the new profile data, absence evidence and requests. It cannot recreate those records. Preserve new work separately. For a partial migration or failed verification, restore the verified pre-upgrade development backup into a clean database and verify it against the previous branch before reopening. Do not reset either existing database blindly.

## Verification performed here

- 60 automated tests passed with synthetic SQLite data. Deprecation warnings remain. Corrections to the old Arabic test fixture allow its two empty-result cases to run without changing the assertions.
- Rehearsed 0005 → 0006 → 0005 → 0006 on populated SQLite data and verified the original name, marks, release flag and tracking mask. Inspected generated MySQL DDL. MariaDB and production MySQL execution remain pending.
- Chromium exercised form-master submission, admin approval and ABS submission. Ten representative pages were checked at 360, 768 and 1280 pixels without page-width overflow. External assets were disabled. Real Android and large school datasets remain to be tested.
- Relevant code lives in app/routes/profiles.py, app/utils/feedback.py, app/static/portal.js, app/static/css/portal.css, the modified model, score, auth, platform and export routes and their templates. Migration and tests are in migrations/versions/0006_school_profiles.py and tests/test_rc2.py. The included patch lists all changes.
