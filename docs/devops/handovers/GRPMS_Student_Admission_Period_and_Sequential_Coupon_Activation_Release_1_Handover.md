# GRPMS Student Admission Period and Sequential Coupon Activation — Release 1

## DevOps Implementation Handover

**Project:** GRPMS (`grpms.live`)<br>
**Repository:** `https://github.com/computedDodo/grpms.live`<br>
**Target branch:** `main` (use the project's normal review/merge process)<br>
**Release:** 1<br>
**Document type:** Implementation request / DevOps handover<br>
**Status:** Approved for implementation planning; implementation has not yet been authorized by this document alone.

---

## 1. Purpose

Implement a reliable student admission-period record and enforce chronological coupon activation from that admission point onward.

The objective is to ensure that a student is not required to activate coupons for terms before the term in which the system considers the student admitted, while also preventing the student from skipping an outstanding eligible term.

This release includes:

- Admission-period fields for students.
- A controlled one-time backfill for students already in the database.
- Automatic admission-period assignment for future manual and CSV admissions.
- Sequential coupon activation across terms and academic sessions.
- Student dashboard support for activating the next eligible historical or current term.
- Correction of relevant zero-valued school/term ID handling in coupon generation.
- Automated and manual tests, documentation, and a formal implementation report.

Do not implement this as a client-side-only restriction. The server must enforce the activation rules.

## 2. Repository baseline and files already inspected

The following files were inspected on the repository's `main` branch during preparation:

- `app/models.py`
- `app/routes/admin.py`
- `app/routes/student.py`
- `app/routes/platform.py`
- `app/routes/superadmin.py`
- `app/templates/student/dashboard.html`
- `app/templates/platform/generate_coupons.html`

The inspected source included the student registration flows, academic setup, student dashboard and activation flow, and Platform Admin coupon-generation route.

Important baseline observations:

1. The current `Student` model does not contain explicit admission session or admission term fields.
2. Manual student registration and CSV bulk registration both create `Student` records in `app/routes/admin.py`.
3. The current student activation route is tied to the school's active term rather than an explicitly selected eligible term.
4. The student dashboard offers current-term coupon activation; historical results can be viewed, but historical outstanding terms cannot currently be activated through the student dashboard.
5. The Platform Admin coupon-generation route is designed to allow coupon generation for any term belonging to a selected school, including historical terms.
6. The coupon-generation route contains truthiness checks that can reject or mishandle valid IDs equal to `0`. This is relevant because a live school may have `school_id = 0`; term ID `0` must also be handled correctly wherever it is a valid database ID.
7. The academic setup route creates sessions and terms and allows the school SuperAdmin to mark a session and term active.

These are preparation findings, not proof that every production environment has identical code. Before changing code or deploying, inspect the current checked-out branch and compare it with the actual target environment.

## 3. Required admission-point policy

### 3.1 Existing students: one-time backfill

Before the next academic term begins, assign every existing student record an admission point using the active academic session and active term of that student's own school at the time the backfill is executed.

For each school:

- Identify that school's active academic session.
- Identify that school's active term.
- Verify that the active term belongs to the identified active session.
- Assign both IDs to each existing student in that school that does not already have an admission point.
- Do not assume that all schools share the same active session or term.
- Do not hardcode a school ID, session ID, or term ID.
- Do not infer admission periods from admission numbers, account creation timestamps, first score dates, current class, or first coupon activation.
- Do not rewrite, delete, or fabricate existing coupon activations, scores, or results.

The backfill must be safe, auditable, and repeatable. A rerun must not overwrite a student's already-populated admission point. If a school has no valid active session/term pair, or the pair is inconsistent, report that school and leave its students unchanged. Do not silently guess.

Include a dry-run/preview mechanism or a clearly documented preflight query so the operator can review the number of affected students and school-by-school active periods before committing the backfill.

The backfill should include all existing Student records, including inactive/archived students, unless a concrete schema or business rule makes that unsafe. Document any exclusions and their reason.

### 3.2 Future admissions

Every new student created after this release must receive the active session and active term of their school as their admission point at the time of registration.

This applies to both:

- Manual student registration.
- CSV bulk student registration.

Use the same school-scoped validation for both paths. If the school does not have a valid active session and active term, do not create the student record; report a clear error to the administrator. Avoid partially created User/Student records by using a transaction and rollback on failure.

Do not ask administrators to manually select an admission term in this release. The policy is automatic assignment from the school's active academic period.

## 4. Data model and migration requirements

Add explicit fields to `Student`:

- `admission_session_id`
- `admission_term_id`

Use appropriate foreign keys to the academic session and term tables, plus indexes where appropriate.

The implementation must preserve compatibility with existing student records during migration. Plan the migration so that adding the fields does not require an unsafe assumption that all records can immediately receive a valid value before the controlled school-by-school backfill.

The migration and backfill strategy must be documented. If the fields are initially nullable to permit safe migration/backfill, document whether and when the application enforces non-null values for newly created students. Do not introduce a database constraint that makes the controlled backfill impossible.

Validate that the admission term belongs to the admission session and that both belong to the student's school. Enforce this at the application/service layer and, where practical, with database constraints.

Do not create a second competing source of truth for admission period. If the implementation proposes an alternative model (for example, an enrollment-history table), explain why it is necessary and obtain approval before expanding scope.

## 5. Sequential activation policy

### 5.1 Eligibility boundary

A student's first eligible term is the student's recorded `admission_session_id` + `admission_term_id`.

Terms before that point are not required for coupon activation.

The student must then activate every subsequent eligible term in chronological order, continuing across academic sessions.

Examples:

- Student admitted in First Term: First Term, then Second Term, then Third Term, then the next session's First Term.
- Student admitted in Second Term: Second Term, then Third Term, then the next session's First Term. First Term of the admission session is not required.
- Student admitted in Third Term: Third Term, then the next session's First Term. First and Second Terms of the admission session are not required.

These examples illustrate the policy; the implementation must support the actual term records configured for a school.

### 5.2 Determine chronology correctly

Do not assume database primary-key IDs alone always represent academic chronology.

Create or use an explicit, deterministic ordering strategy for academic sessions and terms. For the standard school calendar, the term order is First Term, Second Term, Third Term. Session order must also be reliable.

Inspect the existing schema and academic setup before choosing the implementation. If current records do not contain sufficient information to determine session chronology reliably, do not silently infer it from arbitrary IDs. Propose the smallest safe approach and document it for approval.

The implementation must handle terms across session boundaries and must not mistake a term from another school as part of the student's sequence.

### 5.3 Next eligible term

For a student:

1. Load the student's admission session and admission term.
2. Build the chronologically ordered term sequence for that student's school, starting at the admission point.
3. Find the earliest term in that sequence for which the student has no valid `CouponActivation`.
4. That is the only term for which the student may activate a coupon next.
5. If every term through the school's current relevant academic period has been activated, report that no activation is currently due.

The server must calculate this independently for every activation request. Do not trust a term ID supplied by the browser without checking it against the server-calculated next eligible term.

### 5.4 Coupon validation and activation

Update the activation flow so the student can submit a coupon for the next eligible term, including an outstanding historical term.

Validate all of the following on the server:

- The authenticated user is a student and the student record is valid.
- The student belongs to the school associated with the coupon.
- The requested term belongs to the student's school.
- The requested term is exactly the student's next eligible unactivated term.
- The coupon belongs to that same school and requested term.
- The coupon is unused and otherwise valid under the existing coupon rules.
- No activation already exists for that student and term.
- Duplicate or concurrent submissions cannot create duplicate activations or consume a coupon incorrectly.

Use transactions and appropriate locking/uniqueness protections where needed. Preserve and respect the existing unique constraint on `(student_id, term_id)` in `CouponActivation`.

Do not weaken school isolation, coupon ownership checks, result-release rules, or authentication requirements.

### 5.5 Preserve existing records

Do not delete or rewrite existing `CouponActivation` records.

The new admission point establishes the boundary for future sequence enforcement. Existing activation records should count as already completed for their respective terms. The implementation must not manufacture missing historical activations.

If a legacy activation exists outside the newly assigned admission boundary, preserve it and document how it is treated. Do not silently alter it.

## 6. Student dashboard requirements

Update the student dashboard so students can understand and act on their next eligible activation.

Display, as appropriate:

- The student's admission session and admission term.
- The next term requiring coupon activation.
- A clear status for terms already activated.
- A coupon-entry/activation action for the next eligible term, even if that term is historical relative to the school's current active term.
- A clear message when activation is not currently due or when the admission point is missing/invalid and requires administrator attention.

Do not offer activation for later terms while an earlier eligible term remains outstanding.

Preserve the existing result-history experience. Coupon activation and result access are separate concerns: do not automatically grant access to unreleased results merely because a coupon has been activated. Continue to respect existing cashier result-release and eligibility rules.

Do not expose another student's records or term status.

## 7. Platform Admin historical coupon generation and zero-valued IDs

Inspect and correct the Platform Admin coupon-generation route and any related template/JavaScript as necessary.

In particular:

- Replace truthiness checks for integer IDs with explicit `is not None` checks where `0` is a valid ID.
- Check school selection, selected term loading, POST school lookup, and any related filtering.
- Ensure a school with ID `0` can be selected and can receive coupons.
- Ensure a term with ID `0` can be selected and can receive coupons.
- Keep strict validation that the selected term belongs to the selected school.
- Preserve the ability to generate coupons for historical terms.
- Ensure generated coupons are associated with the selected school and selected term.
- Check coupon listing/filtering paths for the same zero-ID bug if they are in the activation/generation workflow.

Do not change unrelated coupon pricing, commercial policy, or payment-settlement behaviour. Coupon activation is not proof that Grade6ix has received payment; do not add assumptions about automated payment verification.

## 8. Scope boundaries

Included:

- Student admission session/term fields.
- Safe migration and one-time backfill.
- Manual and CSV registration updates.
- Sequential activation logic.
- Student dashboard changes.
- Historical coupon activation support.
- Related school/term ID-zero fixes in coupon generation.
- Tests, documentation, and implementation report.

Not included unless separately approved:

- A full student enrollment-history or transfer-history system.
- Retroactive reconstruction of each existing student's true historical admission date.
- Changes to fees, subscription contracts, pricing, or payment settlement.
- Changes to score calculations, report-card logic, or result-release policy.
- Unrelated dashboard redesigns.
- Automatic activation of coupons.
- Deletion or rewriting of historical coupon or score records.

## 9. Security, reliability, and data-integrity requirements

- All student and term lookups must be school-scoped.
- Never trust client-submitted student IDs, school IDs, or term IDs without authorization and ownership checks.
- Enforce sequence rules server-side.
- Use database transactions for registration, coupon redemption, and activation.
- Handle concurrent activation attempts safely.
- Keep coupon codes and secrets out of logs.
- Do not expose student personal data in debug output.
- Do not silently skip invalid schools during backfill; produce an operator-readable report.
- Do not modify production data during development or testing.
- Use development data for tests and a reviewed backup/rollback plan before any production backfill.

## 10. Required test plan and acceptance criteria

The release is not complete until the following cases pass.

### Admission point

1. Existing students in a school with a valid active session/term receive that school's active pair in the one-time backfill.
2. Students in different schools receive their own school's active pair.
3. A school without an active session or active term is reported and its students remain unchanged.
4. A term that does not belong to the active session is rejected as an invalid pair.
5. Re-running the backfill does not overwrite already assigned admission points.
6. Inactive/archived students are handled according to the approved backfill policy and are reported.

### Future registration

7. Manual registration assigns the current active session and term automatically.
8. CSV registration assigns the same active pair to every successfully created student.
9. Registration fails safely when no valid active pair exists.
10. Failed registration leaves no orphaned User or Student rows.
11. School ID `0` works correctly.

### Sequence rules

12. A First-Term admission requires First, Second, and Third Term in order.
13. A Second-Term admission does not require the preceding First Term.
14. A Third-Term admission does not require preceding First or Second Terms.
15. A student cannot skip an outstanding eligible term.
16. After completing Third Term, the student can proceed to the next session's First Term.
17. A term before the admission point cannot be activated as the next required term.
18. A term belonging to another school cannot be activated.
19. Existing activation records are preserved and count as completed.
20. Duplicate and concurrent activation attempts do not consume multiple coupons or create duplicate activations.

### Dashboard and coupon generation

21. The dashboard displays the correct next eligible term.
22. Historical outstanding terms can be activated through the dashboard.
23. Later terms are not offered while an earlier eligible term remains outstanding.
24. Coupon activation alone does not bypass result-release restrictions.
25. Platform Admin can generate coupons for a historical term.
26. School ID `0` works in coupon generation.
27. Term ID `0` works wherever valid.
28. A coupon for the wrong school or term is rejected.

### Regression and quality

29. Existing login, student dashboard, result history, coupon activation and cashier release workflows continue to work.
30. Automated tests cover the new logic and critical edge cases.
31. No production data is changed as part of development testing.
32. The migration can be applied and, where practical, rolled back safely in the development environment.

Provide test output or reproducible test references. Do not mark a test as passed merely because the code was written.

## 11. Implementation sequence

Recommended order:

1. Inspect current `main`, current models, migrations, registration routes, coupon routes and deployment environment.
2. Design and implement the admission fields and migration.
3. Implement a dry-run/preflight and controlled backfill.
4. Implement a shared school-scoped admission-period resolver for manual and CSV registration.
5. Implement reliable academic chronology and next-eligible-term calculation.
6. Update server-side coupon activation validation and transaction handling.
7. Update the student dashboard.
8. Correct zero-ID handling in coupon generation and related paths.
9. Add and run tests.
10. Review the diff, migration, backfill output and security boundaries.
11. Prepare the implementation report described below.
12. Submit the work for review. Do not deploy to production or run the production backfill without explicit authorization.

## 12. Mandatory implementation report and GitHub record

**This is a mandatory deliverable, not an optional summary.**

The handover is the implementation request. After completing the work, DevOps must create a separate implementation report that records what was actually done.

### Required repository structure

Create and maintain the following documentation structure in the GRPMS repository:

```text
docs/
└── devops/
    ├── handovers/
    │   └── GRPMS_Student_Admission_Period_and_Sequential_Coupon_Activation_Release_1_Handover.md
    └── implementation-reports/
        └── GRPMS_Student_Admission_Period_and_Sequential_Coupon_Activation_Release_1_Implementation_Report.md
```

Save the completed implementation report at:

`docs/devops/implementation-reports/GRPMS_Student_Admission_Period_and_Sequential_Coupon_Activation_Release_1_Implementation_Report.md`

Commit the report to the same GitHub repository. If the folders do not exist, create them. Do not save the implementation report only on a local machine, in a chat, or in an untracked deployment directory.

### Required contents of the implementation report

The report must be written after implementation and must accurately document:

1. **Completion summary**
   - What was implemented.
   - What was not implemented.
   - Any approved deviations from this handover.

2. **Repository references**
   - Repository name and branch.
   - Final commit SHA(s).
   - Pull request link, if applicable.
   - Relevant file paths and line/function references.
   - Links to the migration, tests, and supporting documentation.

3. **Code changes**
   - Every changed or added application file.
   - What changed in each file and why.
   - Important functions, services, routes, templates and validation rules.
   - Any removed or deprecated behaviour.

4. **Database and migration record**
   - Migration filename/revision and parent revision.
   - Exact schema changes.
   - Foreign keys, indexes and constraints.
   - Backfill implementation and execution method.
   - Number of student records updated, grouped by school.
   - Schools skipped and reasons.
   - Confirmation that pre-existing coupon activations, scores and results were preserved.
   - Rollback or recovery procedure.

5. **Academic chronology**
   - How session order is determined.
   - How term order is determined.
   - How the next eligible term is calculated.
   - How missing, invalid or inconsistent academic-period data is handled.

6. **Coupon activation behaviour**
   - Server-side validation steps.
   - Transaction/concurrency protections.
   - How duplicate activations and wrong-school/wrong-term coupons are rejected.
   - How legacy activation records are treated.

7. **Testing evidence**
   - Tests added and exact test commands.
   - Tests executed and pass/fail results.
   - Any manual test scenarios and their outcomes.
   - Any tests not run and why.
   - Known test limitations. Never claim unexecuted tests passed.

8. **Deployment and operational notes**
   - Whether changes were tested in development.
   - Whether production deployment occurred; include date/time and commit if authorized.
   - Whether the production backfill was run; include operator, date/time, counts and outcome if authorized.
   - Backup and rollback references.
   - Any required post-deployment checks.

9. **Known limitations and follow-up work**
   - Remaining defects or risks.
   - Deferred items.
   - Recommended next steps.

10. **Sign-off**
    - Implementer/team.
    - Completion date.
    - Review status.
    - Explicit statement of whether the work is ready for review, ready for deployment, or deployed.

The report must distinguish clearly between **implemented**, **tested**, **deployed**, and **backfill executed**. These are separate statuses.

## 13. Completion package required from DevOps

When reporting completion, provide:

- Link to the implementation report committed at the required GitHub path.
- Pull request or commit references.
- Summary of changed files.
- Migration and backfill details.
- Test results.
- Any outstanding issues.
- Confirmation that production deployment and production backfill were not performed unless separately authorized.

A verbal “done” or a short chat response is not sufficient without the repository implementation report.

## 14. Production safety and authorization

This handover authorizes preparation and implementation work in the development workflow, subject to the project's normal review process. It does **not** authorize production deployment, production database migration, or production backfill.

Before production work:

- Review the final code and migration.
- Take and verify a production backup.
- Present the proposed backfill counts and school-by-school active session/term mapping.
- Confirm the rollback/recovery plan.
- Obtain explicit approval before deployment or data mutation.

Do not run a production backfill merely because the code is merged.

---

**End of handover.**
